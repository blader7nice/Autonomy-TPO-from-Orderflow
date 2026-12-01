"""Multi-exchange lines for the BTC CVD pane and the Bitfinex margin pane (D-061, display only).

- "coinbase_spot", "bitfinex_spot": that exchange's taker delta.
- "perp_all": Binance + Bybit + OKX perp delta, only over minutes all three hold (a minute
  missing at any of them is a coverage gap: the line is then drawn as partial, never mixed
  from fewer venues).
- margin: Bitfinex margin longs / shorts change since the CVD window start, from the samples
  strictly before each time point (sample time = Bitfinex MTS).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.shadow import cvd
from flowlevels.xflow import store

MIN = 60_000
DAY = 86_400_000
LABELS = {"coinbase_spot": "Coinbase spot", "bitfinex_spot": "Bitfinex spot",
          "perp_all": "Perp (Binance+Bybit+OKX)"}  # fmt: skip


def frames(root: Path, start: int, end: int, binance_perp: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """Minute frames (minute_ts, volume, taker_buy_volume) over [start, end) of the extra lines."""
    out = {s: store.as_delta_frame(store.load_minutes(root, s, start, end))
           for s in ("coinbase_spot", "bitfinex_spot")}  # fmt: skip
    parts = [cvd._norm(binance_perp).select("minute_ts", "volume", "taker_buy_volume")]
    for s in ("bybit_perp", "okx_perp"):
        parts.append(store.as_delta_frame(store.load_minutes(root, s, start, end)))
    j = parts[0]
    for k, p in enumerate(parts[1:], 1):
        j = j.join(p, on="minute_ts", how="inner", suffix=f"_{k}")
    vol, tb = pl.col("^volume.*$"), pl.col("^taker_buy_volume.*$")
    out["perp_all"] = j.select(
        "minute_ts", pl.sum_horizontal(vol).alias("volume"),
        pl.sum_horizontal(tb).alias("taker_buy_volume"),
    ).sort("minute_ts")  # fmt: skip
    return out


def deltas(root: Path, start: int, end: int, binance_perp: pl.DataFrame) -> dict[str, cvd.Delta]:
    """Delta objects over [start, end) for the extra lines (empty Delta when no data)."""
    return {k: cvd.Delta(f) for k, f in frames(root, start, end, binance_perp).items()}


def line(dl: cvd.Delta, pts: list[int], mode: str) -> dict[str, Any]:
    v, c = cvd.series_cov(dl, pts, mode)
    out: dict[str, Any] = {"v": v, "cov": c, "end": dl.end}
    if dl.end is not None:
        nv: float | None
        nc: float | None
        if mode == "day" and dl.end % DAY == 0:
            nv, nc = 0.0, 1.0  # the new day has just started
        else:
            t0 = dl.end // DAY * DAY if mode == "day" else dl.end - DAY
            nv, nc = cvd.value_cov(dl, dl.end, mode, t0=t0)
        out["now"] = {"to": dl.end, "value": nv, "cov": nc}
    if mode == "day":
        out["eod"] = cvd.day_totals_cov(dl, pts)
    return out


def margin(root: Path, pts: list[int], mode: str, max_age_ms: int = 15 * MIN) -> dict[str, Any]:
    """Change of Bitfinex margin longs / shorts (BTC) over the CVD window ending at each point:
    value(t) - value(window start), value(x) = the newest sample with ts < x (None when that
    sample is older than `max_age_ms`)."""
    if not pts:
        return {"long": [], "short": [], "end": None}
    lo = min(cvd.anchor(t, mode) for t in pts) - DAY
    df = store.load_margin(root, lo, max(pts) + MIN)
    ts = df["ts"].to_numpy().astype(np.int64)
    out: dict[str, Any] = {"end": int(ts[-1]) if len(ts) else None}
    for side in ("long", "short"):
        v = df[side].to_numpy().astype(float)

        def at(x: int, _v: np.ndarray = v) -> float | None:
            i = int(np.searchsorted(ts, x, side="left")) - 1  # newest sample strictly before x
            return None if i < 0 or x - ts[i] > max_age_ms else float(_v[i])

        vals: list[float | None] = []
        for t in pts:
            if mode == "day" and t % DAY == 0:
                vals.append(0.0 if at(t) is not None else None)
                continue
            a, b = at(t), at(cvd.anchor(t, mode))
            vals.append(None if a is None or b is None else a - b)
        out[side] = vals
        if len(ts):
            last = int(ts[-1]) + 1  # "now": just after the newest sample
            base = at(last // DAY * DAY if mode == "day" else last - DAY)
            out[f"{side}_now"] = None if base is None else float(v[-1]) - base
            out[f"{side}_level"] = float(v[-1])
    return out
