"""The trader's own view (research tooling, D-071): Binance perp CVD in every combination of
method / unit / anchor, and the session volume profile under several anchors, at a call or
plan time t (minutes before t only).

He confirmed his CVD source is "Binance, Perps". Sources (D-071, revised: a full 1s span per
anchor took hours of REST at a pace the shared IP tolerates):
- Binance USD-M 1m klines with taker-buy volume (the store the rules read) for "aggressor" =
  true taker delta (2 x taker buy - volume) and "tv1m" = TradingView-style on 1m bars (each
  bar's whole volume to the side of its direction, `cvdsrc.tv_direction`: close vs open, a doji
  takes close vs the previous close, else the previous direction). All anchors use these;
- Binance perp 1s bars from aggTrades (`research.perp1s`) only within S1_HALF (45 min) of the
  sweep (of t for a plan): "tv1s" = the TV rule on 1s bars inside that window, the "tv1m"
  minutes outside it (so the anchored level comes from 1m bars and the part near the sweep at
  1 s resolution). No 1s bars (fetch budget exceeded, no data) -> no "tv1s" rows. TradingView's
  exact rule is not verified;
- units: "btc" (base volume) and "usdt": exact quote volume on 1s bars; on 1m klines (which
  carry no quote column) base x the minute's typical price (h + l + c) / 3, an approximation;
- anchors (CVD resets at each period start, as a TradingView anchored CVD shows it):
  "utc_day" 00:00 UTC; "s20" 20:00 UTC (3 PM New York in winter, the start of the session
  profile on his chart); "ny1330" 13:30 UTC (the NY open; for these calls the same as variant g's
  anchor, 13:30 of the previous UTC day); "w6h" one fixed start 6 h before t (a chart's first
  bar).

Checks at the card's 1m sweep (swing = the swept fractal's minute, sweep = the extreme's minute):
divergence = CVD at the sweep minute's close <= CVD at the swing minute's close (short; long >=),
each value in its own anchor period; "czerwone" (short; long "zielone") = CVD at the close of
the last of the 5 minutes after the sweep minute < CVD at the sweep (only minutes before t; none
-> unknown). A missing minute in a needed span gives unknown, never a guess.

Profiles: `method9.profile_of` (the variant g / dashboard profile: 1m volume spread over each
candle's range, value area `levels.value_area_pct`) on Binance perp 1m candles from each anchor to
t: "s20", "utc_day", "ny1330" (variant g), "s22" 22:00 UTC, "roll24" the 24 h before t.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.research import cvdsrc
from flowlevels.strategies import method9 as m9

MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
METHODS = ("aggressor", "tv1s", "tv1m")
UNITS = ("btc", "usdt")
ANCHORS = ("utc_day", "s20", "ny1330", "w6h")
PROFILE_ANCHORS = ("s20", "utc_day", "ny1330", "s22", "roll24")
LABELS = {"aggressor": "agresor", "tv1s": "TV 1s", "tv1m": "TV 1m", "btc": "BTC", "usdt": "USDT",
          "utc_day": "00:00 UTC", "s20": "20:00 UTC", "ny1330": "13:30 UTC", "w6h": "okno 6h",
          "s22": "22:00 UTC", "roll24": "24h kroczące"}  # fmt: skip
CHART_BEFORE = 3 * HOUR
CHART_AFTER = 1 * HOUR
S1_HALF = 45 * MIN  # 1s bars only within this of the sweep (of t for a plan)
S1_BUDGET_S = 600.0  # wall-clock budget of the 1s fetch per call; over it -> no "tv1s"
SWING_SPAN = 6 * HOUR  # swings older than this before t are not checked


def key(method: str, unit: str, anchor: str) -> str:
    return f"{method}|{unit}|{anchor}"


def keys() -> list[str]:
    return [key(m, u, a) for m in METHODS for u in UNITS for a in ANCHORS]


def coverage_start(t: int) -> int:
    """The earliest minute any anchor period needs for a swing up to SWING_SPAN before t: for
    calls before 13:30 UTC this is 13:30 UTC of the previous day."""
    x = t - SWING_SPAN
    return min([x] + [period_start(a, x, t) for a in ANCHORS if a != "w6h"])


# --------------------------------------------------------------------------- per-minute deltas


def minute_deltas(k1: pl.DataFrame, s1: pl.DataFrame | None = None,
                  window: tuple[int, int] | None = None) -> dict[tuple[str, str], pl.DataFrame]:  # fmt: skip
    """1m klines (minute_ts, open, high, low, close, volume, taker_buy_volume) and optional 1s
    bars (perp1s.SCHEMA) over window [a, z) -> {(method, unit): frame(minute_ts, delta)}. A
    minute without taker-buy volume has no aggressor delta (unknown, never guessed)."""
    k = k1.sort("minute_ts").with_columns(((pl.col("high") + pl.col("low") + pl.col("close")) / 3)
                                          .alias("_tp"))  # fmt: skip
    out: dict[tuple[str, str], pl.DataFrame] = {}
    for u, vol in (("btc", pl.col("volume")), ("usdt", pl.col("volume") * pl.col("_tp"))):
        dl = (2 * pl.col("taker_buy_volume") - pl.col("volume")) * (
            1 if u == "btc" else pl.col("_tp")
        )
        out[("aggressor", u)] = (k.filter(pl.col("taker_buy_volume").is_not_null())
                                 .select("minute_ts", dl.cast(pl.Float64).alias("delta")))  # fmt: skip
        out[("tv1m", u)] = cvdsrc.tv_minutes(
            k.select(pl.col("minute_ts").alias("ts"), "open", "close", vol.alias("volume")), MIN
        )
    if s1 is not None and s1.height and window is not None:
        wa, wz = window
        s1 = s1.filter((pl.col("ts") >= wa) & (pl.col("ts") < wz)).sort("ts")
        for u, col in (("btc", "volume"), ("usdt", "quote")):
            inner = cvdsrc.tv_minutes(
                s1.select("ts", "open", "close", pl.col(col).alias("volume")), 1000
            )
            outer = out[("tv1m", u)].filter(
                (pl.col("minute_ts") < wa) | (pl.col("minute_ts") >= wz)
            )
            out[("tv1s", u)] = pl.concat([outer, inner.cast(outer.schema)]).sort("minute_ts")
    return out


def fill_taker(k1: pl.DataFrame, s1: pl.DataFrame | None) -> pl.DataFrame:
    """Fill a null taker_buy_volume of a 1m kline from cached 1s bars of the same trades (the
    minute's summed aggressor buy volume); a minute the 1s bars do not cover stays null."""
    if s1 is None or not s1.height:
        return k1
    b = (s1.group_by((pl.col("ts") // MIN * MIN).alias("minute_ts"))
         .agg(pl.col("buy").sum().alias("_b")))  # fmt: skip
    return (k1.join(b, on="minute_ts", how="left")
            .with_columns(pl.coalesce("taker_buy_volume", "_b").alias("taker_buy_volume"))
            .drop("_b").sort("minute_ts"))  # fmt: skip


# --------------------------------------------------------------------------- anchored CVD


def period_start(anchor: str, x: int, t: int) -> int:
    """Start of the anchor period that holds minute x (w6h: one fixed start, t - 6 h)."""
    if anchor == "w6h":
        return t - 6 * HOUR
    off = {"utc_day": 0, "s20": 20 * HOUR, "ny1330": 13 * HOUR + 30 * MIN, "s22": 22 * HOUR}[anchor]
    return (x - off) // DAY * DAY + off


class Grid:
    """Dense minute grid of one delta frame over [g0, g1): sums with a missing-minute guard."""

    def __init__(self, f: pl.DataFrame, g0: int, g1: int) -> None:
        self.g0 = g0
        n = max(0, (g1 - g0) // MIN)
        v = np.full(n, np.nan)
        w = f.filter((pl.col("minute_ts") >= g0) & (pl.col("minute_ts") < g1))
        v[((w["minute_ts"].to_numpy() - g0) // MIN).astype(int)] = w["delta"].to_numpy()
        self.n = n
        self.P = np.r_[0.0, np.cumsum(np.nan_to_num(v))]
        self.M = np.r_[0, np.cumsum(np.isnan(v))]

    def sum(self, a: int, b: int) -> float | None:
        """Summed delta of minutes [a, b); None when a minute is missing or outside the grid."""
        i, j = (a - self.g0) // MIN, (b - self.g0) // MIN
        if i < 0 or j > self.n or j < i:
            return None
        if self.M[j] - self.M[i]:
            return None
        return float(self.P[j] - self.P[i])

    def cvd(self, anchor: str, x: int, t: int) -> float | None:
        """CVD at the close of minute x, cumulative from the start of x's anchor period."""
        ps = period_start(anchor, x, t)
        return None if x < ps else self.sum(ps, x + MIN)


def checks(ser: dict[tuple[str, str], pl.DataFrame], swing_ts: int, ext_ts: int, t: int,
           d: int) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Per "method|unit|anchor": CVD at the swing / sweep, divergence, the move over the 5 min
    after the sweep and "red" (short) / "green" (long). Minutes >= t are never read."""
    tm = t // MIN * MIN
    r_last = min(ext_ts + cvdsrc.RED_MIN * MIN, tm - MIN)  # last minute of the after window
    out: dict[str, dict[str, Any]] = {}
    for (m, u), f in ser.items():
        g = Grid(f.filter(pl.col("minute_ts") < tm), coverage_start(t), tm)
        for a in ANCHORS:
            cs, ce = g.cvd(a, swing_ts, t), g.cvd(a, ext_ts, t)
            cr = g.cvd(a, r_last, t) if r_last > ext_ts else None
            out[key(m, u, a)] = {
                "method": m, "unit": u, "anchor": a,
                "cvd_swing": None if cs is None else round(cs, 3),
                "cvd_sweep": None if ce is None else round(ce, 3),
                "divergence": None if cs is None or ce is None else bool(ce <= cs if d < 0 else ce >= cs),
                "after_minutes": max(0, (r_last - ext_ts) // MIN),
                "after_move": None if cr is None or ce is None else round(cr - ce, 3),
                "red": None if cr is None or ce is None else bool(cr < ce if d < 0 else cr > ce),
            }  # fmt: skip
    return out


def line(f: pl.DataFrame, anchor: str, a: int, z: int, t: int) -> tuple[np.ndarray, np.ndarray]:
    """(minute_ts, CVD at each minute's close) over [a, z) with the anchor's resets (chart)."""
    g = Grid(f, coverage_start(t), z)
    xs = np.arange(a, z, MIN)
    ys = np.array([np.nan if (v := g.cvd(anchor, int(x), t)) is None else v for x in xs])
    return xs, ys


# --------------------------------------------------------------------------- profiles


def profile_anchor(anchor: str, t: int) -> int:
    if anchor == "roll24":
        return t - DAY
    return period_start(anchor, t - MIN, t)


def profiles(mm: pl.DataFrame, cfg: AppConfig, symbol: str, t: int, zone: tuple[float, float],
             atr: float, drawn: float | None, tol: float) -> dict[str, Any]:  # fmt: skip
    """VAH / POC / VAL per anchor from Binance perp 1m candles in [anchor, t) and their distance
    to his zone (0 inside) and to the VAH he drew."""
    zl, zh = zone
    out: dict[str, Any] = {}
    for a in PROFILE_ANCHORS:
        anc = m9.anchor_of(t, cfg) if a == "ny1330" else profile_anchor(a, t)
        x = mm.filter((pl.col("minute_ts") >= anc) & (pl.col("minute_ts") < t))
        vp = m9.profile_of(x["low"].to_numpy(), x["high"].to_numpy(), x["volume"].to_numpy(), anc,
                           cfg, symbol)  # fmt: skip
        if vp is None:
            out[a] = None
            continue

        def gap(v: float) -> float | None:
            g = max(0.0, zl - v, v - zh)
            return round(g / atr, 2) if atr > 0 else None

        dv = None if drawn is None else vp.vah - drawn
        out[a] = {"anchor_ts": anc, "minutes": x.height, "vah": vp.vah, "poc": vp.poc, "val": vp.val,
                  "vah_zone_atr": gap(vp.vah), "poc_zone_atr": gap(vp.poc), "val_zone_atr": gap(vp.val),
                  "vah_vs_drawn": None if dv is None else round(dv, 1),
                  "vah_vs_drawn_atr": None if dv is None or atr <= 0 else round(dv / atr, 2),
                  "vah_matches_drawn": None if dv is None else abs(dv) <= tol}  # fmt: skip
    return out


def load_drawn(path: Path) -> dict[str, Any]:
    """His drawn levels per call id (docs/research/calls/drawn.json; research input, not a
    config): {"tolerance": 20, "calls": {"1": {"vah": 61160}, ...}}."""
    import json

    if not path.exists():
        return {"tolerance": 0.0, "calls": {}}
    return dict(json.loads(path.read_text()))


# --------------------------------------------------------------------------- chart


def chart(c: dict[str, Any], k1: pl.DataFrame, ser: dict[tuple[str, str], pl.DataFrame],
          t: int, swing_ts: int | None, ext_ts: int | None, path: Path,
          window: tuple[int, int] | None = None) -> None:  # fmt: skip
    """Small multiples: one column per anchor, 1m price on top, then CVD per method x unit, all
    on the same time axis (t - 3 h to t + 1 h; the part after t is shaded)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    from flowlevels import chartstyle as cs

    a, z = t // MIN * MIN - CHART_BEFORE, t // MIN * MIN + CHART_AFTER
    px = k1.filter((pl.col("minute_ts") >= a) & (pl.col("minute_ts") < z)).rename(
        {"minute_ts": "m"}
    )
    rows = [(m, u) for m in METHODS for u in UNITS if (m, u) in ser]
    fig, axs = plt.subplots(1 + len(rows), len(ANCHORS), figsize=(16, 2 + 1.35 * len(rows)), dpi=100,
                            sharex=True, gridspec_kw={"height_ratios": [2.2] + [1] * len(rows)})  # fmt: skip
    for ax in axs.ravel():
        cs.dark_axes(fig, ax)
        ax.tick_params(labelsize=6)

    def hx(v: Any) -> Any:
        return (np.asarray(v) - a) / MIN

    xt = hx(t // MIN * MIN)
    marks = [
        (v, col) for v, col in ((swing_ts, cs.MUTED), (ext_ts, cs.color("amber"))) if v is not None
    ]
    for j, an in enumerate(ANCHORS):
        ax = axs[0, j]
        if px.height:
            cs.draw_candles(ax, hx(px["m"].to_numpy()), px["open"].to_numpy(), px["high"].to_numpy(),
                            px["low"].to_numpy(), px["close"].to_numpy(), width=0.7, wick_lw=0.4,
                            border_lw=0.3)  # fmt: skip
        ax.axhspan(float(c["zone_low"]), float(c["zone_high"]), color=cs.color("amber"), alpha=0.18)
        ax.set_title(f"kotwica {LABELS[an]}", fontsize=8, color=cs.TEXT)
        for i, (m, u) in enumerate(rows, start=1):
            ax = axs[i, j]
            xs, ys = line(ser[(m, u)].filter(pl.col("minute_ts") < z), an, a, z, t)
            ax.plot(hx(xs), ys, color=cs.color("cvd-perp"), lw=0.9)
            ax.yaxis.set_major_formatter(FuncFormatter(_compact))
            if j == 0:
                ax.set_ylabel(f"{LABELS[m]}\n{LABELS[u]}", fontsize=7, color=cs.TEXT2)
        for i in range(1 + len(rows)):
            ax = axs[i, j]
            ax.axvspan(xt, hx(z), color=cs.MUTED, alpha=0.08, zorder=0)
            ax.axvline(xt, color=cs.MUTED, lw=0.7, ls=":")
            for v, col in marks:
                ax.axvline(hx(v), color=col, lw=0.6, ls="--")
            if window is not None and i > 0 and rows[i - 1][0] == "tv1s":
                ax.axvspan(hx(max(window[0], a)), hx(min(window[1], z)), color=cs.color("cvd-perp"),
                           alpha=0.06, zorder=0)  # fmt: skip
    ticks = np.arange(a, z + 1, HOUR)
    for ax in axs[-1]:
        ax.set_xticks(hx(ticks))
        ax.set_xticklabels([cvdsrc_time(int(v)) for v in ticks], fontsize=6)
    fig.suptitle(f"#{c['id']} {c['symbol']} {c.get('kind', 'entry')} {cvdsrc_time(t, True)} UTC — CVD "
                 "Binance perp (1m) wg metody / jednostki / kotwicy; przerywane: swing (szary), sweep "
                 "(bursztyn); kropki: call; tło TV 1s: okno barów 1s", fontsize=8, color=cs.TEXT)  # fmt: skip
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)


def _compact(v: float, _pos: Any = None) -> str:
    a = abs(v)
    return (f"{v / 1e9:.1f}B" if a >= 1e9 else f"{v / 1e6:.0f}M" if a >= 1e6
            else f"{v / 1e3:.1f}k" if a >= 1e3 else f"{v:.0f}")  # fmt: skip


def cvdsrc_time(ms: int, full: bool = False) -> str:
    import datetime as dt

    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime(
        "%Y-%m-%d %H:%M" if full else "%H:%M"
    )
