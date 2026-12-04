"""Telegram presentation: Polish templates, one message per setup / bar, phone charts, the
long-caption fallback and `telegram-preview`. Presentation only: no rule or ledger effect."""

from __future__ import annotations

import asyncio
import itertools
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from PIL import Image

from flowlevels.paper import notify, preview, tgcharts
from flowlevels.paper.notify import ExitEvent
from flowlevels.paper.store import Store
from tests.test_paper import MIN, _cfg, _engine, _setup

T = 1_795_869_000_000  # 2026-11-28 12:30 UTC


def _sol(variant: str, stop: float, tp1_r: float, cfg_exit: str, **kw: Any) -> dict[str, Any]:
    t = {
        "id": {"a": 1, "b": 2, "c": 3}[variant],
        "variant": variant,
        "version": "v" + variant,
        "symbol": "SOLUSDT",
        "config": f"T2|k0.5|{cfg_exit}",
        "trigger": "T2",
        "direction": -1,
        "entry_ts": T,
        "entry": 70.84,
        "stop": stop,
        "r_unit": stop - 70.84,
        "tp1": 69.96,
        "tp2": 68.64,
        "tp1_r": tp1_r,
        "ema4": 71.61,
        "emad": 86.31,
        "close_d": 80.0,
        "pois": "zone_30m:70.98/71.14",
        "detected_late": 0,
        "status": "open",
        "tp1_hit": 0,
        "x1_ts": None,
        "x1_px": None,
        "x2_px": None,
        "exit_ts": None,
        "exit_px": None,
        "exit_kind": None,
        "net_r": 0.5,
    }
    return t | kw


GROUP = [
    _sol("a", 71.3878571428571, 1.607, "trail"),
    _sol("b", 71.3878571428571, 1.607, "lvl"),
    _sol("c", 71.23252, 2.24, "trail"),
]


def test_entry_message_matches_the_template() -> None:
    txt = notify.entry_text(list(reversed(GROUP)), "https://x.ts.net")
    assert txt.splitlines() == [
        "<b>🔴 SHORT · SOL/USDT</b>",
        "Setup: strefa podaży 30m 70.98–71.14 + świeca potwierdzająca",
        "Trend: 4H ↓ (EMA50 71.61) · D1 ↓ (EMA50 86.31)",
        "Wejście: <b>70.84</b> · 28.11 13:30",  # Europe/Warsaw (12:30 UTC)
        "TP1: 69.96 (wszystkie)",
        "Warianty:",
        "<pre>   SL     ryz.  TP1   reszta",
        "a  71.39  0.8%  1.6R  trail",
        "b  71.39  0.8%  1.6R  68.64",
        "c  71.23  0.6%  2.2R  trail</pre>",
        '<a href="https://x.ts.net#/trades/1">Otwórz w panelu</a>',
    ]
    assert "T2|" not in txt and "zone_30m" not in txt  # no internal codes
    pre = txt.split("<pre>")[1].split("</pre>")[0].splitlines()
    assert max(map(len, pre)) <= 28  # one line per variant on a phone
    btc = notify.entry_text([GROUP[1] | {"entry": 86434.7, "stop": 86754.0, "tp1": 86165.3,
                                         "tp2": 86100.1, "symbol": "BTCUSDT"}], None)  # fmt: skip
    rows = btc.split("<pre>")[1].split("</pre>")[0].splitlines()
    assert rows[1] == "b  86,754.0  0.4%  1.6R  86,100.1" and len(rows[1]) <= 34
    mixed = notify.entry_text([GROUP[0], GROUP[1] | {"tp1": 70.1}], None)
    assert "TP1: a 69.96 · b 70.10" in mixed and "wszystkie" not in mixed
    lng = notify.entry_text([_sol("a", 70.0, 1.2, "trail", direction=1, close_d=60.0,
                                  pois="day_val:70.5/70.5", detected_late=1)], None)  # fmt: skip
    assert lng.startswith("<b>🟢 LONG · SOL/USDT</b>")
    assert "VAL poprz. dnia 70.50 + świeca" in lng and "D1 ↓" in lng and "opóźnieniem" in lng


def test_exit_events_from_ledger_transitions() -> None:
    a = GROUP[0]
    tp1 = a | {"tp1_hit": 1, "x1_ts": T + 90 * MIN, "x1_px": 69.96}
    ev = notify.exit_events(a, tp1)
    assert [(e.kind, e.half, e.total_r) for e in ev] == [("tp1", True, None)]
    assert notify.exit_events(tp1, tp1) == []  # nothing new
    closed = tp1 | {"status": "closed", "exit_kind": "tp1+trail", "exit_ts": T + 300 * MIN,
                    "exit_px": 69.5, "x2_px": 69.5, "net_r": 1.9}  # fmt: skip
    ev = notify.exit_events(tp1, closed)
    assert [(e.kind, e.half, e.total_r) for e in ev] == [("trail", True, 1.9)]
    assert abs(ev[0].r - (70.84 - 69.5) / a["r_unit"]) < 1e-12
    # TP1 and the final close found in the same minute: two events
    assert [e.kind for e in notify.exit_events(a, closed)] == ["tp1", "trail"]
    stop = a | {"status": "closed", "exit_kind": "stop", "exit_ts": T + 9 * MIN,
                "exit_px": a["stop"], "x2_px": a["stop"], "net_r": -1.08}  # fmt: skip
    (e,) = notify.exit_events(a, stop)
    assert (e.kind, e.half, round(e.r, 9), e.total_r) == ("stop", False, -1.0, -1.08)
    tm = a | {"status": "closed", "exit_kind": "time", "exit_ts": T, "exit_px": 70.0,
              "x2_px": 70.0, "net_r": 0.1}  # fmt: skip
    assert notify.exit_events(None, tm)[0].kind == "time"
    # both sides in one bar: the side moves from the header to the lines
    long = ExitEvent("time", GROUP[0] | {"direction": 1}, T, 70.0, 0.2, False, 0.1)
    short = ExitEvent("stop", GROUP[1], T + MIN, 71.39, -1.0, False, -1.1)
    lines = notify.exit_text([long, short], None).splitlines()
    assert lines[0].startswith("<b>SOL/USDT</b> · wyjścia")
    assert lines[1] == "⏱ czas · a LONG · <b>+0.20R</b>"


def test_exit_message_groups_one_bar() -> None:
    b = GROUP[1]
    evs = [
        ExitEvent("tp2", b, T + 95 * MIN, 68.64, 4.02, True, 2.57),
        ExitEvent("tp1", GROUP[0], T + 91 * MIN, 69.96, 1.61, True, None),
        ExitEvent("tp1", b, T + 91 * MIN, 69.96, 1.61, True, None),
        ExitEvent("stop", GROUP[2], T + 92 * MIN, 71.23, -1.0, False, -1.07),
    ]
    lines = notify.exit_text(evs, "https://x.ts.net").splitlines()
    assert lines[0] == "<b>SOL/USDT · SHORT</b> · wyjścia 28.11 15:00–15:30"  # Warsaw
    assert lines[1:6] == [
        "✅ TP1 · a · <b>+1.61R</b> (½ poz.)",
        "✅ TP1 · b · <b>+1.61R</b> (½ poz.)",
        "❌ SL · c · <b>-1.00R</b>",
        "      wynik transakcji c: <b>-1.07R</b> netto",
        "🎯 TP2 · b · <b>+4.02R</b> (½ poz.)",
    ]
    assert lines[6] == "      wynik transakcji b: <b>+2.57R</b> netto"


def test_weekly_table() -> None:
    def st(n: int, wins: int, s: float, dd: float, week: list[dict[str, Any]]) -> dict[str, Any]:
        return {"n_closed": n, "n_open": 1, "win_rate": wins / n if n else None,
                "exp_r": s / n if n else None, "sum_r": s, "max_dd_r": dd, "weekly": week,
                "progress": {"freeze": 30}}  # fmt: skip

    rows = [
        {
            "variant": "a",
            "stats": st(12, 5, 2.52, 3.1, [{"week": "2026-W48", "n": 3, "sum_r": 1.2}]),
        },
        {"variant": "b", "stats": st(0, 0, 0.0, 0.0, [])},
    ]
    txt = notify.weekly_text("2026-W48", rows, None)
    pre = txt.split("<pre>")[1].split("</pre>")[0].splitlines()
    assert pre == [
        "    N traf.  wynik  suma R  maxDD",
        "a  12   42%  +0.21   +2.52  -3.10",
        "b   0     –      –   +0.00      –",
    ]
    assert "Ten tydzień: a +1.20R (3) · b –" in txt and "Otwarte pozycje: 2" in txt
    assert max(len(x) for x in pre) <= 34  # fits a phone without wrapping


def test_long_caption_goes_as_text_then_chart(tmp_path: Path) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.url.path.rsplit("/", 1)[1], {}))
        return httpx.Response(200, json={"ok": True})

    png = tmp_path / "c.png"
    Image.new("RGB", (4, 4)).save(png)
    tg = notify.Telegram("1:X", "42", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert asyncio.run(tg.send("<b>short</b>", str(png))) == (True, None)
    assert [c[0] for c in calls] == ["sendPhoto"]
    calls.clear()
    long = "<b>x</b>" * 300 + "y" * 200  # 500 visible characters, > 1024 raw
    assert notify.visible_len(long) == 500
    asyncio.run(tg.send(long, str(png)))
    assert [c[0] for c in calls] == ["sendPhoto"]  # visible length counts, not raw HTML
    calls.clear()
    asyncio.run(tg.send("z" * 1500, str(png)))
    assert [c[0] for c in calls] == ["sendMessage", "sendPhoto"]


def test_spread_keeps_labels_apart_and_inside() -> None:
    ys = [500.0, 505.0, 503.0, 10.0, 990.0]
    out = tgcharts._spread(ys, 40, 0, 1000)
    s = sorted(out)
    assert all(b - a >= 40 - 1e-9 for a, b in itertools.pairwise(s))
    assert min(out) >= 20 and max(out) <= 980
    assert np.argsort(out).tolist() == np.argsort(ys, kind="stable").tolist()


class _TG:
    """Telegram stand-in: enabled, records what would be sent."""

    enabled = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str | None]] = []

    async def send(self, text: str, photo: str | None = None) -> tuple[bool, str | None]:
        self.sent.append((text, photo))
        return True, None

    async def aclose(self) -> None:
        return None


def test_engine_sends_one_message_per_setup_with_phone_chart(tmp_path: Path) -> None:
    cfg = _cfg()
    _, ex = _setup(tmp_path)
    eng = _engine(tmp_path, ex, cfg)
    tg = _TG()
    eng.tg = tg  # type: ignore[assignment]
    asyncio.run(eng.start())
    for _ in range(8):
        ex.now += 6 * 60 * MIN
        asyncio.run(eng.step())
    trades = eng.store.rows("SELECT * FROM trades")
    assert trades
    entries = [s for s in tg.sent if "Warianty:" in s[0]]
    setups = {(t["entry_ts"], t["direction"], t["trigger"]) for t in trades}
    assert len(entries) == len(setups) < len(trades)  # grouped: fewer messages than trades
    for text, photo in entries:
        assert photo and Path(photo).exists()
        assert Image.open(photo).size == (1080, 1080)
        rows = text.split("<pre>")[1].split("</pre>")[0].splitlines()
        assert len(rows) == len({r[0] for r in rows})  # one row per variant
    exits = [s for s in tg.sent if "wyjścia" in s[0]]
    assert exits and all(p and Image.open(p).size == (1080, 1080) for _, p in exits)
    n_close = sum(t.count("wynik transakcji") for t, _ in exits)
    assert n_close == sum(1 for t in trades if t["status"] == "closed")
    assert not any("ENTRY" in t or "variant " in t for t, _ in tg.sent)  # Polish only
    eng.store.close()


def test_preview_builds_three_messages(tmp_path: Path) -> None:
    cfg = _cfg()
    _, ex = _setup(tmp_path)
    eng = _engine(tmp_path, ex, cfg)
    asyncio.run(eng.start())
    for _ in range(8):
        ex.now += 6 * 60 * MIN
        asyncio.run(eng.step())
    asyncio.run(eng.shutdown())
    eng.store.close()
    store = Store(tmp_path / "paper" / "paper.sqlite", readonly=True)
    msgs = preview.build(cfg, store, tmp_path, tmp_path / "out", "https://x.ts.net")
    store.close()
    assert [k for k, _, _ in msgs] == ["entry", "exit", "weekly"]
    for _, text, photo in msgs:
        assert text.startswith("🧪 <b>PODGLĄD</b>")
        assert photo and Path(photo).exists()
    assert Image.open(msgs[2][2]).size == (1080, 810)
