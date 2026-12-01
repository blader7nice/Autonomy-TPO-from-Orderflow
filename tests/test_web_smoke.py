"""Browser smoke test of the dashboard (mobile iPhone + desktop viewports, every tab): fails on
any console error, uncaught exception, failed request, wrong MIME type or empty page. Runs the
real app in-process on the synthetic engine ledger. Skipped when no Playwright Chromium is
installed (on the VPS it lives in the repo's gitignored .cache/, see README)."""

from __future__ import annotations

import asyncio
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from flowlevels.web.app import create_app
from tests.test_paper import MIN, _cfg, _engine, _setup

ROOT = Path(__file__).resolve().parents[1]


def _browser_env() -> bool:
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".cache" / "playwright"))
    libs = ROOT / ".cache" / "pwlibs" / "usr" / "lib" / "x86_64-linux-gnu"
    if libs.is_dir() and str(libs) not in os.environ.get("LD_LIBRARY_PATH", ""):
        os.environ["LD_LIBRARY_PATH"] = f"{libs}:{os.environ.get('LD_LIBRARY_PATH', '')}"
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            pw.chromium.launch().close()
        return True
    except Exception:
        return False


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.skipif(not _browser_env(), reason="no Playwright Chromium")
def test_every_tab_mobile_and_desktop(tmp_path: Path) -> None:
    from flowlevels.web import smoke

    cfg = _cfg()
    _, ex = _setup(tmp_path)
    eng = _engine(tmp_path, ex, cfg)
    asyncio.run(eng.start())
    for _ in range(12):
        ex.now += 6 * 60 * MIN
        asyncio.run(eng.step())
    eng.store.close()
    app = create_app(cfg, tmp_path / "paper" / "paper.sqlite", tmp_path, verify_loop=False)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    try:
        problems = smoke.run(f"http://127.0.0.1:{port}", settle_ms=800)
    finally:
        server.should_exit = True
        th.join(10)
    assert problems == []
