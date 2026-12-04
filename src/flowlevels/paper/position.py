"""Open positions as the rules manage them now (D-076, display only).

The paper rules never store the stop in force after TP1; it follows from the trade, its
variant's exit rule and the 1m candles since the entry. This module recomputes it with the
same rules as the strategy simulators (`method5.simulate_split`, `method8.simulate_be`,
`method9.simulate`) and never feeds anything back into them:

- trail (variants a, c): after TP1 the runner's stop = max(initial stop, best price since the
  TP1 minute - 1.5 x ATR(1h) at the entry) for a long (mirrored for a short), the best price
  taken over completed 1m candles from the TP1 minute on; it never moves to break-even on its
  own, only when the trail passes the entry;
- lvl (variants b, d): the initial stop for the whole trade;
- be (variants e, f, g): after TP1 the runner's stop = entry + round-trip cost (break-even).

`locked_r` = the trade's net R (after costs, as the ledger) if the stop in force were hit now:
the TP1 half at TP1 plus the rest at the stop (the whole position before TP1).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.research.iteration1 import round_trip_cost
from flowlevels.research.report import apply_costs

MIN = 60_000
G_TRIGGER = "P1M"  # variant g (method9.TRIGGER)
STOP_NAMES = {"initial": "początkowy", "trail": "trail", "be": "break-even"}  # Polish (dashboard)


def exit_mode(t: dict[str, Any]) -> str:
    """'trail' (a, c), 'lvl' (b, d) or 'be' (e, f, g)."""
    if str(t.get("trigger")) in ("SFP", "SFP2", G_TRIGGER):
        return "be"
    return str(t["config"]).split("|")[-1]


def is_g(t: dict[str, Any]) -> bool:
    return str(t.get("trigger")) == G_TRIGGER


def tp1_fraction(cfg: AppConfig, t: dict[str, Any]) -> float:
    if is_g(t):
        return cfg.iteration9.tp1_fraction
    if exit_mode(t) == "be":
        return cfg.iteration8.tp1_fraction
    return cfg.iteration5.tp1_fraction


def be_price(cfg: AppConfig, t: dict[str, Any]) -> float:
    """Break-even stop of e / f (entry + taker round trip) and g (maker + taker, method9)."""
    entry, d = float(t["entry"]), int(t["direction"])
    if is_g(t):
        from flowlevels.strategies.method9 import rt_cost

        return entry + d * rt_cost(cfg, str(t["symbol"]), entry)
    return entry + d * round_trip_cost(cfg, str(t["symbol"]), entry)


def net_r(
    cfg: AppConfig,
    t: dict[str, Any],
    legs: list[tuple[float, float, bool]],
) -> float:
    """Net R of the trade closed by `legs` [(fraction, price, maker exit)] with the ledger's cost
    model (`report.apply_costs`, default scenario). Maker flags only matter for variant g."""
    fr = legs[0][0] if len(legs) == 2 else 1.0
    x1, x2 = legs[0][1], legs[-1][1]
    row: dict[str, Any] = {
        "valid": True, "symbol": str(t["symbol"]), "direction": int(t["direction"]),
        "entry": float(t["entry"]), "r_unit": float(t["r_unit"]),
        "session": int(t["entry_ts"]) // 86_400_000 * 86_400_000,
        "exit_px": fr * x1 + (1 - fr) * x2,
    }  # fmt: skip
    if is_g(t):
        row.update(entry_maker=True, tp1_frac=fr, x1_px=x1, x2_px=x2,
                   x1_maker=legs[0][2], x2_maker=legs[-1][2])  # fmt: skip
    out = apply_costs(pl.DataFrame([row]), cfg, only=("default",))
    return float(out["net_r_default"][0])


def trail_dist(cfg: AppConfig, t: dict[str, Any], k: float | None = None) -> float:
    return (cfg.iteration5.trail_k_atr if k is None else k) * float(t["atr1h"])


def effective_stop_df(cfg: AppConfig, t: dict[str, Any], m: pl.DataFrame) -> dict[str, Any] | None:
    """`effective_stop` from a 1m candle frame (minute_ts, high, low, ...)."""
    if not m.height:
        return None
    cols = [m[c].to_numpy() for c in ("minute_ts", "high", "low")]
    return effective_stop(cfg, t, *cols)


def effective_stop(
    cfg: AppConfig, t: dict[str, Any], ts: np.ndarray, hi: np.ndarray, lo: np.ndarray
) -> dict[str, Any] | None:
    """The stop in force for the next minute of an open trade, from the closed 1m candles
    (sorted open times `ts`, highs, lows). None if the candles do not reach the entry."""
    if t.get("status") != "open" or not len(ts):
        return None
    d, entry, stop0 = int(t["direction"]), float(t["entry"]), float(t["stop"])
    e_ts = int(t["entry_ts"])
    i0 = int(np.searchsorted(ts, e_ts))
    if i0 >= len(ts):
        return None
    mode, tp1_hit = exit_mode(t), bool(t.get("tp1_hit"))
    fr = tp1_fraction(cfg, t)
    stop, kind, best, dist = stop0, "initial", None, None
    if tp1_hit and mode == "be":
        stop, kind = be_price(cfg, t), "be"
    elif tp1_hit and mode == "trail" and t.get("x1_ts") is not None:
        kt = int(np.searchsorted(ts, int(t["x1_ts"])))
        fav = (hi if d > 0 else lo)[kt:]
        if len(fav):
            best = float(fav.max() if d > 0 else fav.min())
            dist = trail_dist(cfg, t)
            trail = best - d * dist
            if d * (trail - stop0) > 0:
                stop, kind = trail, "trail"
    if tp1_hit:
        locked = net_r(cfg, t, [(fr, float(t["tp1"]), True), (1 - fr, stop, False)])
    else:
        locked = net_r(cfg, t, [(1.0, stop, False)])
    return {
        "stop_now": stop,
        "stop_init": stop0,
        "kind": kind,
        "name": STOP_NAMES[kind],
        "stop_r": d * (stop - entry) / float(t["r_unit"]),  # the stop's own distance in R
        "locked_r": locked,  # whole trade, net, if the stop in force is hit now
        "past_entry": bool(d * (stop - entry) > 0),
        "best": best,
        "trail_dist": dist,
        "asof_ts": int(ts[-1]),  # last closed minute used
    }
