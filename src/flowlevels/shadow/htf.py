"""HTF supply/demand zones (4H, 1D) and 4H swing take-outs, with their reaction (D-058).

Zones use the H1/M30 zone pattern of the rules (`method4.zones`: base candle i-1 before an
impulse i that leaves an FVG with i+1; the zone exists from the close of bar i+1) on UTC-aligned
4H / daily bars, but WITHOUT the 168 h expiry: a zone stays active until its first touch
(mitigation) = the first 1m candle at or after its creation that reaches the near edge (low <=
near for demand, high >= near for supply).

4H swings are strict n-bar fractals (`method4.fractals`), known at the close of bar j + n. A
swing is "taken out" by the first 1m candle after that whose high (low) goes beyond it. The
event is classified at the close of the 4H bar containing the take-out: a close back at or
inside the swing = SFP (expected direction against the take-out), a close beyond = breakout.

Reaction: from the event minute t (inclusive), over the next H hours, the maximum favorable and
adverse excursion from the zone's near edge / the swing level, in ATR(1h) as known at t
(`iteration1.hourly_atr`, complete hours only). Everything before t uses data < t only.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import polars as pl

from flowlevels.research.iteration1 import hourly_atr
from flowlevels.strategies import method4 as m4

MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
TF_MS = {"4h": 4 * HOUR, "1d": DAY}
NEVER_EXPIRES = 2**61  # max_age for method4.zones: no expiry


@dataclass
class HtfZone:
    tf: str  # "4h" | "1d"
    direction: int  # +1 demand, -1 supply
    near: float
    far: float
    created: int  # ms, close of bar i+1
    touch: int | None = None  # open of the first 1m candle reaching the near edge (< end)

    @property
    def low(self) -> float:
        return min(self.near, self.far)

    @property
    def high(self) -> float:
        return max(self.near, self.far)

    def as_dict(self) -> dict[str, Any]:
        return {
            "tf": self.tf, "dir": self.direction, "near": self.near, "far": self.far,
            "low": self.low, "high": self.high, "created": self.created, "touch": self.touch,
            "status": "fresh" if self.touch is None else "mitigated",
        }  # fmt: skip


class Minutes:
    """1m candles as numpy arrays (sorted, unique minute_ts)."""

    def __init__(self, m: pl.DataFrame) -> None:
        self.ts = m["minute_ts"].to_numpy().astype(np.int64)
        self.h = m["high"].to_numpy().astype(float)
        self.l = m["low"].to_numpy().astype(float)
        self.c = m["close"].to_numpy().astype(float)
        self.end = int(self.ts[-1]) + MIN if len(self.ts) else 0  # coverage end (exclusive)

    def idx(self, t: int) -> int:
        return int(np.searchsorted(self.ts, t))

    def first(self, t0: int, t1: int, level: float, above: bool, strict: bool) -> int | None:
        """Open of the first minute in [t0, t1) with high >(=) level (above) or low <(=) level."""
        i0, i1 = self.idx(t0), self.idx(t1)
        if i0 >= i1:
            return None
        if above:
            hit = self.h[i0:i1] > level if strict else self.h[i0:i1] >= level
        else:
            hit = self.l[i0:i1] < level if strict else self.l[i0:i1] <= level
        return int(self.ts[i0 + int(np.argmax(hit))]) if hit.any() else None


def _clip(m: pl.DataFrame, end: int) -> pl.DataFrame:
    return m.filter(pl.col("minute_ts") < end)


def zones(m: pl.DataFrame, tfs: list[str], since: int, end: int) -> list[HtfZone]:
    """HTF zones created in [since, end) from the 1m candles before `end`, with their first
    touch before `end`. `end` is capped at the candles' coverage (last minute + 1 min), so a
    zone never comes from a bar whose last minutes are not stored yet."""
    m = _clip(m, end)
    if not m.height:
        return []
    mins = Minutes(m)
    end = min(end, mins.end)
    out: list[HtfZone] = []
    for tf in tfs:
        b = m4.make_bars(m, TF_MS[tf])
        for p in m4.zones(b, NEVER_EXPIRES, tf):
            if not since <= p.start < end:
                continue
            z = HtfZone(tf, p.direction, p.near, p.far, p.start)
            z.touch = mins.first(p.start, end, p.near, above=p.direction < 0, strict=False)
            out.append(z)
    out.sort(key=lambda z: (z.created, z.tf, z.direction))
    return out


def atr_4h(m: pl.DataFrame, end: int, period: int = 14) -> float | None:
    """ATR(4h) = SMA(period) of the true range of the complete 4H bars before `end` (display
    only: the chart merges HTF zones closer than a fraction of it, D-065)."""
    step = TF_MS["4h"]
    h = (
        _clip(m, end // step * step)
        .with_columns((pl.col("minute_ts") // step * step).alias("b"))
        .group_by("b")
        .agg(pl.col("high").max(), pl.col("low").min(), pl.col("close").last())
        .sort("b")
        .tail(period + 1)
    )
    if h.height < period + 1:
        return None
    hi, lo, cl = (h[c].to_numpy().astype(float) for c in ("high", "low", "close"))
    pc = cl[:-1]
    tr = np.maximum(hi[1:] - lo[1:], np.maximum(abs(hi[1:] - pc), abs(lo[1:] - pc)))
    return float(tr.mean())


# --------------------------------------------------------------------------- swings


@dataclass
class SwingEvent:
    side: str  # "high" | "low"
    swing_ts: int  # open of the fractal bar j
    level: float
    confirmed: int  # close of bar j + n (known from)
    event_ts: int  # open of the take-out minute
    kind: str | None = None  # "sfp" | "breakout" | None (4H bar not closed yet)
    classify_ts: int | None = None  # close of the 4H bar containing the take-out

    @property
    def direction(self) -> int | None:
        """Expected direction: against the take-out for an SFP, with it for a breakout."""
        if self.kind is None:
            return None
        up = self.side == "high"
        return (1 if up else -1) * (1 if self.kind == "breakout" else -1)


def swing_events(m: pl.DataFrame, n: int, since: int, end: int) -> list[SwingEvent]:
    """Take-outs in [since, end) of 4H fractal swings, each swing at most once."""
    m = _clip(m, end)
    if not m.height:
        return []
    mins = Minutes(m)
    end = min(end, mins.end)
    step = TF_MS["4h"]
    b = m4.make_bars(m, step)
    is_hi, is_lo = m4.fractals(b.h, b.l, n)
    out: list[SwingEvent] = []
    for j in range(len(b.ts) - n):
        for side, flag, lvl in (("high", is_hi, b.h), ("low", is_lo, b.l)):
            if not flag[j]:
                continue
            conf = int(b.ts[j + n]) + step
            if conf >= end:
                continue
            level = float(lvl[j])
            t = mins.first(conf, end, level, above=side == "high", strict=True)
            if t is None or t < since:
                continue
            ev = SwingEvent(side, int(b.ts[j]), level, conf, t)
            bar0 = t // step * step
            if bar0 + step <= end:
                k = mins.idx(bar0 + step) - 1
                if k >= 0 and int(mins.ts[k]) >= bar0:
                    close = float(mins.c[k])
                    back = close <= level if side == "high" else close >= level
                    ev.kind, ev.classify_ts = ("sfp" if back else "breakout"), bar0 + step
            out.append(ev)
    out.sort(key=lambda e: (e.event_ts, e.side))
    return out


# --------------------------------------------------------------------------- reaction


class Atr1h:
    """ATR(1h) known at time t: complete hours only (`iteration1.hourly_atr`)."""

    def __init__(self, m: pl.DataFrame, period: int) -> None:
        self.known, self.atr = hourly_atr(m.select("minute_ts", "high", "low", "close"), period)

    def at(self, t: int) -> float | None:
        k = int(np.searchsorted(self.known, t, side="right")) - 1
        return float(self.atr[k]) if k >= 0 else None


def excursions(
    mins: Minutes, t: int, level: float, direction: int, atr: float | None, hours: Sequence[int]
) -> dict[str, float | None]:
    """mfe_<H>h / mae_<H>h in ATR(1h) from `level` over [t, t + H); None until the candles
    cover the whole horizon (or without an ATR)."""
    out: dict[str, float | None] = {}
    for hz in hours:
        t1 = t + hz * HOUR
        val: tuple[float | None, float | None] = (None, None)
        if atr and atr > 0 and mins.end >= t1:
            i0, i1 = mins.idx(t), mins.idx(t1)
            if i1 > i0:
                hi, lo = float(mins.h[i0:i1].max()), float(mins.l[i0:i1].min())
                up, down = (hi - level) / atr, (level - lo) / atr
                val = (up, down) if direction > 0 else (down, up)
        out[f"mfe_{hz}h"], out[f"mae_{hz}h"] = val
    return out
