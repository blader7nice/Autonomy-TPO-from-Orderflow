"""Values for the chart's crosshair readout, per bar.

- **TPO levels:** prior-day and prior-week VAH/POC/VAL in force on each bar's UTC day. They
  are computed with the rule code itself (`method4.static_levels`) on the same 1m candles the
  engine uses.
- **Session VWAP:** UTC day, typical price (H+L+C)/3 weighted by 1m volume, as of the bar's
  close. It is display only and not a rule input.
- **Zone history:** the H1/M30 demand/supply zones of the last N days with their life cycle
  (`rule_zones`), built with the rule code (`method4.zones`, `method5.first_touch`).

The 4H/daily EMA50 readout comes from the engine's own chart payload (in the browser). The
independent cross-check of all of these is `flowlevels.paper.verify`.
"""

from __future__ import annotations

import threading
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method5 as m5

DAY = m4.DAY
NEVER = 2**62
NAMES = ("pdVAH", "pdPOC", "pdVAL", "pwVAH", "pwPOC", "pwVAL")
_lock = threading.Lock()
_levels: dict[tuple[str, int], dict[str, float]] = {}  # completed inputs only, never change
_zones: dict[str, tuple[tuple[int, int, int], list[dict[str, Any]]]] = {}  # newest per symbol


def rule_levels(
    cfg: AppConfig, symbol: str, df: pl.DataFrame, days: list[int]
) -> dict[int, dict[str, float]]:
    """{UTC day: {pdVAH, ..., pwVAL}} by the rule code; days without data are left out."""
    if not df.height:
        return {}
    last = int(df["minute_ts"][-1])
    with _lock:
        todo = sorted({d for d in days if (symbol, d) not in _levels and d <= last})
    if todo:
        lv = m4.static_levels(df, todo, cfg, symbol)
        for d in todo:
            vals: dict[str, float] = {}
            if d in lv.day:
                va = lv.day[d]
                vals.update(pdVAH=va.vah, pdPOC=va.poc, pdVAL=va.val)
            w0 = m4.week_start(d)
            if w0 in lv.week:
                wv = lv.week[w0]
                vals.update(pwVAH=wv.vah, pwPOC=wv.poc, pwVAL=wv.val)
            with _lock:
                _levels[(symbol, d)] = vals
    with _lock:
        return {d: _levels[(symbol, d)] for d in days if (symbol, d) in _levels}


def session_vwap(df: pl.DataFrame, times_ms: list[int]) -> list[float | None]:
    """UTC-session VWAP after the last 1m candle that closes by each time (None if the
    session has no candle yet or no volume)."""
    if not df.height or not times_ms:
        return [None] * len(times_ms)
    lo = (min(times_ms) - 1) // DAY * DAY
    d = df.filter(pl.col("minute_ts") >= lo)
    ts = d["minute_ts"].to_numpy()
    if not len(ts):
        return [None] * len(times_ms)
    v = d["volume"].to_numpy()
    pv = (d["high"].to_numpy() + d["low"].to_numpy() + d["close"].to_numpy()) / 3.0 * v
    day = ts // DAY
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    seg = np.cumsum(np.r_[True, day[1:] != day[:-1]]) - 1
    cpv, cv = np.cumsum(pv), np.cumsum(v)
    base_pv = (cpv[starts] - pv[starts])[seg]
    base_v = (cv[starts] - v[starts])[seg]
    out: list[float | None] = []
    for t in times_ms:
        i = int(np.searchsorted(ts, t - 60_000, side="right")) - 1  # minute closes <= t
        if i < 0 or day[i] != (t - 1) // DAY:
            out.append(None)
            continue
        vol = cv[i] - base_v[i]
        out.append(float((cpv[i] - base_pv[i]) / vol) if vol > 0 else None)
    return out


def for_chart(
    cfg: AppConfig,
    symbol: str,
    step_ms: int,
    bars: list[list[float]],
    end_ms: int,
    df: pl.DataFrame,
) -> dict[str, Any]:
    if not bars or not df.height:
        return {"vwap": [], "levels": {}, "coverage": None}
    cov = int(df["minute_ts"][-1]) + 60_000
    closes = [min(int(b[0]) * 1000 + step_ms, end_ms, cov) for b in bars]
    days = sorted({int(b[0]) * 1000 // DAY * DAY for b in bars})
    lv = rule_levels(cfg, symbol, df, days)
    return {
        "vwap": session_vwap(df, closes),
        "levels": {str(d // 1000): [lv[d].get(n) for n in NAMES] for d in days if d in lv},
        "names": list(NAMES),
        "coverage": cov // 1000,
    }


def zone_life(p: m4.POI, b30: m4.Bars, end: int) -> dict[str, Any]:
    """Life cycle of one zone as of `end` (display; the rules only use "fresh" and the
    first touch):

    - fresh: not touched yet and younger than its life (168 h): an active POI;
    - tested: the first 15m bar reaching the near edge (`first_touch_ts`). The rules take only
      this first test (T2: the touch bar + 2 bars; T1: a sweep after it), so it is no longer a
      fresh POI;
    - invalidated: broken (the first closed 30m bar from the touch bar on that closes beyond
      the far edge) or expired (life over). "Broken" is information only: no rule uses it.
    """
    touch = p.first_touch_ts if p.first_touch_ts < NEVER else None
    broken = None
    if touch is not None:
        i0 = int(np.searchsorted(b30.ts, touch // m4.M30 * m4.M30))
        i1 = int(np.searchsorted(b30.close_ts, min(end, p.end), side="right"))
        c = b30.c[i0:i1]
        hit = c < p.far if p.direction > 0 else c > p.far
        if hit.any():
            broken = int(b30.close_ts[i0 + int(np.argmax(hit))])
    if broken is not None:
        status, reason, changed = "invalidated", "broken", broken
    elif p.end <= end:
        status, reason, changed = "invalidated", "expired", p.end
    elif touch is not None:
        status, reason, changed = "tested", "first_test", touch
    else:
        status, reason, changed = "fresh", "", None
    return {
        "tf": p.kind.removeprefix("zone_"),
        "dir": p.direction,
        "near": p.near,
        "far": p.far,
        "created": p.start,
        "expires": p.end,
        "touch": touch,
        "broken": broken,
        "status": status,
        "reason": reason,
        "changed": changed,
    }


def rule_zones(
    cfg: AppConfig, symbol: str, df: pl.DataFrame, end: int, days: int
) -> list[dict[str, Any]]:
    """Zones created in [end - days, end) with their life cycle as of `end` (1m candles
    before `end` only), oldest first. Same functions the engine runs in `method5.prepare`;
    a zone depends on three bars only, so a tail of the candles gives the same zones."""
    i5 = cfg.iteration5
    since = end - days * DAY
    lo = since // m4.H1 * m4.H1 - 4 * m4.H4  # >= 3 bars of every zone timeframe before `since`
    m = df.filter((pl.col("minute_ts") >= lo) & (pl.col("minute_ts") < end))
    if not m.height:
        return []
    b15, b30 = m4.make_bars(m, m4.M15), m4.make_bars(m, m4.M30)
    out = []
    for tf in i5.zone_timeframes:
        for p in m4.zones(m4.make_bars(m, m4.TF_MS[tf]), i5.zone_max_age_h * m4.H1, f"zone_{tf}"):
            if since <= p.start < end:
                m5.first_touch(p, b15)
                out.append(zone_life(p, b30, end))
    out.sort(key=lambda z: (z["created"], z["tf"] != "1h", z["dir"]))
    return out


def zones_cached(
    cfg: AppConfig, symbol: str, df: pl.DataFrame, end: int, days: int
) -> list[dict[str, Any]]:
    """`rule_zones`, cached per symbol until the end time or the candles change."""
    key = (end, days, int(df["minute_ts"][-1]) if df.height else 0)
    with _lock:
        hit = _zones.get(symbol)
    if hit and hit[0] == key:
        return hit[1]
    z = rule_zones(cfg, symbol, df, end, days)
    with _lock:
        _zones[symbol] = (key, z)
    return z
