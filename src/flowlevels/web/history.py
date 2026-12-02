"""Older chart bars for lazy history (D-061, display only).

The engine's chart cache holds the newest 400 bars per timeframe. Scrolling left on 15m / 30m /
1h loads older bars built from the same stored 1m candles with the engine's own bar builder
(`method4.make_bars`), back to the first bar of the 4H chart (the "4H view start"). EMA points
come from the 4H chart payload (the 4H / daily EMA50 in force are the same series for every
timeframe). Only closed bars exist before the cache's first bar, so nothing here looks ahead.
"""

from __future__ import annotations

from typing import Any

import polars as pl

from flowlevels.strategies.method4 import make_bars

LAZY_TFS = ("1m", "5m", "15m", "30m", "1h")  # 1m / 5m: BTC only (D-068)


def bars_between(df: pl.DataFrame, step: int, start_s: int, before_s: int) -> list[list[float]]:
    """Bars with open time in [start_s, before_s) (seconds), from 1m candles."""
    lo, hi = start_s * 1000 // step * step, before_s * 1000
    m = df.filter((pl.col("minute_ts") >= lo) & (pl.col("minute_ts") < hi))
    if not m.height:
        return []
    b = make_bars(m, step)
    return [[int(t) // 1000, float(o), float(h), float(low), float(c)]
            for t, o, h, low, c in zip(b.ts, b.o, b.h, b.l, b.c, strict=True)]  # fmt: skip


def older(df: pl.DataFrame, step: int, before_s: int, floor_s: int, limit: int,
          h4: dict[str, Any]) -> dict[str, Any]:  # fmt: skip
    """Up to `limit` bars before `before_s`, not earlier than `floor_s`; `done` when the floor
    is reached. EMA points from the 4H payload `h4` with time < before_s."""
    start_s = max(floor_s, before_s - limit * step // 1000)
    bars = bars_between(df, step, start_s, before_s) if start_s < before_s else []
    first = bars[0][0] if bars else before_s
    ema = {k: [p for p in h4.get(k, []) if first - 86_400 <= p[0] < before_s]
           for k in ("ema4", "emad")}  # fmt: skip
    return {"bars": bars, **ema, "floor": floor_s, "done": start_s <= floor_s}
