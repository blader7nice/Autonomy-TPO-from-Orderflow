"""Candle store: Binance USD-M 1m klines per symbol and month (candles only, no orderflow).

Layout: `<data_dir>/klines/<SYMBOL>/<YYYY-MM>.parquet` with columns minute_ts (open time,
ms), open, high, low, close, volume (base asset). Complete past months come from the monthly
archive; the current month from daily files up to a given last day (a partial month file is
named `<YYYY-MM>.partial-<DD>.parquet` and replaced when a later fill runs). Downloads are
sha256-verified by the adapter; the raw zip is deleted after parsing.

Writes are atomic: a month file is written to a temp file in the same directory (not matching
`*.parquet`, so readers never see it), fsynced and moved into place with os.replace; older
partial files of the month are deleted only after that replace succeeded. A reader therefore
always sees the old files, or the new file (plus, for a moment, an older partial: readers
deduplicate on minute_ts), never a month with no file.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
import shutil
from collections.abc import Callable
from pathlib import Path

import polars as pl

from flowlevels.venues.base import VenueAdapter

log = logging.getLogger(__name__)
COLS = ["minute_ts", "open", "high", "low", "close", "volume"]
# Aggressor volume store (ITERATION-8, D-054): `<data_dir>/klines_taker/<SYMBOL>/<YYYY-MM>.parquet`
# with the base-asset volume and the taker-buy (buyer-aggressor) volume of every 1m kline.
TAKER_COLS = ["minute_ts", "volume", "taker_buy_volume"]


def _norm(df: pl.DataFrame, cols: list[str] = COLS) -> pl.DataFrame:
    return (
        df.rename({"open_time": "minute_ts"})
        .select(cols)
        .unique("minute_ts", keep="first")
        .sort("minute_ts")
    )


def month_files(root: Path, symbol: str) -> list[Path]:
    return sorted((root / symbol).glob("*.parquet"))


def partial_files(root: Path, symbol: str, year: int, month: int) -> list[Path]:
    return sorted((root / symbol).glob(f"{year:04d}-{month:02d}.partial-*.parquet"))


def write_atomic(df: pl.DataFrame, path: Path) -> Path:
    """Write `df` to `path` atomically: same-directory temp file, fsync, os.replace, then
    fsync the directory so the rename itself is durable."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        df.write_parquet(tmp)
        with open(tmp, "rb") as f:
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    return path


def _commit(
    df: pl.DataFrame,
    out: Path,
    old_partials: list[Path],
    check: Callable[[pl.DataFrame], None] | None,
) -> Path:
    """Check (raises -> nothing written or deleted), write atomically, then drop the older
    partial files of the month."""
    if check is not None:
        check(df)
    write_atomic(df, out)
    for p in old_partials:
        if p != out:
            p.unlink(missing_ok=True)
    return out


async def fill_month(
    adapter: VenueAdapter,
    root: Path,
    symbol: str,
    year: int,
    month: int,
    last_day: dt.date,
    cols: list[str] = COLS,
    check: Callable[[pl.DataFrame], None] | None = None,
) -> Path | None:
    """Ensure the month is stored. Returns the parquet path, or None if no data exists.

    `check` sees the new month frame before anything is written; raising aborts the fill and
    leaves the existing files untouched (used to verify a monthly archive against the partial
    file it replaces)."""
    d = root / symbol
    d.mkdir(parents=True, exist_ok=True)
    full = d / f"{year:04d}-{month:02d}.parquet"
    if full.exists():
        return full
    first = dt.date(year, month, 1)
    nxt = dt.date(year + (month == 12), month % 12 + 1, 1)
    tmp = d / "_raw"
    tmp.mkdir(exist_ok=True)
    try:
        if nxt - dt.timedelta(days=1) <= last_day:
            try:
                z = await adapter.download_klines_1m_month(symbol, year, month, tmp)
            except Exception as exc:  # 404 for symbols not listed that month
                log.warning("no monthly klines %s %04d-%02d: %s", symbol, year, month, exc)
                return None
            df = _norm(adapter.read_klines_file(z), cols)
            return _commit(df, full, partial_files(root, symbol, year, month), check)
        old = partial_files(root, symbol, year, month)  # kept until the new file is in place
        parts = []
        day = first
        while day <= last_day:
            try:
                z = await adapter.download_klines_1m_day(symbol, day, tmp)
                parts.append(_norm(adapter.read_klines_file(z), cols))
                z.unlink()
            except Exception as exc:
                log.warning("no daily klines %s %s: %s", symbol, day, exc)
            day += dt.timedelta(days=1)
        if not parts:
            return None
        out = d / f"{year:04d}-{month:02d}.partial-{last_day.day:02d}.parquet"
        return _commit(pl.concat(parts).unique("minute_ts").sort("minute_ts"), out, old, check)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


async def fill_range(
    adapter: VenueAdapter,
    root: Path,
    symbol: str,
    start: dt.date,
    end: dt.date,
    cols: list[str] = COLS,
) -> list[Path]:
    out = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        p = await fill_month(adapter, root, symbol, y, m, end, cols)
        if p is not None:
            out.append(p)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def load(
    root: Path, symbol: str, start_ms: int, end_ms: int, cols: list[str] = COLS
) -> pl.DataFrame:
    """1m rows with start_ms <= minute_ts < end_ms (sorted, unique). A file a concurrent fill
    removes between listing and reading (an older partial) is handled by listing again."""
    for attempt in range(3):
        files = month_files(root, symbol)
        if not files:
            break
        lf = pl.scan_parquet(files).filter(
            (pl.col("minute_ts") >= start_ms) & (pl.col("minute_ts") < end_ms)
        )
        try:
            return lf.collect().unique("minute_ts").sort("minute_ts")
        except FileNotFoundError:
            if attempt == 2:
                raise
    return pl.DataFrame(schema={c: pl.Int64 if c == "minute_ts" else pl.Float64 for c in cols})
