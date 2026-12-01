"""Spot vs perp delta from 1m klines (D-058).

Per-minute delta = 2 x taker_buy_volume - volume (buyer-aggressor minus seller-aggressor
volume, base asset). Spot: `data/spot_klines` (this package's store). Perp: the ITERATION-8
aggressor store `data/klines_taker` and the paper engine's live kline store (taker-buy volume
kept since 2026-11-30), both read-only, plus an optional REST tail.

Windows are half-open [t0, t1) in minute open times, so "the 60 min before t" never contains
the minute starting at t.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.data import klines
from flowlevels.paper.feed import load_store

MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
COLS = ["minute_ts", "volume", "taker_buy_volume"]
SCHEMA = {"minute_ts": pl.Int64, "volume": pl.Float64, "taker_buy_volume": pl.Float64}


def _norm(df: pl.DataFrame) -> pl.DataFrame:
    if not df.height:
        return pl.DataFrame(schema=SCHEMA)
    return (
        df.select(COLS)
        .cast(SCHEMA)  # type: ignore[arg-type]
        .drop_nulls("taker_buy_volume")
        .unique("minute_ts", keep="first")
        .sort("minute_ts")
    )


def load_spot(root: Path, symbol: str, start: int, end: int) -> pl.DataFrame:
    """Spot minutes [start, end) from the spot store (`data/spot_klines`)."""
    return _norm(klines.load(root, symbol, start, end, cols=COLS))


def load_perp(
    data_dir: Path, symbol: str, start: int, end: int, tail: pl.DataFrame | None = None
) -> pl.DataFrame:
    """Perp minutes [start, end): klines_taker, then the paper live store (rows that carry the
    taker-buy volume), then a REST tail; the first source holding a minute wins."""
    parts = [klines.load(data_dir / "klines_taker", symbol, start, end, cols=COLS)]
    live = load_store(data_dir / "paper" / "klines", symbol, start)
    parts.append(live.filter(pl.col("minute_ts") < end))
    if tail is not None and tail.height:
        parts.append(tail.filter((pl.col("minute_ts") >= start) & (pl.col("minute_ts") < end)))
    return _norm(pl.concat([_norm(p) for p in parts]))


class Delta:
    """Prefix sums of delta and volume over sorted minutes: O(log n) window queries."""

    def __init__(self, df: pl.DataFrame) -> None:
        d = _norm(df)
        self.ts = d["minute_ts"].to_numpy().astype(np.int64)
        v = d["volume"].to_numpy().astype(float)
        tb = d["taker_buy_volume"].to_numpy().astype(float)
        self.cd = np.r_[0.0, np.cumsum(2.0 * tb - v)]
        self.cv = np.r_[0.0, np.cumsum(v)]
        self.end = int(self.ts[-1]) + MIN if len(self.ts) else None  # coverage end

    def window(self, t0: int, t1: int) -> tuple[float, float, int]:
        """(delta, volume, minutes present) of [t0, t1)."""
        i0 = int(np.searchsorted(self.ts, t0))
        i1 = int(np.searchsorted(self.ts, t1))
        return float(self.cd[i1] - self.cd[i0]), float(self.cv[i1] - self.cv[i0]), i1 - i0

    def complete(self, t0: int, t1: int) -> tuple[float, float] | None:
        """(delta, volume) of [t0, t1) when every minute is present, else None."""
        d, v, n = self.window(t0, t1)
        return (d, v) if n == (t1 - t0) // MIN else None


def series(dl: Delta, closes: list[int], mode: str, min_coverage: float) -> list[float | None]:
    """Cumulative delta at each bar close (ms): since the UTC day start ("day") or over the
    24 h before ("24h"). A close after the data is cut at the coverage end; a window with fewer
    than `min_coverage` of its minutes present is None (gap)."""
    out: list[float | None] = []
    for c in closes:
        if dl.end is None:
            out.append(None)
            continue
        t1 = min(c, dl.end)
        t0 = (c - 1) // DAY * DAY if mode == "day" else c - DAY
        want = (t1 - t0) // MIN
        if want <= 0:  # no minute of the window stored yet
            out.append(None)
            continue
        d, _, n = dl.window(t0, t1)
        out.append(d if n >= min_coverage * want else None)
    return out


def badge(spot: Delta, perp: Delta, minutes: int, min_imb: float, lead: float) -> dict[str, Any]:
    """Spot vs perp over the last `minutes` both sources hold. Imbalance = delta / volume.

    - "rozbieżne": opposite signs, both |imbalance| >= min_imb;
    - "spot prowadzi" / "perp prowadzi": that side's |imbalance| >= min_imb and >= lead x the
      other's (and not opposite as above);
    - "zgodne": otherwise (same sign at a similar strength, or both flat).
    """
    if spot.end is None or perp.end is None:
        return {"state": None}
    t1 = min(spot.end, perp.end)
    t0 = t1 - minutes * MIN
    s, p = spot.complete(t0, t1), perp.complete(t0, t1)
    if s is None or p is None:
        return {"state": None, "end": t1}
    rs = s[0] / s[1] if s[1] > 0 else 0.0
    rp = p[0] / p[1] if p[1] > 0 else 0.0
    return {
        "state": classify(rs, rp, min_imb, lead), "end": t1, "minutes": minutes,
        "spot_delta": s[0], "perp_delta": p[0], "spot_imb": rs, "perp_imb": rp,
    }  # fmt: skip


def classify(rs: float, rp: float, min_imb: float, lead: float) -> str:
    a, b = abs(rs), abs(rp)
    if a >= min_imb and b >= min_imb and rs * rp < 0:
        return "rozbieżne"
    if a >= min_imb and a >= lead * b:
        return "spot prowadzi"
    if b >= min_imb and b >= lead * a:
        return "perp prowadzi"
    return "zgodne"
