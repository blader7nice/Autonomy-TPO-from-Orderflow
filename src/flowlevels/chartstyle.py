"""Chart colours for the Python renderers (Telegram images, paper-trade and research PNGs).

`web/static/theme.css` is the single definition of the design tokens. This module reads the
candle and surface tokens from it, so the dashboard, the Telegram images and the research
charts draw the same candles (D-066). Candle direction is monochrome; green / red are kept
for meaning only (long / short, P&L, supply / demand zones, bias). Display only: nothing here
reaches a rule.
"""

from __future__ import annotations

import functools
import re
from pathlib import Path
from typing import Any

import numpy as np

THEME = Path(__file__).resolve().parent / "web" / "static" / "theme.css"


@functools.cache
def tokens() -> dict[str, str]:
    """The `:root` custom properties of theme.css, name without the leading `--`."""
    css = THEME.read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(.*?)\n\}", css, re.S)
    if root is None:
        raise RuntimeError(f"no :root block in {THEME}")
    body = re.sub(r"/\*.*?\*/", "", root.group(1), flags=re.S)
    return {k: v.strip() for k, v in re.findall(r"--([\w-]+)\s*:\s*([^;]+);", body)}


def color(name: str) -> str | tuple[float, float, float, float]:
    """A theme token as a matplotlib colour: '#rrggbb' as is, rgba(...) as an RGBA tuple."""
    v = tokens()[name]
    num = r"\s*([\d.]+)\s*"
    m = re.fullmatch(rf"rgba?\({num},{num},{num}(?:,{num})?\)", v)
    if m:
        r, g, b = (float(m.group(i)) / 255 for i in (1, 2, 3))
        return (r, g, b, float(m.group(4)) if m.group(4) else 1.0)
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        raise ValueError(f"--{name}: {v!r} is not a #rrggbb / rgba() colour")
    return v


def _hex(name: str) -> str:
    v = color(name)
    assert isinstance(v, str), name
    return v


# candles (D-066)
CANDLE_UP = _hex("candle-up")
CANDLE_UP_BORDER = _hex("candle-up-border")
CANDLE_DOWN = _hex("candle-down")
CANDLE_DOWN_BORDER = _hex("candle-down-border")
CANDLE_WICK = _hex("candle-wick")
# surfaces and text
BG = _hex("bg")
SURFACE = _hex("surface")
SURFACE2 = _hex("surface-2")
BORDER = _hex("border-strong")
TEXT = _hex("text")
TEXT2 = _hex("text-2")
MUTED = _hex("muted")
GRID = color("grid")
GREEN = _hex("green")
EMA4 = _hex("ema4")  # 4H EMA50 (D-067)
EMAD = _hex("emad")  # daily EMA50, drawn dashed
RED = _hex("red")


def draw_candles(
    ax: Any,
    x: Any,
    o: Any,
    h: Any,
    lo: Any,
    c: Any,
    *,
    width: float,
    wick_lw: float,
    border_lw: float,
    min_body: float = 0.0,
    zorder: float = 2,
) -> None:
    """Monochrome candles: up (close >= open) light body and border, down black body with a
    light border, one light-grey wick colour. Line widths in points; a body is at least
    `min_body` high (a doji stays visible)."""
    x, o, h, lo, c = (np.asarray(v, dtype=float) for v in (x, o, h, lo, c))
    if not len(x):
        return
    up = c >= o
    ax.vlines(x, lo, h, colors=CANDLE_WICK, lw=wick_lw, zorder=zorder)
    body = np.maximum(np.abs(c - o), min_body)
    ax.bar(
        x,
        body,
        bottom=np.minimum(o, c),
        width=width,
        color=np.where(up, CANDLE_UP, CANDLE_DOWN).tolist(),
        edgecolor=np.where(up, CANDLE_UP_BORDER, CANDLE_DOWN_BORDER).tolist(),
        linewidth=border_lw,
        zorder=zorder + 0.1,
    )


def dark_axes(fig: Any, ax: Any) -> None:
    """The dashboard's dark chart surface for a matplotlib figure (research / paper PNGs)."""
    fig.set_facecolor(SURFACE)
    ax.set_facecolor(SURFACE)
    ax.tick_params(colors=MUTED, which="both")
    for sp in ax.spines.values():
        sp.set_color(BORDER)
    ax.title.set_color(TEXT)
    ax.xaxis.label.set_color(TEXT2)
    ax.yaxis.label.set_color(TEXT2)


def legend_style() -> dict[str, Any]:
    """Keyword arguments for ax.legend on the dark surface."""
    return {"labelcolor": TEXT2, "facecolor": SURFACE2, "edgecolor": BORDER, "framealpha": 0.9}
