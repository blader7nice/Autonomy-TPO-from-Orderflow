"""Binance USD-M perp open interest, 5-minute history (D-072; display and shadow logging only,
no rule reads it).

Source: public REST `GET /futures/data/openInterestHist?symbol&period=5m&limit&startTime`
(VERIFIED live 2026-12-02: fields sumOpenInterest (base), sumOpenInterestValue (USDT),
timestamp; a startTime older than 30 days is refused with HTTP 400; startTime alone returns
the newest `limit` samples, startTime + endTime the samples in that span; the response carries
no used-weight header). Polled by the shadow service every cycle for the six symbols; at start
the missing part of the last BACKFILL_DAYS is filled. Stored per symbol in
data/oi/<SYMBOL>.parquet (ts, oi, oi_value), rewritten atomically (a few thousand rows).

A sample's `timestamp` is taken as the time its value is known: an indicator at a bar's close
uses the newest sample at or before that close (and none older than MAX_AGE).
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

log = logging.getLogger(__name__)
MIN = 60_000
PERIOD = 5 * MIN
PATH = "/futures/data/openInterestHist"
PAGE = 500
BACKFILL_DAYS = 29  # the endpoint refuses a startTime older than 30 days
MAX_AGE = 10 * MIN  # a sample older than this at a bar close is not used
SCHEMA = {"ts": pl.Int64, "oi": pl.Float64, "oi_value": pl.Float64}


def path(data_dir: Path, symbol: str) -> Path:
    return data_dir / "oi" / f"{symbol}.parquet"


def parse(payload: Any) -> pl.DataFrame:
    rows = [(int(r["timestamp"]), float(r["sumOpenInterest"]), float(r["sumOpenInterestValue"]))
            for r in payload or []]  # fmt: skip
    return pl.DataFrame(rows, schema=SCHEMA, orient="row")


def load(
    data_dir: Path, symbol: str, start: int | None = None, end: int | None = None
) -> pl.DataFrame:
    f = path(data_dir, symbol)
    if not f.exists():
        return pl.DataFrame(schema=SCHEMA)
    df = pl.read_parquet(f)
    if start is not None:
        df = df.filter(pl.col("ts") >= start)
    if end is not None:
        df = df.filter(pl.col("ts") < end)
    return df


def _write(f: Path, df: pl.DataFrame) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    df.write_parquet(tmp)
    os.replace(tmp, f)


def update(rest: Any, data_dir: Path, symbol: str, now_ms: int,
           pace: Callable[[], None] = lambda: time.sleep(1.0)) -> int:  # fmt: skip
    """Fetch the samples after the newest stored one (or the last BACKFILL_DAYS); return the
    number of new rows. `rest`: a shadow.spot.SpotRest on the fapi base URL."""
    old = load(data_dir, symbol)
    first = now_ms - BACKFILL_DAYS * 86_400_000
    start = max(first, int(old["ts"].max()) + PERIOD) if old.height else first  # type: ignore[arg-type]
    got = []
    while start <= now_ms - PERIOD:
        # startTime alone returns the NEWEST `limit` samples; with endTime it pages forward
        # (VERIFIED live 2026-12-02)
        stop = min(start + (PAGE - 1) * PERIOD, now_ms)
        q = {"symbol": symbol, "period": "5m", "limit": PAGE, "startTime": start, "endTime": stop}
        page = parse(rest.get(PATH, q)).filter((pl.col("ts") >= start) & (pl.col("ts") <= stop))
        if page.height:
            got.append(page)
        start = stop + 1
        if start <= now_ms - PERIOD:
            pace()
    if not got:
        return 0
    new = pl.concat(got)
    df = pl.concat([old, new]).unique("ts", keep="last").sort("ts")
    _write(path(data_dir, symbol), df)
    return df.height - old.height


def at(df: pl.DataFrame, times_ms: list[int], col: str = "oi") -> list[float | None]:
    """The newest sample at or before each time (None when none within MAX_AGE)."""
    if not df.height or not times_ms:
        return [None] * len(times_ms)
    ts = df["ts"].to_numpy()
    v = df[col].to_numpy()
    out: list[float | None] = []
    for t in times_ms:
        i = int(np.searchsorted(ts, t, side="right")) - 1
        out.append(float(v[i]) if i >= 0 and t - int(ts[i]) <= MAX_AGE else None)
    return out
