"""Call annotator (research tooling, not a rule set): a feature card for every logged Profesor
call, computed at the call time t from candles before t only (no lookahead), plus the variant
rule diagnostics (e, f, g) around t and an outcome replay after t (labelled as such).

Output: docs/research/calls/call-N.json + call-N.md and docs/research/calls/SUMMARY.md.
Nothing here feeds a rule (variant g was pre-registered before this module existed, D-068).

D-070 adds, per call or plan: the overlap of his zone with our zone / level types
(`research.overlap`), the CVD condition at the sweep for every source in two methods
(`research.cvdsrc`), whether the entry sweep was the first or the second push within 60 min,
and for plans the reach of his zone in the 48 h after it (outcome, labelled).

D-075 adds the volume bubbles (`shadow.bubbles`: Binance + Bybit perp taker volume per 1m bar x
price bucket above the day's threshold) from 60 min before to 30 min after the call; the ones
after t are outcome, labelled as such."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.research import cvdsrc
from flowlevels.research import hisview as hv
from flowlevels.research import overlap as ov
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method8 as m8
from flowlevels.strategies import method9 as m9

MIN = 60_000
H1 = 60 * MIN
DAY = 86_400_000
LONDON_OPEN_END_MIN = 600  # 10:00 UTC (end of the London open, as in D-064)
NY_OPEN_MIN = 810  # 13:30 UTC (the owner's NY open, D-068)
SWEEP_LOOKBACK_MIN = 30
SWING_N = {"1m": 3, "5m": 2, "15m": 2}  # fractal n per timeframe ("local" swing)
TF = {"1m": MIN, "5m": 5 * MIN, "15m": 15 * MIN}
NEAR_K_ATR = 0.5
ORD = {1: "first", 2: "second", 3: "third", 4: "fourth"}


def _utc(ms: int | None, f: str = "%Y-%m-%d %H:%M") -> str | None:
    return None if ms is None else dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime(f)


def _f(x: Any, nd: int = 6) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return round(v, nd) if np.isfinite(v) else None


def load(data_dir: Path, symbol: str, t: int, cfg: AppConfig) -> pl.DataFrame:
    """1m klines (research + live store, taker-buy filled from the aggressor store) from the
    warm-up before t to the newest stored minute (the part after t is used only by the rule
    diagnostics and the outcome replay)."""
    from flowlevels.paper.calls import _candles

    a = t // DAY * DAY - (cfg.iteration5.warmup_days + 2) * DAY
    return m9.with_taker(_candles(data_dir, symbol, a, 2**62), data_dir, symbol)


# --------------------------------------------------------------------------- features


def _touch(p: Any, lo: float, hi: float, a: int, b: int) -> int | None:
    """Open of the first 1m candle in [a, b) whose range meets [lo, hi]."""
    i0, i1 = (int(v) for v in np.searchsorted(p.ts, [a, b]))
    hit = (p.high[i0:i1] >= lo) & (p.low[i0:i1] <= hi)
    return int(p.ts[i0 + int(np.argmax(hit))]) if hit.any() else None


def _pois(ctx8: m8.Context, cfg: AppConfig, mm: pl.DataFrame, t: int, ref: float, atr: float,
          dropped: list[int]) -> list[dict[str, Any]]:  # fmt: skip
    """Zones and levels within +/- 0.5 x ATR(1h) of ref, known at t, with their first touch;
    zones invalidated before t are left out and counted in dropped[0]."""
    p = ctx8.path
    tol = NEAR_K_ATR * atr
    lo_b, hi_b = ref - tol, ref + tol
    out: list[dict[str, Any]] = []
    for z in m9.zones_of(mm, ["1h", "30m", "4h", "1d"]):
        age = 7 * DAY if z.tf in ("1h", "30m") else cfg.iteration9.htf_runner_days * DAY
        if not (t - age <= z.start <= t) or z.high < lo_b or z.low > hi_b:
            continue
        if z.invalid <= t:  # closed beyond its far edge before t: no longer a POI
            dropped[0] += 1
            continue
        tch = _touch(p, z.low, z.high, z.start, t)
        out.append({"kind": f"zone_{z.tf}", "side": "supply" if z.direction < 0 else "demand",
                    "low": z.low, "high": z.high, "created": _utc(z.start),
                    "fresh": tch is None, "first_touch": _utc(tch)})  # fmt: skip
    d0 = t // DAY * DAY
    lv: list[tuple[str, float, int]] = []
    va = ctx8.lv.day.get(d0)
    if va is not None:
        lv += [("pd_vah", va.vah, d0), ("pd_val", va.val, d0), ("pd_poc", va.poc, d0)]
    wa = ctx8.lv.week.get(m4.week_start(d0))
    if wa is not None:
        w0 = m4.week_start(d0)
        lv += [("pw_vah", wa.vah, w0), ("pw_val", wa.val, w0), ("pw_poc", wa.poc, w0)]
    for np_ in ctx8.npoc.get(d0, []):
        lv.append(("npoc", np_.near, d0))
    for x in m8.liquidity(ctx8, cfg, t):
        if not x.kind.startswith("dev_") and x.kind not in ("pd_vah", "pd_val"):
            lv.append((x.kind, x.price, x.known if x.known >= 0 else t))
    for kind, price, known in lv:
        if not lo_b <= price <= hi_b:
            continue
        tch = _touch(p, price, price, known, t) if known < t else None
        out.append({"kind": kind, "price": float(price), "known_from": _utc(known),
                    "fresh": tch is None, "first_touch": _utc(tch)})  # fmt: skip
    return out


def _sweep(p: Any, mm: pl.DataFrame, tf: str, d: int, t: int) -> dict[str, Any] | None:
    """The latest sweep of a local `tf` swing (fractal SWING_N[tf], confirmed and intact when
    swept) by a 1m candle in [t - 30 min, t): swing, sweep time, extreme up to t, size in bps."""
    step, n = TF[tf], SWING_N[tf]
    if step == MIN:
        ts, hi, lo = p.ts, p.high, p.low
    else:
        b = m4.make_bars(mm.filter(pl.col("minute_ts") < t // step * step), step)
        ts, hi, lo = b.ts, b.h, b.l
    fh, fl = m4.fractals(hi, lo, n)
    flag, ext = (fh, hi) if d < 0 else (fl, lo)
    it = int(np.searchsorted(p.ts, t))
    best: dict[str, Any] | None = None
    for j in np.nonzero(flag)[0]:
        j = int(j)
        if j + n >= len(ts):
            continue
        conf = int(ts[j + n]) + step
        if conf >= t:
            continue
        x = float(ext[j])
        i0 = int(np.searchsorted(p.ts, max(conf, int(ts[j]) + step)))
        seg = p.high[i0:it] if d < 0 else p.low[i0:it]
        hit = seg > x if d < 0 else seg < x
        if not hit.any():
            continue
        k = i0 + int(np.argmax(hit))
        if int(p.ts[k]) < t - SWEEP_LOOKBACK_MIN * MIN:
            continue
        xs = p.high[k:it] if d < 0 else p.low[k:it]
        kx = k + (int(np.argmax(xs)) if d < 0 else int(np.argmin(xs)))
        e = float(p.high[kx] if d < 0 else p.low[kx])
        cand = {"tf": tf, "swing": x, "swing_ts": int(ts[j]), "sweep_ts": int(p.ts[k]),
                "extreme": e, "extreme_ts": int(p.ts[kx]), "size_bps": abs(e - x) / x * 1e4}  # fmt: skip
        if best is None or cand["size_bps"] > best["size_bps"]:
            best = cand
    return best


def _cvd_div(ctx8: m8.Context, sw: dict[str, Any], d: int, res: int) -> dict[str, Any]:
    """CVD at the sweep extreme vs at the swing extreme on res-minute bars (sum of the 1m
    perp delta between the two res bars' closes): short divergence = sum <= 0."""
    step = res * MIN
    p = ctx8.path
    t_sw = int(sw["swing_ts"]) // step * step + step
    t_sp = int(sw["extreme_ts"]) // step * step + step
    i0, i1 = (int(v) for v in np.searchsorted(p.ts, [t_sw, t_sp]))
    dd = ctx8.delta1[i0:i1]
    if i1 <= i0 or np.isnan(dd).any():
        return {"res": f"{res}m", "delta_sum": None, "divergence": None}
    s = float(dd.sum())
    return {"res": f"{res}m", "delta_sum": round(s, 3), "divergence": s <= 0 if d < 0 else s >= 0}


def _shift_times(p: Any, mm: pl.DataFrame, sw: dict[str, Any], d: int, t: int) -> dict[str, Any]:
    """Per timeframe: the first close before t beyond the leg's swing (short: the lowest low of
    the bars between the swept swing and the sweep extreme), after the extreme."""
    out: dict[str, Any] = {}
    for tf, step in TF.items():
        b = m4.make_bars(mm.filter(pl.col("minute_ts") < t // step * step), step)
        a, x = int(sw["swing_ts"]) // step * step, int(sw["extreme_ts"]) // step * step
        i0, i1 = (int(v) for v in np.searchsorted(b.ts, [a, x]))
        if i1 - i0 < 2:
            out[tf] = {"level": None, "shift": None}
            continue
        seg = b.l[i0 + 1 : i1] if d < 0 else b.h[i0 + 1 : i1]
        lvl = float(seg.min() if d < 0 else seg.max())
        after = np.nonzero((b.c[i1:] < lvl) if d < 0 else (b.c[i1:] > lvl))[0]
        out[tf] = {"level": lvl,
                   "shift": _utc(int(b.ts[i1 + int(after[0])]) + step) if len(after) else None}  # fmt: skip
    return out


def _prior_sweep(p: Any, sw: dict[str, Any], d: int) -> dict[str, Any] | None:
    """Was the swept 1m swing itself made by an earlier sweep (a push beyond an intact,
    confirmed 1m fractal) starting in the 60 min before the entry sweep? Then the entry sweep
    is the second sweep of that high (it takes the first sweep's high)."""
    n = SWING_N["1m"]
    a = int(sw["sweep_ts"]) - cvdsrc.SECOND_SWEEP_MIN * MIN
    s_ts = int(sw["swing_ts"])
    i0, iz = (int(v) for v in np.searchsorted(p.ts, [a - 6 * H1, s_ts + MIN]))
    hi, lo, ts = p.high[i0:iz], p.low[i0:iz], p.ts[i0:iz]
    fh, fl = m4.fractals(hi, lo, n)
    flag, ext = (fh, hi) if d < 0 else (fl, lo)
    best: tuple[float, int] | None = None
    for j in np.nonzero(flag)[0]:
        j = int(j)
        conf = int(ts[j]) + (n + 1) * MIN
        x = float(ext[j])
        k0 = int(np.searchsorted(ts, conf))
        seg = hi[k0:] if d < 0 else lo[k0:]
        hit = seg > x if d < 0 else seg < x
        if not hit.any():
            continue
        k = k0 + int(np.argmax(hit))
        h_ts = int(ts[k])
        swing_px = float(sw["swing"])
        above = (swing_px > x) if d < 0 else (swing_px < x)
        if a <= h_ts <= s_ts and above and (best is None or h_ts > best[1]):
            best = (x, h_ts)
    if best is None:
        return None
    return {"level": best[0], "first_sweep": _utc(best[1]),
            "minutes_between": (int(sw["sweep_ts"]) - best[1]) // MIN}  # fmt: skip


def _sweep_order(p: Any, sw: dict[str, Any], d: int, t: int) -> dict[str, Any]:
    same = cvdsrc.sweep_order(p.ts, p.high, p.low, float(sw["swing"]), d, int(sw["extreme_ts"]), t)
    prior = _prior_sweep(p, sw, d)
    ordinal = max(same["ordinal"] or 1, 2 if prior is not None else 1)
    gaps: list[int] = [int(g) for g in (same.get("minutes_between"),
                                        prior["minutes_between"] if prior else None)
                       if g is not None]  # fmt: skip
    return {"ordinal": ordinal, "minutes_between": min(gaps) if gaps else None,
            "same_level": {**same, "previous": _utc(same.get("previous")),
                           "push_starts": [_utc(x) for x in same.get("push_starts", [])],
                           "start": _utc(same.get("start"))},
            "of_prior_sweep": prior}  # fmt: skip


def _cvd_sources(c: dict[str, Any], mm: pl.DataFrame, sw: dict[str, Any] | None, cfg: AppConfig,
                 data_dir: Path, t: int, d: int, rest: Any | None,
                 now_ms: int | None) -> dict[str, Any]:  # fmt: skip
    st = cvdsrc.stated(c.get("note"))
    out: dict[str, Any] = {"stated": st, "checks": None, "agree": None, "meta": None}
    if sw is None:
        return out
    anchor = m9.anchor_of(t, cfg)
    ser, meta = cvdsrc.series(data_dir, str(c["symbol"]), anchor, t,
                              mm.filter(pl.col("minute_ts") >= anchor), rest, now_ms)  # fmt: skip
    ck = cvdsrc.checks(ser, anchor, int(sw["swing_ts"]), int(sw["extreme_ts"]), t, d)
    out.update(checks=ck, meta={**meta, "anchor": _utc(anchor), "swing": _utc(int(sw["swing_ts"])),
                                "sweep": _utc(int(sw["extreme_ts"]))},
               agree={k: cvdsrc.agrees(v, st) for k, v in ck.items()})  # fmt: skip
    return out


def _perp_cvd(c: dict[str, Any], m: pl.DataFrame, sw: dict[str, Any] | None, data_dir: Path,
              t: int, d: int, kind: str, rest: Any | None, now_ms: int | None,
              out_dir: Path | None) -> dict[str, Any]:  # fmt: skip
    """Binance perp CVD in every method x unit x anchor (D-071): 1m klines with taker-buy volume
    for every anchor, 1s bars from aggTrades only within hv.S1_HALF of the sweep (of t for a
    plan) for "tv1s", fetched within hv.S1_BUDGET_S (over it: no "tv1s", the card says so).
    Checks only for an entry with a 1m sweep (minutes before t)."""
    import time as _time

    from flowlevels.research import perp1s

    st = cvdsrc.stated(c.get("note"))
    out: dict[str, Any] = {"stated": st, "checks": None, "agree": None, "meta": None, "chart": None}
    a = hv.coverage_start(t)
    k1 = m.filter((pl.col("minute_ts") >= a) & (pl.col("minute_ts") < t + hv.CHART_AFTER))
    if not k1.height:
        out["meta"] = {"error": "no 1m klines"}
        return out
    miss = k1.filter(pl.col("taker_buy_volume").is_null())["minute_ts"]
    if miss.len():  # e.g. before the live feed carried taker-buy: cached 1s bars, never fetched
        lo, hi = int(miss.min()), int(miss.max()) + MIN  # type: ignore[arg-type]
        k1 = hv.fill_taker(k1, perp1s.load(data_dir, str(c["symbol"]), lo, hi, None))
    has_sw = sw is not None and kind != "plan"
    center = int(sw["extreme_ts"]) if sw is not None else t
    wa, wz = center - hv.S1_HALF, center + hv.S1_HALF
    s1, s1_note = None, None
    try:
        s1 = perp1s.load(data_dir, str(c["symbol"]), wa, wz, rest, now_ms,
                         deadline=_time.monotonic() + hv.S1_BUDGET_S)  # fmt: skip
        if s1 is None or not s1.height:
            s1, s1_note = None, "no 1s bars (archive not published, no REST / cache)"
    except perp1s.BudgetExceededError:
        s1_note = f"1s fetch over {hv.S1_BUDGET_S / 60:.0f} min: TV 1s skipped"
    except Exception as exc:  # network / archive problem: the card says so, nothing guessed
        s1_note = "1s bars unavailable: " + str(exc)[:120]
    ser = hv.minute_deltas(k1, s1, (wa, wz))
    meta: dict[str, Any] = {"bars_from": _utc(a), "bars_to": _utc(t), "s1_from": _utc(wa),
                            "taker_filled_from_1s": int(miss.len()),
                            "s1_to": _utc(wz), "seconds": 0 if s1 is None else s1.height,
                            "s1_note": s1_note}  # fmt: skip
    swing_ts = ext_ts = None
    if has_sw and sw is not None:
        swing_ts, ext_ts = int(sw["swing_ts"]), int(sw["extreme_ts"])
        ck = hv.checks(ser, swing_ts, ext_ts, t, d)
        meta.update(swing=_utc(swing_ts), sweep=_utc(ext_ts))
        out.update(checks=ck, agree={k: cvdsrc.agrees(v, st) for k, v in ck.items()})
    out["meta"] = meta
    if out_dir is not None:
        rel = f"charts/call-{c['id']}-cvd.png"
        hv.chart(
            c, k1, ser, t, swing_ts, ext_ts, out_dir / rel, (wa, wz) if s1 is not None else None
        )
        out["chart"] = rel
    return out


def _profiles(c: dict[str, Any], mm: pl.DataFrame, cfg: AppConfig, t: int, atr: float,
              drawn: dict[str, Any] | None) -> dict[str, Any]:  # fmt: skip
    dr = ((drawn or {}).get("calls") or {}).get(str(c["id"])) or {}
    vah = dr.get("vah")
    tol = float((drawn or {}).get("tolerance") or 0.0)
    pr = hv.profiles(mm, cfg, str(c["symbol"]), t, (float(c["zone_low"]), float(c["zone_high"])),
                     atr, None if vah is None else float(vah), tol)  # fmt: skip
    return {"drawn_vah": vah, "tolerance": tol,
            "by_anchor": {k: (None if v is None else {**v, "anchor_ts": _utc(v["anchor_ts"])})
                          for k, v in pr.items()}}  # fmt: skip


def _session(t: int, cfg: AppConfig) -> str:
    mod = (t % DAY) // MIN
    for name, (a, b) in m8.ctx_sessions(cfg):
        if a <= mod < b:
            return name
    return "off"


def _costs_r(cfg: AppConfig, symbol: str, entry: float, r: float) -> dict[str, float]:
    c = cfg.costs
    fp = c.fee_profiles[c.fee_profile]
    slip = cfg.symbol(symbol).bucket * c.slippage_scenarios[c.slippage].amount
    return {
        "taker_taker": (2 * fp.taker_fee * entry + 2 * slip) / r,
        "maker_taker": ((fp.maker_fee + fp.taker_fee) * entry + slip) / r,
        "maker_maker": 2 * fp.maker_fee * entry / r,
    }


def _outcome(p: Any, c: dict[str, Any], t: int, horizon_h: int = 24) -> dict[str, Any] | None:
    """After t (outcome, not a feature): limit-style fill at the call entry, then MAE (R), TP
    hit and minutes to it, stop, and a return to entry after +1R before the target (BE)."""
    e, sl, tp = c.get("entry"), c.get("sl"), c.get("tp")
    if e is None or sl is None or tp is None:
        return None
    e, sl, tp = float(e), float(sl), float(tp)
    d = 1 if c["side"] == "long" else -1
    r = d * (e - sl)
    if r <= 0:
        return {"status": "invalid"}
    i0, i1 = (int(v) for v in np.searchsorted(p.ts, [t, t + horizon_h * H1]))
    fill = None
    for i in range(i0, i1):
        if p.low[i] <= e <= p.high[i]:
            fill = i
            break
    if fill is None:
        return {"status": "not filled", "horizon_h": horizon_h}
    mae, mfe, plus1 = 0.0, 0.0, False
    for i in range(fill, i1):
        adv = p.low[i] if d > 0 else p.high[i]
        fav = p.high[i] if d > 0 else p.low[i]
        mae = max(mae, d * (e - adv) / r)
        stop = adv <= sl if d > 0 else adv >= sl
        if stop:
            return {"status": "stop", "fill": _utc(int(p.ts[fill])), "mae_r": round(min(mae, 1.0), 3),
                    "mfe_r": round(mfe, 3), "tp_hit": False, "be_touch_after_1r": plus1,
                    "minutes_to_exit": (int(p.ts[i]) - int(p.ts[fill])) // MIN}  # fmt: skip
        if (fav >= tp) if d > 0 else (fav <= tp):
            return {"status": "target", "fill": _utc(int(p.ts[fill])), "mae_r": round(mae, 3),
                    "tp_r": round(d * (tp - e) / r, 3), "tp_hit": True,
                    "be_touch_after_1r": plus1,
                    "minutes_to_tp": (int(p.ts[i]) - int(p.ts[fill])) // MIN}  # fmt: skip
        mfe = max(mfe, d * (fav - e) / r)
        if mfe >= 1.0 and i > fill and ((adv <= e) if d > 0 else (adv >= e)):
            plus1 = True
    return {"status": "open", "fill": _utc(int(p.ts[fill])), "mae_r": round(mae, 3),
            "mfe_r": round(mfe, 3), "tp_hit": False, "be_touch_after_1r": plus1}  # fmt: skip


def _variants(ctx8: m8.Context, ctx9: m9.Context, cfg: AppConfig, d: int, t: int
              ) -> dict[str, Any]:  # fmt: skip
    """Rule diagnostics of e, f (per 15m bar, the p8-explain rows) and g (per 1m sweep, the
    p9-explain rows) for the bars / sweeps from 60 min before to 15 min after t."""
    from flowlevels.paper.variants import key_of

    out: dict[str, Any] = {}
    for v in cfg.paper.variants:
        if v.id in ("e", "f"):
            sp = m8.SPEC_BY_KEY[key_of(v)]
            rows = m8.explain(ctx8, cfg, sp, d, t - H1, t + 15 * MIN)
            out[v.id] = [{"bar": _utc(r["bar"], "%H:%M"),
                          **{k: r.get(k) for k in ("bias", "premium", "poi", "sfp", "outcome")},
                          "pois": r.get("pois"), "div": r.get("div"),
                          "mss_ts": _utc(r.get("mss_ts"), "%H:%M")} for r in rows]  # fmt: skip
    if ctx9.symbol in cfg.iteration9.symbols:
        ex = m9.explain(ctx9, cfg, d, t - H1, t + 15 * MIN)
        out["g"] = [{"sweep": _utc(r["sweep_ts"], "%H:%M"), "swing": r["swing"],
                     "first_fail": r["first_fail"], "fails": r["fails"],
                     "outcome": r["outcome"], "fill": _utc(r["fill_ts"], "%H:%M")}
                    for r in ex["sweeps"]]  # fmt: skip
    else:
        out["g"] = "symbol not traded by g (BTCUSDT only)"
    return out


BUB_BEFORE_MIN, BUB_AFTER_MIN, BUB_AT_SWEEP_MIN = 60, 30, 5


def _bubbles(cfg: AppConfig, data_dir: Path, sym: str, t: int, sw: dict[str, Any] | None,
             perp_rest: Any | None, now_ms: int | None) -> dict[str, Any]:  # fmt: skip
    """Volume bubbles around the call; Binance from perp 1s bars (D-071 cache / archive / REST)
    when the bubble store has no Binance cells there yet (a day before the live feed)."""
    from flowlevels.research import perp1s
    from flowlevels.shadow import bubbles as bb

    a, z = t - BUB_BEFORE_MIN * MIN, t + BUB_AFTER_MIN * MIN
    have = bb.load(data_dir, sym, a, z)
    s1 = None
    log_note: str | None = None
    if not have.filter(pl.col("venue") == "binance").height:
        try:
            s1 = perp1s.load(data_dir, sym, a, z, perp_rest, now_ms)
        except Exception as exc:  # budget / network: the card says so
            log_note = f"Binance 1s: {type(exc).__name__}"
    out = bb.around(data_dir, cfg, sym, t, BUB_BEFORE_MIN, BUB_AFTER_MIN, s1)
    if log_note:
        out["notes"].append(log_note)
    ext = None if sw is None else sw.get("extreme_ts")
    for r in out["rows"]:
        tm = int(
            dt.datetime.strptime(r["time_utc"], "%Y-%m-%d %H:%M").replace(tzinfo=dt.UTC).timestamp()
            * 1000
        )
        r["at_sweep"] = ext is not None and abs(tm - int(ext)) <= BUB_AT_SWEEP_MIN * MIN
    return out


def card(c: dict[str, Any], m: pl.DataFrame, cfg: AppConfig, data_dir: Path,
         trades: list[dict[str, Any]] | None = None, rest: Any | None = None,
         now_ms: int | None = None, perp_rest: Any | None = None,
         drawn: dict[str, Any] | None = None, out_dir: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """The feature card of call / plan c on 1m klines m (see `load`). trades: our trades of
    every variant (for a plan's "traded there"); rest: a spot REST client for the 1s klines of
    the TV-style CVD (None: cached hours only, else 1m candles); perp_rest: a fapi REST client
    for the Binance perp 1s bars (None: archive / cache only); drawn: his drawn levels
    (`hisview.load_drawn`); out_dir: where the perp CVD chart is written (None: no chart)."""
    sym = str(c["symbol"])
    d = 1 if c["side"] == "long" else -1
    t = int(c["ts_utc"]) // MIN * MIN
    mm = m.filter(pl.col("minute_ts") < t)  # everything below "at entry" reads only this
    end = int(m["minute_ts"].max()) + MIN  # type: ignore[arg-type]
    d0 = t // DAY * DAY
    ctx8 = m8.prepare(mm, d0 - DAY, t, cfg, sym)
    p = ctx8.path
    atr = m8.atr_at(ctx8, t)
    zl, zh = float(c["zone_low"]), float(c["zone_high"])
    entry = float(c["entry"]) if c.get("entry") is not None else (zl + zh) / 2
    last = float(p.close[-1])
    kd, k4 = ctx8.bd.last_closed(t), ctx8.b4.last_closed(t)
    # bias
    bias = {
        "daily_b1": int(ctx8.biasd[kd]), "daily_close": float(ctx8.bd.c[kd]),
        "daily_ema50": float(ctx8.emad[kd]),
        "h4_b1": int(ctx8.bias4[k4]), "h4_close": float(ctx8.b4.c[k4]),
        "h4_ema50": float(ctx8.ema4[k4]),
    }  # fmt: skip
    bias["daily_with_call"] = bias["daily_b1"] == d
    bias["h4_counter_move"] = bias["h4_b1"] == -d
    # premium / discount in the 1H dealing range (D-055 definition: last confirmed 1h fractals)
    i8 = cfg.iteration8
    fh, fl = m4.fractals(ctx8.b1h.h, ctx8.b1h.l, i8.range_fractal_n)
    ch, vh = m8._confirmed(ctx8.b1h.ts, H1, fh, ctx8.b1h.h, i8.range_fractal_n)
    cl, vl = m8._confirmed(ctx8.b1h.ts, H1, fl, ctx8.b1h.l, i8.range_fractal_n)
    rh = float(m8._last_before(ch, vh, np.array([t]))[0])
    rl = float(m8._last_before(cl, vl, np.array([t]))[0])
    pos = (entry - rl) / (rh - rl) if np.isfinite(rh) and np.isfinite(rl) and rh > rl else None
    pd_ = {"range_high": _f(rh), "range_low": _f(rl), "entry_pos": _f(pos, 3),
           "zone": None if pos is None else ("premium" if pos > 0.5 else "discount")}  # fmt: skip
    # session volume profile (previous NY open, 13:30 UTC)
    ctx9 = m9.prepare(mm, d0 - DAY, t, cfg, sym)
    vp = m9.session_vp(ctx9, cfg, t)
    vpd = None
    if vp is not None:
        rel = (vp.poc - vp.lo) / (vp.hi - vp.lo) if vp.hi > vp.lo else 0.5
        vpd = {"anchor": _utc(vp.anchor), "vah": vp.vah, "poc": vp.poc, "val": vp.val,
               "high": vp.hi, "low": vp.lo, "poc_pos": round(rel, 3),
               "shape": "P" if rel > 2 / 3 else "b" if rel < 1 / 3 else "D",
               "shape_g": vp.shape, "price_vs_poc": "above" if last > vp.poc else "below"}  # fmt: skip
    # sweeps, CVD divergence, absorption, structure shifts
    sweeps = {tf: _sweep(p, mm, tf, d, t) for tf in TF}
    main = next((sweeps[tf] for tf in ("1m", "5m", "15m") if sweeps[tf]), None)
    div = None
    absorb = None
    shifts = None
    if main is not None:
        div = [_cvd_div(ctx8, main, d, 1), _cvd_div(ctx8, main, d, 5)]
        a_t = m8.first_absorption(ctx8, d, float(main["extreme"]), t - SWEEP_LOOKBACK_MIN * MIN,
                                  t, cfg, sym)  # fmt: skip
        absorb = _utc(a_t)
        shifts = _shift_times(p, mm, main, d, t)
    # deltas before t: Binance perp and the other venues
    deltas: dict[str, Any] = {}
    from flowlevels.shadow import cvd
    from flowlevels.xflow import view as xview

    perp = mm.filter(pl.col("minute_ts") >= t - H1).select(
        "minute_ts", "volume", "taker_buy_volume"
    )
    dls = {"binance_perp": cvd.Delta(perp.drop_nulls())}
    try:
        for k, f in xview.venue_frames(data_dir / "xflow", t - H1, t, perp.drop_nulls()).items():
            dls[k] = cvd.Delta(f.select("minute_ts", "volume", "taker_buy_volume"))
        for k in ("coinbase_spot", "bitfinex_spot"):
            dls[k] = xview.deltas(data_dir / "xflow", t - H1, t, perp.drop_nulls())[k]
    except Exception as exc:  # no xflow store (dev / old calls)
        deltas["error"] = str(exc)[:120]
    for k, dl in dls.items():
        row: dict[str, Any] = {}
        for w in (15, 30, 60):
            dv, _vol, n = dl.window(t - w * MIN, t)
            row[f"{w}m"] = {"delta": round(dv, 3), "minutes": n} if n else None
        deltas[k] = row
    # stop / target / costs from the call
    risk: dict[str, Any] = {}
    if c.get("sl") is not None:
        r = abs(entry - float(c["sl"]))
        risk = {"stop_bps": r / entry * 1e4, "stop_atr": r / atr if atr > 0 else None,
                "target_r": abs(float(c["tp"]) - entry) / r if c.get("tp") is not None and r else None,
                "cost_r": _costs_r(cfg, sym, entry, r) if r else None}  # fmt: skip
    mod = (t % DAY) // MIN
    dropped = [0]
    kind = c.get("kind") or "entry"
    path_all = m8.prepare(m, d0, end, cfg, sym).path
    sw1 = sweeps.get("1m") or main
    return {
        "id": int(c["id"]), "kind": kind, "symbol": sym, "side": c["side"], "time_utc": _utc(t),
        "zone": [zl, zh], "entry": c.get("entry"), "sl": c.get("sl"), "tp": c.get("tp"),
        "note": c.get("note"), "last_close_before": last, "atr1h": atr,
        "session": _session(t, cfg), "min_after_london_open_end": mod - LONDON_OPEN_END_MIN,
        "min_after_ny_open": mod - NY_OPEN_MIN,
        "bias": bias, "premium_discount": pd_, "session_profile": vpd,
        "pois_near": _pois(ctx8, cfg, mm, t, entry, atr, dropped),
        "zones_invalidated_near": dropped[0],
        "sweeps": {k: (None if v is None else {**v, "swing_ts": _utc(v["swing_ts"]),
                                               "sweep_ts": _utc(v["sweep_ts"]),
                                               "extreme_ts": _utc(v["extreme_ts"]),
                                               "size_bps": round(v["size_bps"], 1)})
                   for k, v in sweeps.items()},
        "cvd_divergence": div, "absorption": absorb, "structure_shift": shifts,
        "deltas_before": deltas, "risk": risk,
        "overlap": ov.analyse(c, ctx8, ctx9, mm, cfg, t, atr),
        "cvd_sources": _cvd_sources(c, mm, sw1, cfg, data_dir, t, d, rest, now_ms),
        "sweep_order": None if sw1 is None else _sweep_order(p, sw1, d, t),
        "perp_cvd": _perp_cvd(c, m, sw1, data_dir, t, d, kind, perp_rest, now_ms, out_dir),
        "profiles": _profiles(c, mm, cfg, t, atr, drawn),
        "bubbles": _bubbles(cfg, data_dir, sym, t, sw1, perp_rest, now_ms),
        "plan_after": ov.plan_outcome(c, path_all, t, atr, trades or [], cfg) if kind == "plan" else None,
        "variants": _variants(m8.prepare(m, d0 - DAY, end, cfg, sym),
                              m9.prepare(m, d0 - DAY, end, cfg, sym), cfg, d, t),
        "outcome_after": _outcome(path_all, c, t),
        "data_end": _utc(end),
    }  # fmt: skip


# --------------------------------------------------------------------------- output


def _md(cd: dict[str, Any]) -> str:
    def n(x: Any, f: str = ",.1f") -> str:
        return "–" if x is None else format(x, f)

    b, vp, rk = cd["bias"], cd["session_profile"] or {}, cd["risk"] or {}
    L = [f"# {'Plan' if cd.get('kind') == 'plan' else 'Call'} #{cd['id']} — {cd['symbol']} {cd['side']} {cd['time_utc']} UTC", "",
         f"Zone {cd['zone'][0]:,} – {cd['zone'][1]:,}; entry {cd['entry']}, SL {cd['sl']}, "
         f"TP {cd['tp']}. Note: {cd['note'] or '–'}", "",
         "All features are computed from 1m candles **before** the call time (no lookahead); the "
         "variant diagnostics and the outcome replay use later candles and are labelled.", "",
         "## Context at the call", "",
         f"- Session `{cd['session']}`; {cd['min_after_london_open_end']} min after the London-open "
         f"end (10:00 UTC), {cd['min_after_ny_open']} min after the NY open (13:30 UTC); ATR(1h) "
         f"{n(cd['atr1h'])}.",
         f"- Bias: daily b1 {b['daily_b1']:+d} (close {b['daily_close']:,.1f} vs EMA50 "
         f"{b['daily_ema50']:,.1f}), 4H b1 {b['h4_b1']:+d} (close {b['h4_close']:,.1f} vs EMA50 "
         f"{b['h4_ema50']:,.1f}); daily with the call: {b['daily_with_call']}, 4H counter-move: "
         f"{b['h4_counter_move']}.",
         f"- 1H dealing range {n(cd['premium_discount']['range_low'])} – "
         f"{n(cd['premium_discount']['range_high'])}; entry at "
         f"{n(cd['premium_discount']['entry_pos'], '.0%')} → {cd['premium_discount']['zone']}.",
         f"- Session profile from {vp.get('anchor')}: VAH {n(vp.get('vah'))}, POC {n(vp.get('poc'))}, "
         f"VAL {n(vp.get('val'))}; range {n(vp.get('low'))} – {n(vp.get('high'))}; POC at "
         f"{n(vp.get('poc_pos'), '.0%')} of the range → shape {vp.get('shape')} (g's halves rule: "
         f"{vp.get('shape_g')}); last close {vp.get('price_vs_poc')} POC.", "",
         "## POIs within ± 0.5 × ATR(1h) of the entry", "",
         f"Zones invalidated (close beyond the far edge) before the call and left out: "
         f"{cd.get('zones_invalidated_near', 0)}.", "",
         "| kind | side | level / zone | known from | fresh | first touch |",
         "|---|---|---|---|---|---|"]  # fmt: skip
    for z in cd["pois_near"]:
        lvl = f"{z['low']:,.1f} – {z['high']:,.1f}" if "low" in z else f"{z['price']:,.1f}"
        L.append(
            f"| {z['kind']} | {z.get('side', '')} | {lvl} | {z.get('created') or z.get('known_from')} "
            f"| {z['fresh']} | {z['first_touch'] or '–'} |"
        )
    if not cd["pois_near"]:
        L.append("| – | | | | | |")
    L += [
        "",
        "## Sweep, orderflow, structure (30 min before the call)",
        "",
        "| tf | swing | swing time | sweep | extreme | size bps |",
        "|---|---|---|---|---|---|",
    ]
    for tf, s in cd["sweeps"].items():
        L.append(f"| {tf} | – | – | none | – | – |" if s is None else
                 f"| {tf} | {s['swing']:,.1f} | {s['swing_ts']} | {s['sweep_ts']} | "
                 f"{s['extreme']:,.1f} | {s['size_bps']} |")  # fmt: skip
    if cd["cvd_divergence"]:
        L += ["", "CVD at the sweep vs the swing (Binance perp): " + "; ".join(
            f"{x['res']} Δ {n(x['delta_sum'], '+,.1f')} → divergence {x['divergence']}"
            for x in cd["cvd_divergence"]) + f". Absorption bar: {cd['absorption'] or 'none'}."]  # fmt: skip
        L += ["", "Structure shift after the sweep (first close beyond the leg's swing, before "
              "the call): " + "; ".join(f"{tf} {v['level'] and format(v['level'], ',.1f')} → "
                                         f"{v['shift'] or 'none'}"
                                         for tf, v in cd["structure_shift"].items())]  # fmt: skip
    L += [
        "",
        "Deltas before the call (base asset; minutes present):",
        "",
        "| venue | 15m | 30m | 60m |",
        "|---|---|---|---|",
    ]
    for k, row in cd["deltas_before"].items():
        if k == "error":
            continue
        cells = [("–" if row[w] is None else f"{row[w]['delta']:+,.1f} ({row[w]['minutes']})")
                 for w in ("15m", "30m", "60m")]  # fmt: skip
        L.append(f"| {k} | " + " | ".join(cells) + " |")
    if rk:
        cr = rk.get("cost_r") or {}
        L += ["", f"Risk: stop {n(rk.get('stop_bps'))} bps = {n(rk.get('stop_atr'), '.2f')} × ATR(1h); "
              f"target {n(rk.get('target_r'), '.2f')} R; round-trip cost taker/taker "
              f"{n(cr.get('taker_taker'), '.3f')} R, maker/taker {n(cr.get('maker_taker'), '.3f')} R, "
              f"maker/maker {n(cr.get('maker_maker'), '.3f')} R."]  # fmt: skip
    L += (
        _md_overlap(cd)
        + _md_touches(cd)
        + _md_perp(cd)
        + _md_profiles(cd)
        + _md_bubbles(cd)
        + _md_cvd(cd)
    )
    L += ["", "## Variant rules around the call (diagnostics, later candles)", ""]
    for v, rows in cd["variants"].items():
        if isinstance(rows, str):
            L.append(f"- **{v}**: {rows}")
            continue
        if not rows:
            L.append(f"- **{v}**: no candidate bar / sweep in the window")
            continue
        if v == "g":
            L.append("- **g** (1m sweeps): " + "; ".join(
                f"{r['sweep']} swing {r['swing']:,.1f} → "
                + (r["outcome"] or (f"blocked by {r['first_fail']}" if r["first_fail"] else "passes"))
                for r in rows))  # fmt: skip
        else:

            def stage(r: dict[str, Any]) -> str:
                for k in ("bias", "premium", "poi", "sfp"):
                    if r.get(k) is False:
                        return f"blocked by {k}"
                return str(r.get("outcome") or "no confirmation")

            L.append(f"- **{v}** (15m bars): " + "; ".join(f"{r['bar']} {stage(r)}" for r in rows))
    oc = cd["outcome_after"]
    L += [
        "",
        "## Outcome replay (after the call; not a feature)",
        "",
        "–" if oc is None else ", ".join(f"{k} {v}" for k, v in oc.items()),
        "",
    ]
    return "\n".join(L) + "\n"


def _md_overlap(cd: dict[str, Any]) -> list[str]:
    o = cd.get("overlap")
    if not o:
        return []
    L = ["", "## His zone vs ours (at the call, candles before it)", "",
         f"**{o['badge']}** — our same-side zones cover {o['zone_cover']:.0%} of his zone; "
         f"counterpart (zone ≥ 30 % or level inside): {o['counterpart']}."
         + (f" Chart: [{o['chart']}]({o['chart']})." if o.get("chart") else ""), "",
         "| type | covered | best of ours | overlap | distance ATR | fresh |", "|---|---|---|---|---|---|"]  # fmt: skip
    for g, b in o["by_type"].items():
        L.append(f"| {g} | – | none within 3 ATR | – | – | – |" if b is None else
                 f"| {g} | {b['covered']} | {b['best']} | {b['overlap']:.0%} | "
                 f"{'–' if b['dist_atr'] is None else b['dist_atr']} | {b['fresh']} |")  # fmt: skip
    L += ["", "| ours | type | level / zone | known from | overlap | distance ATR | fresh | first touch |",
          "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for it in o["items"]:
        lvl = f"{it['low']:,.1f} – {it['high']:,.1f}" if "low" in it else f"{it['price']:,.1f}"
        L.append(f"| {it['name']} | {it['type']} | {lvl} | {it['known_from']} | {it['overlap']:.0%} | "
                 f"{'–' if it['dist_atr'] is None else it['dist_atr']} | {it['fresh']} | {it['first_touch'] or '–'} |")  # fmt: skip
    pa = cd.get("plan_after")
    if pa:
        vs = "; ".join(f"{v}: " + ", ".join(f"#{x['id']} {x['entry_ts']}" for x in xs)
                       for v, xs in sorted(pa["variants"].items())) or "none"  # fmt: skip
        L += ["", "### Plan outcome (after the plan time; not a feature)", "",
              f"- Reached within {pa['horizon_h']} h: {pa['reached']}"
              + (f" at {pa['reach_ts']} ({pa['hours_to_reach']} h)" if pa["reached"] else "")
              + f"; data to {pa['data_end']}.",
              f"- From the near edge after the touch: favourable {pa['mfe_atr']} ATR, adverse "
              f"{pa['mae_atr']} ATR; 1m close beyond the far edge: {pa['far_broken'] or 'no'}.",
              f"- Variants trading there (entry within {pa['horizon_h']} h, zone ± tolerance): {vs}."]  # fmt: skip
    return L


def _md_cvd(cd: dict[str, Any]) -> list[str]:
    cs_ = cd.get("cvd_sources") or {}
    so = cd.get("sweep_order")
    L = ["", "## CVD at the sweep by source and method (secondary reference)", ""]
    st = cs_.get("stated") or {}
    L.append(f"His reading (note): {st.get('text') or 'none written'} → divergence "
             f"{st.get('divergence')}, red / green after the sweep {st.get('red')}.")  # fmt: skip
    if so:
        sl, pr = so["same_level"], so["of_prior_sweep"]
        L.append(f"Entry sweep: **{ORD.get(so['ordinal'], str(so['ordinal']))}** within 60 min"
                 + (f", {so['minutes_between']} min after the previous" if so["minutes_between"] is not None else "")
                 + f" (pushes beyond the swept level in 60 min: {sl['pushes_60m']}"
                 + (f", starting {', '.join(x[11:] for x in sl['push_starts'])}" if sl.get("push_starts") else "")
                 + (f"; the swept swing was made by a sweep of {pr['level']:,.1f} at {pr['first_sweep']}" if pr else "")
                 + ").")  # fmt: skip
    if not cs_.get("checks"):
        return L + ["", "No 1m sweep before the call: no CVD check."]
    mt = cs_["meta"]
    L += ["", f"Swing minute {mt['swing']}, sweep minute {mt['sweep']}; CVD from the session anchor "
          f"{mt['anchor']}. TV method sub-bars: Binance spot {mt.get('spot_tv_subbar')}, others 1m"
          " (Bybit / OKX: the Binance perp candle's direction; Coinbase: the Binance spot candle's)."
          + (f" Errors: {mt['errors']}." if mt.get("errors") else ""), "",
          "| source | method | CVD swing → sweep | leg Δ | divergence | Δ 5 min after (min) | red / green | agrees |",
          "|---|---|---|---|---|---|---|---|"]  # fmt: skip

    def n(x: Any) -> str:
        return "–" if x is None else f"{x:+,.1f}"

    for k, v in cs_["checks"].items():
        L.append(f"| {cvdsrc.LABELS[v['source']]} | {v['method']} | {n(v['cvd_swing'])} → {n(v['cvd_sweep'])} | "
                 f"{n(v['leg_delta'])} | {v['divergence']} | {n(v['after_delta'])} ({v['after_minutes']}) | "
                 f"{v['red']} | {cs_['agree'].get(k)} |")  # fmt: skip
    return L


def _touch_txt(h: list[dict[str, Any]]) -> str:
    if not h:
        return "none"
    return "; ".join(f"{x['start'][5:]}–{x['end'][11:]} ({x['minutes']} min, depth {x['depth']:.0%}"
                     + (f", {x['closes_beyond']} closes beyond" if x["closes_beyond"] else "")
                     + (", at the call" if x["at_call"] else "") + ")" for x in h)  # fmt: skip


def _md_touches(cd: dict[str, Any]) -> list[str]:
    o = cd.get("overlap")
    if not o:
        return []
    zs = [it for it in o["items"] if "low" in it and it["overlap"] > 0]
    L = ["", "## Zone reuse: touch history (1m candles before the call)", "",
         "A touch = 1m candles meeting the zone with gaps under 15 min; depth from the near edge "
         "as a share of the zone's width (> 100 % = a wick beyond the far edge); closes beyond = "
         "1m closes beyond the far edge (the zone's own-timeframe close beyond it would have "
         "invalidated it).", "",
         f"- His zone, last {ov.HIS_TOUCH_DAYS} days: {_touch_txt(o.get('his_touches') or [])}."]  # fmt: skip
    for it in zs:
        L.append(f"- {it['name']} {it['low']:,.1f} – {it['high']:,.1f} (known from {it['known_from']}, "
                 f"overlap {it['overlap']:.0%}): {it.get('prior_touches', 0)} touch(es) before the call — "
                 f"{_touch_txt(it.get('touches') or [])}.")  # fmt: skip
    if not zs:
        L.append("- No zone of ours overlaps his zone.")
    return L


def _yn(v: Any) -> str:
    return "–" if v is None else "✓" if v else "✗"


def _md_perp(cd: dict[str, Any]) -> list[str]:
    pc_ = cd.get("perp_cvd")
    if not pc_:
        return []
    mt = pc_.get("meta") or {}
    st = pc_.get("stated") or {}
    L = ["", "## Binance perp CVD as he sees it (method × unit × anchor)", "",
         f"His reading: {st.get('text') or 'none written'}. Aggressor and TV 1m: Binance perp 1m "
         f"klines with taker-buy volume from {mt.get('bars_from', '–')}; TV 1s: 1s bars from "
         f"aggTrades {mt.get('s1_from', '–')} → {mt.get('s1_to', '–')} ({mt.get('seconds', 0):,} s), "
         "TV 1m outside that window; USDT on 1m klines = base × typical price"
         + (f"; {mt['taker_filled_from_1s']} min of taker-buy filled from cached 1s bars"
            if mt.get("taker_filled_from_1s") else "")
         + (f"; error: {mt['error']}" if mt.get("error") else "")
         + (f"; {mt['s1_note']}" if mt.get("s1_note") else "") + "."
         + (f" Swing minute {mt['swing']}, sweep minute {mt['sweep']}." if mt.get("swing") else "")
         + (f" Chart: [{pc_['chart']}]({pc_['chart']})." if pc_.get("chart") else "")]  # fmt: skip
    if not pc_.get("checks"):
        return L + ["", "No check: " + ("a plan has no entry sweep." if cd.get("kind") == "plan"
                                        else "no 1m sweep or no data.")]  # fmt: skip
    L += ["", "| method | unit | anchor | CVD swing → sweep | divergence | move after (min) | czerwone / zielone | agrees |",
          "|---|---|---|---|---|---|---|---|"]  # fmt: skip

    def n(x: Any) -> str:
        return "–" if x is None else f"{x:+,.1f}"

    for k, v in pc_["checks"].items():
        L.append(f"| {hv.LABELS[v['method']]} | {hv.LABELS[v['unit']]} | {hv.LABELS[v['anchor']]} | "
                 f"{n(v['cvd_swing'])} → {n(v['cvd_sweep'])} | {_yn(v['divergence'])} | "
                 f"{n(v['after_move'])} ({v['after_minutes']}) | {_yn(v['red'])} | {_yn(pc_['agree'].get(k))} |")  # fmt: skip
    return L


def _md_profiles(cd: dict[str, Any]) -> list[str]:
    pr = cd.get("profiles")
    if not pr:
        return []
    L = ["", "## Session profile under different anchors (Binance perp 1m, to the call)", "",
         f"His drawn VAH: {pr['drawn_vah'] or 'not recorded'}"
         + (f" (± {pr['tolerance']:g})" if pr["drawn_vah"] else "") + ". Distances to his zone in "
         "ATR(1h), 0 = inside.", "",
         "| anchor | from | VAH | POC | VAL | VAH − his VAH | in ATR | within ± | VAH / POC / VAL to his zone ATR |",
         "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for a, v in pr["by_anchor"].items():
        if v is None:
            L.append(f"| {hv.LABELS[a]} | – | – | – | – | – | – | – | – |")
            continue
        L.append(f"| {hv.LABELS[a]} | {v['anchor_ts']} | {v['vah']:,.1f} | {v['poc']:,.1f} | {v['val']:,.1f} | "
                 f"{'–' if v['vah_vs_drawn'] is None else f'{v['vah_vs_drawn']:+,.1f}'} | "
                 f"{'–' if v['vah_vs_drawn_atr'] is None else v['vah_vs_drawn_atr']} | {_yn(v['vah_matches_drawn'])} | "
                 f"{v['vah_zone_atr']} / {v['poc_zone_atr']} / {v['val_zone_atr']} |")  # fmt: skip
    return L


def _summary_touches(cards: list[dict[str, Any]]) -> list[str]:
    L = ["", "## Zone reuse: prior touches of his zones", "",
         "Our H1 / M30 and HTF zones overlapping his zone at his time, with every 1m visit since "
         "they formed (gaps under 15 min = one visit), and his zone's own visits in the 7 days "
         "before.", "",
         "| # | kind | his zone | his zone's visits (7 d, before the call) | our overlapping zone | formed | touches before | visits (depth, closes beyond far edge) |",
         "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for cd in cards:
        o = cd.get("overlap")
        if not o:
            continue
        hz = [x for x in o.get("his_touches") or [] if not x["at_call"]]
        zs = [it for it in o["items"] if "low" in it and it["overlap"] > 0] or [None]
        for it in zs:
            L.append(f"| {cd['id']} | {cd.get('kind', 'entry')} | {o['zone'][0]:,.0f} – {o['zone'][1]:,.0f} | "
                     f"{len(hz)} | " + ("none | – | – | – |" if it is None else
                     f"{it['name']} {it['low']:,.0f} – {it['high']:,.0f} ({it['overlap']:.0%}) | "
                     f"{it['known_from']} | {it.get('prior_touches', 0)} | {_touch_txt(it.get('touches') or [])} |"))  # fmt: skip
    return L


def _summary_perp(cards: list[dict[str, Any]]) -> list[str]:
    ks = hv.keys()
    rated = [cd for cd in cards if (cd.get("perp_cvd") or {}).get("agree")]
    L = ["", "## Binance perp CVD: which method × unit × anchor agrees with his reading", "",
         "His source is Binance perps. ✓ = every CVD condition he wrote holds in that combination "
         "(divergence at the sweep; \"czerwone\" = CVD lower 5 min after the sweep); ✗ = not; – = "
         "unknown (data, or no minute between the sweep and the call). Plans carry no reading.", ""]  # fmt: skip
    if not rated:
        return L + ["No call with a stated reading and 1s data yet."]
    L += ["| method | unit | anchor | " + " | ".join(f"#{cd['id']} {(cd['perp_cvd']['stated'] or {}).get('text') or ''}"
                                                   for cd in rated) + " | agrees |",
          "|---|---|---|" + "---|" * (len(rated) + 1)]  # fmt: skip
    sc = {}
    for k in ks:
        vals = [cd["perp_cvd"]["agree"].get(k) for cd in rated]
        sc[k] = (sum(1 for v in vals if v), sum(1 for v in vals if v is not None))
    top = max((x[0] for x in sc.values()), default=0)
    for k in ks:
        m_, u, a = k.split("|")
        cell = f"{sc[k][0]}/{sc[k][1]}"
        L.append(f"| {hv.LABELS[m_]} | {hv.LABELS[u]} | {hv.LABELS[a]} | "
                 + " | ".join(_yn(cd["perp_cvd"]["agree"].get(k)) for cd in rated)
                 + f" | {f'**{cell}**' if top and sc[k][0] == top else cell} |")  # fmt: skip
    best = [k for k in ks if top and sc[k][0] == top]
    full = [k for k in ks if sc[k][0] == sc[k][1] == len(rated)]
    L += ["", f"Best: {len(best)} combination(s) agree on {top} of {len(rated)} call(s)"
          + (f"; on every call: {', '.join(k.replace('|', ' · ') for k in full)}" if full else "; none on every call")
          + ". Divergence and \"czerwone\" depend on the anchor only when a reset falls between the "
          "swing and the sweep (or in the 5 min after), so most rows of one method × unit agree. "
          "A handful of calls describes, it does not decide."]  # fmt: skip
    return L


def _summary_profiles(cards: list[dict[str, Any]]) -> list[str]:
    cs_ = [cd for cd in cards if (cd.get("profiles") or {}).get("by_anchor")]
    if not cs_:
        return []
    L = ["", "## His session-profile anchor: which one reproduces the VAH he drew", "",
         "VAH per anchor (Binance perp 1m volume, `method9.profile_of`) minus the VAH he drew; "
         "report only, variant g and the dashboard profile are unchanged.", "",
         "| anchor | " + " | ".join(f"#{cd['id']} (his {cd['profiles']['drawn_vah'] or '–'})" for cd in cs_)
         + " | mean abs diff | within ± tol |", "|---|" + "---|" * (len(cs_) + 2)]  # fmt: skip
    rows = []
    for a in hv.PROFILE_ANCHORS:
        ds, cells, hits = [], [], 0
        for cd in cs_:
            v = cd["profiles"]["by_anchor"].get(a)
            if v is None:
                cells.append("–")
                continue
            dv = v["vah_vs_drawn"]
            cells.append(f"{v['vah']:,.0f}" + ("" if dv is None else f" ({dv:+,.0f})"))
            if dv is not None:
                ds.append(abs(dv))
                hits += int(bool(v["vah_matches_drawn"]))
        rows.append((a, cells, float(np.mean(ds)) if ds else None, hits, len(ds)))
    best = min((r[2] for r in rows if r[2] is not None), default=None)
    for a, cells, mean, hits, nd in rows:
        mtxt = "–" if mean is None else f"{mean:,.0f}"
        L.append(f"| {hv.LABELS[a]} | " + " | ".join(cells)
                 + f" | {f'**{mtxt}**' if mean is not None and mean == best else mtxt} | {hits}/{nd} |")  # fmt: skip
    return L


def _md_bubbles(cd: dict[str, Any]) -> list[str]:
    bu = cd.get("bubbles")
    if not bu:
        return []
    th = ", ".join(
        f"{d}: {'–' if v is None else f'{v:,.1f}'}" for d, v in bu.get("threshold", {}).items()
    )
    L = ["", f"## Volume bubbles around the call (Binance + Bybit perp, 1m, {bu['window'][0]} – "
         f"{bu['window'][1]} UTC)", "",
         f"Bubble = 1m bar x {bu.get('step')} price bucket with taker volume ≥ the day's threshold "
         f"(top {100 * (1 - bu.get('quantile', 0.995)):.1f} % of the previous 7 days; {th}). Rows "
         "at or after the call time are outcome (later candles).", ""]  # fmt: skip
    for x in bu.get("notes") or []:
        L.append(f"- {x}")
    if not bu["rows"]:
        return [*L, "", "No bubble in the window."]
    L += ["", "| time UTC | min vs call | price | size | buy % | Binance | Bybit | × threshold | at sweep | |",
          "|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for r in bu["rows"]:
        L.append(f"| {r['time_utc']} | {r['min_from_t']:+d} | {r['price']:,.2f} | {r['size']:,.1f} | "
                 f"{100 * r['buy_share']:.0f} | {r['binance']:,.1f} | {r['bybit']:,.1f} | "
                 f"{r['x_threshold']:.2f} | {'yes' if r.get('at_sweep') else ''} | "
                 f"{'after (outcome)' if r['after_t'] else ''} |")  # fmt: skip
    return L


def _summary_bubbles(cards: list[dict[str, Any]]) -> list[str]:
    L = ["", "## Volume bubbles before each call (60 min, Binance + Bybit perp, 1m)", "",
         "| # | bubbles before | of them sell-dominated | at the 1m sweep (±5 min) | largest before: size, buy %, price | notes |",
         "|---|---|---|---|---|---|"]  # fmt: skip
    for cd in cards:
        bu = cd.get("bubbles")
        if not bu:
            L.append(f"| {cd['id']} | – | – | – | – | not annotated |")
            continue
        pre = [r for r in bu["rows"] if not r["after_t"]]
        big = max(pre, key=lambda r: r["size"]) if pre else None
        sw = [r for r in pre if r.get("at_sweep")]
        L.append(f"| {cd['id']} | {len(pre)} | {sum(1 for r in pre if r['buy_share'] < 0.5)} | "
                 + (", ".join(f"{r['size']:,.0f} ({100 * r['buy_share']:.0f} % buy) @ {r['price']:,.0f}" for r in sw) or "none")
                 + " | " + (f"{big['size']:,.0f}, {100 * big['buy_share']:.0f} %, {big['price']:,.0f}" if big else "–")
                 + " | " + ("; ".join(bu.get("notes") or []) or "") + " |")  # fmt: skip
    return L


def summary_md(cards: list[dict[str, Any]]) -> str:
    L = ["# Profesor calls — annotator summary", "",
         "One row per logged call; features at the call time from earlier candles only. Cards: "
         "`call-N.md` / `call-N.json`. Research tooling, not a rule set (D-068 was pre-registered "
         "before the annotator existed).", "",
         "| # | time UTC | side | session | daily / 4H b1 | P/D | profile shape, price vs POC | "
         "POIs near (fresh) | sweep (tf, bps) | CVD div 1m / 5m | stop bps / ATR | target R | "
         "cost R t/t | e | f | g | outcome |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for cd in cards:
        b, vp, rk = cd["bias"], cd["session_profile"] or {}, cd["risk"] or {}
        sw = next(((tf, s) for tf, s in cd["sweeps"].items() if s), None)
        dv = cd["cvd_divergence"] or []
        pn = cd["pois_near"]

        def vres(v: str, cd: dict[str, Any] = cd) -> str:
            rows = cd["variants"].get(v)
            if isinstance(rows, str) or not rows:
                return "–"
            oc = [r.get("outcome") for r in rows if r.get("outcome")]
            return oc[0] if oc else "blocked"

        oc = cd["outcome_after"] or {}
        L.append(
            f"| {cd['id']} | {cd['time_utc']} | {cd['side']} | {cd['session']} | "
            f"{b['daily_b1']:+d} / {b['h4_b1']:+d} | {cd['premium_discount']['zone'] or '–'} | "
            f"{vp.get('shape', '–')}, {vp.get('price_vs_poc', '–')} | "
            f"{len(pn)} ({sum(1 for z in pn if z['fresh'])}) | "
            + (f"{sw[0]} {sw[1]['size_bps']}" if sw else "none") + " | "
            + " / ".join(str(x["divergence"]) for x in dv) + (" | " if dv else "– | ")
            + (f"{rk['stop_bps']:.0f} / {rk['stop_atr']:.2f}" if rk.get("stop_atr") else "–") + " | "
            + (f"{rk['target_r']:.2f}" if rk.get("target_r") else "–") + " | "
            + (f"{rk['cost_r']['taker_taker']:.3f}" if rk.get("cost_r") else "–") + " | "
            f"{vres('e')} | {vres('f')} | {vres('g')} | {oc.get('status', '–')} |"
        )  # fmt: skip
    L += (
        _summary_overlap(cards)
        + _summary_touches(cards)
        + _summary_perp(cards)
        + _summary_profiles(cards)
        + _summary_bubbles(cards)
        + _summary_cvd(cards)
    )
    return "\n".join(L) + "\n"


def _summary_overlap(cards: list[dict[str, Any]]) -> list[str]:
    cs = [cd for cd in cards if cd.get("overlap")]
    if not cs:
        return []
    L = ["", "## His zones vs ours", "",
         "Per type of ours: share of his zones (calls and plans) with a zone of that type "
         "overlapping ≥ 30 % of his zone, or a level of that type inside it (at his time, "
         "candles before it).", "", "| type | covered | share |", "|---|---|---|"]  # fmt: skip
    for g in ov.TYPES:
        k = sum(1 for cd in cs if (cd["overlap"]["by_type"].get(g) or {}).get("covered"))
        L.append(f"| {g} | {k} / {len(cs)} | {k / len(cs):.0%} |")
    L += ["", "| # | kind | time UTC | his zone | badge |", "|---|---|---|---|---|"]
    for cd in cs:
        o = cd["overlap"]
        L.append(f"| {cd['id']} | {cd.get('kind', 'entry')} | {cd['time_utc']} | "
                 f"{o['zone'][0]:,.1f} – {o['zone'][1]:,.1f} | {o['badge']} |")  # fmt: skip
    nc = [cd for cd in cs if not cd["overlap"]["counterpart"]]
    L += ["", "### Brak odpowiednika", ""]
    L += [f"- #{cd['id']} {cd['time_utc']} {cd['side']} {cd['overlap']['zone'][0]:,.1f} – "
          f"{cd['overlap']['zone'][1]:,.1f}" + (f": ![5m]({cd['overlap']['chart']})" if cd["overlap"].get("chart") else "")
          for cd in nc] or ["- none: every zone of his has a counterpart of ours."]  # fmt: skip
    pl_ = [cd for cd in cs if cd.get("plan_after")]
    if pl_:
        L += ["", "### Plans: did price come to his zone (48 h, outcome)", "",
              "| # | time UTC | reached | after h | MFE ATR | MAE ATR | far edge broken | variants there |",
              "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for cd in pl_:
            pa = cd["plan_after"]
            L.append(f"| {cd['id']} | {cd['time_utc']} | {pa['reached']} | {pa['hours_to_reach'] or '–'} | "
                     f"{pa['mfe_atr'] if pa['mfe_atr'] is not None else '–'} | "
                     f"{pa['mae_atr'] if pa['mae_atr'] is not None else '–'} | {pa['far_broken'] or 'no'} | "
                     f"{', '.join(sorted(pa['variants'])) or '–'} |")  # fmt: skip
    return L


def _summary_cvd(cards: list[dict[str, Any]]) -> list[str]:
    keys = [f"{s}|{m}" for s in cvdsrc.SOURCES for m in cvdsrc.METHODS]
    L = ["", "## Other venues: which source × method agrees with his reading (secondary reference)", "",
         "✓ = every CVD condition he wrote in the note (divergence at the sweep; \"czerwone\" = "
         "CVD falling in the 5 min after it) holds at that source in that method; ✗ = not; – = "
         "he wrote none, or data missing at that source. Methods: agg = true aggressor delta, "
         "tv = TradingView-style candle approximation.", "",
         "| # | his reading | sweep | " + " | ".join(
             f"{cvdsrc.LABELS[k.split('|')[0]]} {'agg' if k.endswith('aggressor') else 'tv'}" for k in keys) + " |",
         "|---|---|---|" + "---|" * len(keys)]  # fmt: skip
    score = dict.fromkeys(keys, 0)
    rated = dict.fromkeys(keys, 0)
    for cd in cards:
        cs_ = cd.get("cvd_sources") or {}
        ag = cs_.get("agree") or {}
        so = cd.get("sweep_order") or {}
        cells = []
        for k in keys:
            v = ag.get(k)
            cells.append("–" if v is None else "✓" if v else "✗")
            if v is not None:
                rated[k] += 1
                score[k] += int(v)
        sw = (
            "–"
            if not so
            else {1: "1st", 2: "2nd", 3: "3rd"}.get(so["ordinal"], f"{so['ordinal']}th")
            + (f" (+{so['minutes_between']} min)" if so.get("minutes_between") is not None else "")
        )
        L.append(
            f"| {cd['id']} | {(cs_.get('stated') or {}).get('text') or '–'} | {sw} | "
            + " | ".join(cells)
            + " |"
        )

    def share(k: str) -> float:
        return score[k] / rated[k] if rated[k] else 0.0

    top = max(score.values()) if score else 0
    best_share = max((share(k) for k in keys if score[k] == top), default=0.0)
    best = [k for k in keys if top > 0 and score[k] == top and share(k) == best_share]
    L.append(
        "| **matches** | | | "
        + " | ".join(
            (f"**{score[k]}/{rated[k]}**" if k in best else f"{score[k]}/{rated[k]}") for k in keys
        )
        + " |"
    )
    n_rated = sum(
        1 for cd in cards if ((cd.get("cvd_sources") or {}).get("stated") or {}).get("text")
    )
    every = [k for k in keys if rated[k] and score[k] == rated[k] == n_rated]
    L += ["", "Most often in agreement (count, then share of the calls rated there): " + (", ".join(
        f"{cvdsrc.LABELS[k.split('|')[0]]} {'aggressor' if k.endswith('aggressor') else 'TV-style'}"
        f" ({score[k]}/{rated[k]})" for k in best) if best else "none yet") + ". "
        + (f"Agreeing on every call with a stated reading ({n_rated}): " + ", ".join(every) + ". " if every
           else f"No combination agrees on every call with a stated reading ({n_rated}). ")
        + "With a handful of calls this is a description, not evidence."]  # fmt: skip
    return L


def write(cards: list[dict[str, Any]], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for cd in cards:
        pj, pm = out_dir / f"call-{cd['id']}.json", out_dir / f"call-{cd['id']}.md"
        pj.write_text(json.dumps(cd, indent=1, default=str) + "\n")
        pm.write_text(_md(cd))
        paths += [pj, pm]
    return paths
