"""ITERATION-8 "El Profesor replica": one fixed rule set (DECISIONS D-054 data, D-055 rules).

Thresholds in config `iteration8`. Reuses the ITERATION-5 bars, bias inputs, levels, POIs and
ATR (`method5.prepare(..., triggers=False)`) and the existing absorption detector thresholds.
Orderflow = 1m delta from Binance kline taker-buy volume (delta = 2 x taker_buy - volume,
D-054); a minute without taker data has an unknown delta and never confirms anything.

Per closed 15m candle i (open ts[i], close T = ts[i] + 15m) and direction d (+1 long, -1 short;
the short side is described, long mirrors it):
1. bias at T as ITERATION-5 (4H b1 = d, close[i] on the bias side of the 4H EMA50, last daily
   close on the bias side of the daily EMA50); re-checked at the entry exactly as ITERATION-5;
2. dealing range = last 1H fractal (3/3) high H and low L confirmed by T (H > L); the sweep
   extreme X = high[i] must be >= L + 0.5 (H - L) (premium);
3. X inside a same-side POI +/- 0.1 x ATR(1h at T): an ITERATION-5 POI still untested at bar i
   (no 15m bar before i touched its near edge), a naked POC (same direction rule as the day
   levels), or the weekly VWAP at T (either side);
4. SFP: a 15m fractal (2/2) swing high S, confirmed before bar i opens, at most 48 bars old and
   not traded through since, with high[i] > S and close[i] < S (the highest such S);
5. within 60 min after T, both
   a. orderflow: CVD at the 1m (or 5m) bar that made X is below the CVD at the bar that made S
      (sum of delta between them < 0), or an absorption bar (1m or 5m, the existing detector)
      opened at/after ts[i], closed by the entry, high within X +/- 1 bucket;
   b. 5m MSS: the first 5m close below the last 5m fractal (2/2) low confirmed by the close of
      the 5m bar that made X, closing in [T, T + 60 min]; a 1m high above X after T and before
      the MSS close invalidates the setup;
   entry = market at the MSS candle close (open of that minute; taker cost);
6. stop = X + 0.1 x ATR(1h), at least 3 x the round-trip cost away;
7. 50 % at TP1 = the first target >= 1 R among {latest confirmed opposite 15m swing, today's
   developing TPO POC, prior-day VAL / VAH, naked POCs}; then the stop moves to break-even +
   costs; the runner exits at the next target in that list, else at the 24 h time stop;
8. entries 07:00 <= t < 20:00 UTC, none from Fri 18:00 UTC through Sun 23:59 UTC, no short
   within 0.5 x ATR(1h) above L (no long within 0.5 x ATR(1h) below H), 1 trade per symbol and
   UTC day.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.research.iteration1 import round_trip_cost
from flowlevels.research.trades import Path1m, plan_stop
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method5 as m5
from flowlevels.strategies.method4 import DAY, H1, M15, MIN, POI, WEEK, Bars

M5 = 5 * MIN
STAGES = ("candidates", "bias", "premium", "poi", "sfp", "orderflow", "mss", "filters",
          "target", "daily_limit")  # fmt: skip


@dataclass(frozen=True)
class Spec:
    """One ITERATION-8 configuration: the primary rule set or a diagnostic."""

    name: str  # primary | diag1 | diag2
    orderflow: bool = True  # rule 5a
    premium: bool = True  # rule 2

    @property
    def key(self) -> str:
        return f"P8|{self.name}"


SPECS = {
    "primary": Spec("primary"),
    "diag1": Spec("diag1", orderflow=False),
    "diag2": Spec("diag2", premium=False),
}


def specs(cfg: AppConfig) -> list[Spec]:
    return [SPECS[n] for n in cfg.iteration8.configs]


# --------------------------------------------------------------------------- context


@dataclass
class Context(m5.Context):
    """method5.Context (bars, bias, levels, POIs, ATR) + the ITERATION-8 inputs."""

    b5: Bars = field(default=None)  # type: ignore[assignment]
    b1h: Bars = field(default=None)  # type: ignore[assignment]
    vol1: np.ndarray = field(default_factory=lambda: np.empty(0))
    delta1: np.ndarray = field(default_factory=lambda: np.empty(0))
    npoc: dict[int, list[POI]] = field(default_factory=dict)
    day0: int = 0  # first UTC day of the volume matrices
    vmat: dict[int, np.ndarray] = field(default_factory=dict)  # res min -> day x bar volume
    weekend: np.ndarray = field(default_factory=lambda: np.empty(0))
    cs_pv: np.ndarray = field(default_factory=lambda: np.empty(0))
    cs_v: np.ndarray = field(default_factory=lambda: np.empty(0))


def delta_of(m: pl.DataFrame) -> np.ndarray:
    """1m delta = buyer - seller aggressor volume = 2 x taker_buy - volume (nan if unknown)."""
    if "taker_buy_volume" not in m.columns:
        return np.full(m.height, np.nan)
    tb = m["taker_buy_volume"].cast(pl.Float64).fill_null(np.nan).to_numpy()
    out: np.ndarray = 2.0 * tb - m["volume"].to_numpy()
    return out


def _vol_matrix(ts: np.ndarray, vol: np.ndarray, d0: int, n_days: int, res_min: int) -> np.ndarray:
    per_day = 1440 // res_min
    mat = np.full((n_days, per_day), np.nan)
    k = (ts - d0) // (res_min * MIN)
    sums = np.bincount(k, weights=vol, minlength=n_days * per_day)
    has = np.bincount(k, minlength=n_days * per_day) > 0
    flat = np.where(has, sums[: n_days * per_day], np.nan)
    mat[:] = flat.reshape(n_days, per_day)
    return mat


def _weekend(day_idx: np.ndarray) -> np.ndarray:
    # 1970-01-01 was a Thursday (weekday 3, Monday = 0)
    return ((day_idx + 3) % 7) >= 5


def naked_pocs(m: pl.DataFrame, days: list[int], lv: m4.Levels, cfg: AppConfig,
               symbol: str) -> dict[int, list[POI]]:  # fmt: skip
    """Naked TPO POCs at each session open d0 (levels.engine semantics): POCs of the sessions
    d0 - k days (k = 2 .. naked_poc_lookback_days) not traded between their session end and
    d0. Direction as the day levels: long below the day open, short above."""
    ts = m["minute_ts"].to_numpy()
    hi, lo, op = (m[c].to_numpy() for c in ("high", "low", "open"))
    look = cfg.levels.naked_poc_lookback_days
    poc: dict[int, float | None] = {}

    def poc_of(s: int) -> float | None:
        if s not in poc:
            a, b = np.searchsorted(ts, [s, s + DAY])
            va = m4.va_of(m[int(a) : int(b)], cfg, symbol) if b - a >= 1380 else None
            poc[s] = None if va is None else va.poc
        return poc[s]

    out: dict[int, list[POI]] = {}
    for d0 in days:
        j = int(np.searchsorted(ts, d0))
        if j >= len(ts) or int(ts[j]) != d0:
            continue
        o = lv.day_open.get(d0, float(op[j]))
        lst: list[POI] = []
        for k in range(2, look + 1):
            s = d0 - k * DAY
            p = poc_of(s)
            if p is None:
                continue
            a, b = np.searchsorted(ts, [s + DAY, d0])
            if ((lo[a:b] <= p) & (hi[a:b] >= p)).any():
                continue
            d = 1 if p < o else -1 if p > o else 0
            if d:
                lst.append(POI(d, "npoc", p, p, d0, d0 + DAY))
        out[d0] = lst
    return out


def prepare(m: pl.DataFrame, start: int, end: int, cfg: AppConfig, symbol: str) -> Context:
    """m = 1m klines (warm-up included, ending at `end`), optionally with taker_buy_volume."""
    c5 = m5.prepare(m, start, end, cfg, symbol, triggers=False)
    ts = c5.path.ts
    vol = m["volume"].to_numpy()
    days = list(range(start, end, DAY))
    npoc = naked_pocs(m, days, c5.lv, cfg, symbol)
    for lst in npoc.values():
        for p in lst:
            m5.first_touch(p, c5.b15)
    d0 = int(ts[0]) // DAY * DAY if len(ts) else start
    n_days = (int(ts[-1]) - d0) // DAY + 1 if len(ts) else 0
    vmat = {r: _vol_matrix(ts, vol, d0, n_days, r)
            for r in sorted(set(cfg.iteration8.absorption_res_minutes))}  # fmt: skip
    tp = (c5.path.high + c5.path.low + c5.path.close) / 3.0
    return Context(
        **c5.__dict__,
        b5=m4.make_bars(m, M5),
        b1h=m4.make_bars(m, H1),
        vol1=vol,
        delta1=delta_of(m),
        npoc=npoc,
        day0=d0,
        vmat=vmat,
        weekend=_weekend(np.arange(n_days) + d0 // DAY),
        cs_pv=np.r_[0.0, np.cumsum(tp * vol)],
        cs_v=np.r_[0.0, np.cumsum(vol)],
    )


# --------------------------------------------------------------------------- helpers


def atr_at(ctx: Context, t: int) -> float:
    j = int(np.searchsorted(ctx.atr_ts, t, side="right")) - 1
    return float(ctx.atr[j]) if j >= 0 else float("nan")


def week_vwap(ctx: Context, week0: int, t: int) -> float:
    """Weekly VWAP (typical price) of the 1m candles in [week0, t)."""
    a, b = np.searchsorted(ctx.path.ts, [week0, t])
    v = ctx.cs_v[b] - ctx.cs_v[a]
    return float((ctx.cs_pv[b] - ctx.cs_pv[a]) / v) if v > 0 else float("nan")


def volume_z(ctx: Context, bar_ts: int, res_min: int, cfg: AppConfig) -> float | None:
    """Robust z of a bar's volume vs the same 30-min time-of-day slot on the previous
    `baseline_days` calendar days of the same kind (weekday / weekend): `features.add_baselines`
    semantics, evaluated for one bar (a test checks the equality)."""
    fc = cfg.footprint
    mat = ctx.vmat[res_min]
    di = (bar_ts - ctx.day0) // DAY
    bi = (bar_ts % DAY) // (res_min * MIN)
    if di < 0 or di >= mat.shape[0] or np.isnan(mat[di, bi]):
        return None
    per_slot = max(fc.baseline_slot_minutes // res_min, 1)
    s0 = bi // per_slot * per_slot
    lo = max(di - fc.baseline_days, 0)
    rows = np.arange(lo, di)
    rows = rows[ctx.weekend[rows] == ctx.weekend[di]]
    smp = mat[rows, s0 : s0 + per_slot]
    smp = smp[~np.isnan(smp)]
    if len(smp) < fc.baseline_min_samples:
        return None
    med = float(np.median(smp))
    mad = float(np.median(np.abs(smp - med)))
    if mad <= 0:
        return None
    return (float(mat[di, bi]) - med) / (1.4826 * mad)


def _bars_of(ctx: Context, res_min: int, a: int, b: int) -> tuple[np.ndarray, ...]:
    """(ts, open, high, low, close, volume, delta) of the res bars with open in [a, b)."""
    p = ctx.path
    if res_min == 1:
        i0, i1 = np.searchsorted(p.ts, [a, b])
        s = slice(int(i0), int(i1))
        return p.ts[s], p.open[s], p.high[s], p.low[s], p.close[s], ctx.vol1[s], ctx.delta1[s]
    bb = ctx.b5
    i0, i1 = np.searchsorted(bb.ts, [a, b])
    ts = bb.ts[i0:i1]
    vol = np.empty(len(ts))
    dl = np.empty(len(ts))
    for k, t in enumerate(ts):
        j0, j1 = np.searchsorted(p.ts, [t, t + res_min * MIN])
        vol[k] = ctx.vol1[j0:j1].sum()
        dd = ctx.delta1[j0:j1]
        dl[k] = dd.sum() if (j1 - j0) == res_min and not np.isnan(dd).any() else np.nan
    return ts, bb.o[i0:i1], bb.h[i0:i1], bb.l[i0:i1], bb.c[i0:i1], vol, dl


def _argext(x: np.ndarray, d: int) -> int:
    """Index of the first maximum (short, d = -1: the high) or first minimum (long)."""
    return int(np.argmax(x)) if d < 0 else int(np.argmin(x))


def cvd_divergence(ctx: Context, swing_bar: int, sweep_bar: int, d: int, res_min: int) -> bool:
    """CVD at the res bar that made the sweep extreme vs at the res bar that made the swing
    extreme (inside 15m bars swing_bar and sweep_bar): short = lower CVD high (sum of delta
    after the swing bar up to the sweep bar < 0), long = higher CVD low (> 0)."""
    b15 = ctx.b15
    sw = _bars_of(ctx, res_min, int(b15.ts[swing_bar]), int(b15.ts[swing_bar]) + M15)
    sp = _bars_of(ctx, res_min, int(b15.ts[sweep_bar]), int(b15.ts[sweep_bar]) + M15)
    if not len(sw[0]) or not len(sp[0]):
        return False
    ext = 2 if d < 0 else 3
    t_sw = int(sw[0][_argext(sw[ext], d)]) + res_min * MIN  # close of the swing res bar
    t_sp = int(sp[0][_argext(sp[ext], d)]) + res_min * MIN
    i0, i1 = np.searchsorted(ctx.path.ts, [t_sw, t_sp])
    dd = ctx.delta1[i0:i1]
    if (i1 - i0) != (t_sp - t_sw) // MIN or np.isnan(dd).any():
        return False  # a missing minute or unknown delta: no divergence
    s = float(dd.sum())
    return s < 0 if d < 0 else s > 0


def first_absorption(ctx: Context, d: int, x: float, a: int, until: int, cfg: AppConfig,
                     symbol: str) -> int | None:  # fmt: skip
    """Close time of the first absorption bar (1m or 5m, `signals.absorption` thresholds) with
    open >= a, close <= until and its extreme within x +/- bucket tolerance; None if none."""
    ab = cfg.signals.absorption
    tol = cfg.iteration8.absorption_bucket_tol * cfg.symbol(symbol).bucket
    best: int | None = None
    for r in cfg.iteration8.absorption_res_minutes:
        ts, _o, h, lo, c, vol, dl = _bars_of(ctx, r, a, until - r * MIN + 1)
        for k in range(len(ts)):
            ext = h[k] if d < 0 else lo[k]
            if abs(ext - x) > tol + 1e-12 * abs(x) or not np.isfinite(dl[k]) or vol[k] <= 0:
                continue
            rng = h[k] - lo[k]
            cp = (c[k] - lo[k]) / rng if rng > 0 else 0.5
            frac = dl[k] / vol[k]
            side_ok = (frac >= ab.delta_frac_min and cp <= 1 - ab.close_pos_min) if d < 0 else (
                -frac >= ab.delta_frac_min and cp >= ab.close_pos_min)  # fmt: skip
            if not side_ok:
                continue
            z = volume_z(ctx, int(ts[k]), r, cfg)
            if z is not None and z >= ab.vol_z_min:
                t_c = int(ts[k]) + r * MIN
                best = t_c if best is None else min(best, t_c)
                break
    return best


# --------------------------------------------------------------------------- candidates


@dataclass
class Cand:
    """A (15m bar, direction) candidate that passed stages 1-4 for some configuration."""

    i: int
    d: int
    bias: bool
    premium: bool
    rng_hi: float
    rng_lo: float
    pois: list[POI]
    swing_bar: int
    swing: float
    extreme: float
    # filled by detail()
    div: bool = False
    abs_ts: int | None = None
    mss_ts: int | None = None  # MSS candle close (= entry time)
    mss_bar_ts: int | None = None
    mss_level: float = float("nan")
    invalid_ts: int | None = None
    pending: bool = False  # the confirmation window is not complete yet (live)


def _confirmed(ts: np.ndarray, step: int, flag: np.ndarray, val: np.ndarray, n: int
               ) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """(confirmation time, value) of every fractal, confirmation = close of bar j + n."""
    j = np.nonzero(flag)[0]
    j = j[j + n < len(ts)]
    return ts[j + n] + step, val[j]


def _last_before(conf_t: np.ndarray, vals: np.ndarray, t: np.ndarray) -> np.ndarray:
    k = np.searchsorted(conf_t, t, side="right") - 1
    return np.where(k >= 0, vals[np.maximum(k, 0)], np.nan)


def sfp_swings(b: Bars, n: int, look: int, d: int) -> tuple[np.ndarray, np.ndarray]:
    """Per 15m bar i: (swing value, swing bar index) of the SFP against the highest intact
    fractal swing high (d = -1; lowest swing low for d = +1), nan / -1 if bar i is no SFP."""
    hi, lo = m4.fractals(b.h, b.l, n)
    N = len(b.ts)
    best = np.full(N, np.nan)
    best_j = np.full(N, -1)
    x, flag = (b.h, hi) if d < 0 else (b.l, lo)
    for o in range(n + 1, look + 1):
        if o >= N:
            break  # no bar has a swing this old
        j = np.arange(N) - o
        ok = j >= 0
        jj = np.maximum(j, 0)
        sv = x[jj]
        cond = ok & flag[jj]
        # intact: not traded through by bars j+1 .. i-1
        if o > 1:
            w = np.lib.stride_tricks.sliding_window_view(x, o - 1)
            ext = w.max(axis=1) if d < 0 else w.min(axis=1)  # window [k, k + o - 2]
            k = jj + 1
            kk = np.minimum(k, len(ext) - 1)
            inner = np.where(k < len(ext), ext[kk], np.nan)
            cond &= (inner <= sv) if d < 0 else (inner >= sv)
        if d < 0:
            cond &= (b.h > sv) & (b.c < sv)
            better = cond & (np.isnan(best) | (sv > best))
        else:
            cond &= (b.l < sv) & (b.c > sv)
            better = cond & (np.isnan(best) | (sv < best))
        best = np.where(better, sv, best)
        best_j = np.where(better, jj, best_j)
    return best, best_j


def candidates(ctx: Context, cfg: AppConfig, sl: list[Spec],
               counts: dict[str, dict[str, int]]) -> list[Cand]:  # fmt: skip
    """Stages 1-4 for every closed 15m bar in [start, end) and both directions. Returns the
    candidates that pass bias, POI and SFP (premium is recorded; only specs with rule 2 need
    it). `counts[spec][stage]` counts the funnel; a rule a spec does not use passes through."""
    i8 = cfg.iteration8
    b15 = ctx.b15
    T = b15.ts + M15
    win = (b15.ts >= ctx.start) & (ctx.end >= T)
    idx = np.nonzero(win)[0]
    # bias at T
    k4 = np.searchsorted(ctx.b4.close_ts, T, side="right") - 1
    kd = np.searchsorted(ctx.bd.close_ts, T, side="right") - 1
    ok4 = (k4 >= 0) & (kd >= 0)
    k4c, kdc = np.maximum(k4, 0), np.maximum(kd, 0)
    b4v = ctx.bias4[k4c]
    e4 = ctx.ema4[k4c]
    dc, de = ctx.bd.c[kdc], ctx.emad[kdc]
    # dealing range at T
    fh, fl = m4.fractals(ctx.b1h.h, ctx.b1h.l, i8.range_fractal_n)
    ch, vh = _confirmed(ctx.b1h.ts, H1, fh, ctx.b1h.h, i8.range_fractal_n)
    cl, vl = _confirmed(ctx.b1h.ts, H1, fl, ctx.b1h.l, i8.range_fractal_n)
    R_hi, R_lo = _last_before(ch, vh, T), _last_before(cl, vl, T)
    mid = R_lo + i8.premium_split * (R_hi - R_lo)
    rng_ok = np.isfinite(R_hi) & np.isfinite(R_lo) & (R_hi > R_lo)
    # ATR at T (POI tolerance) and the weekly VWAP at T
    ja = np.searchsorted(ctx.atr_ts, T, side="right") - 1
    atr_T = np.where(ja >= 0, ctx.atr[np.maximum(ja, 0)], np.nan)
    tol = i8.poi_tol_k_atr * atr_T
    vw = np.full(len(T), np.nan)
    w0s = np.zeros(len(T), np.int64)
    for iw in idx:
        w0s[iw] = m4.week_start(int(b15.ts[iw]))
        vw[iw] = week_vwap(ctx, int(w0s[iw]), int(T[iw]))
    order = ("candidates", "bias", "premium", "poi", "sfp")
    out: list[Cand] = []
    for d in (1, -1):
        bias = ok4 & (b4v == d) & (d * (b15.c - e4) > 0) & (d * (dc - de) > 0)
        x = b15.l if d > 0 else b15.h
        prem = rng_ok & ((x <= mid) if d > 0 else (x >= mid))
        poi_hit: dict[int, list[POI]] = {}
        allp = [p for p in ctx.pois + ctx.zs if p.direction == d]
        allp += [p for lst in ctx.npoc.values() for p in lst if p.direction == d]
        for p in allp:
            i0, i1 = np.searchsorted(b15.ts, [p.start, p.end])
            if i0 >= i1:
                continue
            ii = np.arange(i0, i1)
            lo_e, hi_e = min(p.near, p.far), max(p.near, p.far)
            hit = (b15.ts[ii] <= p.first_touch_ts) & win[ii] & (x[ii] >= lo_e - tol[ii]) & (
                x[ii] <= hi_e + tol[ii])  # fmt: skip
            for ih in ii[hit]:
                poi_hit.setdefault(int(ih), []).append(p)
        near_vw = np.isfinite(vw) & np.isfinite(tol) & (np.abs(x - vw) <= tol)
        for iv in idx[near_vw[idx]]:
            w0 = int(w0s[iv])
            poi_hit.setdefault(int(iv), []).append(POI(d, "week_vwap", float(vw[iv]),
                                                       float(vw[iv]), w0, w0 + WEEK))  # fmt: skip
        sv, sj = sfp_swings(b15, i8.sfp_fractal_n, i8.sfp_lookback_bars, d)
        for i_ in idx:
            i = int(i_)
            st = {"candidates": True, "bias": bool(bias[i]), "premium": bool(prem[i]),
                  "poi": i in poi_hit, "sfp": bool(np.isfinite(sv[i]))}  # fmt: skip
            for sp in sl:
                alive = True
                for stage in order:
                    if stage != "premium" or sp.premium:
                        alive = alive and st[stage]
                    if not alive:
                        break
                    counts[sp.name][stage] += 1
            if st["bias"] and st["poi"] and st["sfp"]:
                out.append(Cand(i, d, True, st["premium"], float(R_hi[i]), float(R_lo[i]),
                                poi_hit[i], int(sj[i]), float(sv[i]), float(x[i])))  # fmt: skip
    out.sort(key=lambda c: (int(b15.ts[c.i]), c.d))
    return out


def detail(ctx: Context, c: Cand, cfg: AppConfig) -> None:
    """Stage 5 (orderflow) and 6 (MSS) inputs of one candidate, without lookahead: everything
    is taken from bars closed by the time it is used; nothing after ctx.end is read."""
    i8 = cfg.iteration8
    b15, b5 = ctx.b15, ctx.b5
    T = int(b15.ts[c.i]) + M15
    lim = T + i8.confirm_minutes * MIN
    c.pending = lim > ctx.end
    c.div = any(cvd_divergence(ctx, c.swing_bar, c.i, c.d, r) for r in i8.cvd_res_minutes)
    c.abs_ts = first_absorption(ctx, c.d, c.extreme, int(b15.ts[c.i]), min(lim, ctx.end), cfg,
                                ctx.symbol)  # fmt: skip
    # 5m bar that made the sweep extreme, inside the SFP candle
    k0, k1 = np.searchsorted(b5.ts, [int(b15.ts[c.i]), T])
    if k1 <= k0:
        return
    k_x = int(k0) + _argext((b5.h if c.d < 0 else b5.l)[k0:k1], c.d)
    fh, fl = m4.fractals(b5.h, b5.l, i8.mss_fractal_n)
    n = i8.mss_fractal_n
    flag, val = (fl, b5.l) if c.d < 0 else (fh, b5.h)
    js = np.nonzero(flag[: max(k_x - n + 1, 0)])[0]  # j + n <= k_x
    if not len(js):
        return
    lvl = float(val[js[-1]])
    c.mss_level = lvl
    # 1m path after T: invalidation and the MSS close
    p = ctx.path
    for k in range(k_x, len(b5.ts)):
        close_t = int(b5.ts[k]) + M5
        if close_t < T:
            continue
        if close_t > lim or close_t > ctx.end:
            break
        a, b = np.searchsorted(p.ts, [T, close_t])
        if b - a and (
            (p.high[a:b].max() > c.extreme) if c.d < 0 else (p.low[a:b].min() < c.extreme)
        ):
            # the extreme was traded through before this 5m close: setup invalid
            beyond = (p.high[a:b] > c.extreme) if c.d < 0 else (p.low[a:b] < c.extreme)
            c.invalid_ts = int(p.ts[a + int(np.argmax(beyond))])
            return
        if (b5.c[k] < lvl) if c.d < 0 else (b5.c[k] > lvl):
            c.mss_ts = close_t
            c.mss_bar_ts = int(b5.ts[k])
            return


# --------------------------------------------------------------------------- exits


def targets_ahead(
    ctx: Context, d: int, entry: float, t: int, cfg: AppConfig
) -> list[tuple[float, str]]:
    """Rule 7 targets strictly beyond the entry, nearest first: the latest confirmed opposite
    15m fractal swing, today's developing TPO POC, prior-day VAL / VAH, naked POCs."""
    i8 = cfg.iteration8
    b15 = ctx.b15
    n = i8.swing_target_fractal_n
    fh, fl = m4.fractals(b15.h, b15.l, n)
    flag, val = (fl, b15.l) if d < 0 else (fh, b15.h)
    ct, cv = _confirmed(b15.ts, M15, flag, val, n)
    k = int(np.searchsorted(ct, t, side="right")) - 1
    cand: list[tuple[float, str]] = []
    if k >= 0:
        cand.append((float(cv[k]), "swing_15m"))
    d0 = t // DAY * DAY
    a, b = np.searchsorted(ctx.path.ts, [d0, t])
    if b > a:
        va = m4.va_of(ctx.m[int(a) : int(b)], cfg, ctx.symbol)
        if va is not None:
            cand.append((va.poc, "today_poc"))
    if d0 in ctx.lv.day:
        va = ctx.lv.day[d0]
        cand += [(va.val, "pd_val"), (va.vah, "pd_vah")]
    cand += [(p.near, "npoc") for p in ctx.npoc.get(d0, [])]
    ahead = sorted({(x, k_) for x, k_ in cand if d * (x - entry) > 0},
                   key=lambda z: (d * (z[0] - entry), z[1]))  # fmt: skip
    return ahead


@dataclass
class Exit:
    entry: float
    stop: float
    r_unit: float
    x1_ts: int
    x1_px: float
    x2_ts: int
    x2_px: float
    kind: str
    mfe_r: float
    mae_r: float


def simulate_be(path: Path1m, i0: int, d: int, stop: float, r: float, tp1: float,
                tp2: float | None, be: float, hold_min: int) -> Exit:  # fmt: skip
    """Rule 7 on the 1m path from minute i0 (entry at its open). Phase 1: stop before TP1
    within a minute; the whole position exits at the stop or (time) at the close of the last
    minute. After TP1 in minute kt, the runner from minute kt + 1: break-even stop `be`
    (filled at the open if the minute opens beyond it) before TP2 within a minute, else time."""
    entry = float(path.open[i0])
    end_ts = int(path.ts[i0]) + hold_min * MIN
    i1 = int(np.searchsorted(path.ts, end_ts))
    hi, lo, op, cl = path.high[i0:i1], path.low[i0:i1], path.open[i0:i1], path.close[i0:i1]
    n = len(hi)
    adv, fav = (lo, hi) if d > 0 else (hi, lo)

    def first(mask: np.ndarray, frm: int = 0) -> int:
        mm = mask[frm:]
        return frm + int(np.argmax(mm)) if mm.any() else n

    def ts(k: int) -> int:
        return int(path.ts[i0 + k])

    def exc(k_end: int, stopped: bool) -> tuple[float, float]:
        mfe = float(d * (fav[: k_end + 1] - entry).max()) if d > 0 else float(
            (entry - fav[: k_end + 1]).max())  # fmt: skip
        mae = float((entry - adv[: k_end + 1]).max()) if d > 0 else float(
            (adv[: k_end + 1] - entry).max())  # fmt: skip
        return mfe / r, (min(mae, r) if stopped else mae) / r

    hit_s = adv <= stop if d > 0 else adv >= stop
    hit_t = fav >= tp1 if d > 0 else fav <= tp1
    ks, kt = first(hit_s), first(hit_t)
    if ks <= kt and ks < n:
        mf, ma = exc(ks, True)
        return Exit(entry, stop, r, ts(ks), stop, ts(ks), stop, "stop", mf, ma)
    if kt >= n:
        mf, ma = exc(n - 1, False)
        px = float(cl[n - 1])
        return Exit(entry, stop, r, ts(n - 1), px, ts(n - 1), px, "time", mf, ma)
    k, px, kind = n - 1, float(cl[n - 1]), "tp1+time"
    if kt + 1 < n:
        a = adv[kt + 1 :]
        f = fav[kt + 1 :]
        hb = a <= be if d > 0 else a >= be
        ht = (f >= tp2 if d > 0 else f <= tp2) if tp2 is not None else np.zeros(len(f), bool)
        kb = int(np.argmax(hb)) if hb.any() else len(a)
        k2 = int(np.argmax(ht)) if ht.any() else len(a)
        if kb <= k2 and kb < len(a):
            k = kt + 1 + kb
            o = float(op[k])
            px = min(o, be) if d > 0 else max(o, be)
            kind = "tp1+be"
        elif k2 < len(a):
            k, px, kind = kt + 1 + k2, float(tp2), "tp1+tp2"  # type: ignore[arg-type]
    mf, ma = exc(k, False)
    return Exit(entry, stop, r, ts(kt), float(tp1), ts(k), px, kind, mf, ma)


# --------------------------------------------------------------------------- runner


def _blocked_time(t: int, cfg: AppConfig) -> str:
    i8 = cfg.iteration8
    mod = (t % DAY) // MIN
    if not (i8.session_start_min <= mod < i8.session_end_min):
        return "filter_session"
    since_monday = ((t - m4.MONDAY_OFFSET_MS) % WEEK) // MIN
    if since_monday >= i8.weekend_block_from_min:
        return "filter_weekend"
    return ""


def trades(
    ctx: Context,
    cfg: AppConfig,
    sl: list[Spec],
    signals: list[dict[str, Any]] | None = None,
    funnel: dict[str, dict[str, int]] | None = None,
) -> list[dict[str, Any]]:
    """Trades of every spec in `sl` with the SFP candle and the entry in [ctx.start, ctx.end).
    `signals`: one row per decided setup (MSS found) per spec, taken or the skip reason.
    `funnel[spec][stage]`: candidates surviving each stage (see STAGES)."""
    i8 = cfg.iteration8
    counts = funnel if funnel is not None else {s.name: dict.fromkeys(STAGES, 0) for s in sl}
    for s in sl:
        counts.setdefault(s.name, dict.fromkeys(STAGES, 0))
    cands = candidates(ctx, cfg, sl, counts)
    for c in cands:
        detail(ctx, c, cfg)
    # decided setups in entry-time order (the daily limit takes the first entry of the day)
    cands.sort(
        key=lambda c: (c.mss_ts if c.mss_ts is not None else 2**62, int(ctx.b15.ts[c.i]), c.d)
    )
    path, b4, bd = ctx.path, ctx.b4, ctx.bd
    rows: list[dict[str, Any]] = []
    for sp in sl:
        cnt = counts[sp.name]
        taken_days: set[int] = set()
        entries: set[tuple[int, int]] = set()
        for c in cands:
            if sp.premium and not c.premium:
                continue
            if sp.orderflow and not (c.div or c.abs_ts is not None):
                continue
            cnt["orderflow"] += 1  # passed, or not applied (diag1)
            if c.mss_ts is None:
                continue
            if sp.orderflow and not (c.div or (c.abs_ts is not None and c.abs_ts <= c.mss_ts)):
                continue
            cnt["mss"] += 1
            et, d = c.mss_ts, c.d
            sig = _signal(ctx.symbol, sp, c, et, int(ctx.b15.ts[c.i]))
            i = path.index(et)
            if i is None:  # the entry minute is not closed yet (live): decide next minute
                continue
            entry = float(path.open[i])
            a1h = atr_at(ctx, et)
            why = _blocked_time(et, cfg)
            if not why and np.isfinite(c.rng_hi) and np.isfinite(c.rng_lo) and c.rng_hi > c.rng_lo:
                edge = i8.range_edge_k_atr * a1h
                if (d < 0 and entry < c.rng_lo + edge) or (d > 0 and entry > c.rng_hi - edge):
                    why = "filter_range_edge"
            if not why:
                k4, kd = b4.last_closed(et), bd.last_closed(et)
                if (
                    k4 < 0
                    or kd < 0
                    or not (
                        ctx.bias4[k4] == d
                        and d * (entry - ctx.ema4[k4]) > 0
                        and d * (bd.c[kd] - ctx.emad[kd]) > 0
                    )
                ):
                    why = "bias_at_entry"
            if why:
                if signals is not None:
                    signals.append({**sig, "outcome": why})
                continue
            cnt["filters"] += 1
            k4, kd = b4.last_closed(et), bd.last_closed(et)
            rt = round_trip_cost(cfg, ctx.symbol, entry)
            stop, r = plan_stop(entry, c.extreme - d * i8.stop_k_atr * a1h, d,
                                i8.min_stop_cost_mult * rt)  # fmt: skip
            ahead = targets_ahead(ctx, d, entry, et, cfg) if r > 0 else []
            far = [z for z in ahead if d * (z[0] - entry) >= i8.tp1_min_r * r]
            if r <= 0 or not far:
                if signals is not None:
                    signals.append(
                        {**sig, "outcome": "stop_beyond_entry" if r <= 0 else "no_target"}
                    )
                continue
            cnt["target"] += 1
            tp1, tp1_kind = far[0]
            nxt = [z for z in ahead if d * (z[0] - tp1) > 0]
            tp2 = nxt[0][0] if nxt else None
            if et // DAY in taken_days or (et, d) in entries:
                if signals is not None:
                    signals.append({**sig, "outcome": "daily_limit"})
                continue
            cnt["daily_limit"] += 1
            be = entry + d * rt
            f = simulate_be(path, i, d, stop, r, tp1, tp2, be, i8.time_stop_minutes)
            fr = i8.tp1_fraction
            exit_px = fr * f.x1_px + (1 - fr) * f.x2_px
            exit_ts = max(f.x1_ts, f.x2_ts)
            taken_days.add(et // DAY)
            entries.add((et, d))
            if signals is not None:
                signals.append({**sig, "outcome": "taken"})
            pattern = (
                "+".join(
                    k
                    for k, v in (("div", c.div), ("abs", c.abs_ts is not None and c.abs_ts <= et))
                    if v
                )
                or "none"
            )
            rows.append(
                {
                    "symbol": ctx.symbol, "config": sp.key, "trigger": "SFP", "k": i8.stop_k_atr,
                    "exit2": "be", "direction": d, "decision_ts": et, "entry_ts": et,
                    "session": et // DAY * DAY, "entry": f.entry, "stop": f.stop,
                    "r_unit": f.r_unit, "far": c.extreme, "stop_anchor": c.extreme, "atr1h": a1h,
                    "tp1": tp1, "tp1_kind": tp1_kind, "tp2": float("nan") if tp2 is None else tp2,
                    "tp1_r": d * (tp1 - entry) / r, "be_px": be,
                    "x1_ts": f.x1_ts, "x1_px": f.x1_px, "x2_ts": f.x2_ts, "x2_px": f.x2_px,
                    "exit_ts": exit_ts, "exit_px": exit_px, "exit_kind": f.kind,
                    "gross_r": d * (exit_px - f.entry) / r, "mfe_r": f.mfe_r, "mae_r": f.mae_r,
                    "valid": True, "a_ts": int(ctx.b15.ts[c.i]), "b_ts": c.mss_bar_ts,
                    "trig_step": M15, "extreme": c.extreme, "swing": c.swing,
                    "swing_ts": int(ctx.b15.ts[c.swing_bar]), "mss_level": c.mss_level,
                    "pattern": pattern, "rng_hi": c.rng_hi, "rng_lo": c.rng_lo,
                    "ema4": float(ctx.ema4[k4]), "emad": float(ctx.emad[kd]), "close_d": float(bd.c[kd]),
                    "pois": _pois_str(c.pois), "rt_cost": rt,
                    "window_end_close": bool(f.kind.endswith("time") and et + i8.time_stop_minutes * MIN > ctx.end),
                }
            )  # fmt: skip
    return rows


def _pois_str(pois: list[POI]) -> str:
    seen: list[str] = []
    for p in pois:
        s = f"{p.kind}:{p.near:g}/{p.far:g}"
        if s not in seen:
            seen.append(s)
    return ";".join(seen)


def _signal(symbol: str, sp: Spec, c: Cand, et: int, a_ts: int) -> dict[str, Any]:
    return {
        "symbol": symbol, "config": sp.key, "trigger": "SFP", "direction": c.d,
        "decision_ts": et, "a_ts": a_ts, "b_ts": c.mss_bar_ts, "far": c.extreme,
        "pois": _pois_str(c.pois), "extreme": c.extreme,
    }  # fmt: skip


def run_symbol(m: pl.DataFrame, start: int, end: int, cfg: AppConfig, symbol: str,
               sl: list[Spec] | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
    ctx = prepare(m, start, end, cfg, symbol)
    funnel: dict[str, dict[str, int]] = {}
    rows = trades(ctx, cfg, specs(cfg) if sl is None else sl, funnel=funnel)
    return rows, {"funnel": funnel, "pois": ctx.meta["pois"],
                  "npoc_days": sum(len(v) for v in ctx.npoc.values())}  # fmt: skip
