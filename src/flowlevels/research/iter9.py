"""Variant g "Profesor 1m" = `P9|g` (DECISIONS D-068): informational backtest on windows A and B
(BTCUSDT only) in the ITER-8 report format, plus the limit fill rate and the cost in R, and the
1m trade chart used by the paper engine and the report. Never touches the hold-out; nothing here
gates paper (g runs regardless, owner decision)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.research.iter8 import HEAD, _row, block, load_window8, top_dependence
from flowlevels.research.plan import windows
from flowlevels.research.report import apply_costs, cost_scenarios
from flowlevels.strategies import method9 as m9

MIN = 60_000
DAY = 86_400_000


def g_trades(cfg: AppConfig, data_dir: Path) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Trades and the funnel / signal outcomes of `P9|g` on A and B (iteration9.symbols)."""
    rows: list[dict[str, Any]] = []
    meta: dict[str, Any] = {"funnel": {}, "outcomes": {}, "taker_null_pct": {}}
    for w in ("A", "B"):
        start, end = windows(cfg)[w]
        for s in cfg.iteration9.symbols:
            m = load_window8(data_dir / "klines", data_dir / "klines_taker", s, cfg, w)
            inside = m.filter(pl.col("minute_ts") >= start)
            meta["taker_null_pct"][f"{s} {w}"] = float(
                inside["taker_buy_volume"].null_count() / max(inside.height, 1)
            )
            tr, info = m9.run_symbol(m, start, end, cfg, s)
            for r in tr:
                r["window"] = w
            rows += tr
            meta["funnel"][f"{s} {w}"] = info["funnel"]
            oc: dict[str, int] = {}
            for x in info["signals"]:
                oc[x["outcome"]] = oc.get(x["outcome"], 0) + 1
            meta["outcomes"][f"{s} {w}"] = oc
    return pl.DataFrame(rows, infer_schema_length=None), meta


def _fill_rate(oc: dict[str, int]) -> tuple[int, int, float]:
    """(placed orders, filled, fill rate): an order is placed at every shift with a target
    unless another order is live (`order_live`, never placed); filled = taken + blocked at the
    fill (filters, daily limit). Same definition as the dashboard (paper.calls.PLACED_EXCLUDE)."""
    from flowlevels.paper.calls import PLACED_EXCLUDE

    placed = sum(v for k, v in oc.items() if k not in PLACED_EXCLUDE)
    filled = placed - oc.get("not_filled", 0)
    return placed, filled, filled / placed if placed else float("nan")


def report(
    tr_raw: pl.DataFrame, meta: dict[str, Any], cfg: AppConfig
) -> tuple[str, dict[str, Any]]:
    stages = list(m9.STAGES)
    L = ["## Funnel — 1m sweeps surviving each rule (BTCUSDT)", "",
         "A sweep = the first 1m minute trading beyond an intact 1m fractal 3/3 swing (≤ 60 min "
         "old); rules in the pre-registered top-down order (R3 daily bias → R4 session profile → "
         "R5 zone at VAH / VAL → R6 inside → R7 shift and CVD divergence → R10 target ≥ 3 R → R8 "
         "order (not while another order is live) → R8 limit fill → R1 filters → daily limit). Every sweep is evaluated on its own; the resulting orders are taken in placement order and one placed while another order is live is skipped (`order_live`).",
         "", "| window | " + " | ".join(stages) + " |", "|---|" + "---|" * len(stages)]  # fmt: skip
    for k, f in meta["funnel"].items():
        L.append(f"| {k} | " + " | ".join(f"{f.get(s, 0):,}" for s in stages) + " |")
    L += ["", "Order outcomes (one row per placed order or setup without a target):", "",
          "| window | " + " | ".join(sorted({o for v in meta["outcomes"].values() for o in v}))
          + " | placed | filled | fill rate |"]  # fmt: skip
    keys = sorted({o for v in meta["outcomes"].values() for o in v})
    L.append("|---|" + "---|" * (len(keys) + 3))
    fills: dict[str, Any] = {}
    for k, oc in meta["outcomes"].items():
        placed, filled, rate = _fill_rate(oc)
        fills[k] = {"placed": placed, "filled": filled, "rate": rate}
        rt = f"{rate:.1%}" if np.isfinite(rate) else "–"
        L.append(f"| {k} | " + " | ".join(str(oc.get(o, 0)) for o in keys)
                 + f" | {placed} | {filled} | {rt} |")  # fmt: skip
    L += ["", "Taker-buy (delta) coverage inside the windows: "
          + ", ".join(f"{k} {100 * (1 - v):.1f} %" for k, v in meta["taker_null_pct"].items())
          + " (unknown delta never confirms the divergence).", ""]  # fmt: skip
    summary: dict[str, Any] = {"fills": fills}
    if tr_raw.height == 0:
        L += ["## Results: 0 trades in A and B.", ""]
        return "\n".join(L) + "\n", summary
    tr = apply_costs(tr_raw, cfg)
    tr = tr.with_columns((pl.col("gross_r") - pl.col("net_r_default")).alias("cost_r"))
    days = {w: (b - a) / DAY for w, (a, b) in windows(cfg).items()}
    L += ["## Results (default costs: maker limit entry, maker TP legs, taker + 1 bucket on "
          "stop / BE / time exits) — informational only, no verdict, g runs in paper regardless",
          "", HEAD]  # fmt: skip
    blocks: dict[str, Any] = {}
    for name, x, dd in (("A", tr.filter(pl.col("window") == "A"), days["A"]),
                        ("B", tr.filter(pl.col("window") == "B"), days["B"]),
                        ("A+B", tr, days["A"] + days["B"])):  # fmt: skip
        b = block(x, dd, cfg)
        blocks[name] = b
        L.append(_row(f"BTCUSDT {name}", b))
    L += ["", "Cost in R per trade (gross R − net R, default costs) and exits:", "",
          "| window | N | mean cost R | median cost R | mean gross R | mean net R | TP1 hit | "
          "exit kinds |", "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for name, x in (("A", tr.filter(pl.col("window") == "A")),
                    ("B", tr.filter(pl.col("window") == "B")), ("A+B", tr)):  # fmt: skip
        if not x.height:
            L.append(f"| {name} | 0 | – | – | – | – | – | – |")
            continue
        kinds = x.group_by("exit_kind").len().sort("exit_kind")
        ks = ", ".join(f"{k} {n}" for k, n in kinds.iter_rows())
        tp1 = float(x["exit_kind"].str.starts_with("tp1").mean())  # type: ignore[arg-type]
        cm, cmed = float(x["cost_r"].mean()), float(x["cost_r"].median())  # type: ignore[arg-type]
        gm, nm = float(x["gross_r"].mean()), float(x["net_r_default"].mean())  # type: ignore[arg-type]
        L.append(f"| {name} | {x.height} | {cm:.3f} | {cmed:.3f} | {gm:+.3f} | {nm:+.3f} | "
                 f"{tp1:.1%} | {ks} |")  # fmt: skip
        blocks[name]["cost_r"] = float(x["cost_r"].mean())  # type: ignore[arg-type]
    L += ["", "### Top-3 dependence (net R, default costs)", "",
          "| group | N | mean R | mean R without the 3 best | 3 best: sum R | all trades: sum R |",
          "|---|---|---|---|---|---|"]  # fmt: skip
    for name, x in (("A", tr.filter(pl.col("window") == "A")),
                    ("B", tr.filter(pl.col("window") == "B")), ("A+B", tr)):  # fmt: skip
        if x.height:
            t3 = top_dependence(x)
            L.append(f"| {name} | {x.height} | {t3['mean']:+.3f} | {t3['mean_wo']:+.3f} | "
                     f"{t3['top_sum']:+.2f} | {t3['total']:+.2f} |")  # fmt: skip
    L += ["", "Cost sensitivity (mean net R; identical trades; g's entry is always a maker "
          "limit, so `maker_entry` equals `default`):", "",
          "| scenario | A | B | A+B | A+B bps |", "|---|---|---|---|---|"]  # fmt: skip
    for sc in cost_scenarios(cfg):
        col = f"net_r_{sc}"
        a = tr.filter(pl.col("window") == "A")[col].mean()
        bb = tr.filter(pl.col("window") == "B")[col].mean()
        fa = f"{float(a):+.3f}" if a is not None else "–"  # type: ignore[arg-type]
        fb = f"{float(bb):+.3f}" if bb is not None else "–"  # type: ignore[arg-type]
        tot, bps = float(tr[col].mean()), float(tr[f"bps_{sc}"].mean())  # type: ignore[arg-type]
        L.append(f"| {sc} | {fa} | {fb} | {tot:+.3f} | {bps:+.1f} |")
    summary["blocks"] = blocks
    return "\n".join(L) + "\n", summary


# --------------------------------------------------------------------------- 1m chart


def chart_trade9(t: dict[str, Any], m: pl.DataFrame, path: Path, title: str) -> None:
    """1m chart of one g trade: the swept swing, the sweep, the shift and its level (the limit),
    entry / stop / TP1 / TP2 / BE, the session VAH / POC / VAL and the POI(s)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from flowlevels import chartstyle as cs
    from flowlevels.research.iter5 import (
        BOX,
        C_ENTRY,
        C_HI,
        C_POI,
        C_RNG,
        C_STOP,
        C_SWING,
        C_TGT,
        GRID,
        INK,
        INK2,
        _utc,
        candles,
    )  # fmt: skip
    from flowlevels.strategies import method4 as m4

    a = int(t["swing_ts"]) - 30 * MIN
    end = int(t.get("exit_ts") or t["entry_ts"])
    b = min(end + 30 * MIN, int(t["entry_ts"]) + 10 * m4.H1)
    bb = m4.make_bars(m.filter((pl.col("minute_ts") >= a) & (pl.col("minute_ts") < b)), MIN)
    fig, ax = plt.subplots(figsize=(12, 5.8), dpi=110)
    x = (bb.ts - bb.ts[0]) / MIN

    def xp(ts: int) -> float:
        return float((ts - bb.ts[0]) / MIN)

    cs.dark_axes(fig, ax)
    candles(ax, x, bb)
    d = int(t["direction"])
    sw0 = int(t["a_ts"])
    ax.axvspan(xp(sw0) - 0.5, xp(sw0) + 0.5, color=C_HI, alpha=0.35, zorder=1)
    ax.annotate("sweep 1m", (xp(sw0), float(t["extreme"])), xytext=(0, 8 if d < 0 else -14),
                textcoords="offset points", fontsize=8, color=INK)  # fmt: skip
    sh = int(t["b_ts"])
    ax.axvspan(xp(sh) - 0.5, xp(sh) + 0.5, color=C_SWING, alpha=0.30, zorder=1)
    ax.annotate("shift 1m", (xp(sh), float(t["mss_level"])), xytext=(4, -12 if d < 0 else 8),
                textcoords="offset points", fontsize=8, color=INK)  # fmt: skip
    x_end = float(x[-1]) + 0.5
    xe = xp(int(t["entry_ts"]))
    lines = [(t["entry"], C_ENTRY, "limit entry", "-", xp(int(t["order_ts"]))),
             (t["stop"], C_STOP, "stop", "-", xe),
             (t["tp1"], C_TGT, f"TP1 ({t['tp1_kind']})", "-", xe),
             (t["be_px"], INK2, "BE + costs", ":", xe),
             (t["swing"], C_SWING, "1m swing (swept)", ":", xp(int(t["swing_ts"]))),
             (t["vah"], C_RNG, "session VAH", "-.", 0.0), (t["poc"], C_RNG, "session POC", "--", 0.0),
             (t["val"], C_RNG, "session VAL", "-.", 0.0)]  # fmt: skip
    if np.isfinite(t["tp2"]):
        lines.append((t["tp2"], C_TGT, f"TP2 ({t['tp2_kind']})", "--", xe))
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
        ax.axhspan(min(near, far), max(near, far), color=C_POI, alpha=0.12, zorder=0)
        poi_txt.append(f"{kind} {min(near, far):,.6g}–{max(near, far):,.6g}")
    ax.text(0.01, 0.02, "POI at session VAH (orange): " + "; ".join(poi_txt[:4])
            + (f" (+{len(poi_txt) - 4})" if len(poi_txt) > 4 else "")
            + f"; profile {t['vp_shape']}-shape; Δ swing→sweep {t['delta_sum']:+,.0f}",
            transform=ax.transAxes, fontsize=8, color=INK, va="bottom", bbox=BOX)  # fmt: skip
    for xts, xpx, lab in ((t["x1_ts"], t["x1_px"], "exit 1"), (t["x2_ts"], t["x2_px"], "exit 2")):
        if xts is None or xpx is None:
            continue
        xx = xp(int(xts) // MIN * MIN)
        ax.plot(xx, xpx, marker="X", ms=8, color=INK, zorder=6)
        ax.annotate(
            lab, (xx, xpx), xytext=(6, 4), textcoords="offset points", fontsize=8, color=INK
        )
    ax.axvline(xe - 0.5, color=C_ENTRY, lw=0.8, alpha=0.6)
    every = max(len(x) // 10, 1)
    ticks = np.arange(0, len(x), every)
    ax.set_xticks(ticks)
    ax.set_xticklabels([_utc(int(bb.ts[i]), "%H:%M") for i in ticks], fontsize=8, color=INK2)
    ax.tick_params(axis="y", labelsize=8, colors=INK2)
    ax.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for sp in ax.spines.values():
        sp.set_color(GRID)
    ax.set_xlim(-1, x_end + 16)
    ax.set_ylim(ylo - pad, yhi + pad)
    ax.set_title(f"{title}\n1m candles; yellow = sweep minute, blue = structure-shift minute; "
                 "bias daily only", fontsize=9, color=INK, loc="left")  # fmt: skip
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def example_charts(tr: pl.DataFrame, cfg: AppConfig, data_dir: Path, out_dir: Path) -> str:
    """Up to 5 best and 5 worst g trades (net R), linked as ../screens/iter9/."""
    from flowlevels.research.iter5 import _utc

    x = tr.sort("net_r_default", "entry_ts")
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("trade-*.png"):
        old.unlink()
    n = x.height
    if n == 0:
        return "No trades to show.\n"
    picks = [("best", n - 1 - i) for i in range(min(5, n))]
    picks += [("worst", i) for i in range(min(5, n)) if i not in {p for _, p in picks}]
    cache: dict[str, pl.DataFrame] = {}
    L = []
    for k, (kind, i) in enumerate(picks, 1):
        t = x.row(i, named=True)
        if t["window"] not in cache:
            cache[t["window"]] = load_window8(data_dir / "klines", data_dir / "klines_taker",
                                              t["symbol"], cfg, t["window"])  # fmt: skip
        side = "LONG" if t["direction"] > 0 else "SHORT"
        title = (f"#{k} {kind}: {t['symbol']} {side} {_utc(t['entry_ts'], '%Y-%m-%d %H:%M')} UTC, "
                 f"window {t['window']}, P9|g, net {t['net_r_default']:+.2f} R")  # fmt: skip
        fn = f"trade-{k:02d}-{kind}.png"
        chart_trade9(t, cache[t["window"]], out_dir / fn, title)
        L += [
            f"### {k}. {kind} — {side}, fill {_utc(t['entry_ts'], '%Y-%m-%d %H:%M')} UTC (window {t['window']})",
            "",
            f"![trade {k}](../screens/iter9/{fn})",
            "",
            f"- session profile (from {_utc(t['vp_anchor'])}): VAH {t['vah']:,.6g}, POC {t['poc']:,.6g}, "
            f"VAL {t['val']:,.6g}, {t['vp_shape']}-shape; POI(s) `{t['pois']}`",
            f"- sweep {_utc(t['a_ts'])} of the 1m swing {t['swing']:,.6g} ({_utc(t['swing_ts'])}), extreme "
            f"{t['extreme']:,.6g}, Δ {t['delta_sum']:+,.0f}; shift close {_utc(t['b_ts'])} beyond {t['mss_level']:,.6g}",
            f"- limit {t['entry']:,.6g} placed {_utc(t['order_ts'])}, filled {_utc(t['entry_ts'])}; stop {t['stop']:,.6g} "
            f"({t['r_unit'] / t['entry'] * 1e4:.0f} bps); TP1 {t['tp1']:,.6g} ({t['tp1_kind']}, {t['tp1_r']:.2f} R)"
            + (f"; TP2 {t['tp2']:,.6g} ({t['tp2_kind']})" if np.isfinite(t["tp2"]) else ""),
            f"- exit 1 {t['x1_px']:,.6g} at {_utc(t['x1_ts'])}, exit 2 {t['x2_px']:,.6g} at {_utc(t['x2_ts'])} "
            f"({t['exit_kind']}); gross {t['gross_r']:+.2f} R, net {t['net_r_default']:+.2f} R "
            f"(cost {t['gross_r'] - t['net_r_default']:.2f} R)",
            "",
        ]
    return "\n".join(L) + "\n"
