"""ITERATION-8 "El Profesor replica": data check (D-054), runner, report and example charts.

Pre-registration: DECISIONS D-055 (rules), D-054 (orderflow data). Windows and the hold-out
guard are the MASTER-PLAN ones (`research.plan`); candles from the kline store with the
150-day warm-up of `iteration5.warmup_days` (B's warm-up = hold-out-span candles as indicator
input only, owner decision 2026-11-27); 1m aggressor volume from the taker store
(`data/klines_taker`, D-054), loaded only from 1 day before each window (the 15m swing of an
SFP is at most 12 h old). Nothing is simulated or scored outside A or B.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.data import klines
from flowlevels.research.iter5 import load_window5
from flowlevels.research.plan import _ms, windows

DAY_MS = 86_400_000
MIN = 60_000


# --------------------------------------------------------------------------- data


def load_window8(kroot: Path, troot: Path, symbol: str, cfg: AppConfig, w: str) -> pl.DataFrame:
    """1m klines of window w with its warm-up (load_window5) + taker_buy_volume (null before
    window start - 1 day and wherever the taker store has no row)."""
    m = load_window5(kroot, symbol, cfg, w)
    start, end = windows(cfg)[w]
    hs, he = _ms(cfg.plan.holdout_start), _ms(cfg.plan.holdout_end) + DAY_MS
    tb = klines.load(troot, symbol, start - DAY_MS, end, klines.TAKER_COLS)
    if w == "A":
        assert tb.height == 0 or int(tb["minute_ts"].max()) < hs  # type: ignore[arg-type]
    if w == "B":
        assert tb.height == 0 or int(tb["minute_ts"].min()) >= he - DAY_MS  # type: ignore[arg-type]
    return m.join(tb.select("minute_ts", "taker_buy_volume"), on="minute_ts", how="left").sort(
        "minute_ts"
    )


def _footprint_delta(data_dir: Path, symbol: str, start: int, end: int) -> pl.DataFrame:
    """Per-minute buy (ask) and sell (bid) aggressor volume from the aggTrade footprint."""
    root = data_dir / "derived" / "footprint_1m" / f"symbol={symbol}"
    days = []
    d = start
    while d < end:
        day = dt.datetime.fromtimestamp(d / 1000, dt.UTC).date().isoformat()
        p = root / f"date={day}"
        if (p / "_SUCCESS.json").exists():
            days.append(str(p / "*.parquet"))
        d += DAY_MS
    if not days:
        return pl.DataFrame(schema={"minute_ts": pl.Int64, "fp_buy": pl.Float64,
                                    "fp_sell": pl.Float64})  # fmt: skip
    return (
        pl.scan_parquet(days)
        .filter((pl.col("minute_ts") >= start) & (pl.col("minute_ts") < end))
        .group_by("minute_ts")
        .agg(pl.col("ask_vol").sum().alias("fp_buy"), pl.col("bid_vol").sum().alias("fp_sell"))
        .collect()
        .sort("minute_ts")
    )


def data_check(cfg: AppConfig, data_dir: Path) -> tuple[str, dict[str, Any]]:
    """D-054: taker-store coverage of A and B for every symbol, and (BTC, ETH) the kline
    taker-buy delta vs the aggTrade footprint delta, per minute, 5m bar and day."""
    kroot, troot = data_dir / "klines", data_dir / "klines_taker"
    out: dict[str, Any] = {"coverage": {}, "fidelity": {}}
    L = ["| window symbol | minutes in window | klines missing | taker missing | footprint days |",
         "|---|---|---|---|---|"]  # fmt: skip
    for w, (start, end) in windows(cfg).items():
        n_min = (end - start) // MIN
        for s in cfg.iteration8.symbols:
            m = load_window8(kroot, troot, s, cfg, w).filter(pl.col("minute_ts") >= start)
            miss_k = n_min - m.height
            miss_t = n_min - int(m["taker_buy_volume"].is_not_null().sum())
            fp_days = 0
            root = data_dir / "derived" / "footprint_1m" / f"symbol={s}"
            for d in range(start, end, DAY_MS):
                day = dt.datetime.fromtimestamp(d / 1000, dt.UTC).date().isoformat()
                fp_days += (root / f"date={day}" / "_SUCCESS.json").exists()
            out["coverage"][f"{w} {s}"] = {"missing_klines": miss_k, "missing_taker": miss_t,
                                           "footprint_days": fp_days,
                                           "days": (end - start) // DAY_MS}  # fmt: skip
            L.append(
                f"| {w} {s} | {n_min} | {miss_k} | {miss_t} | {fp_days} / {(end - start) // DAY_MS} |"
            )
    L += ["", "Kline taker-buy delta vs aggTrade footprint delta (delta = buy - sell aggressor volume):", "",
          "| window symbol | minutes | exact 1m (abs diff ≤ 1e-6 × vol) | corr 1m | corr 5m | 5m sign agree | days with equal buy volume (rel 1e-9) |",
          "|---|---|---|---|---|---|---|"]  # fmt: skip
    for w, (start, end) in windows(cfg).items():
        for s in ("BTCUSDT", "ETHUSDT"):
            m = load_window8(kroot, troot, s, cfg, w).filter(pl.col("minute_ts") >= start)
            fp = _footprint_delta(data_dir, s, start, end)
            j = m.join(fp, on="minute_ts", how="inner").drop_nulls("taker_buy_volume")
            if not j.height:
                continue
            k_d = 2 * j["taker_buy_volume"] - j["volume"]
            f_d = j["fp_buy"] - j["fp_sell"]
            exact = float(np.mean(((k_d - f_d).abs() <= 1e-6 * j["volume"].clip(1e-12)).to_numpy()))
            c1 = float(np.corrcoef(k_d.to_numpy(), f_d.to_numpy())[0, 1])
            j5 = (
                j.with_columns((pl.col("minute_ts") // (5 * MIN)).alias("b"),
                               (2 * pl.col("taker_buy_volume") - pl.col("volume")).alias("kd"),
                               (pl.col("fp_buy") - pl.col("fp_sell")).alias("fd"))
                .group_by("b").agg(pl.col("kd").sum(), pl.col("fd").sum())
            )  # fmt: skip
            c5 = float(np.corrcoef(j5["kd"].to_numpy(), j5["fd"].to_numpy())[0, 1])
            sg = float((np.sign(j5["kd"].to_numpy()) == np.sign(j5["fd"].to_numpy())).mean())
            dd = (
                j.with_columns((pl.col("minute_ts") // DAY_MS).alias("day"))
                .group_by("day").agg(pl.col("taker_buy_volume").sum().alias("k"),
                                     pl.col("fp_buy").sum().alias("f"), pl.len().alias("n"))
                .filter(pl.col("n") == 1440)
            )  # fmt: skip
            eq = int(((dd["k"] - dd["f"]).abs() <= 1e-9 * dd["k"].abs().clip(1e-12)).sum())
            out["fidelity"][f"{w} {s}"] = {"minutes": j.height, "exact_1m": exact, "corr_1m": c1,
                                           "corr_5m": c5, "sign_5m": sg, "days_equal": eq,
                                           "days": dd.height}  # fmt: skip
            L.append(
                f"| {w} {s} | {j.height} | {exact:.2%} | {c1:.5f} | {c5:.5f} | {sg:.2%} | {eq} / {dd.height} |"
            )
    return "\n".join(L) + "\n", out


# --------------------------------------------------------------------------- run


def iter8_trades(cfg: AppConfig, data_dir: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    """All ITERATION-8 configurations on A and B, six symbols (one pass per symbol-window)."""
    from flowlevels.strategies import method8 as m8

    kroot, troot = data_dir / "klines", data_dir / "klines_taker"
    rows: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}
    for w, (start, end) in windows(cfg).items():
        for s in cfg.iteration8.symbols:
            m = load_window8(kroot, troot, s, cfg, w)
            assert int(m["minute_ts"][-1]) < end
            r, mt = m8.run_symbol(m, start, end, cfg, s)
            for x in r:
                x["window"] = w
            rows += r
            meta[f"{w} {s}"] = mt
    df = pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()
    return df, meta


# --------------------------------------------------------------------------- statistics


def boot_mean(df: pl.DataFrame, reps: int, seed: int, level: float) -> tuple[float, float, float]:
    """Session-clustered (symbol, UTC day) percentile bootstrap of the mean net R:
    (lo, hi, se)."""
    if df.height < 2:
        return float("nan"), float("nan"), float("nan")
    g = (
        df.group_by("symbol", "session")
        .agg(pl.col("net_r_default").sum().alias("s"), pl.len().alias("n"))
        .sort("symbol", "session")  # fixed cluster order: the seed alone fixes the CI (D-065)
    )
    s, n = g["s"].to_numpy(), g["n"].to_numpy().astype(float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), size=(reps, len(s)))
    mu = s[idx].sum(1) / n[idx].sum(1)
    a = (1 - level) / 2
    return float(np.quantile(mu, a)), float(np.quantile(mu, 1 - a)), float(mu.std(ddof=1))


def _dd(x: np.ndarray) -> float:
    eq = np.r_[0.0, np.cumsum(x)]
    return float((np.maximum.accumulate(eq) - eq).max())


def block(df: pl.DataFrame, days: float, cfg: AppConfig) -> dict[str, Any]:
    """The pre-registered metrics of one group of trades (default costs)."""
    from statistics import NormalDist

    i8, rc = cfg.iteration8, cfg.research
    n = df.height
    if n == 0:
        return {"n": 0, "per_month": 0.0}
    x = df.sort("entry_ts")
    r = x["net_r_default"].to_numpy()
    lo, hi, se = boot_mean(x, i8.bootstrap_reps, rc.seed, rc.ci_level)
    z = NormalDist().inv_cdf
    mde = (z(1 - (1 - rc.ci_level) / 2) + z(rc.power)) * se if np.isfinite(se) else float("nan")
    return {
        "n": n,
        "win": float((r > 0).mean()),
        "be": float(np.mean((x["exit_kind"] == "tp1+be").to_numpy())),
        "mean": float(r.mean()),
        "median": float(np.median(r)),
        "bps": float(np.mean(x["bps_default"].to_numpy())),
        "lo": lo,
        "hi": hi,
        "se": se,
        "mde": mde,
        "dd": _dd(r),
        "per_month": n / (days / 30.4375),
        "stop_bps": float(np.mean((x["r_unit"] / x["entry"] * 1e4).to_numpy())),
        "cost_bps": float(np.mean((x["rt_cost"] / x["entry"] * 1e4).to_numpy())),
    }


def _row(name: str, b: dict[str, Any]) -> str:
    if not b["n"]:
        return f"| {name} | 0 | – | – | – | – | – | – | – | 0.0 | – | – |"
    fin = bool(np.isfinite(b["lo"]) and np.isfinite(b["hi"]))
    ci = f"[{b['lo']:+.3f}, {b['hi']:+.3f}]" if fin else "– (n < 2)"
    mde = f"{b['mde']:.3f}" if np.isfinite(b["mde"]) else "–"
    return (
        f"| {name} | {b['n']} | {b['win']:.1%} | {b['be']:.1%} | {b['mean']:+.3f} | "
        f"{b['median']:+.3f} | {b['bps']:+.1f} | {ci} | "
        f"{b['dd']:.1f} | {b['per_month']:.1f} | {b['stop_bps']:.0f} / {b['cost_bps']:.1f} | "
        f"{mde} |"
    )


HEAD = (
    "| group | N | win | BE exits | mean R | median R | mean bps | 90 % CI mean R | max DD R | "
    "trades / month | stop / RT cost bps | MDE R |\n|---|---|---|---|---|---|---|---|---|---|---|---|"
)


def verdict(a: dict[str, Any], cfg: AppConfig) -> tuple[str, str]:
    i8 = cfg.iteration8
    if a["n"] < i8.min_trades_a:
        return (
            "INCONCLUSIVE",
            f"{a['n']} pooled trades in A < {i8.min_trades_a} (no tuning allowed)",
        )
    if not a["mean"] > 0:
        return "KILL", f"mean net R in A {a['mean']:+.3f} ≤ 0"
    if a["lo"] < i8.kill_ci_lower_r:
        return "KILL", f"90 % CI lower bound in A {a['lo']:+.3f} R < {i8.kill_ci_lower_r:+.1f} R"
    return "CANDIDATE", (
        f"mean {a['mean']:+.3f} R > 0 and CI lower bound {a['lo']:+.3f} ≥ {i8.kill_ci_lower_r:+.1f} R"
    )


def report(
    tr_raw: pl.DataFrame, meta: dict[str, Any], cfg: AppConfig
) -> tuple[str, dict[str, Any]]:
    from flowlevels.research.iter4 import _sens
    from flowlevels.research.report import apply_costs
    from flowlevels.strategies import method8 as m8

    i8 = cfg.iteration8
    wins = windows(cfg)
    days = {w: (e - s) / DAY_MS for w, (s, e) in wins.items()}
    days["A+B"] = days["A"] + days["B"]
    L: list[str] = []
    out: dict[str, Any] = {"n_configs": len(i8.configs),
                           "cumulative_configs": i8.prior_configs + len(i8.configs)}  # fmt: skip
    # funnel
    L += ["## Funnel — candidates surviving each rule (pooled over the six symbols)", "",
          "A candidate is a closed 15m candle × direction. Rules in the pre-registered order; a "
          "rule a diagnostic does not use passes everything through (shown in italics).", ""]  # fmt: skip
    stages = m8.STAGES
    L += ["| config | window | " + " | ".join(stages) + " |", "|---|---|" + "---|" * len(stages)]
    funnel: dict[str, Any] = {}
    for sp in m8.specs(cfg):
        for w in ("A", "B"):
            tot = {st: sum(mt["funnel"][sp.name][st] for k, mt in meta.items() if k.startswith(w))
                   for st in stages}  # fmt: skip
            funnel[f"{sp.key} {w}"] = tot
            cells = []
            for st in stages:
                skip = (st == "premium" and not sp.premium) or (
                    st == "orderflow" and not sp.orderflow
                )
                cells.append(f"*{tot[st]:,}*" if skip else f"{tot[st]:,}")
            L.append(f"| `{sp.key}` | {w} | " + " | ".join(cells) + " |")
    L += ["", "Primary funnel per symbol (A + B):", "",
          "| symbol | " + " | ".join(stages) + " |", "|---|" + "---|" * len(stages)]  # fmt: skip
    for s in i8.symbols:
        tot = {
            st: sum(meta[f"{w} {s}"]["funnel"]["primary"][st] for w in ("A", "B")) for st in stages
        }
        L.append(f"| {s} | " + " | ".join(f"{tot[st]:,}" for st in stages) + " |")
    L.append("")
    out["funnel"] = funnel
    if tr_raw.height == 0:
        L.append("**No trades in any configuration.**")
        out.update(verdict="INCONCLUSIVE", reason="0 pooled trades in A")
        return "\n".join(L) + "\n", out
    tr = apply_costs(tr_raw, cfg, only=tuple(cfg.plan.sensitivities))
    # verdict first
    prim = tr.filter(pl.col("config") == "P8|primary")
    a = block(prim.filter(pl.col("window") == "A"), days["A"], cfg)
    v, why = (
        verdict(a, cfg) if a["n"] else ("INCONCLUSIVE", f"0 pooled trades in A < {i8.min_trades_a}")
    )
    out.update(verdict=v, reason=why)
    L += [f"## Verdict (pre-registered, `P8|primary`, window A pooled): **{v}** — {why}.", ""]
    if v == "CANDIDATE":
        L += ["No hold-out run; the decision is taken at the 30-trade paper review.", ""]
    # stats per config
    for sp in m8.specs(cfg):
        x = tr.filter(pl.col("config") == sp.key)
        tag = "" if sp.name == "primary" else " (diagnostic, cannot be promoted)"
        L += [f"## `{sp.key}`{tag}", "", HEAD]
        stats: dict[str, Any] = {}
        for w in ("A", "B", "A+B"):
            xw = x if w == "A+B" else x.filter(pl.col("window") == w)
            stats[w] = block(xw, days[w], cfg)
            L.append(_row(f"pooled {w}", stats[w]))
        for s in i8.symbols:
            for w in ("A", "B"):
                xs = x.filter((pl.col("symbol") == s) & (pl.col("window") == w))
                L.append(_row(f"{s} {w}", block(xs, days[w], cfg)))
        out[sp.key] = stats
        L.append("")
        if sp.name == "primary" and x.height:
            L += ["Cost sensitivity (mean net R; identical trades):", ""] + _sens(x, cfg) + [""]
            ek = dict(x.group_by("exit_kind").len().sort("exit_kind").iter_rows())
            tk = dict(x.group_by("tp1_kind").len().sort("tp1_kind").iter_rows())
            pk = dict(x.group_by("pattern").len().sort("pattern").iter_rows())
            dk = dict(x.group_by("direction").len().sort("direction").iter_rows())
            pois = (
                x.select(pl.col("pois").str.split(";").list.eval(pl.element().str.split(":").list.first()))
                .explode("pois")["pois"].value_counts().sort("count", descending=True)
            )  # fmt: skip
            L += [
                f"Exits {ek}; TP1 kinds {tk}; orderflow confirmation {pk} (div = CVD divergence, "
                f"abs = absorption); direction {{-1: short, 1: long}} {dk}; POI kinds "
                + ", ".join(f"{p} {n}" for p, n in pois.iter_rows())
                + f"; median TP1 {float(x['tp1_r'].median()):.2f} R; closed at a window end: "  # type: ignore[arg-type]
                f"{int(x['window_end_close'].sum())}.",
                "",
            ]
    L += [f"**Cumulative configurations tried in the in-sample windows: {i8.prior_configs} + "
          f"{len(i8.configs)} = {i8.prior_configs + len(i8.configs)}.** Hold-out runs: 0.", ""]  # fmt: skip
    return "\n".join(L) + "\n", out


# --------------------------------------------------------------------------- charts


def chart_trade8(t: dict[str, Any], m: pl.DataFrame, path: Path, title: str) -> None:
    """5m chart of one ITERATION-8 trade with every rule element."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from flowlevels.research.iter5 import (
        C_DEMA,
        C_EMA,
        C_ENTRY,
        C_HI,
        C_POI,
        C_STOP,
        C_SWING,
        C_TGT,
        GRID,
        INK,
        INK2,
        _utc,
    )  # fmt: skip
    from flowlevels.strategies import method4 as m4

    step = 5 * MIN
    a = int(t["swing_ts"]) - 2 * m4.H1
    b = int(t["exit_ts"]) + 2 * m4.H1
    bb = m4.make_bars(m.filter((pl.col("minute_ts") >= a) & (pl.col("minute_ts") < b)), step)
    fig, ax = plt.subplots(figsize=(12, 5.8), dpi=110)
    x = (bb.ts - bb.ts[0]) / step

    def xp(ts: int) -> float:
        return float((ts - bb.ts[0]) / step)

    for xi, o, h, lo, c in zip(x, bb.o, bb.h, bb.l, bb.c, strict=True):
        ax.vlines(xi, lo, h, color=INK2, lw=0.6, zorder=2)
        ax.bar(xi, abs(c - o) or (h - lo) * 0.02, bottom=min(o, c), width=0.7,
               color="white" if c >= o else INK2, edgecolor=INK2, lw=0.6, zorder=3)  # fmt: skip
    d = int(t["direction"])
    sfp0 = int(t["a_ts"])
    ax.axvspan(xp(sfp0) - 0.5, xp(sfp0 + 15 * MIN) - 0.5, color=C_HI, alpha=0.30, zorder=1)
    ax.annotate("SFP 15m", (xp(sfp0), float(t["extreme"])), xytext=(0, 8 if d < 0 else -14),
                textcoords="offset points", fontsize=8, color=INK)  # fmt: skip
    mss = int(t["b_ts"])
    mtf = f"{int(t.get('mss_step') or step) // MIN}m"  # 5m (D-055) / 15m (P8|v2, D-062)
    mw = (int(t.get("mss_step") or step) // step) / 2 - 0.05
    ax.axvspan(xp(mss) - 0.45, xp(mss) + 2 * mw - 0.45, color=C_SWING, alpha=0.25, zorder=1)
    ax.annotate(f"MSS {mtf}", (xp(mss), float(t["mss_level"])), xytext=(4, -12 if d < 0 else 8),
                textcoords="offset points", fontsize=8, color=INK)  # fmt: skip
    x_end = float(x[-1]) + 0.5
    xe = xp(int(t["entry_ts"]))
    lines = [(t["entry"], C_ENTRY, "entry", "-", xe), (t["stop"], C_STOP, "stop", "-", xe),
             (t["tp1"], C_TGT, f"TP1 ({t['tp1_kind']})", "-", xe),
             (t["be_px"], INK2, "BE + costs", ":", xe),
             (t["swing"], C_SWING, "15m swing (swept)", ":", xp(int(t["swing_ts"]))),
             (t["mss_level"], C_SWING, f"{mtf} MSS level", "--", xp(sfp0)),
             (t["rng_hi"], C_EMA, "1H range high", "-.", 0.0),
             (t["rng_lo"], C_EMA, "1H range low", "-.", 0.0),
             ((t["rng_hi"] + t["rng_lo"]) / 2, C_DEMA, "range 50 %", ":", 0.0)]  # fmt: skip
    if np.isfinite(t["tp2"]):
        lines.append((t["tp2"], C_TGT, "TP2 (runner)", "--", xe))
    ylo, yhi = float(bb.l.min()), float(bb.h.max())
    pad = (yhi - ylo) * 0.15
    for y, col, lab, ls, x0 in lines:
        if not np.isfinite(y) or not (ylo - pad <= y <= yhi + pad):
            continue
        ax.hlines(y, x0, x_end, colors=col, lw=1.4 if ls == "-" else 1.0, linestyles=ls, zorder=4)  # type: ignore[arg-type]
        ax.text(x_end + 0.5, y, f"{lab} {y:,.6g}", va="center", fontsize=7.5, color=INK)
    poi_txt = []
    for p in str(t["pois"]).split(";"):
        kind, rest = p.split(":")
        near, far = (float(v) for v in rest.split("/"))
        if near == far:
            ax.hlines(near, 0, x_end, colors=C_POI, lw=1.2, linestyles="--", zorder=4)
        else:
            ax.axhspan(min(near, far), max(near, far), color=C_POI, alpha=0.15, zorder=0)
        poi_txt.append(f"{kind} {near:,.6g}" + ("" if near == far else f"–{far:,.6g}"))
    ax.text(0.01, 0.02, "POI (orange): " + "; ".join(poi_txt) + f"; orderflow: {t['pattern']}",
            transform=ax.transAxes, fontsize=8, color=INK, va="bottom",
            bbox={"facecolor": "white", "alpha": 0.8, "lw": 0})  # fmt: skip
    for xts, xpx, lab in ((t["x1_ts"], t["x1_px"], "exit 1"), (t["x2_ts"], t["x2_px"], "exit 2")):
        xx = xp(int(xts) // step * step)
        ax.plot(xx, xpx, marker="X", ms=8, color=INK, zorder=6)
        ax.annotate(
            lab, (xx, xpx), xytext=(6, 4), textcoords="offset points", fontsize=8, color=INK
        )
    ax.axvline(xe - 0.5, color=C_ENTRY, lw=0.8, alpha=0.6)
    every = max(len(x) // 10, 1)
    ticks = np.arange(0, len(x), every)
    ax.set_xticks(ticks)
    ax.set_xticklabels([_utc(int(bb.ts[i])) for i in ticks], fontsize=8, color=INK2)
    ax.tick_params(axis="y", labelsize=8, colors=INK2)
    ax.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for sp in ax.spines.values():
        sp.set_color(GRID)
    ax.set_xlim(-1, x_end + 14)
    ax.set_ylim(ylo - pad, yhi + pad)
    bias_txt = (
        "bias daily only" if t.get("trigger") == "SFP2" else f"bias 4H EMA50 {t['ema4']:,.6g}"
    )
    ax.set_title(f"{title}\n5m candles; yellow = SFP candle, violet = MSS candle; {bias_txt}, "
                 f"daily close {t['close_d']:,.6g} vs daily EMA50 {t['emad']:,.6g}",
                 fontsize=9, color=INK, loc="left")  # fmt: skip
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def example_charts(tr: pl.DataFrame, cfg: AppConfig, data_dir: Path, out_dir: Path,
                   key: str = "P8|primary", rel: str = "iter8") -> str:  # fmt: skip
    """5 best and 5 worst trades of config `key` (net R, A + B); images linked from
    docs/research as ../screens/<rel>/."""
    from flowlevels.research.iter5 import _utc

    x = tr.filter(pl.col("config") == key).sort("net_r_default", "entry_ts")
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("trade-*.png"):
        old.unlink()
    n = x.height
    if n == 0:
        return "No primary trades to show.\n"
    picks = [("best", n - 1 - i) for i in range(min(5, n))]
    picks += [("worst", i) for i in range(min(5, n)) if i not in {p for _, p in picks}]
    cache: dict[tuple[str, str], pl.DataFrame] = {}
    L = []
    for k, (kind, i) in enumerate(picks, 1):
        t = x.row(i, named=True)
        ck = (t["window"], t["symbol"])
        if ck not in cache:
            cache[ck] = load_window8(
                data_dir / "klines", data_dir / "klines_taker", t["symbol"], cfg, t["window"]
            )
        side = "LONG" if t["direction"] > 0 else "SHORT"
        title = (f"#{k} {kind}: {t['symbol']} {side} {_utc(t['entry_ts'], '%Y-%m-%d %H:%M')} UTC, "
                 f"window {t['window']}, {key}, net {t['net_r_default']:+.2f} R")  # fmt: skip
        fn = f"trade-{k:02d}-{kind}.png"
        chart_trade8(t, cache[ck], out_dir / fn, title)
        tp2 = (
            f", runner target {t['tp2']:,.6g}"
            if np.isfinite(t["tp2"])
            else ", runner: 24 h time stop"
        )
        L += [
            f"### {k}. {kind} — {t['symbol']} {side}, entry {_utc(t['entry_ts'], '%Y-%m-%d %H:%M')} UTC (window {t['window']})",
            "",
            f"![trade {k}](../screens/{rel}/{fn})",
            "",
            f"- POI(s): `{t['pois']}`; 1H dealing range {t['rng_lo']:,.6g} – {t['rng_hi']:,.6g}",
            f"- SFP 15m candle {_utc(t['a_ts'])}: extreme {t['extreme']:,.6g} beyond the 15m swing {t['swing']:,.6g} "
            f"({_utc(t['swing_ts'])}); orderflow `{t['pattern']}`; {int(t.get('mss_step') or 300_000) // MIN}m MSS close {_utc(t['entry_ts'])} beyond {t['mss_level']:,.6g}"
            + (
                f"; swept `{t['sfp_refs']}`, delta since the sweep {t['delta_sum']:+,.4g}"
                if t.get("sfp_refs") is not None
                else ""
            ),
            f"- entry {t['entry']:,.6g}; stop {t['stop']:,.6g} ({t['r_unit'] / t['entry'] * 1e4:.0f} bps, round trip "
            f"{t['rt_cost'] / t['entry'] * 1e4:.1f} bps); TP1 {t['tp1']:,.6g} ({t['tp1_kind']}, {t['tp1_r']:.2f} R){tp2}",
            f"- exit 1 {t['x1_px']:,.6g} at {_utc(t['x1_ts'])}, exit 2 {t['x2_px']:,.6g} at {_utc(t['x2_ts'])} "
            f"({t['exit_kind']}); gross {t['gross_r']:+.2f} R, net {t['net_r_default']:+.2f} R ({t['bps_default']:+.1f} bps)",
            "",
        ]
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- P8|v2 (D-062)


def v2_trades(
    cfg: AppConfig, data_dir: Path, v3: bool = False
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """P8|v2 (paper variant f) or P8|v3 (research, D-064) on A and B, six symbols; same data
    path as `iter8_trades`."""
    from flowlevels.strategies import method8 as m8

    kroot, troot = data_dir / "klines", data_dir / "klines_taker"
    rows: list[dict[str, Any]] = []
    meta: dict[str, Any] = {}
    for w, (start, end) in windows(cfg).items():
        for s in cfg.iteration8.symbols:
            m = load_window8(kroot, troot, s, cfg, w)
            assert int(m["minute_ts"][-1]) < end
            r, mt = m8.run_symbol(m, start, end, cfg, s, [m8.SPEC_V3 if v3 else m8.SPEC_V2])
            for x in r:
                x["window"] = w
            rows += r
            meta[f"{w} {s}"] = mt
    df = pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()
    return df, meta


def top_dependence(x: pl.DataFrame, k: int = 3) -> dict[str, Any]:
    """Mean net R with and without the k best trades, and the k best trades' share of the
    total net R."""
    r = np.sort(x["net_r_default"].to_numpy())[::-1]
    if len(r) <= k:
        return {"n": len(r), "mean": float(r.mean()) if len(r) else float("nan"),
                "mean_wo": float("nan"), "top_sum": float(r.sum()), "total": float(r.sum())}  # fmt: skip
    return {"n": len(r), "mean": float(r.mean()), "mean_wo": float(r[k:].mean()),
            "top_sum": float(r[:k].sum()), "total": float(r.sum())}  # fmt: skip


def decision_v3(a: dict[str, Any], cfg: AppConfig) -> tuple[str, str]:
    """D-064: add P8|v3 to paper as variant g only if window A pooled has N >= 30, mean net
    R > 0 and the 90 % CI lower bound > -0.1 R; otherwise KILL."""
    v3 = cfg.iteration8v3
    if a["n"] < v3.min_trades_a:
        return "KILL", f"{a['n']} pooled trades in A < {v3.min_trades_a}"
    if not a["mean"] > 0:
        return "KILL", f"mean net R in A {a['mean']:+.3f} ≤ 0"
    if not a["lo"] > v3.min_ci_lower_r:
        return "KILL", f"90 % CI lower bound in A {a['lo']:+.3f} R ≤ {v3.min_ci_lower_r:+.1f} R"
    return "ADD TO PAPER (g — Profesor v3)", (
        f"N {a['n']} ≥ {v3.min_trades_a}, mean {a['mean']:+.3f} R > 0, CI lower bound "
        f"{a['lo']:+.3f} > {v3.min_ci_lower_r:+.1f} R"
    )


def report_v2(
    tr_raw: pl.DataFrame, meta: dict[str, Any], cfg: AppConfig, v3: bool = False
) -> tuple[str, dict[str, Any]]:
    """ITER-8 report format + top-3 dependence for P8|v2 (informational, D-062) or P8|v3
    (with the pre-registered paper decision, D-064)."""
    from flowlevels.research.iter4 import _sens
    from flowlevels.research.report import apply_costs
    from flowlevels.strategies import method8 as m8

    i8 = cfg.iteration8
    sp = m8.SPEC_V3 if v3 else m8.SPEC_V2
    key, name = sp.key, sp.name
    prior = cfg.iteration8v3.prior_configs if v3 else cfg.iteration8v2.prior_configs
    wins = windows(cfg)
    days = {w: (e - s) / DAY_MS for w, (s, e) in wins.items()}
    days["A+B"] = days["A"] + days["B"]
    out: dict[str, Any] = {"cumulative_configs": prior + 1}
    L = ["## Funnel — candidates surviving each rule (pooled over the six symbols)", "",
         "A candidate is a closed 15m candle × direction; rules in the pre-registered order "
         "(bias = daily only; POI and SFP include the liquidity levels; orderflow = perp delta "
         "or D-055 divergence / absorption; mss = 15m MSS within 90 min"
         + ("; v3: sfp = second sweep of a London high / low or VAH / VAL swept before, mss = "
            "close beyond the internal 15m swing between the two sweeps" if v3 else "")
         + ").", ""]  # fmt: skip
    stages = m8.STAGES
    L += ["| window | " + " | ".join(stages) + " |", "|---|" + "---|" * len(stages)]
    funnel: dict[str, Any] = {}
    for w in ("A", "B"):
        tot = {st: sum(mt["funnel"][name][st] for k, mt in meta.items() if k.startswith(w))
               for st in stages}  # fmt: skip
        funnel[w] = tot
        L.append(f"| {w} | " + " | ".join(f"{tot[st]:,}" for st in stages) + " |")
    L += ["", "Per symbol (A + B):", "", "| symbol | " + " | ".join(stages) + " |",
          "|---|" + "---|" * len(stages)]  # fmt: skip
    for s in i8.symbols:
        tot = {st: sum(meta[f"{w} {s}"]["funnel"][name][st] for w in ("A", "B")) for st in stages}
        L.append(f"| {s} | " + " | ".join(f"{tot[st]:,}" for st in stages) + " |")
    L.append("")
    out["funnel"] = funnel
    if tr_raw.height == 0:
        if v3:
            out.update(decision="KILL", reason="0 pooled trades in A")
            L += ["## Decision (pre-registered, D-064): **KILL** — 0 pooled trades in A.", ""]
        L.append("**No trades.**")
        return "\n".join(L) + "\n", out
    tr = apply_costs(tr_raw, cfg, only=tuple(cfg.plan.sensitivities))
    a = block(tr.filter(pl.col("window") == "A"), days["A"], cfg)
    if v3:
        v, why = decision_v3(a, cfg)
        out.update(decision=v, reason=why)
        L += [f"## Decision (pre-registered, D-064, `{key}`, window A pooled): **{v}** — {why}.",
              "", HEAD]  # fmt: skip
    else:
        v, why = verdict(a, cfg) if a["n"] else ("INCONCLUSIVE", "0 pooled trades in A")
        out.update(reference_verdict=v, reason=why)
        L += [f"## Reference only — D-055 verdict thresholds applied to `{key}`, window A pooled: "
              f"**{v}** — {why}.", "",
              "Informational (D-062): f runs in paper regardless; nothing is tuned or promoted "
              "from this table.", "", HEAD]  # fmt: skip
    stats: dict[str, Any] = {}
    for w in ("A", "B", "A+B"):
        xw = tr if w == "A+B" else tr.filter(pl.col("window") == w)
        stats[w] = block(xw, days[w], cfg)
        L.append(_row(f"pooled {w}", stats[w]))
    for s in i8.symbols:
        for w in ("A", "B"):
            xs = tr.filter((pl.col("symbol") == s) & (pl.col("window") == w))
            L.append(_row(f"{s} {w}", block(xs, days[w], cfg)))
    out["stats"] = stats
    L += ["", "### Top-3 dependence (net R, default costs)", "",
          "| group | N | mean R | mean R without the 3 best | 3 best: sum R | all trades: sum R |",
          "|---|---|---|---|---|---|"]  # fmt: skip
    dep: dict[str, Any] = {}
    for w in ("A", "B", "A+B"):
        xw = tr if w == "A+B" else tr.filter(pl.col("window") == w)
        t3 = top_dependence(xw) if xw.height else None
        dep[w] = t3
        if t3 is None:
            L.append(f"| pooled {w} | 0 | – | – | – | – |")
            continue
        wo = f"{t3['mean_wo']:+.3f}" if np.isfinite(t3["mean_wo"]) else "– (N ≤ 3)"
        L.append(f"| pooled {w} | {t3['n']} | {t3['mean']:+.3f} | {wo} | {t3['top_sum']:+.2f} | "
                 f"{t3['total']:+.2f} |")  # fmt: skip
    out["top3"] = dep
    L += ["", "Cost sensitivity (mean net R; identical trades):", ""] + _sens(tr, cfg) + [""]
    ek = dict(tr.group_by("exit_kind").len().sort("exit_kind").iter_rows())
    tk = dict(tr.group_by("tp1_kind").len().sort("tp1_kind").iter_rows())
    pk = dict(tr.group_by("pattern").len().sort("pattern").iter_rows())
    dk = dict(tr.group_by("direction").len().sort("direction").iter_rows())

    def kinds(col: str, sep: str) -> str:
        vc = (
            tr.select(pl.col(col).str.split(";").list.eval(pl.element().str.split(sep).list.first()))
            .explode(col)[col].value_counts().sort("count", descending=True)
        )  # fmt: skip
        return ", ".join(f"{p} {n}" for p, n in vc.iter_rows())

    L += [
        f"Exits {ek}; TP1 kinds {tk}; orderflow confirmation {pk} (div = CVD divergence, abs = "
        f"absorption, delta = perp delta since the sweep); direction {{-1: short, 1: long}} {dk}; "
        f"SFP references swept: {kinds('sfp_refs', ':')}; POI kinds: {kinds('pois', ':')}; "
        f"median TP1 {float(tr['tp1_r'].median()):.2f} R; closed at a window end: "  # type: ignore[arg-type]
        f"{int(tr['window_end_close'].sum())}.",
        "",
        f"**Cumulative configurations tried in the in-sample windows: {prior} + 1 = "
        f"{prior + 1}.** Hold-out runs: 0.",
        "",
    ]
    return "\n".join(L) + "\n", out
