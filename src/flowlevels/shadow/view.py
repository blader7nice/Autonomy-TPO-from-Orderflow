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
# newest per symbol: (zones, ATR(4h))
_zones: dict[str, tuple[tuple[int, int], tuple[list[dict[str, Any]], float | None]]] = {}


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
        zl = htf.zones(df, list(sc.htf_timeframes), end - sc.lookback_days * DAY, end)
        allz = ([z.as_dict() for z in zl], htf.atr_4h(df, end))
        with _lock:
            _zones[symbol] = (key, allz)
    zs, atr4 = allz
    shown = [z for z in zs if z["touch"] is None or z["touch"] >= shown_from]
    return {"zones": shown, "lookback_days": sc.lookback_days, "atr4h": atr4,
            "fresh": sum(1 for z in zs if z["touch"] is None)}  # fmt: skip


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
    pp_df = cvd.load_perp(data_dir, symbol, start, end, tail)
    pp = cvd.Delta(pp_df)
    pts = [int(t) * 1000 for t in bar_times_s]
    cov = sc.cvd_min_coverage

    def now(dl: cvd.Delta) -> dict[str, Any] | None:
        if dl.end is None:
            return None
        if mode == "day" and dl.end % DAY == 0:
            return {"to": dl.end, "value": 0.0, "cov": 1.0}  # the new day has just started
        t0 = dl.end // DAY * DAY if mode == "day" else dl.end - DAY
        v, c = cvd.value_cov(dl, dl.end, mode, t0=t0)
        return {"to": dl.end, "value": v, "cov": c}

    out: dict[str, Any] = {
        "mode": mode,
        "times": [int(t) for t in bar_times_s],
        "spot_end": sp.end,
        "perp_end": pp.end,
        "spot_now": now(sp),
        "perp_now": now(pp),
        "badge": cvd.badge(sp, pp, sc.badge_window_min, sc.badge_min_imbalance,
                           sc.badge_lead_factor),
    }  # fmt: skip
    # Part 2 (D-061): partial windows are shown too (dashed), with the share of minutes behind
    # each value; exact (solid) where coverage >= cvd_min_coverage.
    out["spot"], out["spot_cov"] = cvd.series_cov(sp, pts, mode)
    out["perp"], out["perp_cov"] = cvd.series_cov(pp, pts, mode)
    out["min_coverage"] = cov
    if mode == "day":
        out["spot_eod"] = cvd.day_totals_cov(sp, pts)
        out["perp_eod"] = cvd.day_totals_cov(pp, pts)
    from flowlevels.xflow.view import bar_deltas, gaps

    out["spot_gaps"], out["perp_gaps"] = gaps(sp, pts[0]), gaps(pp, pts[0])
    xc = sc.xflow
    if symbol == xc.symbol:
        out["spot_bd"], out["perp_bd"] = bar_deltas(sp, pts, step), bar_deltas(pp, pts, step)
    if symbol == xc.symbol:  # multi-exchange BTC lines (D-061)
        from flowlevels.xflow import store as xstore
        from flowlevels.xflow import view as xview

        xd = xview.deltas(data_dir / "xflow", start, end, pp_df)
        out["x"] = {
            k: {**xview.line(dl, pts, mode, step), "label": xview.LABELS[k]} for k, dl in xd.items()
        }
        # per-venue perp lines and their sum over the venues present (display only)
        vf = xview.venue_frames(data_dir / "xflow", start, end, pp_df)
        for k, f in vf.items():
            out["x"][k] = {**xview.line(cvd.Delta(f), pts, mode, step), "label": xview.LABELS[k]}
        out["x"]["perp_sum"]["n"] = xview.venues_at(vf["perp_sum"], pts)
        last = vf["perp_sum"].tail(1)
        out["x"]["perp_sum"]["n_now"] = int(last["n"][0]) if last.height else 0
        out["x"]["perp_sum"]["n_max"] = 1 + len(xview.VENUES)
        for k in ("coinbase_spot", "bitfinex_spot", *xview.VENUES):
            out["x"][k]["first"] = xstore.first_minute(data_dir / "xflow", k)
        out["margin"] = xview.margin(data_dir / "xflow", pts, mode)
        cb, px = xd["coinbase_spot"], xd["perp_all"]
        out["xbadge"] = cvd.badge(cb, px, sc.badge_window_min, sc.badge_min_imbalance,
                                  sc.badge_lead_factor, ("Coinbase", "perp"))  # fmt: skip
        out["xbadge"]["sources"] = {
            k: _imb(dl, sc.badge_window_min) for k, dl in [("spot", sp), ("perp", pp), *xd.items()]
        }
    return out


def _imb(dl: cvd.Delta, minutes: int) -> dict[str, Any] | None:
    """Delta and imbalance over the last `minutes` a source holds (badge tooltip)."""
    if dl.end is None:
        return None
    t1 = dl.end
    d, v, n = dl.window(t1 - minutes * 60_000, t1)
    return {"delta": d, "imb": d / v if v > 0 else 0.0, "cov": n / minutes, "end": t1}
