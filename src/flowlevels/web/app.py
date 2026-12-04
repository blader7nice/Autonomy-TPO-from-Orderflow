"""Paper-test dashboard: read-only FastAPI backend + static frontend (DECISIONS PAPER-PLAN).

Binds to 127.0.0.1 only (remote access through `tailscale serve`). Opens the engine's SQLite
read-only and has no write endpoints. Live updates: a WebSocket that tells the browser to
refetch when the database changes. If the engine heartbeat goes stale, this process sends a
Telegram alert itself (the engine cannot when it is down).
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import hashlib
import html
import json
import logging
import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import polars as pl
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from flowlevels.config import AppConfig
from flowlevels.paper import notify, verify
from flowlevels.paper.engine import clean, ledger_stats
from flowlevels.paper.store import Store, now_ms
from flowlevels.paper.variants import label_of
from flowlevels.shadow import view as shadow_view
from flowlevels.web import history, overlays, readout

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
MIN = 60_000
TF_MS = {"15m": 900_000, "30m": 1_800_000, "1h": 3_600_000, "4h": 14_400_000}
# 1m / 5m (D-068, BTC only = iteration9.symbols): built on demand from the stored 1m candles
# (the engine's chart cache holds 15m-4h); default spans 48 h / 7 d, older bars lazily.
FINE_MS = {"1m": 60_000, "5m": 300_000}
FINE_SPAN = {"1m": 2 * 86_400_000, "5m": 7 * 86_400_000}
ALL_MS = {**FINE_MS, **TF_MS}
CALLS_DIR = Path("docs/research/calls")  # annotator cards (flowlevels calls annotate)
# Frontend assets whose content sets the version in their URLs (cache busting, see index()).
VERSIONED = ("app.js", "charts.js", "theme.css", "wide.css")
CLIENT_ERRORS_PER_MIN = 30


def asset_version() -> str:
    """Short content hash of the frontend modules and the stylesheet."""
    h = hashlib.sha256()
    for name in VERSIONED:
        h.update((STATIC / name).read_bytes())
    return h.hexdigest()[:12]


def index_html() -> str:
    """index.html with versioned asset URLs. The import map pins the version of every module
    app.js imports (a relative import drops the query string), so a browser can never pair a
    new app.js with a stale charts.js: that pairing fails to link and blanks the whole app."""
    v = asset_version()
    html = (STATIC / "index.html").read_text()
    for name in ("theme.css", "wide.css", "app.js"):
        html = html.replace(f'/static/{name}"', f'/static/{name}?v={v}"')
    imap = json.dumps({"imports": {"/static/charts.js": f"/static/charts.js?v={v}"}})
    return html.replace("<!--importmap-->", f'<script type="importmap">{imap}</script>')


VARIANT_COLORS = {
    "a": "#9887ef",
    "b": "#22d3ee",
    "c": "#ec4899",
    "d": "#f1f5f9",
    "e": "#f59e0b",
    "f": "#bef264",
    "g": "#f9a8d4",  # D-068: light orchid, validated against a-f, chart and CVD colours
}


class Db:
    """Lazily opened read-only store (the engine may start after the web process)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._s: Store | None = None

    def get(self) -> Store | None:
        if self._s is None and self.path.exists():
            try:
                self._s = Store(self.path, readonly=True)
                self._s.data_version()
            except Exception:
                self._s = None
        return self._s


def _j(x: Any) -> JSONResponse:
    return JSONResponse(clean(x))


def _clock(s: Store, demo: bool) -> int:
    """'Now' for lag displays: the wall clock, or the replay time of a demo database."""
    if demo:
        d = s.get_kv("demo_now")
        if d:
            return int(d[0])
    return now_ms()


def _engine_state(s: Store, cfg: AppConfig, demo: bool = False) -> dict[str, Any]:
    hb = s.get_kv("heartbeat")
    st = s.get_kv("engine_state")
    if hb is None:
        return {"status": "unknown"}
    info = json.loads(hb[0])
    if demo:
        return {**info, "status": "demo", "heartbeat_age_s": 2.0}
    age = (now_ms() - int(info["ts"])) / 1000
    status = "running"
    if st and st[0] == "stopped":
        status = "stopped"
    elif age > cfg.paper.heartbeat_stale_minutes * 60:
        status = "stale"
    return {"status": status, "heartbeat_age_s": age, **info}


def _reasons_sfp(t: dict[str, Any]) -> list[dict[str, Any]]:
    """Variant e (ITERATION-8 primary, D-055)."""
    d = int(t["direction"])
    cmp = ">" if d > 0 else "<"
    raw = float(t["extreme"]) - d * 0.1 * float(t["atr1h"])
    widened = abs(raw - float(t["stop"])) > 1e-12
    of = {"div": "CVD divergence", "abs": "absorption", "div+abs": "CVD divergence + absorption"}
    return [
        {"rule": "Bias (4H + daily)", "ok": True,
         "text": f"entry {t['entry']:.6g} {cmp} 4H EMA50 {t['ema4']:.6g}; daily close "
                 f"{t['close_d']:.6g} {cmp} daily EMA50 {t['emad']:.6g}"},
        {"rule": "Premium / discount", "ok": True,
         "text": f"sweep extreme in the {'discount' if d > 0 else 'premium'} half of the last "
                 "1H dealing range"},
        {"rule": "POI", "ok": True, "text": str(t["pois"]).replace(";", " · ")},
        {"rule": "SFP 15m", "ok": True,
         "text": f"15m candle at {_utc(t['a_ts'])} swept the 15m swing {t['swing']:.6g} to "
                 f"{t['extreme']:.6g} and closed back inside"},
        {"rule": "Orderflow", "ok": True,
         "text": of.get(str(t.get("pattern")), str(t.get("pattern")))},
        {"rule": "MSS 5m", "ok": True,
         "text": f"5m close at {_utc(int(t['b_ts']) + 300_000)} beyond the sweep-leg swing; "
                 "market entry at that close"},
        {"rule": "Stop", "ok": True,
         "text": f"sweep extreme {t['extreme']:.6g} {'−' if d > 0 else '+'} 0.1 × ATR(1h) = "
                 f"{raw:.6g}"
                 + (f"; moved to 3 × round-trip cost → {t['stop']:.6g}" if widened else "")},
        {"rule": "TP1 ≥ 1R", "ok": True,
         "text": f"{t['tp1']:.6g} = {t['tp1_r']:.2f}R; 50 % exits there, then stop to "
                 "break-even + costs"},
        {"rule": "Runner", "ok": True,
         "text": "next target in the list (TP2)" if t.get("tp2") is not None else "24 h time stop"},
        {"rule": "Filters", "ok": True,
         "text": "07:00–20:00 UTC, not Fri 18:00 – Sun, not at the range edge, first trade "
                 "of the UTC day"},
    ]  # fmt: skip


def _reasons_sfp2(t: dict[str, Any]) -> list[dict[str, Any]]:
    """Variant f (P8|v2, D-062): D-055 with the daily-only bias, liquidity levels, perp delta
    and the 15m MSS."""
    rows = _reasons_sfp(t)
    d = int(t["direction"])
    cmp = ">" if d > 0 else "<"
    of = {"div": "CVD divergence", "abs": "absorption", "delta": "perp delta since the sweep "
          f"{'> 0' if d > 0 else '< 0'}"}  # fmt: skip
    pat = " + ".join(of.get(p, p) for p in str(t.get("pattern") or "none").split("+"))
    rows[0] = {"rule": "Bias (daily)", "ok": True,
               "text": f"daily close {t['close_d']:.6g} {cmp} daily EMA50 {t['emad']:.6g}, EMA50 "
                       f"{'rising' if d > 0 else 'falling'}; 4H not used"}  # fmt: skip
    rows[2] = {"rule": "POI / liquidity", "ok": True, "text": str(t["pois"]).replace(";", " · ")}
    rows[3] = {"rule": "SFP 15m", "ok": True,
               "text": f"15m candle at {_utc(t['a_ts'])} swept {t['swing']:.6g} (swing / "
                       f"session high-low / VAH-VAL) to {t['extreme']:.6g} and closed back "
                       "inside"}  # fmt: skip
    rows[4] = {"rule": "Orderflow", "ok": True, "text": pat}
    rows[5] = {"rule": "MSS 15m", "ok": True,
               "text": f"15m close at {_utc(int(t['b_ts']) + 900_000)} beyond the sweep-leg 15m "
                       "swing, within 90 min; market entry at that close"}  # fmt: skip
    runner = "next liquidity / profile level or HTF zone"
    rows[8] = {**rows[8], "text": rows[8]["text"].replace("next target in the list", runner)}
    return rows


def _reasons_p1m(t: dict[str, Any]) -> list[dict[str, Any]]:
    """Variant g (P9|g, D-068): top-down daily bias -> session profile -> POI at VAH / VAL ->
    1m sweep + CVD divergence -> 1m structure shift -> limit retest entry."""
    d = int(t["direction"])
    cmp = ">" if d > 0 else "<"
    cj: dict[str, Any] = {}
    with contextlib.suppress(TypeError, ValueError):
        cj = json.loads(t.get("chart_json") or "{}")

    def num(k: str) -> str:
        v = cj.get(k)
        return f"{float(v):.6g}" if v is not None else "?"

    edge = "VAH" if d < 0 else "VAL"
    return [
        {"rule": "Bias (daily)", "ok": True,
         "text": f"daily close {t['close_d']:.6g} {cmp} daily EMA50 {t['emad']:.6g}, EMA50 "
                 f"{'rising' if d > 0 else 'falling'}; 4H counter-moves are the setup"},
        {"rule": "Session volume profile", "ok": True,
         "text": f"from 13:30 UTC of the previous day: VAH {num('vah')}, POC {num('poc')}, VAL "
                 f"{num('val')}; POC in the {'upper' if d > 0 else 'lower'} half "
                 f"({'P' if d > 0 else 'b'}-shape), price {'below' if d > 0 else 'above'} POC"},
        {"rule": "POI at VAH / VAL", "ok": True,
         "text": f"1h / 30m / 4H / D zone(s) overlapping the session {edge} ± 0.25 × ATR(1h), "
                 "price inside: " + str(t["pois"]).replace(";", " · ")},
        {"rule": "Sweep 1m + CVD", "ok": True,
         "text": f"1m candle at {_utc(t['a_ts'])} traded beyond the 1m swing {t['swing']:.6g} to "
                 f"{t['extreme']:.6g}; perp 1m CVD at the sweep extreme "
                 f"{'≥' if d > 0 else '≤'} CVD at that swing (divergence)"},
        {"rule": "Structure shift 1m", "ok": True,
         "text": f"1m close at {_utc(int(t['b_ts']) + 60_000)} beyond the leg's 1m swing "
                 f"{num('mss_level')}, within 15 min of the sweep"},
        {"rule": "Limit entry (retest)", "ok": True,
         "text": f"limit at {t['entry']:.6g}, valid 15 min, filled only when traded through by "
                 f"≥ 1 tick; maker fee; filled at {_utc(t['entry_ts'])}"},
        {"rule": "Stop", "ok": True,
         "text": f"sweep extreme {t['extreme']:.6g} {'−' if d > 0 else '+'} max(2 ticks, 0.05 × "
                 f"ATR(1h)) → {t['stop']:.6g}; at least 2 × (maker + taker cost); never widened"},
        {"rule": "TP1 ≥ 3R", "ok": True,
         "text": f"{t['tp1']:.6g} = {t['tp1_r']:.2f}R (first 1m / 5m swing, session POC or "
                 f"{'VAH' if d > 0 else 'VAL'} ≥ 3R); 50 % exits there, then stop to BE + fees"},
        {"rule": "Runner", "ok": True,
         "text": ("next level in the list or HTF zone (TP2); " if t.get("tp2") is not None
                  else "") + "time stop 20:00 UTC or 8 h, whichever first"},
        {"rule": "Filters", "ok": True,
         "text": "BTCUSDT only; fill 07:00–20:00 UTC, not Fri 18:00 – Sun; one trade per UTC day"},
    ]  # fmt: skip


def _reasons(t: dict[str, Any]) -> list[dict[str, Any]]:
    if t["trigger"] == "P1M":
        return _reasons_p1m(t)
    if t["trigger"] == "SFP":
        return _reasons_sfp(t)
    if t["trigger"] == "SFP2":
        return _reasons_sfp2(t)
    d = int(t["direction"])
    side = "long" if d > 0 else "short"
    cmp = ">" if d > 0 else "<"
    k = "0.1" if t.get("stop_anchor") is not None else "0.5"
    anchor = (
        f"confirmation-candle wick {t['stop_anchor']:.6g}"
        if t.get("stop_anchor") is not None
        else f"POI far edge {t['far']:.6g}"
    )
    raw = (t["stop_anchor"] if t.get("stop_anchor") is not None else t["far"]) - d * float(
        k
    ) * float(t["atr1h"])
    widened = abs(raw - float(t["stop"])) > 1e-12
    trig = (
        f"15m sweep of the POI and the last 15m swing at {_utc(t['a_ts'])}, close back at "
        f"{_utc(t['b_ts'])} with a confirming candle"
        if t["trigger"] == "T1"
        else f"30m bar touched the POI at {_utc(t['a_ts'])}; confirmation candle "
        f"({t.get('pattern') or 'engulf/pin'}) closed at {_utc(int(t['b_ts']) + 1_800_000)}, "
        "not beyond the far edge"
    )
    second = "next structural level (TP2)" if t["config"].endswith("lvl") else "1.5 × ATR(1h) trail"
    return [
        {
            "rule": "Bias (4H)",
            "ok": True,
            "text": f"4H close {cmp} EMA50 and EMA50 rising"
            if d > 0
            else "4H close < EMA50 and EMA50 falling",
        },
        {
            "rule": "Entry vs 4H EMA50",
            "ok": True,
            "text": f"entry {t['entry']:.6g} {cmp} 4H EMA50 {t['ema4']:.6g}",
        },
        {
            "rule": "Daily bias",
            "ok": True,
            "text": f"daily close {t['close_d']:.6g} {cmp} daily EMA50 {t['emad']:.6g}",
        },
        {"rule": "POI (first test)", "ok": True, "text": str(t["pois"]).replace(";", " · ")},
        {"rule": "Trigger", "ok": True, "text": trig},
        {
            "rule": "Stop",
            "ok": True,
            "text": f"{anchor} {'−' if d > 0 else '+'} {k} × ATR(1h) {t['atr1h']:.4g} = {raw:.6g}"
            + (
                f"; widened to the minimum distance → {t['stop']:.6g}"
                if widened
                else f" → {t['stop']:.6g}"
            )
            + f" (1R = {float(t['r_unit']) / float(t['entry']) * 1e4:.0f} bps)",
        },
        {
            "rule": "TP1 ≥ 1R",
            "ok": True,
            "text": (
                f"nearest structural level {t['tp1']:.6g} = {t['tp1_r']:.2f}R; 50 % exits there"
            ),
        },
        {"rule": "Second half", "ok": True, "text": second},
        {
            "rule": "Limits",
            "ok": True,
            "text": f"first {side} trade of the UTC day, no open position",
        },
    ]


def _utc(ms: int | None) -> str:
    if ms is None:
        return "–"
    return dt.datetime.fromtimestamp(int(ms) / 1000, dt.UTC).strftime("%m-%d %H:%M")


def create_app(cfg: AppConfig, db_path: Path, data_dir: Path, demo: bool = False,
               tg: notify.Telegram | None = None, rest_url: str | None = None,
               verify_loop: bool = True, calls_dir: Path = CALLS_DIR) -> FastAPI:  # fmt: skip
    db = Db(db_path)
    symbols = list(cfg.iteration5.symbols)
    fetch = verify.rest_fetcher(rest_url) if rest_url and not demo else None
    candles = verify.Candles(data_dir, fetch)
    fine_syms = set(cfg.iteration9.symbols)
    vstate: dict[str, Any] = {"result": None, "running": False, "last_run": 0.0}
    vlock = asyncio.Lock()

    async def run_verify() -> dict[str, Any] | None:
        s = db.get()
        if s is None:
            return None
        async with vlock:
            vstate["running"] = True
            try:
                res = await asyncio.to_thread(
                    verify.run, cfg, s, candles, symbols, fetch is not None
                )
            finally:
                vstate["running"] = False
                vstate["last_run"] = asyncio.get_running_loop().time()
        prev = vstate["result"]
        vstate["result"] = res
        if tg is not None and tg.enabled and not demo:
            await _verify_alert(tg, prev, res)
        return res

    async def verify_loop_task() -> None:
        await asyncio.sleep(45)
        while True:
            try:
                await run_verify()
            except Exception as exc:  # never let the check kill the web process
                log.warning("verify error: %s", type(exc).__name__)
            await asyncio.sleep(cfg.paper.verify_minutes * 60)

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        tasks = []
        if tg is not None and tg.enabled and not demo:
            tasks.append(asyncio.create_task(_watchdog(db, cfg, tg)))
        if verify_loop:
            tasks.append(asyncio.create_task(verify_loop_task()))
        yield
        for task in tasks:
            task.cancel()

    app = FastAPI(title="flowlevels paper", docs_url=None, redoc_url=None, lifespan=lifespan)

    def eff_stop(s: Store, t: dict[str, Any]) -> dict[str, Any] | None:
        """D-076 (display only): the stop in force now, from the engine's 1m candles."""
        from flowlevels.paper import position

        anchor = verify.anchor_of(s)
        if anchor is None:
            return None
        try:
            df, _ = candles.get(str(t["symbol"]), anchor)
            m = df.filter(pl.col("minute_ts") >= int(t["entry_ts"]))
            if t.get("last_ts") is not None:  # the ledger's last minute: card and stop agree
                m = m.filter(pl.col("minute_ts") <= int(t["last_ts"]))
            return position.effective_stop_df(cfg, t, m)
        except Exception as exc:
            log.warning("effective stop %s: %s", t.get("id"), type(exc).__name__)
            return None

    def store() -> Store:
        s = db.get()
        if s is None:
            raise HTTPException(503, "paper database not available yet (engine not started)")
        return s

    def variants(s: Store) -> list[dict[str, Any]]:
        return [
            {
                "id": v["variant"],
                "key": v["key"],
                "version": v["version"],
                "paper_start": v["paper_start"],
                "color": VARIANT_COLORS.get(v["variant"], "#cbd5e1"),
                "label": label_of(v["variant"]),
            }
            for v in s.versions()
        ]

    @app.get("/api/summary")
    def summary() -> JSONResponse:
        s = db.get()
        base: dict[str, Any] = {"demo": demo, "symbols": symbols, "server_ms": now_ms()}
        if s is None:
            return _j({**base, "engine": {"status": "unknown"}, "variants": [], "open": 0})
        states = s.rows("SELECT symbol, last_minute_ts, updated_ts FROM symbol_state")
        clk = _clock(s, demo)
        lags = [clk - (int(x["last_minute_ts"]) + MIN) for x in states if x["last_minute_ts"]]
        n_open = len(s.open_trades())
        last_upd = max((int(x["updated_ts"]) for x in states), default=None)
        if demo and last_upd is not None:
            last_upd = now_ms() - 3000
        return _j({
            **base,
            "engine": _engine_state(s, cfg, demo),
            "variants": variants(s),
            "open": n_open,
            "max_lag_s": max(lags) / 1000 if lags else None,
            "fine_symbols": sorted(fine_syms),
            "last_update_ms": last_upd,
            "thresholds": {
                "freeze": cfg.paper.freeze_trades,
                "decision": cfg.paper.decision_trades,
                "ci_lower_min_r": cfg.paper.ci_lower_min_r,
                "ci_min": cfg.paper.ci_min_trades,
            },
        })  # fmt: skip

    def known_tf(symbol: str, tf: str) -> bool:
        return symbol in symbols and (tf in TF_MS or (tf in FINE_MS and symbol in fine_syms))

    def payload(s: Store, symbol: str, tf: str) -> tuple[dict[str, Any], int] | None:
        """(chart payload, updated_ts): the engine's cache for 15m-4h; 1m / 5m built from the
        stored 1m candles up to the engine's last computation (same bar builder, EMA points
        of the 4H payload), so they show exactly the minutes the engine had."""
        if tf in TF_MS:
            r = s.one(
                "SELECT payload, updated_ts FROM chart_cache WHERE symbol=? AND tf=?", (symbol, tf)
            )
            return None if r is None else (json.loads(r["payload"]), int(r["updated_ts"]))
        ov = s.one("SELECT payload, updated_ts FROM chart_cache WHERE symbol=? AND tf='overlay'",
                   (symbol,))  # fmt: skip
        r4 = s.one("SELECT payload FROM chart_cache WHERE symbol=? AND tf='4h'", (symbol,))
        anchor = verify.anchor_of(s)
        if ov is None or r4 is None or anchor is None:
            return None
        end = int(json.loads(ov["payload"])["end"]) * 1000
        df, _ = candles.get(symbol, anchor)
        if df.height:  # no REST tail (tests, outage): up to the newest stored minute
            end = min(end, int(df["minute_ts"].max()) + MIN)  # type: ignore[arg-type]
        step = FINE_MS[tf]
        start = (end - FINE_SPAN[tf]) // step * step
        bars = history.bars_between(df, step, start // 1000, end // 1000)
        h4 = json.loads(r4["payload"])
        first = bars[0][0] if bars else end // 1000
        ema = {k: [q for q in h4.get(k, []) if first - 86_400 <= q[0] <= end // 1000]
               for k in ("ema4", "emad")}  # fmt: skip
        return {"tf": tf, "bars": bars, **ema}, int(ov["updated_ts"])

    def session_profile(symbol: str, df: Any, end: int) -> dict[str, Any] | None:
        """Session volume profile of g (from 13:30 UTC of the previous UTC day, D-068)."""
        from flowlevels.strategies import method9 as m9

        c = cfg
        if symbol not in cfg.iteration9.symbols and df.height:
            # display only (D-073): g's profile row is a BTC bucket in USD (10 at ~100k); a
            # symbol g does not trade gets the same share of its price, on its tick grid
            tick = cfg.symbol(symbol).exchange_tick
            row = max(tick, round(float(df["close"][-1]) * 1e-4 / tick) * tick)
            c = cfg.model_copy(
                update={"iteration9": cfg.iteration9.model_copy(update={"profile_row": row})}
            )
        vp = m9.session_vp_df(df, c, symbol, end)
        if vp is None:
            return None
        return {"vah": vp.vah, "poc": vp.poc, "val": vp.val, "hi": vp.hi, "lo": vp.lo,
                "anchor": vp.anchor // 1000, "shape": vp.shape}  # fmt: skip

    @app.get("/api/chart/{symbol}/{tf}")
    def chart(symbol: str, tf: str) -> JSONResponse:
        if not known_tf(symbol, tf):
            raise HTTPException(404, "unknown symbol or timeframe")
        s = store()
        pl_ = payload(s, symbol, tf)
        ov = s.one("SELECT payload FROM chart_cache WHERE symbol=? AND tf='overlay'", (symbol,))
        if pl_ is None or ov is None:
            return _j({"empty": True})
        p, upd = pl_
        step = ALL_MS[tf]
        t_from = int(p["bars"][0][0]) * 1000 if p["bars"] else 0
        vmap = {v["id"]: v for v in variants(s)}
        trades = [
            t
            for t in s.rows(
                "SELECT t.* FROM trades t JOIN versions v ON v.variant=t.variant AND "
                "v.version=t.version AND v.active=1 WHERE t.symbol=? AND "
                "(t.exit_ts IS NULL OR t.exit_ts >= ?) ORDER BY t.entry_ts",
                (symbol, t_from),
            )
        ]
        markers = []
        for t in trades:
            d = int(t["direction"])
            col = vmap.get(t["variant"], {}).get("color", "#cbd5e1")
            if int(t["entry_ts"]) >= t_from:
                markers.append({
                    "time": int(t["entry_ts"]) // step * step // 1000,
                    "position": "belowBar" if d > 0 else "aboveBar",
                    "shape": "arrowUp" if d > 0 else "arrowDown",
                    "kind": "entry", "dir": d, "variant": t["variant"], "color": col,
                    "text": f"{t['variant']} {'L' if d > 0 else 'S'}",
                })  # fmt: skip
            for xt, lab in ((t["x1_ts"], "x1"), (t["x2_ts"], "x2")):
                if (
                    xt is not None
                    and int(xt) >= t_from
                    and not (lab == "x2" and t["x2_ts"] == t["x1_ts"])
                ):
                    markers.append({
                        "time": int(xt) // step * step // 1000,
                        "position": "aboveBar" if d > 0 else "belowBar",
                        "shape": "circle", "kind": "exit", "variant": t["variant"],
                        "win": (t["net_r"] or 0) > 0 if t["status"] == "closed" else (lab == "x1"),
                        "text": t["variant"],
                    })  # fmt: skip
        sig = s.rows(
            "SELECT * FROM signals WHERE symbol=? AND decision_ts >= ? AND outcome != 'taken' "
            "ORDER BY decision_ts",
            (symbol, t_from),
        )
        seen: set[tuple[int, int]] = set()
        for g in sig:
            k = (int(g["decision_ts"]), int(g["direction"]))
            if k in seen:
                continue
            seen.add(k)
            markers.append({
                "time": (int(g["decision_ts"]) - 1) // step * step // 1000,
                "position": "belowBar" if g["direction"] > 0 else "aboveBar",
                "shape": "circle", "kind": "signal", "dir": int(g["direction"]),
                "text": "", "outcome": g["outcome"],
            })  # fmt: skip
        markers.sort(key=lambda m: m["time"])
        open_pos = [
            {
                "id": t["id"], "variant": t["variant"], "dir": int(t["direction"]),
                "entry": t["entry"], "stop": t["stop"], "tp1": t["tp1"], "tp2": t["tp2"],
                "tp1_hit": bool(t["tp1_hit"]), "exit2": notify.exit2(t),
                "color": vmap.get(t["variant"], {}).get("color"), "net_r": t["net_r"],
                "eff": eff_stop(s, t),
            }
            for t in trades
            if t["status"] == "open"
        ]  # fmt: skip
        state = s.one("SELECT * FROM symbol_state WHERE symbol=?", (symbol,))
        overlay = json.loads(ov["payload"])
        rd: dict[str, Any] = {}
        anchor = verify.anchor_of(s)
        if anchor is not None:
            try:
                df, _ = candles.get(symbol, anchor)
                end = int(overlay["end"]) * 1000
                rd = readout.for_chart(cfg, symbol, step, p["bars"], end, df)
                rd["zones"] = readout.zones_cached(
                    cfg, symbol, df, end, cfg.paper.zone_history_days
                )
                rd["zones_days"] = cfg.paper.zone_history_days
                rd["session_vp"] = session_profile(symbol, df, end)  # every symbol (D-072)
            except Exception as exc:
                log.warning("readout %s: %s", symbol, exc)
                rd = {"error": type(exc).__name__}
        hz: dict[str, Any] = {}
        if anchor is not None:  # HTF zones (display only, D-058)
            try:
                df, _ = candles.get(symbol, anchor)
                hz = shadow_view.htf_zones(cfg, symbol, df, int(overlay["end"]) * 1000, t_from)
            except Exception as exc:
                log.warning("htf zones %s: %s", symbol, exc)
                hz = {"error": type(exc).__name__}
        return _j({
            **p, "overlay": overlay, "markers": markers,
            "positions": open_pos, "updated_ts": upd,
            "last_minute_ts": state["last_minute_ts"] if state else None, "readout": rd,
            "htf": hz,
        })  # fmt: skip

    def floor_4h(s: Any, symbol: str) -> tuple[int, dict[str, Any]] | None:
        """(first bar time of the 4H chart, its payload): the lazy-history limit (D-061)."""
        r4 = s.one("SELECT payload FROM chart_cache WHERE symbol=? AND tf='4h'", (symbol,))
        if r4 is None:
            return None
        h4 = json.loads(r4["payload"])
        return (int(h4["bars"][0][0]), h4) if h4.get("bars") else None

    @app.get("/api/bars/{symbol}/{tf}")
    def older_bars(symbol: str, tf: str, before: int, limit: int = 400) -> JSONResponse:
        """Bars before `before` (s) for lazy history on 15m / 30m / 1h, back to the 4H chart's
        first bar (D-061)."""
        if not known_tf(symbol, tf) or tf not in history.LAZY_TFS or not 1 <= limit <= 2000:
            raise HTTPException(404, "unknown symbol or timeframe")
        s = store()
        fl, anchor = floor_4h(s, symbol), verify.anchor_of(s)
        if fl is None or anchor is None:
            return _j({"bars": [], "done": True})
        df, _ = candles.get(symbol, anchor)
        return _j(history.older(df, ALL_MS[tf], before, fl[0], limit, fl[1]))

    @app.get("/api/cvd/{symbol}/{tf}")
    def cvd(symbol: str, tf: str, mode: str = "day", start: int | None = None) -> JSONResponse:
        """Spot vs perp CVD at each chart bar's close + the last-hour badge (D-058); with
        `start` (s), also at the lazily loaded older bars from there (D-061)."""
        if not known_tf(symbol, tf) or mode not in ("day", "24h"):
            raise HTTPException(404, "unknown symbol, timeframe or mode")
        s = store()
        pl_ = payload(s, symbol, tf)
        if pl_ is None:
            return _j({"empty": True})
        times = [int(b[0]) for b in pl_[0]["bars"]]
        anchor = verify.anchor_of(s)
        tail = None
        if anchor is not None:
            with contextlib.suppress(Exception):  # REST tail is optional (stored minutes first)
                df, _ = candles.get(symbol, anchor)
                tail = candles.taker_tail(symbol)
                fl = floor_4h(s, symbol)
                if start is not None and fl is not None and times and tf in history.LAZY_TFS:
                    old = history.bars_between(df, ALL_MS[tf], max(start, fl[0]), times[0])
                    times = [int(b[0]) for b in old] + times
        return _j(shadow_view.cvd_payload(cfg, data_dir, symbol, ALL_MS[tf], times, mode, tail))

    @app.get("/api/overlays/{symbol}/{tf}")
    def overlays_(symbol: str, tf: str, start: int | None = None) -> JSONResponse:
        """His indicators for the chart's bars (D-072, display only): volume for the VRVP,
        VWAP + sigma, killzones, HTF candles, open interest, big trades, RSI, divergences.
        With `start` (s), also for the lazily loaded older bars from there."""
        if not known_tf(symbol, tf):
            raise HTTPException(404, "unknown symbol or timeframe")
        s = store()
        pl_ = payload(s, symbol, tf)
        anchor = verify.anchor_of(s)
        if pl_ is None or anchor is None:
            return _j({"empty": True})
        times = [int(b[0]) for b in pl_[0]["bars"]]
        df, _ = candles.get(symbol, anchor)
        fl = floor_4h(s, symbol)
        if start is not None and fl is not None and times and tf in history.LAZY_TFS:
            old = history.bars_between(df, ALL_MS[tf], max(start, fl[0]), times[0])
            times = [int(b[0]) for b in old] + times
        if not times or not df.height:
            return _j({"empty": True})
        step = ALL_MS[tf]
        end = min(times[-1] * 1000 + step, int(df["minute_ts"].max()) + MIN)  # type: ignore[arg-type]
        return _j(overlays.payload(cfg, data_dir, symbol, tf, step, times, df, end))

    @app.get("/api/positions")
    def positions() -> JSONResponse:
        s = store()
        vmap = {v["id"]: v for v in variants(s)}
        out = []
        for t in s.open_trades():
            out.append({**_trade_row(t), "color": vmap.get(t["variant"], {}).get("color"),
                        "eff": eff_stop(s, t)})  # fmt: skip
        return _j({"positions": out, "variants": list(vmap.values())})

    @app.get("/api/trades")
    def trades(variant: str = "", symbol: str = "", result: str = "") -> JSONResponse:
        s = store()
        q = (
            "SELECT t.* FROM trades t JOIN versions v ON v.variant=t.variant AND "
            "v.version=t.version AND v.active=1 WHERE 1=1"
        )
        args: list[Any] = []
        if variant:
            q += " AND t.variant=?"
            args.append(variant)
        if symbol:
            q += " AND t.symbol=?"
            args.append(symbol)
        if result == "win":
            q += " AND t.status='closed' AND t.net_r > 0"
        elif result == "loss":
            q += " AND t.status='closed' AND t.net_r <= 0"
        elif result == "open":
            q += " AND t.status='open'"
        rows = s.rows(q + " ORDER BY t.entry_ts DESC LIMIT 500", tuple(args))
        vmap = {v["id"]: v for v in variants(s)}
        return _j({
            "trades": [
                {**_trade_row(t), "color": vmap.get(t["variant"], {}).get("color")} for t in rows
            ],
            "variants": list(vmap.values()),
        })  # fmt: skip

    @app.get("/api/trades/{tid}")
    def trade(tid: int) -> JSONResponse:
        s = store()
        t = s.one("SELECT * FROM trades WHERE id=?", (tid,))
        if t is None:
            raise HTTPException(404, "trade not found")
        chart_json = json.loads(t["chart_json"]) if t["chart_json"] else None
        vmap = {v["id"]: v for v in variants(s)}
        return _j({
            **_trade_row(t), "chart": chart_json, "reasons": _reasons(t),
            "has_png": bool(t["chart_png"] and Path(t["chart_png"]).exists()),
            "color": vmap.get(t["variant"], {}).get("color"),
        })  # fmt: skip

    @app.get("/api/trades/{tid}/bars")
    def trade_bars(tid: int, tf: str) -> JSONResponse:
        """A BTC trade's chart on 1m / 5m (D-068): bars from the stored 1m candles around the
        trade (sweep / touch - 3 h (1m) or 12 h (5m) to the exit + 1 h / 6 h)."""
        s = store()
        t = s.one("SELECT symbol, a_ts, entry_ts, exit_ts FROM trades WHERE id=?", (tid,))
        if t is None:
            raise HTTPException(404, "trade not found")
        if not known_tf(t["symbol"], tf) or tf not in FINE_MS:
            raise HTTPException(404, "1m / 5m only for " + ", ".join(sorted(fine_syms)))
        anchor = verify.anchor_of(s)
        if anchor is None:
            return _j({"tf": tf, "bars": []})
        df, _ = candles.get(t["symbol"], anchor)
        lead, tail = (3, 1) if tf == "1m" else (12, 6)
        a = int(t["a_ts"] or t["entry_ts"]) - lead * 3_600_000
        z = int(t["exit_ts"] or 2**53) + tail * 3_600_000
        last = int(df["minute_ts"].max()) + MIN if df.height else z  # type: ignore[arg-type]
        return _j({"tf": tf, "bars": history.bars_between(df, FINE_MS[tf], a // 1000,
                                                           min(z, last) // 1000)})  # fmt: skip

    def card_of(c: dict[str, Any]) -> dict[str, Any] | None:
        """The annotator card of call / plan c (docs/research/calls), only when it was written
        for this very call (same symbol and minute; another ledger can reuse an id)."""
        f = calls_dir / f"call-{int(c['id'])}.json"
        if not f.exists():
            return None
        try:
            card = json.loads(f.read_text())
        except ValueError:
            return None
        when = dt.datetime.fromtimestamp(int(c["ts_utc"]) / 1000, dt.UTC)
        if not isinstance(card, dict) or card.get("symbol") != c["symbol"] or card.get(
            "time_utc") != when.strftime("%Y-%m-%d %H:%M"):  # fmt: skip
            return None
        return card

    @app.get("/api/calls/{cid}/chart")
    def call_chart(cid: int) -> JSONResponse:
        """A logged call on 1m (D-068 Part A): bars 3 h before to 3 h after, the Binance perp
        1m CVD from the first bar, and the annotator card (POIs, session VAH / POC / VAL,
        sweep) when `flowlevels calls annotate` has written it."""
        from flowlevels.paper import calls as pc
        from flowlevels.shadow import cvd as scvd

        s = store()
        c = next((x for x in pc.calls(s) if int(x["id"]) == cid), None)
        if c is None:
            raise HTTPException(404, "call not found")
        sym = str(c["symbol"])
        t = int(c["ts_utc"]) // MIN * MIN
        anchor = verify.anchor_of(s)
        card = card_of(c)
        if anchor is None or sym not in symbols:
            return _j({"bars": [], "cvd": [], "card": card, "call": c})
        df, _ = candles.get(sym, min(anchor, t - 86_400_000))
        a, z = t - 3 * 3_600_000, t + 3 * 3_600_000
        bars = history.bars_between(df, MIN, a // 1000, z // 1000)
        cv: list[list[float]] = []
        with contextlib.suppress(Exception):
            dl = scvd.Delta(scvd.load_perp(data_dir, sym, a, z, None))
            for b in bars:
                d, _v, n = dl.window(a, int(b[0]) * 1000 + MIN)
                if n:
                    cv.append([b[0], round(d, 3)])
        sp = None
        with contextlib.suppress(Exception):
            sp = session_profile(sym, df, t)
        return _j({"bars": bars, "cvd": cv, "card": card, "call": c, "session_vp": sp,
                   "t": t // 1000})  # fmt: skip

    @app.get("/api/trades/{tid}/png")
    def trade_png(tid: int) -> FileResponse:
        s = store()
        t = s.one("SELECT chart_png FROM trades WHERE id=?", (tid,))
        if not t or not t["chart_png"]:
            raise HTTPException(404, "no chart")
        p = Path(t["chart_png"]).resolve()
        root = (data_dir / "paper").resolve()
        if root not in p.parents or not p.exists():
            raise HTTPException(404, "no chart")
        return FileResponse(p, media_type="image/png")

    @app.get("/api/performance")
    def performance() -> JSONResponse:
        s = store()
        rows = ledger_stats(s, cfg)
        for r in rows:
            r["color"] = VARIANT_COLORS.get(r["variant"], "#cbd5e1")
        weeks = sorted({w["week"] for r in rows for w in r["stats"]["weekly"]}, reverse=True)
        return _j({"ledgers": rows, "weeks": weeks})

    @app.get("/api/exits")
    def exit_shadow() -> JSONResponse:
        """Shadow exit comparison E0-E7 per variant (D-076, research only; shadow database)."""
        from flowlevels.shadow import exits
        from flowlevels.shadow.log import ShadowDb

        s = store()
        vers = s.versions()
        path = data_dir / "shadow" / "shadow.sqlite"
        rows: list[dict[str, Any]] = []
        err = None
        try:
            sdb = ShadowDb(path, readonly=True)
            try:
                rows = sdb.rows("SELECT * FROM exit_shadow")
            finally:
                sdb.close()
        except Exception as exc:  # table not there yet (shadow service not restarted)
            err = type(exc).__name__
        active = {(v["variant"], v["version"]) for v in vers}
        rows = [r for r in rows if (r["variant"], r["version"]) in active]
        st = exits.stats(rows)
        out = []
        for v in vers:
            ms = st.get(v["variant"]) or {k: {"n": 0, "open": 0, "win_rate": None, "mean_r": None,
                                              "median_r": None, "total_r": 0.0, "max_dd_r": 0.0}
                                          for k in exits.METHODS}  # fmt: skip
            out.append({"variant": v["variant"], "key": v["key"], "label": label_of(v["variant"]),
                        "color": VARIANT_COLORS.get(v["variant"], "#cbd5e1"), "methods": ms,
                        "own": exits.own_of_key(v["key"])})  # fmt: skip
        upd = max((int(r["updated_ts"]) for r in rows), default=None)
        return _j({"variants": out, "names": exits.NAMES, "updated_ts": upd, "error": err})

    @app.get("/api/compare")
    def compare() -> JSONResponse:
        """Profesor call journal vs the variants' signals (ITERATION-8 step 4, D-057)."""
        from flowlevels.paper import calls as pc

        s = store()
        c = pc.compare(s, cfg, data_dir)
        vs = [
            {"id": v, "label": label_of(v), "color": VARIANT_COLORS.get(v, "#cbd5e1"), **r}
            for v, r in sorted(c.rates.items())
        ]
        table = [{**r, "label": label_of(r["id"]), "color": VARIANT_COLORS.get(r["id"], "#cbd5e1")}
                 for r in pc.variant_table(s, cfg, c)]  # fmt: skip
        for x in c.calls:  # overlap badge of the annotator card (D-070), when written
            cd = card_of(x)
            o = (cd or {}).get("overlap") or {}
            x["overlap"] = ({"badge": o.get("badge"), "counterpart": o.get("counterpart"),
                             "cover": o.get("zone_cover")} if o else None)  # fmt: skip
        return _j({"calls": c.calls, "variants": vs, "unmatched": c.unmatched, "table": table})

    @app.get("/api/health")
    def health() -> JSONResponse:
        s = db.get()
        u = shutil.disk_usage(data_dir if data_dir.exists() else Path("."))
        disk = {"pct": 100 * u.used / u.total, "free_gb": u.free / 1e9, "total_gb": u.total / 1e9,
                "limit_pct": cfg.paper.disk_alert_pct}  # fmt: skip
        if s is None:
            return _j({"engine": {"status": "unknown"}, "symbols": [], "disk": disk, "events": [],
                       "notifications": {}, "demo": demo})  # fmt: skip
        sym = []
        clk = _clock(s, demo)
        for x in s.rows("SELECT * FROM symbol_state ORDER BY symbol"):
            lag = (clk - (int(x["last_minute_ts"]) + MIN)) / 1000 if x["last_minute_ts"] else None
            if demo:
                x["updated_ts"] = now_ms() - 3000
            sym.append({**x, "lag_s": lag, "bias": json.loads(x["bias"]) if x["bias"] else None})
        order = {s_: i for i, s_ in enumerate(symbols)}
        sym.sort(key=lambda x: order.get(x["symbol"], 99))
        nots = {r["status"]: r["n"] for r in s.rows(
            "SELECT status, count(*) AS n FROM notifications GROUP BY status")}  # fmt: skip
        last_sent = s.one("SELECT max(sent_ts) AS t FROM notifications WHERE status='sent'")
        return _j({
            "engine": _engine_state(s, cfg, demo), "symbols": sym, "disk": disk,
            "events": s.rows("SELECT * FROM events ORDER BY id DESC LIMIT 60"),
            "notifications": nots, "last_sent_ms": last_sent["t"] if last_sent else None,
            "telegram_web": bool(tg and tg.enabled), "demo": demo,
            "versions": variants(s),
            "stall_minutes": cfg.paper.stall_alert_minutes,
            "verify": _verify_view(vstate, cfg),
        })  # fmt: skip

    @app.get("/api/verify")
    def verify_get() -> JSONResponse:
        return _j(_verify_view(vstate, cfg))

    @app.post("/api/verify/run")
    async def verify_run() -> JSONResponse:
        loop_t = asyncio.get_running_loop().time()
        if not vstate["running"] and loop_t - vstate["last_run"] >= 20:
            await run_verify()
        return _j(_verify_view(vstate, cfg))

    @app.websocket("/ws")
    async def ws(sock: WebSocket) -> None:
        await sock.accept()
        last = None
        tick = 0
        try:
            while True:
                s = db.get()
                dv = s.data_version() if s else None
                hb = s.get_kv("heartbeat") if s else None
                cur = (dv, hb[1] if hb else None)
                if cur != last or tick % 15 == 0:
                    await sock.send_json(
                        {"type": "update", "dv": dv, "hb": cur[1], "server_ms": now_ms()}
                    )
                    last = cur
                tick += 1
                await asyncio.sleep(1.0)
        except (WebSocketDisconnect, RuntimeError):
            return

    @app.get("/", include_in_schema=False)
    def index() -> Response:
        return Response(index_html(), media_type="text/html",
                        headers={"Cache-Control": "no-cache"})  # fmt: skip

    @app.middleware("http")
    async def revalidate_static(request: Request, call_next: Any) -> Any:
        """Static files: always revalidate (ETag -> 304), never a heuristic cache hit."""
        resp = await call_next(request)
        if request.url.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    errs: dict[str, int] = {"minute": 0, "n": 0}

    @app.post("/api/client-error", include_in_schema=False)
    async def client_error(request: Request) -> Response:
        """Browser-side boot / render errors, logged to the journal only (no data written),
        at most CLIENT_ERRORS_PER_MIN per minute."""
        minute = int(now_ms() // 60_000)
        if errs["minute"] != minute:
            errs.update(minute=minute, n=0)
        errs["n"] += 1
        if errs["n"] <= CLIENT_ERRORS_PER_MIN:
            body = (await request.body())[:1500].decode("utf-8", "replace")
            log.warning("client error: %s", " ".join(body.split())[:1000])
        return Response(status_code=204)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def _verify_view(vstate: dict[str, Any], cfg: AppConfig) -> dict[str, Any]:
    return {
        "result": vstate["result"],
        "running": vstate["running"],
        "every_min": cfg.paper.verify_minutes,
    }


async def _verify_alert(tg: notify.Telegram, prev: dict[str, Any] | None,
                        res: dict[str, Any] | None) -> None:  # fmt: skip
    """Telegram on a pass -> fail transition (and when it passes again)."""
    if res is None:
        return
    was = prev["ok"] if prev else None
    if res["ok"] is False and was is not False:
        bad = [
            f"{x['symbol']}: " + ", ".join(c["name"] for c in x["checks"] if c["ok"] is False)
            + (f" ({x['note']})" if x.get("note") and not x["checks"] else "")
            for x in res["symbols"] if x["ok"] is False
        ]  # fmt: skip
        detail = html.escape("; ".join(bad)[:600])
        await tg.send("<b>⚠️ Kontrola krzyżowa: BŁĄD</b> (silnik vs niezależne przeliczenie): "
                      + detail + ". Szczegóły: Health → Cross-check.")  # fmt: skip
    elif res["ok"] is True and was is False:
        await tg.send("<b>✅ Kontrola krzyżowa znowu zgodna</b>")


def _trade_row(t: dict[str, Any]) -> dict[str, Any]:
    keep = {k: v for k, v in t.items() if k not in ("chart_json",)}
    keep["exit2"] = notify.exit2(t)
    keep["held_h"] = (
        (int(t["exit_ts"]) if t["exit_ts"] else int(t["last_ts"] or t["entry_ts"]))
        - int(t["entry_ts"])
    ) / 3_600_000
    return keep


async def _watchdog(db: Db, cfg: AppConfig, tg: notify.Telegram) -> None:
    """Alert when the engine heartbeat is stale; alert again when it is back."""
    down_since: int | None = None
    while True:
        await asyncio.sleep(30)
        try:
            s = db.get()
            if s is None:
                continue
            st = _engine_state(s, cfg)
            if st["status"] in ("stale", "stopped") and down_since is None:
                down_since = now_ms()
                what = "zatrzymany" if st["status"] == "stopped" else "nie odpowiada"
                ok, err = await tg.send(
                    f"<b>⚠️ Silnik paper {what}</b>: brak sygnału życia od "
                    f"{st.get('heartbeat_age_s', 0) / 60:.0f} min (systemd powinien go "
                    "zrestartować; sprawdź <code>journalctl -u flowlevels-paper</code>)."
                )
                if not ok:
                    log.warning("watchdog alert failed: %s", err)
            elif st["status"] == "running" and down_since is not None:
                await tg.send(
                    "<b>✅ Silnik paper znowu działa</b> po "
                    f"{(now_ms() - down_since) / 60000:.0f} min."
                )
                down_since = None
        except Exception as exc:  # never let the watchdog kill the web process
            log.warning("watchdog error: %s", type(exc).__name__)
