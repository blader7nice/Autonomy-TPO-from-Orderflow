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


def anchor(t: int, mode: str) -> int:
    """Start of the CVD window ending at t: the UTC day start of the minute before t ("day":
    t = 00:00 closes the previous day) or t - 24 h ("24h")."""
    return (t - 1) // DAY * DAY if mode == "day" else t - DAY


def value_at(
    dl: Delta, t: int, mode: str, min_coverage: float, t0: int | None = None
) -> float | None:
    """Cumulative delta over [t0, t) (t0 = `anchor(t, mode)` by default), or None when t is
    past the stored data or fewer than `min_coverage` of the window's minutes are present.
    An empty window (a day start) is exactly 0.0 when the minute starting at t is stored."""
    if dl.end is None or t > dl.end:
        return None
    t0 = anchor(t, mode) if t0 is None else t0
    want = (t - t0) // MIN
    if want <= 0:
        return 0.0 if dl.window(t, t + MIN)[2] else None
    d, _, n = dl.window(t0, t)
    return d if n >= min_coverage * want else None


def value_cov(
    dl: Delta, t: int, mode: str, t0: int | None = None
) -> tuple[float | None, float | None]:
    """(cumulative delta over [t0, t), share of the window's minutes present). The value is
    given whenever at least one minute is present (exact only at coverage 1.0); a day start
    is (0.0, 1.0) when the minute starting at t is stored. (None, None) without data."""
    if dl.end is None or t > dl.end:
        return None, None
    t0 = anchor(t, mode) if t0 is None else t0
    want = (t - t0) // MIN
    if want <= 0:
        return (0.0, 1.0) if dl.window(t, t + MIN)[2] else (None, None)
    d, _, n = dl.window(t0, t)
    return (d, n / want) if n else (None, None)


def series_cov(
    dl: Delta, points: list[int], mode: str
) -> tuple[list[float | None], list[float | None]]:
    """`series` without the coverage cut: values plus the share of minutes behind each."""
    vals: list[float | None] = []
    covs: list[float | None] = []
    for t in points:
        v, c = value_cov(dl, t, mode, t0=t if mode == "day" and t % DAY == 0 else None)
        vals.append(v)
        covs.append(None if c is None else round(c, 4))
    return vals, covs


def day_totals_cov(dl: Delta, points: list[int]) -> list[float | None]:
    """`day_totals` without the coverage cut (the end of each day's line, partial or not)."""
    return [value_cov(dl, t, "day")[0] if t % DAY == 0 else None for t in points]


def series(dl: Delta, points: list[int], mode: str, min_coverage: float) -> list[float | None]:
    """CVD at each time point (ms, a bar open time): the delta of [UTC day start, t) ("day",
    so 00:00 is exactly 0) or of [t - 24 h, t) ("24h")."""
    out: list[float | None] = []
    for t in points:
        if mode == "day" and t % DAY == 0:
            out.append(value_at(dl, t, mode, min_coverage, t0=t))  # new day: 0
        else:
            out.append(value_at(dl, t, mode, min_coverage))
    return out


def day_totals(dl: Delta, points: list[int], min_coverage: float) -> list[float | None]:
    """Day mode: at each point that is a UTC day start, the previous day's full total (the
    end of that day's line); None elsewhere."""
    return [value_at(dl, t, "day", min_coverage) if t % DAY == 0 else None for t in points]


def badge(
    spot: Delta, perp: Delta, minutes: int, min_imb: float, lead: float,
    names: tuple[str, str] = ("spot", "perp"),
) -> dict[str, Any]:  # fmt: skip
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
        "state": classify(rs, rp, min_imb, lead, names), "end": t1, "minutes": minutes,
        "spot_delta": s[0], "perp_delta": p[0], "spot_imb": rs, "perp_imb": rp,
    }  # fmt: skip


def classify(rs: float, rp: float, min_imb: float, lead: float,
             names: tuple[str, str] = ("spot", "perp")) -> str:  # fmt: skip
    a, b = abs(rs), abs(rp)
    if a >= min_imb and b >= min_imb and rs * rp < 0:
        return "rozbieżne"
    if a >= min_imb and a >= lead * b:
        return f"{names[0]} prowadzi"
    if b >= min_imb and b >= lead * a:
        return f"{names[1]} prowadzi"
    return "zgodne"
