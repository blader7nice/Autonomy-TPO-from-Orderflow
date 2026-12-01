"""Browser smoke test of the dashboard (mobile iPhone + desktop viewports, every tab): fails on
any console error, uncaught exception, failed request, wrong MIME type or empty page. Runs the
real app in-process on the synthetic engine ledger. Skipped when no Playwright Chromium is
installed (on the VPS it lives in the repo's gitignored .cache/, see README)."""

from __future__ import annotations

import asyncio
import json
import os
import socket
import threading
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import polars as pl
import pytest
import uvicorn

from flowlevels.web.app import create_app
from tests.test_paper import MIN, _cfg, _engine, _setup

ROOT = Path(__file__).resolve().parents[1]
DAY = 86_400_000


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


HAS_BROWSER = _browser_env()
needs_browser = pytest.mark.skipif(not HAS_BROWSER, reason="no Playwright Chromium")


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[str, Path]]:
    tmp = tmp_path_factory.mktemp("web")
    cfg = _cfg()
    _, ex = _setup(tmp)
    eng = _engine(tmp, ex, cfg)
    asyncio.run(eng.start())
    for _ in range(12):
        ex.now += 6 * 60 * MIN
        asyncio.run(eng.step())
    eng.store.close()
    app = create_app(cfg, tmp / "paper" / "paper.sqlite", tmp, verify_loop=False)
    port = _free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.1)
    yield f"http://127.0.0.1:{port}", tmp
    srv.should_exit = True
    th.join(10)


@needs_browser
def test_every_tab_mobile_and_desktop(server: tuple[str, Path]) -> None:
    from flowlevels.web import smoke

    assert smoke.run(server[0], settle_ms=800) == []


# Records every chart, its candle series and its line series (added / removed) for the checks.
HOOK = """
(() => { let lw; Object.defineProperty(window, 'LightweightCharts', { configurable: true,
  get() { return lw; },
  set(v) { const cc = v.createChart; window.__charts = [];
    lw = { ...v, createChart: (...a) => {
      const c = cc(...a), rec = { chart: c, candles: null, lines: [] };
      const acs = c.addCandlestickSeries.bind(c), als = c.addLineSeries.bind(c);
      const rm = c.removeSeries.bind(c);
      c.addCandlestickSeries = (...b) => (rec.candles = acs(...b));
      c.addLineSeries = (...b) => { const s = als(...b); rec.lines.push(s); return s; };
      c.removeSeries = (s) => { rec.lines = rec.lines.filter((x) => x !== s); return rm(s); };
      window.__charts.push(rec); return c; } }; } }); })();
"""
SHARE = """() => {
  const { chart, candles: s } = window.__charts[0];
  const r = chart.timeScale().getVisibleLogicalRange(), H = chart.paneSize().height;
  let lo = Infinity, hi = -Infinity;
  for (let i = Math.max(0, Math.ceil(r.from)); i <= Math.floor(r.to); i++) {
    const b = s.dataByIndex(i);
    if (b && b.high != null) { lo = Math.min(lo, b.low); hi = Math.max(hi, b.high); } }
  return { auto: chart.priceScale("right").options().autoScale,
           share: (hi - lo) / (s.coordinateToPrice(0) - s.coordinateToPrice(H)) };
}"""


def _write_cvd_stores(root: Path, t0: int, t1: int) -> None:
    """Synthetic spot / perp minutes for BTCUSDT over [t0, t1) (different deltas per source)."""
    n = (t1 - t0) // MIN
    i = pl.int_range(0, n, eager=True)
    frames = {
        "spot_klines": pl.DataFrame({"minute_ts": t0 + i * MIN, "volume": 5.0 + i % 3,
                                     "taker_buy_volume": 1.0 + i % 4}),
        "klines_taker": pl.DataFrame({"minute_ts": t0 + i * MIN, "volume": 20.0 + i % 5,
                                      "taker_buy_volume": 12.0 - i % 7}),
    }  # fmt: skip
    for sub, df in frames.items():
        d = root / sub / "BTCUSDT"
        d.mkdir(parents=True, exist_ok=True)
        df = df.with_columns(
            pl.from_epoch(pl.col("minute_ts"), time_unit="ms").dt.strftime("%Y-%m").alias("m")
        )
        for (m,), part in df.group_by("m"):
            part.drop("m").write_parquet(d / f"{m}.parquet")


@needs_browser
def test_price_scale_follows_candles_and_cvd_resets_at_midnight(server: tuple[str, Path]) -> None:
    from playwright.sync_api import sync_playwright

    url, data_dir = server
    with urllib.request.urlopen(f"{url}/api/chart/BTCUSDT/15m") as r:
        bars = json.load(r)["bars"]
    t_first, t_last = bars[0][0] * 1000, bars[-1][0] * 1000
    assert t_last // DAY > t_first // DAY, "the synthetic chart must span a midnight"
    _write_cvd_stores(data_dir, t_first // DAY * DAY - DAY, t_last + DAY)
    with urllib.request.urlopen(f"{url}/api/cvd/BTCUSDT/15m?mode=day") as r:
        payload = json.load(r)
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        ctx = br.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(HOOK)
        ctx.add_init_script("localStorage.setItem('symbol','BTCUSDT');localStorage.setItem('tf','15m');"
                            "localStorage.setItem('cvdMode','day')")  # fmt: skip
        page = ctx.new_page()
        page.goto(f"{url}/#/chart")
        page.wait_for_function("window.__charts?.[1]?.lines.length > 1", timeout=15000)
        page.wait_for_timeout(500)
        # price scale: candles only (+ indicators near them); a drag on the axis keeps it so
        st = page.evaluate(SHARE)
        assert st["auto"] and st["share"] > 0.5
        box = page.locator("#chart").bounding_box()
        assert box is not None
        ax = box["x"] + box["width"] - 25
        page.mouse.move(ax, box["y"] + 100)
        page.mouse.down()
        page.mouse.move(ax, box["y"] + 300, steps=8)
        page.mouse.up()
        assert page.evaluate(SHARE)["auto"] is True
        near = page.evaluate("async () => (await import('/static/charts.js')).nearRange("
                             "100, 110, [111, 130, 95, null])")  # fmt: skip
        assert near == {"minValue": 100, "maxValue": 111}  # 130 and 95 are > 15 % away
        # CVD: one line per day and source, starting at exactly 0 at 00:00 UTC; the previous
        # day's line ends at that 00:00 with the day's total
        runs = page.evaluate("() => window.__charts[1].lines.slice(1).map((s) => s.data()"
                             ".map((p) => [p.time, p.value]))")  # fmt: skip
        br.close()
    times = payload["times"]
    eod = {(t, v) for k in ("spot_eod", "perp_eod")
           for t, v in zip(times, payload[k], strict=True) if v is not None}  # fmt: skip
    starts = [r for r in runs if r[0][0] % 86400 == 0]
    assert len(starts) >= 2  # spot and perp each start a day at 00:00
    assert all(r[0][1] == 0 for r in starts)
    for r in runs:
        day = r[0][0] // 86400
        assert all(t // 86400 == day or (t == (day + 1) * 86400 and k == len(r) - 1)
                   for k, (t, _) in enumerate(r))  # fmt: skip
        if r[-1][0] % 86400 == 0 and len(r) > 1:
            assert (r[-1][0], r[-1][1]) in eod  # the day total of that source
