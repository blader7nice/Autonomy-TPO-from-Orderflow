"""Phone-sized chart images for Telegram (presentation only).

They use the dashboard's dark theme and large type, and come in two kinds:
- **render_setup**: one 1080 x 1080 chart per setup. It shows the last ~48 h of 30m candles,
  zoomed so that the price axis fits only the candles, the POI zone, the entry, every
  variant's stop and the targets. Price labels sit at the right edge (moved apart if they
  would overlap). An EMA50 outside that range is not drawn as a line: it becomes an edge label
  with an arrow and its value, as on the dashboard.
- **render_equity**: the weekly equity mini-chart, cumulative net R per variant.

Everything is drawn from the same strategy `Context` the rules used (bars, EMA values at
closed bars), so the image shows what the rules saw.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from flowlevels import chartstyle as cs
from flowlevels.paper import notify
from flowlevels.paper.notify import ExitEvent, exit2, pair, poi_text, px, side
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method5 as m5

# dashboard tokens (web/static/theme.css, read by flowlevels.chartstyle)
BG = cs.BG
SURF = cs.SURFACE
SURF2 = cs.SURFACE2
BORDER = cs.BORDER
TEXT = cs.TEXT
TEXT2 = cs.TEXT2
MUTED = cs.MUTED
GREEN = cs.GREEN
RED = cs.RED
EMA4 = cs.EMA4
EMAD = cs.EMAD
VARIANT = {
    "a": "#9887ef",
    "b": "#22d3ee",
    "c": "#ec4899",
    "d": "#f1f5f9",
    "e": "#f59e0b",
    "f": "#bef264",
    "g": "#f9a8d4",  # D-068: light orchid, validated against a-f, chart and CVD colours
}
DPI = 100
M30, H1, H4, DAY = m4.M30, m4.H1, m4.H4, m4.DAY


def _pt(pixels: float) -> float:
    """Font size in points for a size in image pixels."""
    return pixels * 72 / DPI


def _plt() -> Any:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    return plt


def _when(ms: int) -> str:
    return notify.when(ms)  # display time zone (paper.display_timezone)


def _spread(ys: list[float], h: float, lo: float, hi: float) -> list[float]:
    """Pixel centres moved apart by at least h, kept inside [lo + h/2, hi - h/2]."""
    order = sorted(range(len(ys)), key=lambda i: -ys[i])
    v = [ys[i] for i in order]
    for k in range(len(v)):
        v[k] = min(v[k], hi - h / 2) if k == 0 else min(v[k], v[k - 1] - h)
    if v and v[-1] < lo + h / 2:
        v[-1] = lo + h / 2
        for k in range(len(v) - 2, -1, -1):
            v[k] = max(v[k], v[k + 1] + h)
    out = [0.0] * len(ys)
    for k, i in enumerate(order):
        out[i] = v[k]
    return out


def _steps(bars: m4.Bars, e: np.ndarray, step: int, t_lo: int, end: int) -> list[tuple[int, float]]:
    """(time, EMA value in force from then on): value at t_lo, then every closed bar."""
    ct = bars.ts + step
    closed = ct <= end
    out: list[tuple[int, float]] = []
    k0 = int(np.searchsorted(ct, t_lo, side="right")) - 1
    if k0 >= 0 and closed[k0] and np.isfinite(e[k0]):
        out.append((t_lo, float(e[k0])))
    sel = closed & (ct > t_lo) & np.isfinite(e)
    out += [(int(t), float(v)) for t, v in zip(ct[sel], e[sel], strict=True)]
    return out


def _letters(vs: list[str], every: list[str]) -> str:
    """'' if the value is shared by every variant of the setup, else 'a·b '."""
    return "" if sorted(vs) == sorted(every) else "·".join(sorted(vs)) + " "


def _merge(items: list[tuple[str, float]]) -> list[tuple[float, list[str]]]:
    by: dict[float, list[str]] = {}
    for v, y in items:
        by.setdefault(y, []).append(v)
    return sorted(by.items())


def render_setup(
    path: Path,
    ctx: m5.Context,
    trades: list[dict[str, Any]],
    events: list[ExitEvent] | None = None,
    hours: int = 48,
    step: int = M30,
) -> str:
    """One chart for one setup (all variants that entered on the same bar); `events` adds the
    exit markers. `step` = bar size (30m; 1m for variant g, D-068). Returns the PNG path."""
    plt = _plt()
    import polars as pl
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    trades = sorted(trades, key=lambda t: str(t["variant"]))
    t0 = trades[0]
    d = int(t0["direction"])
    every = [str(t["variant"]) for t in trades]
    entry_ts = int(t0["entry_ts"])
    # the chart ends at the message's moment, also when it was detected late (backfill):
    # entry -> the detection minute after the entry, exit -> the close of the exit bar
    until = entry_ts + 60_000 if not events else max(e.ts for e in events) // step * step + step
    end = min(int(ctx.end), until)
    lead = 8 * H1 if step >= M30 else max(entry_ts - int(t0.get("a_ts") or entry_ts) + 45 * 60_000,
                                          90 * 60_000)  # fmt: skip
    t_lo = min(end - hours * H1, entry_ts - lead) // step * step
    m = ctx.m.filter((pl.col("minute_ts") >= t_lo) & (pl.col("minute_ts") < end))
    b = m4.make_bars(m, step)
    ts, o, h, lo, c = b.ts, b.o, b.h, b.l, b.c
    n = len(ts)
    if n == 0:
        raise ValueError("no bars in the chart window")

    def xp(t: int) -> float:
        return float((t - int(ts[0])) / step - 0.5)

    fig = plt.figure(figsize=(10.8, 10.8), dpi=DPI, facecolor=BG)
    ax = fig.add_axes((0.105, 0.115, 0.66, 0.745), facecolor=BG)
    for s in ax.spines.values():
        s.set_visible(False)

    # ---- price range: candles, POI, entry, stops, targets (never the EMAs)
    pois = []
    for p in str(t0["pois"]).split(";"):
        _, rest = p.split(":")
        near, far = (float(v) for v in rest.split("/"))
        pois.append((min(near, far), max(near, far)))
    entries = _merge([(str(t["variant"]), float(t["entry"])) for t in trades])
    stops = _merge([(str(t["variant"]), float(t["stop"])) for t in trades])
    tp1s = _merge([(str(t["variant"]), float(t["tp1"])) for t in trades])
    tp2s = _merge(
        [
            (str(t["variant"]), float(t["tp2"]))
            for t in trades
            if exit2(t) != "trail" and t.get("tp2") is not None and np.isfinite(float(t["tp2"]))
        ]
    )
    ys = [float(lo.min()), float(h.max())] + [y for pq in pois for y in pq]
    ys += [y for grp in (entries, stops, tp1s, tp2s) for y, _ in grp]
    ys += [e.price for e in events or []]
    y0, y1 = min(ys), max(ys)
    pad = (y1 - y0) * 0.06 or abs(y1) * 0.002
    y0, y1 = y0 - pad, y1 + pad
    x_end = n - 0.5 + 1.5
    ax.set_xlim(-0.5 - 0.3, x_end)
    ax.set_ylim(y0, y1)

    # ---- grid + axes (prices on the left, the right side is for the labels)
    ax.yaxis.set_major_locator(plt.MaxNLocator(6))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: px(v)))
    ax.grid(axis="y", color=TEXT, alpha=0.06, lw=1)
    ax.tick_params(colors=MUTED, labelsize=_pt(22), length=0, pad=8)
    ticks, labels = [], []
    for k, t in enumerate(ts):
        u = notify.local(int(t))
        if step >= M30 and u.minute == 0 and u.hour in (0, 12):
            ticks.append(k - 0.5)
            labels.append(u.strftime("%d.%m") if u.hour == 0 else "12:00")
        elif step < M30 and u.minute % (60 if n > 240 else 30) == 0:
            ticks.append(k - 0.5)
            labels.append(
                u.strftime("%d.%m") if (u.hour, u.minute) == (0, 0) else u.strftime("%H:%M")
            )
    ax.set_xticks(ticks, labels)
    for t in ticks:
        ax.axvline(t, color=TEXT, alpha=0.04, lw=1, zorder=0)

    # ---- POI band(s)
    zc = GREEN if d > 0 else RED
    for zlo, zhi in pois:
        if zhi > zlo:
            ax.axhspan(zlo, zhi, color=zc, alpha=0.13, lw=0, zorder=1)
        for y in {zlo, zhi}:
            ax.axhline(y, color=zc, alpha=0.5, lw=1.5, zorder=1)
    zname = poi_text(str(t0["pois"]), d).split(" + ")[0].rsplit(" ", 1)[0]
    ax.annotate(
        zname,
        (0.012, pois[0][1] if d < 0 else pois[0][0]),
        xycoords=("axes fraction", "data"),
        xytext=(0, 6 if d < 0 else -6),
        textcoords="offset points",
        va="bottom" if d < 0 else "top",
        fontsize=_pt(22),
        color=TEXT2,
        zorder=6,
        bbox={"boxstyle": "round,pad=0.25", "fc": BG, "ec": "none", "alpha": 0.75},
    )

    # ---- candles: monochrome (D-066); green / red only for meaning (zone, side, SL / TP)
    cs.draw_candles(ax, np.arange(n), o, h, lo, c, width=0.66, wick_lw=_pt(2.4),
                    border_lw=_pt(1.6), min_body=(y1 - y0) * 0.0015)  # fmt: skip

    # ---- EMAs: lines only inside the range; off-range -> edge label
    pills: list[dict[str, Any]] = []
    for bars, e, step, col, ls, name in (
        (ctx.b4, ctx.ema4, H4, EMA4, "-", "EMA 4H"),
        (ctx.bd, ctx.emad, DAY, EMAD, (0, (5, 3)), "EMA D1"),
    ):
        st = _steps(bars, e, step, int(ts[0]), end)
        if not st:
            continue
        xs = [xp(t) for t, _ in st] + [n - 0.5]
        ev_y = [v for _, v in st] + [st[-1][1]]
        last = ev_y[-1]
        inside = y0 <= last <= y1
        if inside or any(y0 <= v <= y1 for v in ev_y):
            ax.step(xs, ev_y, where="post", color=col, lw=2.6, ls=ls, zorder=4, clip_on=True)
        if inside:
            pills.append({"y": last, "text": f"{name} {px(last)}", "fc": SURF2, "fg": col,
                          "ec": col, "lc": col})  # fmt: skip
        else:
            arrow = "↑" if last > y1 else "↓"
            pills.append({"y": y1 if last > y1 else y0, "text": f"{arrow} {name} {px(last)}",
                          "fc": SURF2, "fg": col, "ec": BORDER, "pin": True})  # fmt: skip

    # ---- entry / stop / targets (from the entry bar to the right edge)
    xe = xp(entry_ts)
    ax.axvline(xe, color=TEXT, alpha=0.25, lw=1.2, ls=(0, (2, 3)), zorder=2)
    for grp, col, ls, label, fg in (
        (stops, RED, "-", "SL", BG),
        (tp1s, GREEN, "-", "TP1", BG),
        (tp2s, GREEN, (0, (6, 3)), "TP2", BG),
        (entries, TEXT, "-", "Wejście", BG),
    ):
        for y, vs in grp:
            ax.hlines(y, xe, x_end, colors=col, lw=3.0, linestyles=ls, zorder=5)
            pills.append({"y": y, "text": f"{label} {_letters(vs, every)}{px(y)}", "fc": col,
                          "fg": fg, "ec": col, "lc": col})  # fmt: skip
    ax.plot([xe], [float(t0["entry"])], marker="v" if d < 0 else "^", ms=20,
            color=RED if d < 0 else GREEN, mec=TEXT, mew=1.5, zorder=7)  # fmt: skip

    # ---- exit markers (one per price / kind, letters of the variants)
    marks: dict[tuple[str, float, int], list[str]] = {}
    for ev in events or []:
        marks.setdefault((ev.kind, ev.price, ev.ts // step), []).append(str(ev.trade["variant"]))
    names = {"tp1": "TP1", "tp2": "TP2", "trail": "trail", "stop": "SL", "time": "czas"}
    for (kind, price, bar), vs in marks.items():
        x = xp(bar * step + step // 2)
        good = d * (price - float(t0["entry"])) > 0
        ax.plot([x], [price], marker="X", ms=22, color=GREEN if good else RED, mec=TEXT,
                mew=1.5, zorder=8)  # fmt: skip
        ax.annotate(
            f"{'·'.join(sorted(vs))} {names.get(kind, kind)}",
            (x, price),
            xytext=(-14, 0),
            textcoords="offset points",
            ha="right",
            va="center",
            fontsize=_pt(22),
            color=TEXT,
            zorder=8,
            bbox={"boxstyle": "round,pad=0.25", "fc": BG, "ec": "none", "alpha": 0.8},
        )

    # ---- last price
    lc = TEXT2  # neutral: the last candle's direction is not a meaning (D-066)
    ax.axhline(float(c[-1]), color=lc, alpha=0.6, lw=1.2, ls=(0, (1, 3)), zorder=2)
    pills.append({"y": float(c[-1]), "text": f"cena {px(float(c[-1]))}", "fc": SURF2, "fg": lc,
                  "ec": lc, "lc": lc})  # fmt: skip

    # ---- right-side labels, moved apart with leaders
    # the plot gives the label column exactly the width its widest label needs
    fpx = 25.0
    from matplotlib.font_manager import FontProperties

    fp = FontProperties(size=_pt(fpx), weight="bold")
    rend = fig.canvas.get_renderer()
    need = max(rend.get_text_width_height_descent(p["text"], fp, ismath=False)[0] for p in pills)
    col_w = need + 2 * 0.3 * fpx + 24 + 16
    pos = ax.get_position()
    ax.set_position((pos.x0, pos.y0, (fig.bbox.width - col_w) / fig.bbox.width - pos.x0,
                     pos.height))  # fmt: skip
    fig.canvas.draw()
    to_px = ax.transData.transform
    a_lo, a_hi = to_px((0, y0))[1], to_px((0, y1))[1]
    x_right = ax.transAxes.transform((1, 0))[0]
    hh = fpx * 1.25 + 14 + 6
    centres = _spread([to_px((0, q["y"]))[1] for q in pills], hh, a_lo, a_hi)
    fig_w = fig.bbox.width
    fig_h = fig.bbox.height
    for pill, yc in zip(pills, centres, strict=True):
        yt = to_px((0, pill["y"]))[1]
        if not pill.get("pin") and abs(yc - yt) > 1.5:
            leader = Line2D(
                [x_right / fig_w, (x_right + 10) / fig_w, (x_right + 22) / fig_w],
                [yt / fig_h, yt / fig_h, yc / fig_h],
                color=pill.get("lc", MUTED),
                lw=1.4,
                alpha=0.8,
            )
            fig.add_artist(leader)
        fig.text((x_right + 24) / fig_w, yc / fig_h, pill["text"], va="center", ha="left",
                 fontsize=_pt(fpx), color=pill["fg"], weight="bold",
                 bbox={"boxstyle": "round,pad=0.3,rounding_size=0.5", "fc": pill["fc"],
                       "ec": pill["ec"], "lw": 1.5})  # fmt: skip

    # ---- title strip + subtitle + legend
    head = "Wyjścia" if events else None
    when = until // step * step if events else entry_ts
    tf = f"{step // 60_000}m" if step < H1 else f"{step // H1}h"
    title = f"{pair(str(t0['symbol']))} · {side(d)} · {tf} · {_when(when)}"
    fig.add_artist(Rectangle((0, 0.925), 1, 0.075, transform=fig.transFigure, fc=SURF, lw=0))
    fig.add_artist(Rectangle((0, 0.925), 0.012, 0.075, transform=fig.transFigure,
                             fc=RED if d < 0 else GREEN, lw=0))  # fmt: skip
    fig.text(0.04, 0.9625, title, va="center", ha="left", fontsize=_pt(40), color=TEXT,
             weight="bold")  # fmt: skip
    sub = f"wejście {px(float(t0['entry']))} · warianty {', '.join(every)}"
    sub = f"{head} · {sub}" if head else f"Nowe {sub}"
    fig.text(0.04, 0.893, sub, va="center", ha="left", fontsize=_pt(26), color=TEXT2)
    handles = [
        Line2D([], [], color=EMA4, lw=3, label="EMA50 4H"),
        Line2D([], [], color=EMAD, lw=3, ls=(0, (5, 3)), label="EMA50 D1"),
        Rectangle((0, 0), 1, 1, fc=zc, alpha=0.3, label="strefa"),
    ]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.03, 0.005), ncol=3,
               frameon=False, fontsize=_pt(22), labelcolor=MUTED, handlelength=1.8)  # fmt: skip
    fig.text(0.97, 0.025, "paper · netto po kosztach", ha="right", va="center",
             fontsize=_pt(20), color=MUTED)  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return str(path)


def render_equity(
    path: Path,
    series: dict[str, list[tuple[int, float]]],
    start_ms: int,
    end_ms: int,
    title: str,
) -> str:
    """Cumulative net R per variant (step after each closed trade), 1080 x 810."""
    plt = _plt()
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    fig = plt.figure(figsize=(10.8, 8.1), dpi=DPI, facecolor=BG)
    ax = fig.add_axes((0.1, 0.13, 0.74, 0.69), facecolor=BG)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.axhline(0, color=TEXT, alpha=0.35, lw=1.5, zorder=1)
    x0 = notify.local(min(start_ms, end_ms - 7 * DAY))
    x1 = notify.local(end_ms)
    xs0 = notify.local(start_ms)  # lines start at the paper start
    ends: list[tuple[float, str, str]] = []
    for v, pts in sorted(series.items()):
        col = VARIANT.get(v, TEXT)
        xs = [xs0] + [notify.local(t) for t, _ in pts] + [x1]
        ys = [0.0] + [y for _, y in pts] + [pts[-1][1] if pts else 0.0]
        ax.step(xs, ys, where="post", color=col, lw=4, zorder=3, label=v)
        ax.plot([x1], [ys[-1]], marker="o", ms=12, color=col, mec=BG, mew=2, zorder=4)
        ends.append((ys[-1], v, col))
    lo_v = min([0.0] + [y for pts in series.values() for _, y in pts])
    hi_v = max([0.0] + [y for pts in series.values() for _, y in pts])
    pad = max((hi_v - lo_v) * 0.1, 0.5)
    ax.set_ylim(lo_v - pad, hi_v + pad)
    ax.set_xlim(x0, x1)
    ax.grid(axis="y", color=TEXT, alpha=0.06, lw=1)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:+.0f}R" if v else "0"))
    ax.yaxis.set_major_locator(plt.MaxNLocator(5, integer=True))
    import matplotlib.dates as mdates

    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=3, maxticks=7, tz=notify.TZ))  # type: ignore[no-untyped-call]
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m", tz=notify.TZ))  # type: ignore[no-untyped-call]
    ax.tick_params(colors=MUTED, labelsize=_pt(22), length=0, pad=8)
    # direct labels at the line ends (moved apart), text in text ink, a dot carries identity
    fig.canvas.draw()
    to_px = ax.transData.transform
    a_lo = ax.transAxes.transform((0, 0))[1]
    a_hi = ax.transAxes.transform((0, 1))[1]
    xr = ax.transAxes.transform((1, 0))[0]
    fig_w, fig_h = fig.bbox.width, fig.bbox.height
    xnum = mdates.date2num(x1)  # type: ignore[no-untyped-call]
    cs = _spread([to_px((xnum, y))[1] for y, _, _ in ends], 40, a_lo, a_hi)
    for (y, v, col), yc in zip(ends, cs, strict=True):
        fig.text((xr + 18) / fig_w, yc / fig_h, f"{v} {y:+.2f}R", va="center", ha="left",
                 fontsize=_pt(26), color=TEXT, weight="bold")  # fmt: skip
        fig.add_artist(Line2D([(xr + 4) / fig_w], [yc / fig_h], marker="o", ms=10, color=col))
    if not any(series.values()):
        ax.text(0.5, 0.5, "brak zamkniętych transakcji", transform=ax.transAxes, ha="center",
                va="center", fontsize=_pt(28), color=MUTED)  # fmt: skip
    fig.add_artist(Rectangle((0, 0.9), 1, 0.1, transform=fig.transFigure, fc=SURF, lw=0))
    fig.text(0.04, 0.95, title, va="center", ha="left", fontsize=_pt(36), color=TEXT,
             weight="bold")  # fmt: skip
    fig.text(0.04, 0.862, "Wynik skumulowany, R netto po kosztach", va="center", ha="left",
             fontsize=_pt(24), color=TEXT2)  # fmt: skip
    fig.legend(loc="lower left", bbox_to_anchor=(0.03, 0.0), ncol=max(1, len(series)),
               frameon=False, fontsize=_pt(22), labelcolor=MUTED, handlelength=1.6)  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI, facecolor=BG)
    plt.close(fig)
    return str(path)


def render_weekly(path: Path, rows: list[dict[str, Any]], end_ms: int, week: str) -> str:
    """The weekly equity mini-chart from `ledger_stats` rows (all variants)."""
    series = {
        str(r["variant"]): [(int(ts) * 1000, float(y)) for ts, y in r["stats"]["equity"]]
        for r in rows
    }
    start = min((int(r["paper_start"]) for r in rows), default=end_ms - 7 * DAY)
    return render_equity(path, series, start, end_ms, f"Paper test · tydzień {week}")
