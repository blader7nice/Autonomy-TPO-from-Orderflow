"""Dashboard payloads for the HTF zones and the spot / perp CVD pane (display only, D-058)."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import polars as pl

from flowlevels.config import AppConfig
from flowlevels.shadow import cvd, htf

DAY = htf.DAY
_lock = threading.Lock()
_zones: dict[str, tuple[tuple[int, int], list[dict[str, Any]]]] = {}  # newest per symbol


def htf_zones(
    cfg: AppConfig, symbol: str, df: pl.DataFrame, end: int, shown_from: int
) -> dict[str, Any]:
    """Fresh HTF zones of the lookback, plus the mitigated ones touched at or after
    `shown_from` (the chart's first bar) for the "used zones" toggle. Cached per symbol until
    the end time or the candles change."""
    sc = cfg.shadow
    key = (end, int(df["minute_ts"][-1]) if df.height else 0)
    with _lock:
        hit = _zones.get(symbol)
    if hit and hit[0] == key:
        allz = hit[1]
    else:
        allz = [z.as_dict() for z in htf.zones(df, list(sc.htf_timeframes),
                                                end - sc.lookback_days * DAY, end)]  # fmt: skip
        with _lock:
            _zones[symbol] = (key, allz)
    shown = [z for z in allz if z["touch"] is None or z["touch"] >= shown_from]
    return {"zones": shown, "lookback_days": sc.lookback_days,
            "fresh": sum(1 for z in allz if z["touch"] is None)}  # fmt: skip


def cvd_payload(
    cfg: AppConfig,
    data_dir: Path,
    symbol: str,
    step: int,
    bar_times_s: list[int],
    mode: str,
    tail: pl.DataFrame | None,
) -> dict[str, Any]:
    """Spot and perp cumulative delta at each chart bar's close (base asset) and the badge."""
    sc = cfg.shadow
    if not bar_times_s:
        return {"times": [], "spot": [], "perp": [], "badge": {"state": None}}
    t_first = int(bar_times_s[0]) * 1000
    end = int(bar_times_s[-1]) * 1000 + step
    start = t_first // DAY * DAY - DAY
    sp = cvd.Delta(cvd.load_spot(data_dir / "spot_klines", symbol, start, end))
    pp = cvd.Delta(cvd.load_perp(data_dir, symbol, start, end, tail))
    closes = [int(t) * 1000 + step for t in bar_times_s]
    return {
        "mode": mode,
        "times": [int(t) for t in bar_times_s],
        "spot": cvd.series(sp, closes, mode, sc.cvd_min_coverage),
        "perp": cvd.series(pp, closes, mode, sc.cvd_min_coverage),
        "spot_end": sp.end,
        "perp_end": pp.end,
        "badge": cvd.badge(sp, pp, sc.badge_window_min, sc.badge_min_imbalance,
                           sc.badge_lead_factor),
    }  # fmt: skip
