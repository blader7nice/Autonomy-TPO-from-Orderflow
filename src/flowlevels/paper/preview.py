"""`flowlevels telegram-preview`: render one sample entry, exit and weekly message from a real
paper trade in the ledger, so the owner can check the look on a phone.

It only reads the ledger. The entry message and chart are exactly what the engine sends (the
chart is rebuilt from the candles up to the detection minute). The exit and weekly samples are
**hypothetical** while the position is still open: TP1 for every variant, then TP2 for the
first "lvl" variant (or the trail at the last price). They are marked "PODGLĄD" (preview) in
the text, and their net R uses the trade's current cost estimate.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import polars as pl

from flowlevels.config import AppConfig
from flowlevels.paper import notify, tgcharts
from flowlevels.paper.notify import ExitEvent
from flowlevels.paper.stats import iso_week, variant_stats
from flowlevels.paper.store import Store
from flowlevels.paper.verify import Candles, anchor_of
from flowlevels.strategies import method5 as m5

MIN = 60_000


def pick_setup(store: Store, symbol: str | None) -> list[dict[str, Any]]:
    """The newest setup (symbol, entry bar, side, trigger) of the active ledgers; `symbol`
    restricts it to one symbol."""
    rows = store.rows(
        "SELECT t.* FROM trades t JOIN versions v ON v.variant=t.variant AND v.version=t.version "
        "AND v.active=1 ORDER BY t.entry_ts DESC, t.variant"
    )
    if symbol:
        rows = [r for r in rows if r["symbol"] == symbol]
    if not rows:
        return []
    k = rows[0]
    return [
        r
        for r in rows
        if (r["symbol"], r["entry_ts"], r["direction"], r["trigger"])
        == (k["symbol"], k["entry_ts"], k["direction"], k["trigger"])
    ]


def sample_exits(group: list[dict[str, Any]], last_px: float, now: int) -> list[ExitEvent]:
    """Real exit events where the ledger has them, otherwise a hypothetical TP1 for every
    variant and one full close (TP2 of the first 'lvl' variant, else the trail at last_px)."""
    out: list[ExitEvent] = []
    for t in group:
        out += notify.exit_events({**t, "tp1_hit": 0, "status": "open"}, t)
    if out:
        return out
    closer = next((t for t in group if notify.exit2(t) == "lvl"), group[0])
    for t in group:
        d, e, r = int(t["direction"]), float(t["entry"]), float(t["r_unit"])
        cost = float(t.get("cost_r") or 0.0)
        out.append(ExitEvent("tp1", t, now, float(t["tp1"]), float(t["tp1_r"]), True, None))
        if t is closer:
            lvl = notify.exit2(t) == "lvl" and t.get("tp2") is not None
            x2 = float(t["tp2"]) if lvl else last_px
            r2 = d * (x2 - e) / r
            total = 0.5 * float(t["tp1_r"]) + 0.5 * r2 - cost
            out.append(ExitEvent("tp2" if lvl else "trail", t, now, x2, r2, True, total))
    return out


def build(
    cfg: AppConfig,
    store: Store,
    data_dir: Path,
    out_dir: Path,
    link: str | None,
    symbol: str | None = None,
    fetch: Any = None,
) -> list[tuple[str, str, str | None]]:
    """[(kind, text, photo path)] for the entry, exit and weekly samples."""
    group = pick_setup(store, symbol)
    if not group:
        raise SystemExit("no paper trade in the ledger yet: nothing to preview")
    t0 = group[0]
    s = str(t0["symbol"])
    anchor = anchor_of(store)
    ver = store.one(
        "SELECT run_start FROM versions WHERE variant=? AND version=?",
        (t0["variant"], t0["version"]),
    )
    assert anchor is not None and ver is not None
    df, _ = Candles(data_dir, fetch).get(s, anchor)
    et = dt.datetime.fromtimestamp(int(t0["entry_ts"]) / 1000, dt.UTC)
    when = f"{notify.pair(s)} {et:%d.%m %H:%M}"
    note = f"🧪 <b>PODGLĄD</b> · przykład z transakcji {when} UTC, nie nowy sygnał"
    out: list[tuple[str, str, str | None]] = []

    # entry: exactly what the engine sends (candles up to the detection minute)
    det = int(t0["detected_ts"])
    ctx_e = m5.prepare(df.filter(pl.col("minute_ts") < det), int(ver["run_start"]), det, cfg, s)
    png = tgcharts.render_setup(out_dir / "preview-entry.png", ctx_e, group)
    out.append(("entry", notify.entry_text(group, link, note), png))

    # exit: real events if any, else hypothetical (marked)
    end = int(df["minute_ts"][-1]) + MIN
    ctx = m5.prepare(df, int(ver["run_start"]), end, cfg, s)
    last_px = float(df["close"][-1])
    evs = sample_exits(group, last_px, end - MIN)
    hypo = not any(notify.exit_events({**t, "tp1_hit": 0, "status": "open"}, t) for t in group)
    xnote = note + (" (pozycje otwarte: wyjścia przykładowe)" if hypo else "")
    png = tgcharts.render_setup(out_dir / "preview-exit.png", ctx, group, evs)
    out.append(("exit", notify.exit_text(evs, link, xnote), png))

    # weekly: the ledger's stats, with the sample closes applied while hypothetical
    closed = {(str(e.trade["variant"])): e for e in evs if e.total_r is not None}
    rows = []
    pc = cfg.paper
    week = iso_week(end)
    for v in store.versions():
        trades = store.rows(
            "SELECT * FROM trades WHERE variant=? AND version=? ORDER BY entry_ts",
            (v["variant"], v["version"]),
        )
        if hypo:
            trades = [
                {**t, "status": "closed", "exit_ts": end, "net_r": closed[t["variant"]].total_r}
                if t["variant"] in closed and t["entry_ts"] == t0["entry_ts"]
                else t
                for t in trades
            ]
        st = variant_stats(
            trades, pc.ci_min_trades, pc.freeze_trades, pc.decision_trades, pc.ci_lower_min_r
        )
        rows.append({"variant": v["variant"], "paper_start": v["paper_start"], "stats": st})
    png = tgcharts.render_weekly(out_dir / "preview-weekly.png", rows, end, week)
    out.append(("weekly", notify.weekly_text(week, rows, link, note), png))
    return out
