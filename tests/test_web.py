"""Dashboard API on a ledger written by the real engine (synthetic data, no network)."""

from __future__ import annotations

import asyncio
import itertools
from pathlib import Path

from fastapi.testclient import TestClient

from flowlevels.web.app import create_app
from tests.test_paper import MIN, _cfg, _engine, _setup


def _client(tmp: Path) -> TestClient:
    cfg = _cfg()
    _, ex = _setup(tmp)
    eng = _engine(tmp, ex, cfg)
    asyncio.run(eng.start())
    for _ in range(12):
        ex.now += 6 * 60 * MIN
        asyncio.run(eng.step())
    eng.feed.flush()  # live minutes to disk, as the engine does every paper.flush_minutes
    eng.store.close()
    return TestClient(create_app(cfg, tmp / "paper" / "paper.sqlite", tmp))


def test_api_endpoints(tmp_path: Path) -> None:
    c = _client(tmp_path)
    s = c.get("/api/summary").json()
    assert s["demo"] is False and [v["id"] for v in s["variants"]] == list("abcdefg")
    assert s["fine_symbols"] == ["BTCUSDT"]
    tr = c.get("/api/trades").json()["trades"]
    assert tr, "synthetic data should give trades"
    one = c.get(f"/api/trades/{tr[0]['id']}").json()
    assert one["chart"]["bars"] and one["reasons"]
    assert {r["rule"] for r in one["reasons"]} >= {"Trigger", "Stop"}
    wins = c.get("/api/trades", params={"result": "win"}).json()["trades"]
    assert all(t["status"] == "closed" and t["net_r"] > 0 for t in wins)
    only_a = c.get("/api/trades", params={"variant": "a"}).json()["trades"]
    assert {t["variant"] for t in only_a} <= {"a"}
    perf = c.get("/api/performance").json()
    assert len(perf["ledgers"]) == 7
    assert all("progress" in x["stats"] and "backtest" in x for x in perf["ledgers"])
    for tf in ("15m", "30m", "1h", "4h"):
        ch = c.get(f"/api/chart/BTCUSDT/{tf}").json()
        assert ch["bars"] and "overlay" in ch and "markers" in ch
    # 1m / 5m (BTC only, D-068): built from the stored 1m candles up to the engine's last
    # computation; the session profile of g in the readout; lazy older bars; CVD times
    ov_end = c.get("/api/chart/BTCUSDT/15m").json()["overlay"]["end"]
    for tf, step in (("1m", 60), ("5m", 300)):
        ch = c.get(f"/api/chart/BTCUSDT/{tf}").json()
        b = ch["bars"]
        assert b and all(y[0] - x[0] == step for x, y in itertools.pairwise(b))
        assert b[-1][0] <= ov_end and ch["tf"] == tf and "markers" in ch
        vp = ch["readout"]["session_vp"]
        assert vp is not None and vp["val"] <= vp["poc"] <= vp["vah"] and vp["shape"] in "bPD"
        old = c.get(f"/api/bars/BTCUSDT/{tf}", params={"before": b[0][0], "limit": 50}).json()
        assert old["bars"] and old["bars"][-1][0] == b[0][0] - step
        cv = c.get(f"/api/cvd/BTCUSDT/{tf}", params={"mode": "day"}).json()
        assert cv.get("empty") or len(cv["times"]) == len(b)
    assert c.get("/api/chart/BTCUSDT/3m").status_code == 404
    t1 = c.get(f"/api/trades/{tr[0]['id']}/bars", params={"tf": "1m"}).json()["bars"]
    assert tr[0]["symbol"] == "BTCUSDT" and t1 and t1[1][0] - t1[0][0] == 60
    assert c.get(f"/api/trades/{tr[0]['id']}/bars", params={"tf": "15m"}).status_code == 404
    assert c.get("/api/chart/BTCUSDT/2h").status_code == 404
    assert c.get("/api/chart/FOOUSDT/1h").status_code == 404
    h = c.get("/api/health").json()
    assert h["engine"]["status"] in ("running", "stale", "stopped")
    assert h["symbols"][0]["symbol"] == "BTCUSDT"
    assert c.get("/api/positions").status_code == 200
    cmp = c.get("/api/compare").json()
    assert cmp["calls"] == [] and [v["id"] for v in cmp["variants"]] == list("abcdefg")
    labels = [v["label"] for v in cmp["variants"][-3:]]
    assert labels == ["e — Profesor (replika)", "f — Profesor v2", "g — Profesor 1m"]
    assert [r["id"] for r in cmp["table"]] == ["e", "f", "g"]
    assert all({"match", "trades", "win", "be", "mean_r", "cost_r", "fill", "color"} <= set(r)
               for r in cmp["table"])  # fmt: skip
    assert c.get("/api/calls/1/chart").status_code == 404
    assert c.get("/").status_code == 200 and "app.js" in c.get("/").text
    # cache busting: versioned module / stylesheet URLs, charts.js pinned by an import map,
    # static files always revalidated (a stale charts.js next to a new app.js blanks the app)
    html = c.get("/").text
    assert "/static/app.js?v=" in html and "/static/theme.css?v=" in html
    assert '"imports": {"/static/charts.js": "/static/charts.js?v=' in html
    assert html.index('type="importmap"') < html.index('type="module"')
    js = c.get("/static/charts.js")
    assert js.headers["cache-control"] == "no-cache" and "javascript" in js.headers["content-type"]
    assert c.post("/api/client-error", content=b'{"msg": "x"}').status_code == 204
    with c.websocket_connect("/ws") as ws:
        msg = ws.receive_json()
        assert "dv" in msg and "server_ms" in msg


def test_call_chart_on_1m(tmp_path: Path) -> None:
    """A logged call (Porównanie card, D-068): 1m bars 3 h around it and the card (none yet)."""
    from flowlevels.paper import calls as pc
    from flowlevels.paper.store import Store

    c = _client(tmp_path)
    b = c.get("/api/chart/BTCUSDT/1m").json()["bars"]
    t = b[-200][0] * 1000
    st = Store(tmp_path / "paper" / "paper.sqlite")
    cid = pc.add_call(st, t, "BTC", "short", (b[-200][2], b[-200][2] + 20), note="x")
    st.close()
    st = Store(tmp_path / "paper" / "paper.sqlite")
    pid = pc.add_call(st, t, "BTC", "short", (b[-200][2], b[-200][2] + 20), kind="plan")
    st.close()
    cmp = c.get("/api/compare").json()
    assert [(x["id"], x["kind"], x["overlap"]) for x in cmp["calls"]] == [
        (cid, "entry", None),
        (pid, "plan", None),
    ]
    assert cmp["variants"][0]["total"] == 1  # the match rate counts his entries only
    d = c.get(f"/api/calls/{cid}/chart").json()
    assert d["card"] is None and d["call"]["id"] == cid and d["t"] == t // 1000
    assert d["bars"][0][0] == d["t"] - 3 * 3600 and all(x[0] >= d["bars"][0][0] for x in d["cvd"])


def test_png_path_must_stay_inside_data_dir(tmp_path: Path) -> None:
    c = _client(tmp_path)
    import sqlite3

    db = sqlite3.connect(tmp_path / "paper" / "paper.sqlite")
    db.execute("UPDATE trades SET chart_png='/etc/passwd'")
    db.commit()
    tid = c.get("/api/trades").json()["trades"][0]["id"]
    assert c.get(f"/api/trades/{tid}/png").status_code == 404


def test_no_database_gives_503(tmp_path: Path) -> None:
    c = TestClient(create_app(_cfg(), tmp_path / "missing.sqlite", tmp_path))
    assert c.get("/api/trades").status_code == 503
    assert c.get("/").status_code == 200
