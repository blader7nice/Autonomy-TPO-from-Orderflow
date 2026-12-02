"""Paper variant g "Profesor 1m" = `P9|g` (DECISIONS D-068, pre-registered 2026-12-02).

Parameters in config `iteration9`. Short described (d = -1), long mirrors. Rule numbers are the
pre-registration's (R1-R11):

- R2 top-down order: a 1m sweep minute k is evaluated only when the daily bias (R3), the session
  volume profile (R4) and a POI overlapping the session VAH that minute k trades into (R5, R6)
  all hold with data up to minute k; 1m data is used only for the trigger, the stop and the
  TP1 swing targets.
- R3 daily b1 of the last daily bar closed by ts[k] = d (re-checked at the fill).
- R4 volume profile of the 1m candles in [13:30 UTC of the previous UTC day, ts[k]), each
  candle's volume spread evenly over its rows: close[k-1] above the POC and the POC in the
  lower half of the session range (b-shape) for shorts.
- R5 / R6 a 1h / 30m / 4H / D supply zone created in the last 7 days, not invalidated by a
  close of its own timeframe above it, overlapping VAH +/- 0.25 x ATR(1h); minute k trades
  inside it.
- R7 1m sweep of an intact 1m fractal 3/3 high (<= 60 min old), CVD at the sweep high <= CVD
  at that swing high, a 1m close below the leg's low within 15 min.
- R8 limit at the broken low, valid 15 min, filled only through it by >= 1 tick (maker).
- R9 stop X + max(2 ticks, 0.05 x ATR(1h)), floor 2 x (maker + taker cost).
- R10 TP1 (50 %) = nearest of {1m / 5m fractal lows, session POC, VAL} >= 3 R, then BE + fees;
  runner to the next level or HTF demand edge; time stop min(20:00 UTC, fill + 8 h).

Everything at minute t reads candles before t (or the closed minute itself at its close); a
test truncates the data at each entry and checks that the trade is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.levels.profile import Profile, price_to_row, value_area
from flowlevels.research.trades import Path1m
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method5 as m5
from flowlevels.strategies.method4 import DAY, H1, H4, M30, MIN, WEEK, Bars
from flowlevels.strategies.method8 import delta_of

KEY = "P9|g"
TRIGGER = "P1M"
M5 = 5 * MIN
TF_MS = {"1h": H1, "30m": M30, "4h": H4, "1d": DAY}
NEVER = 2**62
STAGES = ("sweeps", "bias", "profile", "poi_vah", "inside_poi", "shift", "divergence",
          "target", "order", "filled", "filters", "daily_limit")  # fmt: skip


@dataclass(frozen=True)
class Zone:
    tf: str
    direction: int  # +1 demand, -1 supply
    low: float
    high: float
    start: int  # created (close of bar i+1)
    invalid: int  # close time of the first own-timeframe bar closing beyond it (NEVER if none)

    @property
    def near(self) -> float:
        return self.high if self.direction > 0 else self.low

    def label(self) -> str:
        return f"zone_{self.tf}:{self.near:g}/{self.high if self.direction < 0 else self.low:g}"


@dataclass
class SessionVP:
    anchor: int
    vah: float
    poc: float
    val: float
    hi: float
    lo: float

    @property
    def shape(self) -> str:
        """b = POC in the lower half of the session range, P = upper half."""
        mid = (self.hi + self.lo) / 2
        return "b" if self.poc < mid else "P" if self.poc > mid else "D"


@dataclass
class Context(m5.Context):
    """method5.Context (bars, daily EMA, ATR, levels; charts / Telegram read it) + g inputs."""

    b5: Bars = field(default=None)  # type: ignore[assignment]
    vol1: np.ndarray = field(default_factory=lambda: np.empty(0))
    delta1: np.ndarray = field(default_factory=lambda: np.empty(0))
    biasd: np.ndarray = field(default_factory=lambda: np.empty(0))
    gzones: list[Zone] = field(default_factory=list)
    vp_cache: dict[int, SessionVP | None] = field(default_factory=dict)


def zones_of(m: pl.DataFrame, tfs: list[str]) -> list[Zone]:
    """Base-candle + FVG zones (`method4.zones`, no expiry) with their invalidation time."""
    out: list[Zone] = []
    for tf in tfs:
        step = TF_MS[tf]
        b = m4.make_bars(m, step)
        ct = b.ts + step
        for p in m4.zones(b, 2**61, tf):
            lo, hi = min(p.near, p.far), max(p.near, p.far)
            i0 = int(np.searchsorted(b.ts, p.start))
            beyond = b.c[i0:] > hi if p.direction < 0 else b.c[i0:] < lo
            inv = int(ct[i0 + int(np.argmax(beyond))]) if beyond.any() else NEVER
            out.append(Zone(tf, p.direction, float(lo), float(hi), int(p.start), inv))
    out.sort(key=lambda z: (z.start, z.tf, z.direction))
    return out


def prepare(m: pl.DataFrame, start: int, end: int, cfg: AppConfig, symbol: str) -> Context:
    """m = 1m klines (warm-up included, ending at `end`), optionally with taker_buy_volume."""
    c5 = m5.prepare(m, start, end, cfg, symbol, triggers=False)
    i5, i9 = cfg.iteration5, cfg.iteration9
    tfs = sorted(set(i9.zone_timeframes) | {"4h", "1d"})
    return Context(
        **c5.__dict__,
        b5=m4.make_bars(m, M5),
        vol1=m["volume"].to_numpy(),
        delta1=delta_of(m),
        biasd=m4.bias_b1(c5.bd, i5.ema_period, i5.ema_slope_bars),
        gzones=zones_of(m.filter(pl.col("minute_ts") < end), tfs),
    )


def atr_at(ctx: m5.Context, t: int) -> float:
    """ATR(1h) known at t (`hourly_atr`: complete hours only)."""
    j = int(np.searchsorted(ctx.atr_ts, t, side="right")) - 1
    return float(ctx.atr[j]) if j >= 0 else float("nan")


def with_taker(m: pl.DataFrame, data_dir: Path, symbol: str) -> pl.DataFrame:
    """Fill a null taker_buy_volume from the aggressor store `data/klines_taker` (D-054);
    research, replay and annotation only (the live feed carries it from 2026-11-30)."""
    from flowlevels.data import klines

    if m.height == 0:
        return m
    t0, t1 = int(m["minute_ts"].min()), int(m["minute_ts"].max()) + MIN  # type: ignore[arg-type]
    tb = klines.load(data_dir / "klines_taker", symbol, t0, t1, klines.TAKER_COLS)
    if tb.height == 0:
        return m
    tb = tb.select("minute_ts", pl.col("taker_buy_volume").cast(pl.Float64).alias("_tb"))
    if "taker_buy_volume" not in m.columns:
        m = m.with_columns(pl.lit(None, pl.Float64).alias("taker_buy_volume"))
    return (
        m.join(tb, on="minute_ts", how="left")
        .with_columns(pl.coalesce("taker_buy_volume", "_tb").alias("taker_buy_volume"))
        .drop("_tb")
        .sort("minute_ts")
    )


# --------------------------------------------------------------------------- R4 profile


def anchor_of(t: int, cfg: AppConfig) -> int:
    """13:30 UTC (iteration9.profile_anchor_min) of the UTC day before the day of t."""
    return t // DAY * DAY - DAY + cfg.iteration9.profile_anchor_min * MIN


def profile_of(lo: np.ndarray, hi: np.ndarray, vol: np.ndarray, anchor: int, cfg: AppConfig,
               symbol: str) -> SessionVP | None:  # fmt: skip
    """Volume profile of 1m candles (lows, highs, volumes): each candle's volume spread evenly
    over its rows low..high (row = iteration9.profile_row), value area `levels.value_area_pct`."""
    if not len(lo):
        return None
    row = cfg.iteration9.profile_row
    tick = cfg.symbol(symbol).exchange_tick
    lo_r = price_to_row(lo, row, tick)
    hi_r = price_to_row(hi, row, tick)
    base = int(lo_r.min())
    w = vol / (hi_r - lo_r + 1)
    diff = np.zeros(int(hi_r.max()) - base + 2)
    np.add.at(diff, lo_r - base, w)
    np.add.at(diff, hi_r - base + 1, -w)
    counts = np.cumsum(diff)[:-1]
    if not counts.sum() > 0:
        return None
    prof = Profile(np.arange(base, base + len(counts), dtype=np.int64), counts, row)
    va = value_area(prof, cfg.levels.value_area_pct)
    if va is None:
        return None
    return SessionVP(anchor, va.vah, va.poc, va.val, float(hi.max()), float(lo.min()))


def session_vp(ctx: Context, cfg: AppConfig, t: int) -> SessionVP | None:
    """R4: the profile of the 1m candles in [anchor_of(t), t)."""
    if t in ctx.vp_cache:
        return ctx.vp_cache[t]
    p = ctx.path
    anc = anchor_of(t, cfg)
    a, b = (int(v) for v in np.searchsorted(p.ts, [anc, t]))
    out = profile_of(p.low[a:b], p.high[a:b], ctx.vol1[a:b], anc, cfg, ctx.symbol)
    ctx.vp_cache[t] = out
    return out


def session_vp_df(df: pl.DataFrame, cfg: AppConfig, symbol: str, t: int) -> SessionVP | None:
    """The same profile from a 1m kline frame (dashboard display)."""
    anc = anchor_of(t, cfg)
    x = df.filter((pl.col("minute_ts") >= anc) & (pl.col("minute_ts") < t))
    return profile_of(x["low"].to_numpy(), x["high"].to_numpy(), x["volume"].to_numpy(), anc,
                      cfg, symbol)  # fmt: skip


# --------------------------------------------------------------------------- R7a sweeps


@dataclass
class Sweep:
    k: int  # sweep minute index
    d: int
    j: int  # swing minute index
    swing: float


def sweeps(ctx: Context, cfg: AppConfig, i_from: int) -> list[Sweep]:
    """Every minute k >= i_from that is the first to trade beyond an intact 1m fractal swing
    (confirmed before k opens, <= swing_max_age_min old); the highest (lowest) swing per k."""
    i9 = cfg.iteration9
    p = ctx.path
    n = i9.swing_fractal_n
    fh, fl = m4.fractals(p.high, p.low, n)
    age = i9.swing_max_age_min * MIN
    best: dict[tuple[int, int], Sweep] = {}
    j_from = (
        int(np.searchsorted(p.ts, int(p.ts[i_from]) - age)) if i_from < len(p.ts) else len(p.ts)
    )
    for d, flag, ext in ((-1, fh, p.high), (1, fl, p.low)):
        for j in np.nonzero(flag[j_from:])[0] + j_from:
            j = int(j)
            k0 = j + n + 1  # first minute opening after the confirmation (close of j + n)
            k1 = int(np.searchsorted(p.ts, int(p.ts[j]) + age, side="right"))
            if k1 <= max(k0, i_from) or k0 >= len(p.ts):
                continue
            s = float(ext[j])
            seg = ext[k0:k1]
            hit = seg > s if d < 0 else seg < s
            if not hit.any():
                continue
            k = k0 + int(np.argmax(hit))
            if k < i_from:
                continue
            cur = best.get((k, d))
            if cur is None or (s > cur.swing if d < 0 else s < cur.swing):
                best[(k, d)] = Sweep(k, d, j, s)
    return sorted(best.values(), key=lambda w: (int(p.ts[w.k]), w.d))


# --------------------------------------------------------------------------- setup


@dataclass
class Setup:
    """One evaluated sweep: every rule's result (diagnostics) and the trade plan."""

    sw: Sweep
    ts: int  # sweep minute open
    stage: str = ""  # first failing stage ("" = all passed up to the order)
    fails: list[str] = field(default_factory=list)  # every failing stage (full evaluation)
    bias: int | None = None
    vp: SessionVP | None = None
    poi_vah: list[Zone] = field(default_factory=list)  # R5 zones overlapping VAH / VAL
    pois: list[Zone] = field(default_factory=list)  # ... that minute k trades into (R6)
    atr: float = float("nan")
    leg: float = float("nan")  # L, the broken swing low
    s: int = -1  # shift minute index
    x: int = -1  # sweep-extreme minute index
    extreme: float = float("nan")
    dsum: float = float("nan")
    div: bool = False
    place_ts: int = 0  # close of the shift minute
    stop: float = float("nan")
    r: float = float("nan")
    tp1: float = float("nan")
    tp1_kind: str = ""
    tp2: float | None = None
    tp2_kind: str = ""
    targets: list[tuple[float, str]] = field(default_factory=list)
    fill: int = -1
    pending: bool = False  # the window needed is not complete yet (live)


def rt_cost(cfg: AppConfig, symbol: str, px: float, slip_unit: float | None = None) -> float:
    """maker cost + taker cost of one unit at px (R9): (maker + taker fee) x px + 1 bucket."""
    c = cfg.costs
    fp = c.fee_profiles[c.fee_profile]
    ss = c.slippage_scenarios[c.slippage]
    unit = cfg.symbol(symbol).bucket if ss.unit == "bucket" else c.execution_instruments[
        symbol].tick  # fmt: skip
    return (fp.maker_fee + fp.taker_fee) * px + ss.amount * (
        unit if slip_unit is None else slip_unit
    )


def _zones_at(ctx: Context, cfg: AppConfig, d: int, t: int) -> list[Zone]:
    """R5 zones of side d usable at t: created in [t - 7 d, t], not invalidated by t."""
    i9 = cfg.iteration9
    lo = t - i9.zone_max_age_days * DAY
    tfs = set(i9.zone_timeframes)
    return [z for z in ctx.gzones
            if z.tf in tfs and z.direction == d and lo <= z.start <= t and z.invalid > t]  # fmt: skip


def targets(ctx: Context, cfg: AppConfig, d: int, entry: float, t: int,
            vp: SessionVP) -> list[tuple[float, str]]:  # fmt: skip
    """R10 list known at t, beyond the entry, nearest first: intact 1m / 5m fractal lows (short)
    confirmed by t and formed since the session anchor, session POC and VAL (long: VAH)."""
    n = cfg.iteration9.target_fractal_n
    p = ctx.path
    it = int(np.searchsorted(p.ts, t))
    out: list[tuple[float, str]] = []
    for name, bars, step in (("ssl_1m", None, MIN), ("ssl_5m", ctx.b5, M5)):
        ts, hi, lo = (p.ts, p.high, p.low) if bars is None else (bars.ts, bars.h, bars.l)
        fh, fl = m4.fractals(hi, lo, n)
        flag, ext = (fl, lo) if d < 0 else (fh, hi)
        a = int(np.searchsorted(ts, vp.anchor))
        for j in np.nonzero(flag[a:])[0] + a:
            j = int(j)
            if j + n >= len(ts) or int(ts[j + n]) + step > t:
                continue  # not confirmed by t
            x = float(ext[j])
            i0 = int(np.searchsorted(p.ts, int(ts[j]) + step))
            seg = p.low[i0:it] if d < 0 else p.high[i0:it]
            if len(seg) and (seg.min() < x if d < 0 else seg.max() > x):
                continue  # taken out since
            if d * (x - entry) > 0:
                out.append((x, name if d < 0 else name.replace("ssl", "bsl")))
    out += [
        (vp.poc, "session_poc"),
        (vp.val if d < 0 else vp.vah, "session_val" if d < 0 else "session_vah"),
    ]
    return sorted(
        {z for z in out if d * (z[0] - entry) > 0}, key=lambda z: (d * (z[0] - entry), z[1])
    )


def runner_htf(
    ctx: Context, cfg: AppConfig, d: int, beyond: float, t: int
) -> list[tuple[float, str]]:
    """Near edges of opposite HTF 4H / D zones (demand for a short) created in the last
    htf_runner_days, not invalidated by t, beyond `beyond`."""
    lo = t - cfg.iteration9.htf_runner_days * DAY
    return [(z.near, f"htf_{z.tf}") for z in ctx.gzones
            if z.tf in ("4h", "1d") and z.direction == -d and lo <= z.start <= t
            and z.invalid > t and d * (z.near - beyond) > 0]  # fmt: skip


def evaluate(ctx: Context, cfg: AppConfig, sw: Sweep, full: bool = False) -> Setup:
    """Rules R3-R10 (up to the order) for one sweep, in the pre-registered order. `full`
    evaluates every rule (diagnostics) instead of stopping at the first failure."""
    i9 = cfg.iteration9
    p, d, k = ctx.path, sw.d, sw.k
    t = int(p.ts[k])
    st = Setup(sw, t)

    def fail(stage: str) -> bool:
        st.fails.append(stage)
        if not st.stage:
            st.stage = stage
        return not full

    kd = ctx.bd.last_closed(t)
    st.bias = int(ctx.biasd[kd]) if kd >= 0 else None
    if st.bias != d and fail("bias"):
        return st
    st.vp = session_vp(ctx, cfg, t)
    vp = st.vp
    ok = vp is not None and k > 0 and (
        (p.close[k - 1] > vp.poc and vp.shape == "b") if d < 0
        else (p.close[k - 1] < vp.poc and vp.shape == "P")
    )  # fmt: skip
    if not ok and fail("profile"):
        return st
    st.atr = atr_at(ctx, t)
    tol = i9.zone_vah_tol_k_atr * st.atr
    if vp is not None and np.isfinite(tol):
        edge = vp.vah if d < 0 else vp.val
        st.poi_vah = [z for z in _zones_at(ctx, cfg, d, t) if z.low - tol <= edge <= z.high + tol]
    if not st.poi_vah and fail("poi_vah"):
        return st
    st.pois = [z for z in st.poi_vah if p.high[k] >= z.low and p.low[k] <= z.high]
    if not st.pois and fail("inside_poi"):
        return st
    # R7c: the leg's swing low and the shift
    if k - sw.j < 2:
        fail("shift")
        return st
    seg = p.low[sw.j + 1 : k] if d < 0 else p.high[sw.j + 1 : k]
    st.leg = float(seg.min() if d < 0 else seg.max())
    t_last = t + i9.shift_minutes * MIN
    k1 = int(np.searchsorted(p.ts, t_last, side="right"))
    for s in range(k + 1, k1):
        if (p.close[s] < st.leg) if d < 0 else (p.close[s] > st.leg):
            st.s = s
            break
    if st.s < 0:
        st.pending = k1 >= len(p.ts) and int(p.ts[-1]) < t_last
        fail("shift")
        if not full or k1 <= k:
            return st
    st.place_ts = int(p.ts[st.s]) + MIN if st.s >= 0 else 0
    # R7b: CVD at the sweep high <= CVD at the swing high (X up to the shift; diagnostics
    # without a shift: up to the end of the shift window)
    s_end = st.s if st.s >= 0 else k1 - 1
    seg = p.high[k : s_end + 1] if d < 0 else p.low[k : s_end + 1]
    st.x = k + (int(np.argmax(seg)) if d < 0 else int(np.argmin(seg)))
    st.extreme = float(p.high[st.x] if d < 0 else p.low[st.x])
    dd = ctx.delta1[sw.j + 1 : st.x + 1]
    full_minutes = (int(p.ts[st.x]) - int(p.ts[sw.j])) // MIN == len(dd)
    if full_minutes and len(dd) and not np.isnan(dd).any():
        st.dsum = float(dd.sum())
        st.div = st.dsum <= 0 if d < 0 else st.dsum >= 0
    if not st.div and fail("divergence"):
        return st
    if st.s < 0:
        return st
    # R9 stop, R10 targets (at the order placement)
    tick = cfg.symbol(ctx.symbol).exchange_tick
    a_place = atr_at(ctx, st.place_ts)
    buf = max(i9.stop_ticks * tick, i9.stop_k_atr * a_place) if np.isfinite(a_place) else np.nan
    stop = st.extreme - d * buf
    floor = i9.stop_floor_cost_mult * rt_cost(cfg, ctx.symbol, st.leg)
    if d * (st.leg - stop) < floor:
        stop = st.leg - d * floor
    st.stop, st.r = float(stop), float(d * (st.leg - stop))
    vpp = session_vp(ctx, cfg, st.place_ts)
    st.targets = targets(ctx, cfg, d, st.leg, st.place_ts, vpp) if vpp is not None else []
    far = [z for z in st.targets if d * (z[0] - st.leg) >= i9.tp1_min_r * st.r]
    if not (np.isfinite(st.r) and st.r > 0 and far):
        fail("target")
        return st
    st.tp1, st.tp1_kind = far[0]
    nxt = sorted({z for z in st.targets + runner_htf(ctx, cfg, d, st.tp1, st.place_ts)
                  if d * (z[0] - st.tp1) > 0}, key=lambda z: (d * (z[0] - st.tp1), z[1]))  # fmt: skip
    if nxt:
        st.tp2, st.tp2_kind = nxt[0]
    # R8 fill: a minute opening in (ts[s], ts[s] + 15 min] trading through L by >= 1 tick
    t_exp = int(p.ts[st.s]) + i9.limit_valid_minutes * MIN
    f1 = int(np.searchsorted(p.ts, t_exp, side="right"))
    lim = st.leg + d * -1 * i9.fill_through_ticks * tick  # short: L + 1 tick
    for f in range(st.s + 1, f1):
        if (p.high[f] >= lim) if d < 0 else (p.low[f] <= lim):
            st.fill = f
            break
    if st.fill < 0:
        st.pending = f1 >= len(p.ts) and int(p.ts[-1]) < t_exp
        fail("filled")
    return st


# --------------------------------------------------------------------------- exits


@dataclass
class Exit:
    x1_ts: int
    x1_px: float
    x1_maker: bool
    x2_ts: int
    x2_px: float
    x2_maker: bool
    kind: str
    mfe_r: float
    mae_r: float
    t_end: int


def time_end(cfg: AppConfig, t_fill: int) -> int:
    i9 = cfg.iteration9
    return min(
        t_fill // DAY * DAY + i9.time_stop_utc_min * MIN, t_fill + i9.time_stop_minutes * MIN
    )


def simulate(path: Path1m, f: int, d: int, entry: float, stop: float, r: float, tp1: float,
             tp2: float | None, be: float, t_end: int) -> Exit:  # fmt: skip
    """R9-R10 from the fill minute f (entry at the limit price): in minute f only the stop;
    from f + 1 the stop before TP1 within a minute; after TP1 (minute kt) the runner from
    kt + 1 with the break-even stop `be` (filled at the open if a minute opens beyond it)
    before TP2; the minutes opening before t_end, then the close of the last one (time)."""
    i1 = int(np.searchsorted(path.ts, t_end))
    hi, lo, op, cl = (a[f:i1] for a in (path.high, path.low, path.open, path.close))
    n = len(hi)
    adv, fav = (hi, lo) if d < 0 else (lo, hi)

    def ts(k: int) -> int:
        return int(path.ts[f + k])

    def exc(k_end: int, stopped: bool) -> tuple[float, float]:
        mfe = float(np.max(d * (fav[: k_end + 1] - entry)))
        mae = float(np.max(-d * (adv[: k_end + 1] - entry)))
        return mfe / r, (min(mae, r) if stopped else mae) / r

    if n == 0:
        return Exit(ts(0) if f < len(path.ts) else t_end, entry, False, t_end, entry, False,
                    "time", 0.0, 0.0, t_end)  # fmt: skip
    hit_s = adv >= stop if d < 0 else adv <= stop
    hit_t = fav <= tp1 if d < 0 else fav >= tp1
    hit_t[0] = False  # no target in the fill minute
    ks = int(np.argmax(hit_s)) if hit_s.any() else n
    kt = int(np.argmax(hit_t)) if hit_t.any() else n
    if ks <= kt and ks < n:
        mf, ma = exc(ks, True)
        return Exit(ts(ks), stop, False, ts(ks), stop, False, "stop", mf, ma, t_end)
    if kt >= n:
        mf, ma = exc(n - 1, False)
        px = float(cl[n - 1])
        return Exit(ts(n - 1), px, False, ts(n - 1), px, False, "time", mf, ma, t_end)
    k, px, kind, mk = n - 1, float(cl[n - 1]), "tp1+time", False
    if kt + 1 < n:
        a, fv = adv[kt + 1 :], fav[kt + 1 :]
        hb = a >= be if d < 0 else a <= be
        ht = (fv <= tp2 if d < 0 else fv >= tp2) if tp2 is not None else np.zeros(len(fv), bool)
        kb = int(np.argmax(hb)) if hb.any() else len(a)
        k2 = int(np.argmax(ht)) if ht.any() else len(a)
        if kb <= k2 and kb < len(a):
            k = kt + 1 + kb
            o = float(op[k])
            px = max(o, be) if d < 0 else min(o, be)
            kind = "tp1+be"
        elif k2 < len(a):
            k, px, kind, mk = kt + 1 + k2, float(tp2), "tp1+tp2", True  # type: ignore[arg-type]
    mf, ma = exc(k, False)
    return Exit(ts(kt), float(tp1), True, ts(k), px, mk, kind, mf, ma, t_end)


# --------------------------------------------------------------------------- runner


def _blocked_time(t: int, cfg: AppConfig) -> str:
    i9 = cfg.iteration9
    mod = (t % DAY) // MIN
    if not (i9.session_start_min <= mod < i9.session_end_min):
        return "filter_session"
    if ((t - m4.MONDAY_OFFSET_MS) % WEEK) // MIN >= i9.weekend_block_from_min:
        return "filter_weekend"
    return ""


def _may_fill_in_session(t: int, cfg: AppConfig) -> bool:
    """Cheap pre-filter: a sweep at t can only lead to a fill before t + shift + validity."""
    i9 = cfg.iteration9
    horizon = (i9.shift_minutes + i9.limit_valid_minutes) * MIN
    return not (_blocked_time(t, cfg) and _blocked_time(t + horizon, cfg))


def _signal(ctx: Context, st: Setup, outcome: str, decision_ts: int) -> dict[str, Any]:
    return {
        "symbol": ctx.symbol, "config": KEY, "trigger": TRIGGER, "direction": st.sw.d,
        "decision_ts": decision_ts, "a_ts": st.ts,
        "b_ts": int(ctx.path.ts[st.s]) if st.s >= 0 else None, "far": st.extreme,
        "pois": ";".join(z.label() for z in st.poi_vah), "extreme": st.extreme,
        "outcome": outcome,
    }  # fmt: skip


def trades(
    ctx: Context,
    cfg: AppConfig,
    signals: list[dict[str, Any]] | None = None,
    funnel: dict[str, int] | None = None,
    setups: list[Setup] | None = None,
) -> list[dict[str, Any]]:
    """Trades with the sweep in [ctx.start, ctx.end). Every 1m sweep is evaluated on its own
    (R2-R10); the orders that result are then taken in the time order of their placement (the
    close of the shift minute): an order placed while another one is live (placed, not yet
    filled or expired) is not placed (R8, one placed order at a time), so every decision at t
    depends only on candles before t. `signals`: one row per order and per setup without a
    target; `funnel[stage]`: sweeps surviving each stage; `setups`: every evaluated sweep."""
    i9 = cfg.iteration9
    cnt = funnel if funnel is not None else {}
    for s_ in STAGES:
        cnt.setdefault(s_, 0)
    if ctx.symbol not in i9.symbols:
        return []
    p = ctx.path
    i_from = int(np.searchsorted(p.ts, ctx.start))
    orders: list[Setup] = []
    for sw in sweeps(ctx, cfg, i_from):
        if not _may_fill_in_session(int(p.ts[sw.k]), cfg):
            continue
        cnt["sweeps"] += 1
        st = evaluate(ctx, cfg, sw)
        if setups is not None:
            setups.append(st)
        for stage in STAGES[1 : STAGES.index("order")]:
            if st.stage == stage:
                break
            cnt[stage] += 1
        if st.stage == "target":
            if signals is not None:
                signals.append(_signal(ctx, st, "no_target", st.place_ts))
        elif st.stage in ("", "filled") and st.s >= 0:
            orders.append(st)  # an order is placed at the close of the shift minute
    orders.sort(key=lambda o: (o.place_ts, o.ts, o.sw.d))
    rows: list[dict[str, Any]] = []
    live_until = -1  # resolution (fill or expiry) of the live order
    taken_days: dict[int, int] = {}
    for st in orders:
        if st.place_ts <= live_until:
            if signals is not None:
                signals.append(_signal(ctx, st, "order_live", st.place_ts))
            continue
        cnt["order"] += 1
        if st.pending:
            break  # live: this order's fill window is not over; later orders are blocked by it
        if st.stage == "filled":
            live_until = int(p.ts[st.s]) + i9.limit_valid_minutes * MIN
            if signals is not None:
                signals.append(_signal(ctx, st, "not_filled", live_until))
            continue
        cnt["filled"] += 1
        tf = int(p.ts[st.fill])
        live_until = tf
        why = _blocked_time(tf, cfg)
        kd = ctx.bd.last_closed(tf)
        if not why and (kd < 0 or ctx.biasd[kd] != st.sw.d):
            why = "bias_at_entry"
        if why:
            if signals is not None:
                signals.append(_signal(ctx, st, why, tf))
            continue
        cnt["filters"] += 1
        if taken_days.get(tf // DAY, 0) >= i9.max_trades_per_day:
            if signals is not None:
                signals.append(_signal(ctx, st, "daily_limit", tf))
            continue
        cnt["daily_limit"] += 1
        taken_days[tf // DAY] = taken_days.get(tf // DAY, 0) + 1
        if signals is not None:
            signals.append(_signal(ctx, st, "taken", tf))
        rows.append(_row(ctx, cfg, st, tf))
    return rows


def _row(ctx: Context, cfg: AppConfig, st: Setup, tf: int) -> dict[str, Any]:
    i9 = cfg.iteration9
    p, d, sw = ctx.path, st.sw.d, st.sw
    entry = st.leg
    rt = rt_cost(cfg, ctx.symbol, entry)
    be = entry + d * rt
    t_end = time_end(cfg, tf)
    ex = simulate(p, st.fill, d, entry, st.stop, st.r, st.tp1, st.tp2, be, t_end)
    fr = i9.tp1_fraction
    exit_px = fr * ex.x1_px + (1 - fr) * ex.x2_px
    kd, k4 = ctx.bd.last_closed(tf), ctx.b4.last_closed(tf)
    vp = st.vp
    assert vp is not None
    return {
        "symbol": ctx.symbol, "config": KEY, "trigger": TRIGGER, "k": i9.stop_k_atr,
        "exit2": "be", "direction": d, "decision_ts": tf, "entry_ts": tf,
        "session": tf // DAY * DAY, "entry": entry, "stop": st.stop, "r_unit": st.r,
        "far": st.extreme, "stop_anchor": st.extreme, "atr1h": atr_at(ctx, st.place_ts),
        "tp1": st.tp1, "tp1_kind": st.tp1_kind,
        "tp2": float("nan") if st.tp2 is None else st.tp2, "tp2_kind": st.tp2_kind,
        "tp1_r": d * (st.tp1 - entry) / st.r, "be_px": be,
        "x1_ts": ex.x1_ts, "x1_px": ex.x1_px, "x2_ts": ex.x2_ts, "x2_px": ex.x2_px,
        "x1_maker": ex.x1_maker, "x2_maker": ex.x2_maker, "entry_maker": True, "tp1_frac": fr,
        "exit_ts": max(ex.x1_ts, ex.x2_ts), "exit_px": exit_px, "exit_kind": ex.kind,
        "gross_r": d * (exit_px - entry) / st.r, "mfe_r": ex.mfe_r, "mae_r": ex.mae_r,
        "valid": True, "a_ts": st.ts, "b_ts": int(p.ts[st.s]), "trig_step": MIN,
        "extreme": st.extreme, "swing": sw.swing, "swing_ts": int(p.ts[sw.j]),
        "mss_level": st.leg, "pattern": "div", "delta_sum": st.dsum,
        "rng_hi": vp.hi, "rng_lo": vp.lo, "vah": vp.vah, "poc": vp.poc, "val": vp.val,
        "vp_shape": vp.shape, "vp_anchor": vp.anchor, "order_ts": st.place_ts,
        "ema4": float(ctx.ema4[k4]) if k4 >= 0 else float("nan"),
        "emad": float(ctx.emad[kd]), "close_d": float(ctx.bd.c[kd]),
        "biasd": int(ctx.biasd[kd]), "pois": ";".join(z.label() for z in st.poi_vah),
        "rt_cost": rt, "window_end_close": bool(ex.kind.endswith("time") and t_end > ctx.end),
    }  # fmt: skip


def run_symbol(m: pl.DataFrame, start: int, end: int, cfg: AppConfig, symbol: str
               ) -> tuple[list[dict[str, Any]], dict[str, Any]]:  # fmt: skip
    ctx = prepare(m, start, end, cfg, symbol)
    funnel: dict[str, int] = {}
    sig: list[dict[str, Any]] = []
    rows = trades(ctx, cfg, sig, funnel)
    return rows, {"funnel": funnel, "signals": sig}


# --------------------------------------------------------------------------- diagnostics


def explain(ctx: Context, cfg: AppConfig, d: int, t0: int, t1: int) -> dict[str, Any]:
    """Every rule's result for each 1m sweep of side d with the sweep minute in [t0, t1), plus
    the minute-by-minute top-down state (bias, profile, POI) for the same span; the trade
    outcome from the runner. Report only: nothing here changes a rule."""
    p = ctx.path
    i0 = int(np.searchsorted(p.ts, t0))
    sig: list[dict[str, Any]] = []
    trades(ctx, cfg, sig)
    outcome = {(int(s_["a_ts"]), int(s_["direction"])): s_["outcome"] for s_ in sig}
    rows: list[dict[str, Any]] = []
    for sw in sweeps(ctx, cfg, i0):
        t = int(p.ts[sw.k])
        if sw.d != d or not t0 <= t < t1:
            continue
        st = evaluate(ctx, cfg, sw, full=True)
        vp = st.vp
        rows.append({
            "sweep_ts": t, "swing_ts": int(p.ts[sw.j]), "swing": sw.swing,
            "first_fail": st.stage or None, "fails": st.fails, "bias_daily": st.bias,
            "vp": None if vp is None else {"vah": vp.vah, "poc": vp.poc, "val": vp.val,
                                           "hi": vp.hi, "lo": vp.lo, "shape": vp.shape},
            "close_prev": float(p.close[sw.k - 1]) if sw.k > 0 else None,
            "pois_touched": [z.label() for z in st.pois],
            "pois_at_vah": [z.label() for z in st.poi_vah], "atr1h": st.atr,
            "leg_low": st.leg, "shift_ts": int(p.ts[st.s]) if st.s >= 0 else None,
            "extreme": st.extreme, "delta_sum": st.dsum, "div": st.div,
            "stop": st.stop, "r": st.r, "tp1": st.tp1, "tp1_kind": st.tp1_kind,
            "targets": st.targets[:6], "fill_ts": int(p.ts[st.fill]) if st.fill >= 0 else None,
            "outcome": outcome.get((t, d)),
        })  # fmt: skip
    state = []
    for t in range(t0 // MIN * MIN, t1, 15 * MIN):
        kd = ctx.bd.last_closed(t)
        vp = session_vp(ctx, cfg, t)
        zs = _zones_at(ctx, cfg, d, t)
        a = atr_at(ctx, t)
        edge = None if vp is None else (vp.vah if d < 0 else vp.val)
        tol = cfg.iteration9.zone_vah_tol_k_atr * a
        state.append({
            "t": t, "bias_daily": int(ctx.biasd[kd]) if kd >= 0 else None,
            "vp": None if vp is None else {"vah": vp.vah, "poc": vp.poc, "val": vp.val,
                                           "shape": vp.shape},
            "zones": [z.label() for z in zs],
            "zones_at_vah": [z.label() for z in zs if edge is not None
                             and z.low - tol <= edge <= z.high + tol],
        })  # fmt: skip
    return {"sweeps": rows, "state": state}
