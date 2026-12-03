"""Stores (D-061), month files written atomically (new rows win on merge):

- `data/xflow/<source>/<YYYY-MM>.parquet`: minute_ts (open, ms), buy, sell (taker volume, BTC),
  trades (count of messages' trades), src ("live" | "archive"). A missing minute = not observed.
- `data/xflow/bitfinex_margin/<YYYY-MM>.parquet`: ts (Bitfinex MTS, ms), long, short (BTC).
"""

from __future__ import annotations

import datetime as dt
import fcntl
import os
from pathlib import Path

import polars as pl

from flowlevels.data.klines import write_atomic

SOURCES = ("coinbase_spot", "bybit_perp", "okx_perp", "bitfinex_spot")
MARGIN = "bitfinex_margin"
SCHEMA = {
    "minute_ts": pl.Int64,
    "buy": pl.Float64,
    "sell": pl.Float64,
    "trades": pl.Int64,
    "src": pl.String,
}
MSCHEMA = {"ts": pl.Int64, "long": pl.Float64, "short": pl.Float64}


def _month(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%Y-%m")


def _write(d: Path, df: pl.DataFrame, key: str, schema: dict[str, pl.DataType]) -> int:
    if not df.height:
        return 0
    d.mkdir(parents=True, exist_ok=True)
    # the live flush and the backfill process may merge into the same month file
    fd = os.open(d / ".merge.lock", os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        return _merge(d, df, key, schema)
    finally:
        os.close(fd)


def _merge(d: Path, df: pl.DataFrame, key: str, schema: dict[str, pl.DataType]) -> int:
    d.mkdir(parents=True, exist_ok=True)
    df = df.select(list(schema)).cast(schema)  # type: ignore[arg-type]
    n = 0
    for mk in sorted({_month(int(t)) for t in df[key].to_list()}):
        lo = int(dt.datetime.strptime(mk, "%Y-%m").replace(tzinfo=dt.UTC).timestamp() * 1000)
        nxt = dt.datetime.strptime(mk, "%Y-%m").replace(tzinfo=dt.UTC) + dt.timedelta(days=32)
        hi = int(nxt.replace(day=1).timestamp() * 1000)
        part = df.filter((pl.col(key) >= lo) & (pl.col(key) < hi))
        f = d / f"{mk}.parquet"
        if f.exists():
            part = pl.concat([part, pl.read_parquet(f).select(list(schema)).cast(schema)])  # type: ignore[arg-type]
        write_atomic(part.unique(key, keep="first").sort(key), f)
        n += 1
    return n


def write_minutes(root: Path, source: str, rows: pl.DataFrame) -> int:
    return _write(root / source, rows, "minute_ts", SCHEMA)  # type: ignore[arg-type]


def write_margin(root: Path, rows: pl.DataFrame) -> int:
    return _write(root / MARGIN, rows, "ts", MSCHEMA)  # type: ignore[arg-type]


def _load(d: Path, key: str, schema: dict[str, pl.DataType], start: int, end: int) -> pl.DataFrame:
    files = sorted(d.glob("*.parquet")) if d.is_dir() else []
    if not files:
        return pl.DataFrame(schema=schema)
    for attempt in range(3):  # a concurrent atomic replace never leaves a month without a file
        try:
            return (
                pl.scan_parquet(files)
                .filter((pl.col(key) >= start) & (pl.col(key) < end))
                .collect()
                .unique(key, keep="first")
                .sort(key)
            )
        except FileNotFoundError:
            if attempt == 2:
                raise
            files = sorted(d.glob("*.parquet"))
    return pl.DataFrame(schema=schema)


def load_minutes(root: Path, source: str, start: int, end: int) -> pl.DataFrame:
    """Rows with start <= minute_ts < end."""
    return _load(root / source, "minute_ts", SCHEMA, start, end)  # type: ignore[arg-type]


def first_minute(root: Path, source: str) -> int | None:
    """The oldest stored minute of a source (ms), None when nothing is stored."""
    files = sorted((root / source).glob("*.parquet"))
    if not files:
        return None
    try:
        v = pl.scan_parquet(files).select(pl.col("minute_ts").min()).collect().item()
    except (FileNotFoundError, pl.exceptions.ComputeError):  # a concurrent atomic replace
        return None  # (file gone, or metadata and pages read from two versions): no date
    return None if v is None else int(v)


def load_margin(root: Path, start: int, end: int) -> pl.DataFrame:
    return _load(root / MARGIN, "ts", MSCHEMA, start, end)  # type: ignore[arg-type]


def as_delta_frame(df: pl.DataFrame) -> pl.DataFrame:
    """minute_ts, volume, taker_buy_volume: the frame `shadow.cvd.Delta` reads."""
    return df.select(
        "minute_ts",
        (pl.col("buy") + pl.col("sell")).alias("volume"),
        pl.col("buy").alias("taker_buy_volume"),
    )
