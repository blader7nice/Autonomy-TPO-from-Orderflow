"""Telegram notifications (notifications only) and message formatting.

The bot token is a secret: it is only placed in the request URL, which is never logged (httpx
request logging is silenced by the entry points) and never included in errors we store.
"""

from __future__ import annotations

import datetime as dt
import html
import logging
import math
import re
import zoneinfo
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from flowlevels.paper.store import Store
from flowlevels.paper.variants import LABELS

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 6
API = "https://api.telegram.org"
CAPTION_MAX = 1024


def quiet_http_logs() -> None:
    """httpx logs full request URLs at INFO; the Telegram URL contains the token."""
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


class Telegram:
    def __init__(
        self,
        token: str | None,
        chat_id: str | None,
        http: httpx.AsyncClient | None = None,
        api: str = API,
    ) -> None:
        self._token = token or None
        self.chat_id = chat_id or None
        self._api = api
        self._http = http or httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0))

    @property
    def enabled(self) -> bool:
        return bool(self._token and self.chat_id)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def send(self, text: str, photo: str | None = None) -> tuple[bool, str | None]:
        """(ok, error). The error never contains the URL or token."""
        if not self.enabled:
            return False, "telegram not configured"
        base = f"{self._api}/bot{self._token}"
        try:
            has_photo = bool(photo and Path(photo).exists())
            if has_photo and visible_len(text) <= CAPTION_MAX:
                r = await self._photo(base, str(photo), text)
            else:
                r = await self._http.post(
                    f"{base}/sendMessage",
                    data={
                        "chat_id": self.chat_id,
                        "text": text[:4096],
                        "parse_mode": "HTML",
                        "disable_web_page_preview": "true",
                    },
                )
        except httpx.HTTPError as exc:
            return False, type(exc).__name__
        err = _error(r)
        if err is None and has_photo and visible_len(text) > CAPTION_MAX:
            # caption too long: the text went as a message, the chart follows without caption
            try:
                e2 = _error(await self._photo(base, str(photo), None))
            except httpx.HTTPError as exc:
                e2 = type(exc).__name__
            if e2:
                log.warning("telegram chart after long text failed: %s", e2)
        return err is None, err

    async def _photo(self, base: str, photo: str, caption: str | None) -> httpx.Response:
        data = {"chat_id": str(self.chat_id)}
        if caption:
            data |= {"caption": caption, "parse_mode": "HTML"}
        with open(photo, "rb") as fh:
            return await self._http.post(
                f"{base}/sendPhoto",
                data=data,
                files={"photo": ("chart.png", fh.read(), "image/png")},
            )


def _error(r: httpx.Response) -> str | None:
    if r.status_code == 200:
        return None
    try:
        desc = str(r.json().get("description", ""))[:200]
    except ValueError:
        desc = ""
    return f"HTTP {r.status_code} {desc}".strip()


def visible_len(text: str) -> int:
    """Length Telegram counts for a caption: HTML tags removed, entities decoded."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", text)))


async def drain(store: Store, tg: Telegram, pause_s: float = 1.1) -> int:
    """Send pending notifications in order; returns the number sent."""
    import asyncio

    sent = 0
    for n in store.pending_notifications(MAX_ATTEMPTS):
        ok, err = await tg.send(n["text"], n["photo"])
        store.mark_notification(int(n["id"]), ok, err, MAX_ATTEMPTS)
        if ok:
            sent += 1
        else:
            log.warning("telegram send failed (%s): %s", n["kind"], err)
            break  # keep order; retry next loop
        await asyncio.sleep(pause_s)
    return sent


# --------------------------------------------------------------------------- formatting
# User-facing Telegram text is Polish (owner request 2026-11-28); code and logs stay English.

M30 = 30 * 60_000
POI_NAMES = {
    "day_vah": "VAH poprz. dnia",
    "day_poc": "POC poprz. dnia",
    "day_val": "VAL poprz. dnia",
    "week_vah": "VAH poprz. tygodnia",
    "week_poc": "POC poprz. tygodnia",
    "week_val": "VAL poprz. tygodnia",
    "npoc": "nagi POC",
    "week_vwap": "VWAP tygodniowy",
}
TRIGGERS = {
    "T2": "świeca potwierdzająca",
    "T1": "wybicie 15m i powrót",
    "SFP": "SFP 15m + orderflow + zmiana struktury 5m",
    "SFP2": "SFP 15m (płynność) + orderflow + zmiana struktury 15m",
    "P1M": "POI przy VAH/VAL sesji + sweep 1m + dywergencja CVD + zmiana struktury 1m (limit)",
}
EXIT_ICONS = {
    "tp1": "✅ TP1",
    "tp2": "🎯 TP2",
    "trail": "🔁 trailing",
    "stop": "❌ SL",
    "time": "⏱ czas",
    "be": "⚖️ BE",
}


TZ = zoneinfo.ZoneInfo("Europe/Warsaw")  # display only; set from `paper.display_timezone`


def set_timezone(name: str) -> None:
    global TZ
    TZ = zoneinfo.ZoneInfo(name)


def local(ms: int) -> dt.datetime:
    """Exchange time (UTC ms) as display-time-zone datetime (presentation only)."""
    return dt.datetime.fromtimestamp(ms / 1000, TZ)


def when(ms: int) -> str:
    return local(ms).strftime("%d.%m %H:%M")


def _hm(ms: int) -> str:
    return local(ms).strftime("%H:%M")


def px(x: float | None) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    a = abs(x)
    nd = 1 if a >= 1000 else 2 if a >= 10 else 4 if a >= 0.1 else 6
    return f"{x:,.{nd}f}"


def pair(symbol: str) -> str:
    """BTCUSDT -> BTC/USDT."""
    for q in ("USDT", "USDC", "BUSD"):
        if symbol.endswith(q) and len(symbol) > len(q):
            return f"{symbol[: -len(q)]}/{q}"
    return symbol


def base(symbol: str) -> str:
    return pair(symbol).split("/")[0]


def side(d: int) -> str:
    return "LONG" if d > 0 else "SHORT"


def side_icon(d: int) -> str:
    return "🟢 LONG" if d > 0 else "🔴 SHORT"


def exit2(t: dict[str, Any]) -> str:
    """Second-half exit mode of the trade's variant: 'trail', 'lvl' or 'be' (variant e: TP2 or
    the 24 h time stop, stop at break-even after TP1)."""
    if str(t.get("trigger")) in ("SFP", "SFP2", "P1M"):  # e, f, g (g's config is `P9|g`)
        return "be"
    return str(t["config"]).split("|")[-1]


def poi_text(pois: str, direction: int) -> str:
    out = []
    for p in str(pois).split(";"):
        kind, rest = p.split(":")
        near, far = (float(v) for v in rest.split("/"))
        if kind.startswith("zone_"):
            name = f"strefa {'popytu' if direction > 0 else 'podaży'} {kind[5:]}"
        else:
            name = POI_NAMES.get(kind, kind)
        lo, hi = min(near, far), max(near, far)
        out.append(f"{name} {px(lo)}" + ("" if lo == hi else f"–{px(hi)}"))
    return " + ".join(out)


def _arrow(up: bool) -> str:
    return "↑" if up else "↓"


def _link(link: str | None, path: str) -> str | None:
    if not link:
        return None
    return f'<a href="{html.escape(link)}#/{path}">Otwórz w panelu</a>'


def entry_text(group: list[dict[str, Any]], link: str | None, note: str | None = None) -> str:
    """One message per setup: every variant that entered on the same symbol / bar / side."""
    group = sorted(group, key=lambda t: str(t["variant"]))
    t0 = group[0]
    d = int(t0["direction"])
    entry = float(t0["entry"])
    lines = [note] if note else []
    lines += [
        f"<b>{side_icon(d)} · {pair(t0['symbol'])}</b>",
        "Setup: "
        + html.escape(poi_text(t0["pois"], d))
        + f" + {TRIGGERS.get(str(t0['trigger']), str(t0['trigger']))}",
        f"Trend: 4H {_arrow(entry > float(t0['ema4']))} (EMA50 {px(t0['ema4'])}) · "
        f"D1 {_arrow(float(t0['close_d']) > float(t0['emad']))} (EMA50 {px(t0['emad'])})",
        f"Wejście: <b>{px(entry)}</b> · {when(int(t0['entry_ts']))}",
    ]
    for t in group:
        if str(t["variant"]) in LABELS:
            lines.append(f"Wariant: <b>{html.escape(LABELS[str(t['variant'])])}</b>")
    if any(t.get("detected_late") for t in group):
        lines.append("⚠️ wykryte z opóźnieniem (dane uzupełnione po przerwie)")
    # one short line per variant (phone width); the TP1 price is listed once above the table
    tp1s = {px(t["tp1"]) for t in group}
    if len(tp1s) == 1:
        tp1_line = f"TP1: {tp1s.pop()}" + (" (wszystkie)" if len(group) > 1 else "")
    else:
        tp1_line = "TP1: " + " · ".join(f"{t['variant']} {px(t['tp1'])}" for t in group)
    # header row + bare values: about 28 characters a line, so it never wraps on a phone
    rows = [("", "SL", "ryz.", "TP1", "reszta")]
    for t in group:
        risk = abs(float(t["stop"]) - entry) / entry * 100
        rest = "trail" if exit2(t) == "trail" else px(t.get("tp2"))
        if exit2(t) == "be" and t.get("tp2") is None:
            rest = "24h"
        rows.append(
            (str(t["variant"]), px(t["stop"]), f"{risk:.1f}%", f"{float(t['tp1_r']):.1f}R", rest)
        )
    w = [max(len(r[i]) for r in rows) for i in range(5)]
    table = "\n".join(
        "  ".join(c.ljust(w[i]) for i, c in enumerate(r[:4])) + "  " + r[4] for r in rows
    )
    lines += [tp1_line, "Warianty:", f"<pre>{html.escape(table)}</pre>"]
    a = _link(link, f"trades/{t0['id']}") if t0.get("id") is not None else None
    if a:
        lines.append(a)
    return "\n".join(lines)


@dataclass(frozen=True)
class ExitEvent:
    """One exit event of one trade: TP1 (half), or the final close (whole or second half)."""

    kind: str  # tp1 | tp2 | trail | stop | time
    trade: dict[str, Any]
    ts: int
    price: float
    r: float  # gross R of this leg
    half: bool  # this leg is half of the position
    total_r: float | None  # net R of the whole trade, when this event closes it


def exit_events(old: dict[str, Any] | None, rec: dict[str, Any]) -> list[ExitEvent]:
    """New exit events of a trade between the stored record `old` and the new one `rec`."""
    out: list[ExitEvent] = []
    d = int(rec["direction"])
    entry, r = float(rec["entry"]), float(rec["r_unit"])
    tp1_new = bool(rec["tp1_hit"]) and not (old is not None and old["tp1_hit"])
    if tp1_new and rec.get("x1_ts") is not None:
        out.append(
            ExitEvent(
                "tp1", rec, int(rec["x1_ts"]), float(rec["x1_px"]), float(rec["tp1_r"]), True, None
            )
        )
    closed_new = rec["status"] == "closed" and (old is None or old["status"] == "open")
    if closed_new:
        kind = str(rec["exit_kind"])
        leg = kind.split("+")[-1]
        leg = {"tp2": "tp2", "trail": "trail", "stop": "stop", "time": "time", "be": "be"}.get(
            leg, leg
        )
        x_px = float(rec["x2_px"] if rec.get("x2_px") is not None else rec["exit_px"])
        out.append(
            ExitEvent(
                leg,
                rec,
                int(rec["exit_ts"]),
                x_px,
                d * (x_px - entry) / r,
                kind.startswith("tp1"),
                float(rec["net_r"]),
            )
        )
    return out


def exit_text(events: list[ExitEvent], link: str | None, note: str | None = None) -> str:
    """One message per symbol and 30m bar: one line per event, grouped."""
    ev = sorted(events, key=lambda e: (e.ts, e.kind != "tp1", str(e.trade["variant"])))
    t0 = ev[0].trade
    bar = ev[0].ts // M30 * M30
    lines = [note] if note else []
    sides = {int(e.trade["direction"]) for e in ev}
    one_side = len(sides) == 1
    head = pair(t0["symbol"]) + (f" · {side(sides.pop())}" if one_side else "")
    lines.append(f"<b>{head}</b> · wyjścia {when(bar)[:5]} {_hm(bar)}–{_hm(bar + M30)}")
    for e in ev:
        t = e.trade
        half = " (½ poz.)" if e.half else ""
        sd = "" if one_side else f" {side(int(t['direction']))}"
        lines.append(
            f"{EXIT_ICONS.get(e.kind, e.kind)} · {html.escape(str(t['variant']))}{sd} · "
            f"<b>{e.r:+.2f}R</b>{half}"
        )
        if e.total_r is not None:
            lines.append(f"      wynik transakcji {t['variant']}: <b>{e.total_r:+.2f}R</b> netto")
    ids = [e.trade.get("id") for e in ev if e.trade.get("id") is not None]
    a = _link(link, f"trades/{ids[0]}") if ids else None
    if a:
        lines.append(a)
    return "\n".join(lines)


def trail_locked(t: dict[str, Any], locked_r: float) -> str:
    """D-076: a trailing stop moved past the entry for the first time (one message per trade)."""
    d = int(t["direction"])
    return (f"{'🟢' if d > 0 else '🔴'} {html.escape(base(str(t['symbol'])))} "
            f"{side(d).lower()} ({html.escape(str(t['variant']))}): trail zabezpiecza już zysk "
            f"<b>{locked_r:+.2f}R</b>")  # fmt: skip


def weekly_text(
    week: str,
    rows: list[dict[str, Any]],
    link: str | None,
    note: str | None = None,
    extra: list[str] | None = None,
) -> str:
    lines = [note] if note else []
    lines.append(f"<b>📊 Podsumowanie tygodnia {html.escape(week)}</b>")
    head = f"{'':2}{'N':>3} {'traf.':>5} {'wynik':>6} {'suma R':>7} {'maxDD':>6}"
    table = [head]
    week_parts = []
    n_open = 0
    for r in rows:
        s = r["stats"]
        n_open += int(s["n_open"])
        wr = f"{s['win_rate'] * 100:.0f}%" if s["win_rate"] is not None else "–"
        ex = f"{s['exp_r']:+.2f}" if s["exp_r"] is not None else "–"
        dd = f"{-s['max_dd_r']:.2f}" if s["max_dd_r"] > 0 else "0.00" if s["n_closed"] else "–"
        table.append(
            f"{r['variant']:<2}{s['n_closed']:>3} {wr:>5} {ex:>6} {s['sum_r']:>+7.2f} {dd:>6}"
        )
        wk = next((w for w in s["weekly"] if w["week"] == week), None)
        week_parts.append(
            f"{r['variant']} {wk['sum_r']:+.2f}R ({wk['n']:.0f})" if wk else f"{r['variant']} –"
        )
    lines.append(f"<pre>{html.escape(chr(10).join(table))}</pre>")
    lines.append("Ten tydzień: " + " · ".join(week_parts))
    freeze = rows[0]["stats"]["progress"]["freeze"] if rows else 30
    lines.append(f"Otwarte pozycje: {n_open} · reguły zamrożone do {freeze} zamkniętych transakcji")
    lines += [html.escape(x) for x in extra or []]
    lines.append("<i>N = zamknięte, wynik = śr. R na transakcję, wszystko po kosztach</i>")
    a = _link(link, "performance")
    if a:
        lines.append(a)
    return "\n".join(lines)


# --------------------------------------------------------------------------- health texts


def engine_started(commit: str, cfg_hash: str, gap_min: float | None, new: list[str]) -> str:
    lines = ["<b>▶️ Silnik paper uruchomiony</b>", f"commit {commit} · config {cfg_hash}"]
    if gap_min is not None:
        lines.append(f"Poprzedni sygnał życia {gap_min:.0f} min temu.")
    if new:
        lines.append("Nowe wersje reguł (nowe ledgery): " + ", ".join(new))
    return "\n".join(lines)


ENGINE_STOPPED = "<b>⏹ Silnik paper zatrzymany</b>"


def engine_error(symbol: str, exc: str) -> str:
    return f"<b>⚠️ Błąd silnika</b> · {pair(symbol)}: {html.escape(exc)}"


def divergence(variant: str, symbol: str, entry_ts: int, why: str) -> str:
    return (
        f"<b>⚠️ ROZBIEŻNOŚĆ</b> · wariant {html.escape(variant)} · {pair(symbol)}, wejście "
        f"{when(entry_ts)}: {html.escape(why)}. Zapisana transakcja pozostaje bez zmian."
    )


def stall(symbol: str, minutes: float) -> str:
    return f"<b>⚠️ Brak danych</b> · {pair(symbol)}: brak nowej świecy 1m od {minutes:.0f} min"


def stall_recovered(symbol: str) -> str:
    return f"<b>✅ Dane wróciły</b> · {pair(symbol)}"


def disk(pct: float, limit: float) -> str:
    return f"<b>⚠️ Dysk zajęty w {pct:.0f}%</b> (limit {limit:.0f}%)"
