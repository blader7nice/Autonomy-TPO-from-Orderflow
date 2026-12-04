"""D-066: monochrome candles everywhere, defined once in theme.css and read by the Python
renderers (Telegram images, paper-trade and research PNGs). Display only."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from flowlevels import chartstyle as cs

SRC = Path(cs.__file__).resolve().parent


def test_candle_tokens_come_from_theme_css() -> None:
    t = cs.tokens()
    assert t["candle-up"] == t["candle-up-border"] == "#f2f2f2"
    assert (t["candle-down"], t["candle-down-border"], t["candle-wick"]) == (
        "#000000",
        "#d0d0d0",
        "#bdbdbd",
    )
    assert (cs.CANDLE_UP, cs.CANDLE_DOWN, cs.CANDLE_DOWN_BORDER, cs.CANDLE_WICK) == (
        "#f2f2f2",
        "#000000",
        "#d0d0d0",
        "#bdbdbd",
    )
    assert t["green"] == cs.GREEN and t["bg"] == cs.BG and isinstance(cs.GRID, tuple)


def test_draw_candles_is_monochrome() -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import to_hex

    fig, ax = plt.subplots()
    o = np.array([1.0, 2.0, 3.0])
    c = np.array([2.0, 1.0, 3.0])  # up, down, doji (close == open counts as up)
    cs.draw_candles(ax, [0, 1, 2], o, c + 0.5, o - 0.5, c, width=0.6, wick_lw=1, border_lw=1,
                    min_body=0.05)  # fmt: skip
    bodies = ax.patches
    assert [to_hex(b.get_facecolor()) for b in bodies] == ["#f2f2f2", "#000000", "#f2f2f2"]
    assert [to_hex(b.get_edgecolor()) for b in bodies] == ["#f2f2f2", "#d0d0d0", "#f2f2f2"]
    assert abs(bodies[2].get_height() - 0.05) < 1e-9  # a doji stays visible
    (wicks,) = ax.collections
    assert {to_hex(x) for x in wicks.get_colors()} == {"#bdbdbd"}
    plt.close(fig)


def test_no_renderer_colours_candles_by_direction() -> None:
    """Every candle drawer goes through chartstyle / the web candles() helper; no renderer
    picks green / red (or the old research greys) from close vs open."""
    py = ["paper/tgcharts.py", "research/iter4.py", "research/iter5.py", "research/iter8.py",
          "levels/report.py"]  # fmt: skip
    for f in py:
        s = (SRC / f).read_text()
        assert "draw_candles" in s or "candles(ax" in s, f
        assert not re.search(r"(GREEN|RED|\"white\"|#2a9d8f)\s+if\s+(up|c\s*>=\s*o)", s), f
    js = (SRC / "web/static/charts.js").read_text()
    assert (
        'upColor: token("--candle-up")' in js
        and 'token("--green")'
        not in js.split("export function candleColors")[1].split("export function emaSeries")[0]
    )


def _contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        c = [int(h[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b_ = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_4h_ema_hue_is_visible_on_both_candles_and_apart_from_the_daily_ema() -> None:
    """D-067: the 4H EMA50 is a hue (not grey) readable over up and down bodies, the chart
    surface and as a price pill; the daily EMA stays a different (grey, dashed) colour."""
    t = cs.tokens()
    e4 = cs.EMA4
    assert e4 == t["ema4"] == "#d32dfd" and cs.EMAD == t["emad"] != e4
    assert _contrast(e4, cs.CANDLE_UP) >= 3.0
    assert _contrast(e4, cs.CANDLE_DOWN) >= 4.5
    assert _contrast(e4, cs.SURFACE) >= 4.5
    assert _contrast(cs.BG, e4) >= 4.5  # --bg text on the 4H EMA price pill
    from flowlevels.paper import tgcharts
    from flowlevels.research import iter4, iter5

    assert tgcharts.EMA4 == iter5.C_EMA == iter4.C_EMA == e4
    assert tgcharts.EMAD == iter5.C_DEMA == cs.EMAD
