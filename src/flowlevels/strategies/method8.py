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

`P8|v2` (paper variant f "Profesor v2", DECISIONS D-062; parameters in `iteration8v2`) = the
rules above with exactly these changes:
a. bias = daily only: the last closed daily bar's b1 (close vs daily EMA50 and its slope) = d,
   at T and again at the entry; nothing from the 4H;
b. liquidity levels (`liquidity`): prior / current UTC day Asia, London and NY session highs /
   lows (completed or developing), prior-day and developing VAH / VAL, all from candles before
   the bar; a fixed level counts while intact. They are POIs (rule 3, point POI) and SFP
   references (rule 4: the 15m candle trades beyond the level and closes back inside);
c. orderflow = the 1m delta summed from the close of the minute that made X to the entry < 0
   (long > 0), OR rule 5a (divergence also against a swept session extreme's 15m bar);
d. MSS on 15m (replaces 5b): the first 15m close below the last 15m fractal (2/2) low confirmed
   by T, closing in [T, T + 90 min], same invalidation; entry at that close;
e. the target list adds every liquidity level known at the entry and the near edges of the
   fresh 4H / 1D HTF zones (D-058).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.levels.profile import Profile, price_to_row, value_area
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

    name: str  # primary | diag1 | diag2 | v2
    orderflow: bool = True  # rule 5a
    premium: bool = True  # rule 2
    v2: bool = False  # the D-062 rule set (variant f)
    v3: bool = False  # with v2: the D-064 changes (double sweep, internal TS); research only

    @property
    def key(self) -> str:
        return f"P8|{self.name}"


SPECS = {
    "primary": Spec("primary"),
    "diag1": Spec("diag1", orderflow=False),
    "diag2": Spec("diag2", premium=False),
}


SPEC_V2 = Spec("v2", v2=True)  # P8|v2 (D-062); not one of the ITERATION-8 research configs
SPEC_V3 = Spec("v3", v2=True, v3=True)  # P8|v3 (D-064), research only
SPEC_BY_KEY = {s.key: s for s in [*SPECS.values(), SPEC_V2, SPEC_V3]}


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
    biasd: np.ndarray = field(default_factory=lambda: np.empty(0))  # daily b1 (P8|v2)
    htf: list[Any] | None = None  # P8|v2: HTF zones up to ctx.end (lazy)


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
        biasd=m4.bias_b1(c5.bd, cfg.iteration5.ema_period, cfg.iteration5.ema_slope_bars),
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


# --------------------------------------------------------------------------- P8|v2 levels


@dataclass(frozen=True)
class Liq:
    """A liquidity level of P8|v2 rule b, known at the time it was computed for."""

    price: float
    kind: str  # e.g. london_hi, pd_asia_lo, pd_vah, dev_val
    sides: tuple[int, ...]  # directions it serves: -1 (highs, above) / +1 (lows) / both (VA)
    known: int  # fixed from this time on (intact rule from here); -1 = developing
    bar_ts: int  # open of the 15m bar that made it; -1 for a value-area level


def dev_va(ctx: Context, t0: int, t1: int, cfg: AppConfig) -> m4.VA | None:
    """TPO value area of the 1m candles in [t0, t1): `method4.va_of` of that slice (same
    profile and value-area code), computed from the numpy path (a test checks the equality)."""
    p = ctx.path
    a, b = (int(v) for v in np.searchsorted(p.ts, [t0, t1]))
    if b <= a:
        return None
    sc, lc = cfg.symbol(ctx.symbol), cfg.levels
    per = p.ts[a:b] // (lc.tpo_period_minutes * MIN)
    cut = np.r_[0, np.nonzero(np.diff(per))[0] + 1]
    hi = np.maximum.reduceat(p.high[a:b], cut)
    lo = np.minimum.reduceat(p.low[a:b], cut)
    lo_r = price_to_row(lo, sc.tpo_tick, sc.exchange_tick)
    hi_r = price_to_row(hi, sc.tpo_tick, sc.exchange_tick)
    base = int(lo_r.min())
    diff = np.zeros(int(hi_r.max()) - base + 2, dtype=np.float64)
    np.add.at(diff, lo_r - base, 1.0)
    np.add.at(diff, hi_r - base + 1, -1.0)
    counts = np.cumsum(diff)[:-1]
    prof = Profile(np.arange(base, base + len(counts), dtype=np.int64), counts, sc.tpo_tick)
    va = value_area(prof, lc.value_area_pct)
    return None if va is None else m4.VA(va.vah, va.val, va.poc)


def liquidity(ctx: Context, cfg: AppConfig, t: int) -> list[Liq]:
    """Rule b levels known at t (from 1m candles before t only): the session highs / lows of
    the prior and the current UTC day (a session with no minute before t has none; one not yet
    ended is developing), prior-day VAH / VAL and the developing VAH / VAL of today."""
    p = ctx.path
    d0 = t // DAY * DAY
    out: list[Liq] = []
    for day, pre in ((d0 - DAY, "pd_"), (d0, "")):
        for name, (a, b) in ctx_sessions(cfg):
            s, e = day + a * MIN, day + b * MIN
            i0, i1 = (int(v) for v in np.searchsorted(p.ts, [s, min(e, t)]))
            if i1 <= i0:
                continue
            known = e if e <= t else -1
            kh = i0 + int(np.argmax(p.high[i0:i1]))
            kl = i0 + int(np.argmin(p.low[i0:i1]))
            out.append(Liq(float(p.high[kh]), f"{pre}{name}_hi", (-1,), known,
                           int(p.ts[kh]) // M15 * M15))  # fmt: skip
            out.append(Liq(float(p.low[kl]), f"{pre}{name}_lo", (1,), known,
                           int(p.ts[kl]) // M15 * M15))  # fmt: skip
    va = ctx.lv.day.get(d0)
    if va is not None:
        out += [Liq(va.vah, "pd_vah", (-1, 1), d0, -1), Liq(va.val, "pd_val", (-1, 1), d0, -1)]
    dv = dev_va(ctx, d0, t, cfg)
    if dv is not None:
        out += [Liq(dv.vah, "dev_vah", (-1, 1), -1, -1), Liq(dv.val, "dev_val", (-1, 1), -1, -1)]
    return out


def ctx_sessions(cfg: AppConfig) -> list[tuple[str, tuple[int, int]]]:
    return [(k, (int(v[0]), int(v[1]))) for k, v in cfg.iteration8v2.sessions.items()]


def intact(ctx: Context, lv: Liq, d: int, t: int) -> bool:
    """A fixed level counts until a candle before t trades beyond it on the side of d (short:
    above); a developing level always counts."""
    if lv.known < 0:
        return True
    p = ctx.path
    a, b = np.searchsorted(p.ts, [lv.known, t])
    if b <= a:
        return True
    return bool(p.high[a:b].max() <= lv.price) if d < 0 else bool(p.low[a:b].min() >= lv.price)


def htf_fresh(ctx: Context, cfg: AppConfig, t: int) -> list[Any]:
    """4H / 1D zones (D-058 definition) created by t and not touched before t."""
    if ctx.htf is None:
        from flowlevels.shadow import htf

        p = ctx.path
        ctx.htf = (
            htf.zones(ctx.m, list(cfg.iteration8v2.htf_target_timeframes), int(p.ts[0]), ctx.end)
            if len(p.ts)
            else []
        )
    return [z for z in ctx.htf if z.created <= t and (z.touch is None or z.touch >= t)]


def double_sweep(ctx: Context, cfg: AppConfig, i: int, d: int, liq_at: dict[int, list[Liq]]
                 ) -> tuple[int, list[tuple[float, str, int]]]:  # fmt: skip
    """P8|v3 change 1 (D-064): (first sweep bar a, swept references) if 15m bar i is the second
    sweep of an eligible level H as known at the open of bar a (intact then): high[a] > H >
    close[a], high[i] > H > close[i], i >= a + min_bars_between, same UTC day, bar i opens at /
    after `second_sweep_from_min`, every bar between closes <= H. The latest such a; (-1, [])
    if none. Short described, long mirrors. Reads only bars <= i."""
    v3 = cfg.iteration8v3
    b = ctx.b15
    ti = int(b.ts[i])
    d0 = ti // DAY * DAY
    if ti < d0 + v3.second_sweep_from_min * MIN:
        return -1, []
    kinds = set(v3.levels)

    def swept(k: int, h: float) -> bool:
        if d < 0:
            return bool(b.h[k] > h and b.c[k] < h)
        return bool(b.l[k] < h and b.c[k] > h)

    for a in range(i - v3.min_bars_between, -1, -1):
        ta = int(b.ts[a])
        if ta < d0:
            break
        if a not in liq_at:
            liq_at[a] = liquidity(ctx, cfg, ta)
        out: list[tuple[float, str, int]] = []
        for lv in liq_at[a]:
            h = lv.price
            if lv.kind not in kinds or d not in lv.sides or not (swept(a, h) and swept(i, h)):
                continue
            mid = b.c[a + 1 : i]
            if len(mid) and ((mid.max() > h) if d < 0 else (mid.min() < h)):
                continue
            if not intact(ctx, lv, d, ta):
                continue
            jb = int(np.searchsorted(b.ts, lv.bar_ts)) if lv.bar_ts >= 0 else -1
            out.append((h, lv.kind, jb))
        if out:
            return a, out
    return -1, []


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
    # P8|v2 only
    refs: list[tuple[float, str]] = field(default_factory=list)  # swept SFP references
    div_bars: list[int] = field(default_factory=list)  # 15m bars of swept swings / extremes
    swing_ts: int = 0
    first_bar: int = -1  # P8|v3: the first sweep bar a
    dsum: float = float("nan")  # 1m delta from the close of the X minute to the entry
    delta_ok: bool = False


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
               counts: dict[str, dict[str, int]],
               trace: dict[tuple[int, int], dict[str, Any]] | None = None) -> list[Cand]:  # fmt: skip
    """Stages 1-4 for every closed 15m bar in [start, end) and both directions. Returns the
    candidates that pass bias, POI and SFP (premium is recorded; only specs with rule 2 need
    it). `counts[spec][stage]` counts the funnel; a rule a spec does not use passes through.
    All specs in `sl` are of one kind: ITERATION-8 (D-055) or P8|v2 (D-062, rules a and b).
    `trace[(bar open, d)]`: every bar's stage results (diagnostics)."""
    v2, v3 = any(sp.v2 for sp in sl), any(sp.v3 for sp in sl)
    assert all((sp.v2, sp.v3) == (v2, v3) for sp in sl), "one rule-set kind per candidate pass"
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
    liq_at: dict[int, list[Liq]] = {}  # P8|v2: levels per bar, shared by both directions
    for d in (1, -1):
        if v2:  # rule a: the last closed daily bar's b1 only
            bias = (kd >= 0) & (ctx.biasd[kdc] == d)
        else:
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
        refs: dict[int, list[tuple[float, str, int]]] = {}
        first: dict[int, int] = {}  # P8|v3: first sweep bar per entry bar
        if v2:  # rule b: liquidity levels as point POIs and as SFP references (v3: POIs only)
            for i_ in idx[bias[idx] & prem[idx]]:
                i = int(i_)
                t_i = int(b15.ts[i])
                if i not in liq_at:
                    liq_at[i] = liquidity(ctx, cfg, t_i)
                for lv in liq_at[i]:
                    if d not in lv.sides or not intact(ctx, lv, d, t_i):
                        continue
                    if abs(x[i] - lv.price) <= tol[i]:
                        poi_hit.setdefault(i, []).append(
                            POI(d, f"liq_{lv.kind}", lv.price, lv.price, t_i, t_i + M15)
                        )
                    swept = ((b15.h[i] > lv.price) & (b15.c[i] < lv.price) if d < 0
                             else (b15.l[i] < lv.price) & (b15.c[i] > lv.price))  # fmt: skip
                    if swept and not v3:
                        jb = int(np.searchsorted(b15.ts, lv.bar_ts)) if lv.bar_ts >= 0 else -1
                        refs.setdefault(i, []).append((lv.price, lv.kind, jb))
                if v3:  # D-064 (1): the second sweep of a level swept before
                    a_, rr_ = double_sweep(ctx, cfg, i, d, liq_at)
                    if rr_:
                        refs[i], first[i] = rr_, a_
        for i_ in idx:
            i = int(i_)
            sfp_i = (i in refs) if v3 else (bool(np.isfinite(sv[i])) or i in refs)
            st = {"candidates": True, "bias": bool(bias[i]), "premium": bool(prem[i]),
                  "poi": i in poi_hit, "sfp": sfp_i}  # fmt: skip
            if trace is not None:
                trace[(int(b15.ts[i]), d)] = {**st, "refs": refs.get(i, []),
                                              "swing": float(sv[i]), "pois": poi_hit.get(i, []),
                                              "first_sweep": first.get(i, -1)}  # fmt: skip
            for sp in sl:
                alive = True
                for stage in order:
                    if stage != "premium" or sp.premium:
                        alive = alive and st[stage]
                    if not alive:
                        break
                    counts[sp.name][stage] += 1
            if st["bias"] and st["poi"] and st["sfp"] and not v2:
                out.append(Cand(i, d, True, st["premium"], float(R_hi[i]), float(R_lo[i]),
                                poi_hit[i], int(sj[i]), float(sv[i]), float(x[i])))  # fmt: skip
            elif st["bias"] and st["premium"] and st["poi"] and st["sfp"]:
                rr = list(refs.get(i, []))
                if np.isfinite(sv[i]) and not v3:
                    rr.append((float(sv[i]), "swing_15m", int(sj[i])))
                # the reported swing S = the highest swept reference (short; lowest for long)
                top = max(rr, key=lambda z: -d * z[0])
                c = Cand(i, d, True, True, float(R_hi[i]), float(R_lo[i]), poi_hit[i],
                         top[2] if top[2] >= 0 else i, top[0], float(x[i]))  # fmt: skip
                c.refs = [(z[0], z[1]) for z in rr]
                c.div_bars = sorted({z[2] for z in rr if 0 <= z[2] < i})
                c.swing_ts = int(b15.ts[c.swing_bar])
                c.first_bar = first.get(i, -1)
                out.append(c)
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


def detail2(ctx: Context, c: Cand, cfg: AppConfig) -> None:
    """P8|v2 stage 5 (rule c) and the 15m MSS (rule d) of one candidate, without lookahead."""
    i8, v2 = cfg.iteration8, cfg.iteration8v2
    b15, p = ctx.b15, ctx.path
    t_open = int(b15.ts[c.i])
    T = t_open + M15
    lim = T + v2.confirm_minutes * MIN
    c.pending = lim > ctx.end
    c.div = any(cvd_divergence(ctx, j, c.i, c.d, r) for j in c.div_bars for r in i8.cvd_res_minutes)
    c.abs_ts = first_absorption(ctx, c.d, c.extreme, t_open, min(lim, ctx.end), cfg, ctx.symbol)
    a, b = (int(v) for v in np.searchsorted(p.ts, [t_open, T]))
    if b <= a:
        return
    x_close = int(p.ts[a + _argext((p.high if c.d < 0 else p.low)[a:b], c.d)]) + MIN
    n = v2.mss_fractal_n
    fh, fl = m4.fractals(b15.h, b15.l, n)
    flag, val = (fl, b15.l) if c.d < 0 else (fh, b15.h)
    js = np.nonzero(flag[: max(c.i - n + 1, 0)])[0]  # j + n <= i: confirmed by T
    if c.first_bar >= 0:  # P8|v3 (D-064 change 2): internal swing between the two sweeps
        js = js[js > c.first_bar]
    if not len(js):
        return
    if c.first_bar >= 0:  # the nearest to price: highest low (short) / lowest high (long)
        lvl = float(val[js].max() if c.d < 0 else val[js].min())
    else:
        lvl = float(val[js[-1]])
    c.mss_level = lvl
    for k in range(c.i, len(b15.ts)):
        close_t = int(b15.ts[k]) + M15
        if close_t > lim or close_t > ctx.end:
            break
        a, b = (int(v) for v in np.searchsorted(p.ts, [T, close_t]))
        if b - a and (
            (p.high[a:b].max() > c.extreme) if c.d < 0 else (p.low[a:b].min() < c.extreme)
        ):
            beyond = (p.high[a:b] > c.extreme) if c.d < 0 else (p.low[a:b] < c.extreme)
            c.invalid_ts = int(p.ts[a + int(np.argmax(beyond))])
            return
        if (b15.c[k] < lvl) if c.d < 0 else (b15.c[k] > lvl):
            c.mss_ts = close_t
            c.mss_bar_ts = int(b15.ts[k])
            break
    if c.mss_ts is None:
        return
    i0, i1 = (int(v) for v in np.searchsorted(p.ts, [x_close, c.mss_ts]))
    dd = ctx.delta1[i0:i1]
    if (i1 - i0) == (c.mss_ts - x_close) // MIN and not np.isnan(dd).any():
        c.dsum = float(dd.sum())
        c.delta_ok = c.dsum < 0 if c.d < 0 else c.dsum > 0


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


def targets_ahead2(
    ctx: Context, d: int, entry: float, t: int, cfg: AppConfig
) -> list[tuple[float, str]]:
    """P8|v2 rule e targets beyond the entry, nearest first: the D-055 list + every liquidity
    level known at t (no intact rule) + the near edges of the HTF zones fresh at t."""
    cand = set(targets_ahead(ctx, d, entry, t, cfg))
    cand |= {(lv.price, lv.kind) for lv in liquidity(ctx, cfg, t)}
    cand |= {(float(z.near), f"htf_{z.tf}") for z in htf_fresh(ctx, cfg, t)}
    return sorted({z for z in cand if d * (z[0] - entry) > 0},
                  key=lambda z: (d * (z[0] - entry), z[1]))  # fmt: skip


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
    `funnel[spec][stage]`: candidates surviving each stage (see STAGES). D-055 specs and P8|v2
    are computed separately (their candidates differ); rows come in that order."""
    counts = funnel if funnel is not None else {s.name: dict.fromkeys(STAGES, 0) for s in sl}
    for s in sl:
        counts.setdefault(s.name, dict.fromkeys(STAGES, 0))
    rows: list[dict[str, Any]] = []
    for grp in (
        [s for s in sl if not s.v2],
        [s for s in sl if s.v2 and not s.v3],
        [s for s in sl if s.v3],
    ):
        if grp:
            rows += _trades(ctx, cfg, grp, signals, counts)
    return rows


def _trades(
    ctx: Context,
    cfg: AppConfig,
    sl: list[Spec],
    signals: list[dict[str, Any]] | None,
    counts: dict[str, dict[str, int]],
) -> list[dict[str, Any]]:
    i8 = cfg.iteration8
    v2 = sl[0].v2
    cands = candidates(ctx, cfg, sl, counts)
    for c in cands:
        (detail2 if v2 else detail)(ctx, c, cfg)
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
            if sp.orderflow and not (c.div or c.abs_ts is not None or c.delta_ok):
                continue
            cnt["orderflow"] += 1  # passed, or not applied (diag1)
            if c.mss_ts is None:
                continue
            if sp.orderflow and not (
                c.div or c.delta_ok or (c.abs_ts is not None and c.abs_ts <= c.mss_ts)
            ):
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
            if not why and v2:  # rule a at the entry: daily b1 only
                kd = bd.last_closed(et)
                if kd < 0 or ctx.biasd[kd] != d:
                    why = "bias_at_entry"
            elif not why:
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
            ahead = (
                (targets_ahead2 if v2 else targets_ahead)(ctx, d, entry, et, cfg) if r > 0 else []
            )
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
            flags = [("div", c.div), ("abs", c.abs_ts is not None and c.abs_ts <= et)]
            if v2:
                flags.append(("delta", c.delta_ok))
            pattern = "+".join(k for k, v in flags if v) or "none"
            row = (
                {
                    "symbol": ctx.symbol, "config": sp.key, "trigger": _trigger(sp), "k": i8.stop_k_atr,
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
                    "ema4": float(ctx.ema4[k4]) if k4 >= 0 else float("nan"), "emad": float(ctx.emad[kd]), "close_d": float(bd.c[kd]),
                    "pois": _pois_str(c.pois), "rt_cost": rt,
                    "window_end_close": bool(f.kind.endswith("time") and et + i8.time_stop_minutes * MIN > ctx.end),
                }
            )  # fmt: skip
            if v2:
                if c.first_bar >= 0:
                    row["first_sweep_ts"] = int(ctx.b15.ts[c.first_bar])
                row.update({"swing_ts": c.swing_ts, "mss_step": M15,
                            "sfp_refs": ";".join(f"{k}:{x:g}" for x, k in c.refs),
                            "delta_sum": c.dsum, "biasd": int(ctx.biasd[kd])})  # fmt: skip
            rows.append(row)
    return rows


def _pois_str(pois: list[POI]) -> str:
    seen: list[str] = []
    for p in pois:
        s = f"{p.kind}:{p.near:g}/{p.far:g}"
        if s not in seen:
            seen.append(s)
    return ";".join(seen)


def _trigger(sp: Spec) -> str:
    return "SFP3" if sp.v3 else "SFP2" if sp.v2 else "SFP"


def _signal(symbol: str, sp: Spec, c: Cand, et: int, a_ts: int) -> dict[str, Any]:
    return {
        "symbol": symbol, "config": sp.key, "trigger": _trigger(sp), "direction": c.d,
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


# --------------------------------------------------------------------------- diagnostics


def explain(
    ctx: Context, cfg: AppConfig, sp: Spec, d: int, t0: int, t1: int
) -> list[dict[str, Any]]:
    """Every rule's result for each closed 15m bar with open in [t0, t1) and direction d (for
    checking a logged call; nothing here changes a rule). Stages 1-4 from `candidates`, the
    confirmation from `detail` / `detail2`, the final outcome from the decided signals."""
    b15, bd, b4 = ctx.b15, ctx.bd, ctx.b4
    trace: dict[tuple[int, int], dict[str, Any]] = {}
    cands = candidates(ctx, cfg, [sp], {sp.name: dict.fromkeys(STAGES, 0)}, trace)
    by_bar = {(int(b15.ts[c.i]), c.d): c for c in cands}
    sig: list[dict[str, Any]] = []
    trades(ctx, cfg, [sp], sig)
    outcome = {(int(s["a_ts"]), int(s["direction"])): s["outcome"] for s in sig}
    out: list[dict[str, Any]] = []
    for (ts, dd), st in sorted(trace.items()):
        if dd != d or not t0 <= ts < t1:
            continue
        T = ts + M15
        kd, k4 = bd.last_closed(T), b4.last_closed(T)
        row: dict[str, Any] = {
            "bar": ts, "high": float(b15.h[int(np.searchsorted(b15.ts, ts))]),
            "low": float(b15.l[int(np.searchsorted(b15.ts, ts))]),
            "close": float(b15.c[int(np.searchsorted(b15.ts, ts))]),
            **{k: st[k] for k in ("bias", "premium", "poi", "sfp")},
            "pois": _pois_str(st["pois"]), "sfp_refs": ";".join(f"{k}:{x:g}" for x, k, _ in st["refs"]),
            "swing_15m": st["swing"],
            "first_sweep": int(b15.ts[st["first_sweep"]]) if st.get("first_sweep", -1) >= 0 else None, "daily_b1": int(ctx.biasd[kd]) if kd >= 0 else None,
            "daily_close": float(bd.c[kd]) if kd >= 0 else None,
            "daily_ema": float(ctx.emad[kd]) if kd >= 0 else None,
            "h4_b1": int(ctx.bias4[k4]) if k4 >= 0 else None,
            "atr1h": atr_at(ctx, T),
        }  # fmt: skip
        c = by_bar.get((ts, d))
        if c is not None:
            (detail2 if sp.v2 else detail)(ctx, c, cfg)
            row.update({"extreme": c.extreme, "range": (c.rng_lo, c.rng_hi), "div": c.div,
                        "abs_ts": c.abs_ts, "delta_sum": c.dsum, "delta_ok": c.delta_ok,
                        "mss_level": c.mss_level, "mss_ts": c.mss_ts, "invalid_ts": c.invalid_ts,
                        "outcome": outcome.get((ts, d))})  # fmt: skip
        out.append(row)
    return out
