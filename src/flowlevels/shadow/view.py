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
    """Spot and perp CVD at each chart bar's open time (base asset), the day totals that end
    each day's line (day mode), the live value at each source's coverage end, and the badge."""
    sc = cfg.shadow
    if not bar_times_s:
        return {"times": [], "spot": [], "perp": [], "badge": {"state": None}}
    t_first = int(bar_times_s[0]) * 1000
    end = int(bar_times_s[-1]) * 1000 + step
    start = t_first // DAY * DAY - DAY
    sp = cvd.Delta(cvd.load_spot(data_dir / "spot_klines", symbol, start, end))
    pp = cvd.Delta(cvd.load_perp(data_dir, symbol, start, end, tail))
    pts = [int(t) * 1000 for t in bar_times_s]
    cov = sc.cvd_min_coverage

    def now(dl: cvd.Delta) -> dict[str, Any] | None:
        if dl.end is None:
            return None
        if mode == "day" and dl.end % DAY == 0:
            return {"to": dl.end, "value": 0.0}  # the new day has just started
        t0 = dl.end // DAY * DAY if mode == "day" else dl.end - DAY
        return {"to": dl.end, "value": cvd.value_at(dl, dl.end, mode, cov, t0=t0)}

    out: dict[str, Any] = {
        "mode": mode,
        "times": [int(t) for t in bar_times_s],
        "spot": cvd.series(sp, pts, mode, cov),
        "perp": cvd.series(pp, pts, mode, cov),
        "spot_end": sp.end,
        "perp_end": pp.end,
        "spot_now": now(sp),
        "perp_now": now(pp),
        "badge": cvd.badge(sp, pp, sc.badge_window_min, sc.badge_min_imbalance,
                           sc.badge_lead_factor),
    }  # fmt: skip
    if mode == "day":
        out["spot_eod"] = cvd.day_totals(sp, pts, cov)
        out["perp_eod"] = cvd.day_totals(pp, pts, cov)
    return out
