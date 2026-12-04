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
    eng.feed.flush()  # live minutes to disk (as test_web): the session profile needs them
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


def _write_cvd_stores(
    root: Path, t0: int, t1: int, spot_gap: tuple[int, int] | None = None
) -> None:
    """Synthetic spot / perp minutes for BTCUSDT over [t0, t1) (different deltas per source);
    spot minutes in `spot_gap` [a, b) are left out."""
    n = (t1 - t0) // MIN
    i = pl.int_range(0, n, eager=True)
    spot = pl.DataFrame({"minute_ts": t0 + i * MIN, "volume": 5.0 + i % 3,
                         "taker_buy_volume": 1.0 + i % 4})  # fmt: skip
    if spot_gap:
        spot = spot.filter(
            (pl.col("minute_ts") < spot_gap[0]) | (pl.col("minute_ts") >= spot_gap[1])
        )
    frames = {
        "spot_klines": spot,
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
    m1 = (t_first // DAY + 1) * DAY  # first midnight on the chart
    gap = (m1 + 60 * MIN, m1 + 70 * MIN)  # 10 spot minutes missing: that day's CVD is partial
    _write_cvd_stores(data_dir, t_first // DAY * DAY - DAY, t_last + DAY, gap)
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
        # price scale: candles only (+ indicators near them); a drag on the price axis switches
        # autoscale off VISIBLY (AUTO button), a click or a double-click on the axis restores it
        st = page.evaluate(SHARE)
        assert st["auto"] and st["share"] > 0.5
        lit = "() => document.querySelector('#autobtn').classList.contains('active')"
        assert page.evaluate(lit) is True
        box = page.locator("#chart").bounding_box()
        assert box is not None
        ax = box["x"] + box["width"] - 25

        def drag() -> None:
            page.mouse.move(ax, box["y"] + 100)
            page.mouse.down()
            page.mouse.move(ax, box["y"] + 300, steps=8)
            page.mouse.up()
            page.wait_for_timeout(100)

        drag()
        assert page.evaluate(SHARE)["auto"] is False and page.evaluate(lit) is False
        page.click("#autobtn")
        assert page.evaluate(SHARE)["auto"] is True and page.evaluate(lit) is True
        drag()
        page.mouse.dblclick(ax, box["y"] + 200)
        page.wait_for_timeout(100)
        assert page.evaluate(SHARE)["auto"] is True and page.evaluate(lit) is True
        near = page.evaluate("async () => (await import('/static/charts.js')).nearRange("
                             "100, 110, [111, 130, 95, null])")  # fmt: skip
        assert near == {"minValue": 100, "maxValue": 111}  # 130 and 95 are > 15 % away
        # CVD: one line per day and source, starting at exactly 0 at 00:00 UTC; the previous
        # day's line ends at that 00:00 with the day's total
        runs = page.evaluate("() => window.__charts[1].lines.slice(1).map((s) => s.data()"
                             ".map((p) => [p.time, p.value]))")  # fmt: skip
        styles = page.evaluate("() => window.__charts[1].lines.slice(1).map((s) => "
                               "[s.options().lineStyle, s.options().color])")  # fmt: skip
        # D-066: monochrome candles from the theme tokens (never green / red); zoomed far out
        # (< 5 px per bar) a down bar's border and wick turn mid grey so it still reads as down
        co = ("() => { const o = window.__charts[0].candles.options(); return [o.upColor, "
              "o.borderUpColor, o.downColor, o.borderDownColor, o.wickUpColor, o.wickDownColor, "
              "o.borderVisible, o.wickVisible]; }")  # fmt: skip
        zoom = ("n => { const ts = window.__charts[0].chart.timeScale(); "
                "const r = ts.getVisibleLogicalRange(); ts.setVisibleLogicalRange("
                "{ from: r.to - n, to: r.to }); }")  # fmt: skip
        page.evaluate(zoom, 30)
        page.wait_for_timeout(150)
        wide = page.evaluate(co)
        page.evaluate(zoom, 3000)
        page.wait_for_timeout(150)
        thin = page.evaluate(co)
        br.close()
    up, wick = ["#f2f2f2", "#f2f2f2"], "#bdbdbd"
    assert wide == [*up, "#000000", "#d0d0d0", wick, wick, True, True]
    assert thin == [*up, "#000000", "#6e6e6e", wick, "#6e6e6e", True, True]
    # partial windows are drawn (D-065: solid at a lower opacity, never dashed), not hidden;
    # exact values where coverage is complete; the 10 missing minutes are a gap of the payload
    i_gap = [k for k, t in enumerate(payload["times"]) if gap[1] <= t * 1000 < m1 + DAY]
    assert i_gap and all(payload["spot"][k] is not None for k in i_gap)
    assert any(payload["spot_cov"][k] < 0.98 for k in i_gap)
    assert all(st == 0 for st, _ in styles) and any("0.45)" in col for _, col in styles)
    assert payload["spot_gaps"] == [[gap[0], gap[1]]] and payload["perp_gaps"] == []
    assert all(c == 1.0 for c in payload["perp_cov"] if c is not None)
    times = payload["times"]
    eod = {(t, v) for k in ("spot_eod", "perp_eod")
           for t, v in zip(times, payload[k], strict=True) if v is not None}  # fmt: skip
    runs = [r for r in runs if r]  # lines without data (no multi-exchange stores here)
    starts = [r for r in runs if r[0][0] % 86400 == 0]
    assert len(starts) >= 2  # spot and perp each start a day at 00:00
    assert all(r[0][1] == 0 for r in starts)
    for r in runs:
        day = r[0][0] // 86400
        assert all(t // 86400 == day or (t == (day + 1) * 86400 and k == len(r) - 1)
                   for k, (t, _) in enumerate(r))  # fmt: skip
        if r[-1][0] % 86400 == 0 and len(r) > 1:
            assert (r[-1][0], r[-1][1]) in eod  # the day total of that source


# geometry of the main elements per tab: [selector, index, x, y, width, height]
GEOMETRY = """() => [...document.querySelectorAll(
  '.page, .page-head, .page-head > *, .split > *, .chart-wrap, .cvd-wrap, .cvd-head, .card, '
  + '.tabbar, table')].map((e, i) => { const r = e.getBoundingClientRect();
  return [e.className || e.tagName, i, Math.round(r.x), Math.round(r.y), Math.round(r.width),
          Math.round(r.height)]; })"""


@needs_browser
def test_mobile_layout_unchanged_by_wide_desktop_css(server: tuple[str, Path]) -> None:
    """D-061: the full-width desktop rules live in wide.css (media min-width 861px); on a phone
    every element keeps its exact geometry with that stylesheet removed."""
    from playwright.sync_api import sync_playwright

    from flowlevels.web.smoke import VIEWPORTS

    url, _ = server
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        ctx = br.new_context(**VIEWPORTS["mobile"])
        page = ctx.new_page()
        for tab in ("chart", "positions", "trades", "performance", "compare", "health"):
            page.goto(f"{url}/#/{tab}")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(400)
            assert page.evaluate("() => !!document.querySelector('#wide-css')")
            with_wide = page.evaluate(GEOMETRY)
            page.evaluate("() => { document.querySelector('#wide-css').disabled = true; }")
            page.wait_for_timeout(200)
            without = page.evaluate(GEOMETRY)
            page.evaluate("() => { document.querySelector('#wide-css').disabled = false; }")
            assert with_wide == without, tab
        # desktop: the chart column takes the width, the side panel stays fixed
        dctx = br.new_context(viewport={"width": 2560, "height": 1440})
        dp = dctx.new_page()
        dp.goto(f"{url}/#/chart")
        dp.wait_for_load_state("networkidle")
        dp.wait_for_timeout(400)
        g = dp.evaluate("""() => { const w = (q) => document.querySelector(q)
            .getBoundingClientRect().width;
          return { split: w('.split'), side: w('#side'), chart: w('.chart-wrap'),
                   scroll: document.documentElement.scrollWidth, vw: innerWidth }; }""")
        br.close()
    assert 360 <= g["side"] <= 400 and g["chart"] > 0.7 * g["split"] and g["scroll"] <= g["vw"]


HTF_CHECK = """async () => {
  const m = await import('/static/charts.js');
  // 12 supply zones above 100 and 12 demand zones below, some overlapping / near-touching
  const zs = [];
  for (let i = 0; i < 12; i++) {
    zs.push({ dir: -1, tf: i % 3 ? '4h' : '1d', low: 101 + 2 * i, high: 101.8 + 2 * i,
              created: i });
    zs.push({ dir: 1, tf: '4h', low: 98.2 - 2 * i - (i % 2 ? 0.3 : 0), high: 99 - 2 * i,
              created: i });
  }
  const atr = 2;  // gap 0.5: zones 1.2 apart stay apart, overlapping ones merge
  zs.push({ dir: -1, tf: '4h', low: 101.5, high: 102.5, created: 99 });  // overlaps the first
  const groups = m.mergeHtf(zs, 0.25 * atr);
  const def = m.pickHtf(groups, 100, false), all = m.pickHtf(groups, 100, true);
  const merged = groups.find((g) => g.zones.length > 1);
  // labels of every band of the full set on a 300 px pane (1 price = 10 px): never overlap
  const L = new m.PaneLabels();
  L.series = { priceToCoordinate: (p) => 150 - (p - 100) * 10 };
  L.items = all.shown.map((g) => ({ price: (g.low + g.high) / 2, span: [g.low, g.high],
    group: 'htf' + g.dir, mergePx: 14, prio: 1, band: g,
    fmt: (its) => 'strefa ' + m.htfTfs(its.flatMap((i) => i.band.zones)) }));
  const ys = L.layout(300).map((g) => g.y).sort((a, b) => a - b);
  return { def: def.shown.length, all: all.shown.length, groups: groups.length,
    mergedTfs: m.htfTfs(merged.zones), d: merged.d,
    minGap: Math.min(...ys.slice(1).map((y, i) => y - ys[i])),
    above: def.shown.filter((g) => g.low > 100).length,
    below: def.shown.filter((g) => g.high < 100).length };
}"""
PAGE_HTF = """async () => {
  const m = await import('/static/charts.js');
  const out = {};
  const set = m.Bands.prototype.set;
  m.Bands.prototype.set = function (b, ...r) {
    out.bands = b.filter((x) => x.hgroup).length; return set.call(this, b, ...r); };
  document.querySelector('#allhtf').click(); document.querySelector('#allhtf').click();
  await new Promise((r) => setTimeout(r, 300));
  m.Bands.prototype.set = set;
  return out;
}"""


@needs_browser
def test_htf_bands_default_nearest_merged_labels_apart(server: tuple[str, Path]) -> None:
    """D-065: by default at most 3 HTF bands above and 3 below the price; zones of one side
    that overlap or lie closer than 0.25 x ATR(4h) are one band ("D + 4H" wins D styling);
    the right-edge labels never overlap."""
    from playwright.sync_api import sync_playwright

    url, _ = server
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        ctx = br.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(
            "localStorage.setItem('symbol','BTCUSDT');localStorage.setItem('tf','1h')"
        )
        page = ctx.new_page()
        page.goto(f"{url}/#/chart")
        page.wait_for_selector("#allhtf")
        page.wait_for_timeout(1500)
        r = page.evaluate(HTF_CHECK)
        live = page.evaluate(PAGE_HTF)
        br.close()
    assert r["def"] <= 6 and r["above"] == 3 and r["below"] == 3
    assert r["all"] == r["groups"] > 6
    assert r["mergedTfs"] == "D + 4H" and r["d"] is True
    assert r["minGap"] >= 18  # one pill height (PH): merged or pushed apart, never overlapping
    assert live["bands"] <= 6


LABELS = """() => {
  const l = window.__chartLabels || {pills: [], boxes: []};
  const bx = [...l.pills, ...l.boxes], ov = [];
  for (let i = 0; i < bx.length; i++) for (let j = i + 1; j < bx.length; j++) {
    const a = bx[i], b = bx[j];
    const hit = a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
    if (hit) ov.push([a.text, b.text]);
  }
  return {view: l.view, pills: l.pills.length, boxes: l.boxes.length, overlaps: ov,
          render: (window.__chartRender || {}).ms};
}"""


@needs_browser
@pytest.mark.parametrize("tf", ["15m", "1h", "4h"])
def test_simple_view_default_on_mobile_labels_apart(server: tuple[str, Path], tf: str) -> None:
    """D-072: phones open in "widok prosty": at most 8 level labels, no text drawn on the price
    pane overlaps another (pills, zone tags, session / divergence labels), render < 1 s; the
    full view keeps every label apart too and the overlay layer raises no error."""
    from playwright.sync_api import sync_playwright

    from flowlevels.web.smoke import VIEWPORTS

    url, _ = server
    got = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        for vp in ("mobile", "desktop"):
            ctx = br.new_context(**VIEWPORTS[vp])
            ctx.add_init_script(
                f"localStorage.setItem('symbol','BTCUSDT');localStorage.setItem('tf','{tf}');"
                "localStorage.setItem('ind', JSON.stringify({sesje: true, big: true, vrvp: true,"
                " htfc: true, vwap: true, oi: true}));"
            )
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e, a=errs: a.append(str(e)))
            page.on("console", lambda m, a=errs: a.append(m.text) if m.type == "error" else None)
            page.goto(f"{url}/#/chart")
            page.wait_for_selector("#viewseg")
            page.wait_for_timeout(2000)
            got[vp] = page.evaluate(LABELS)
            # leave the page and come back: the overlays bind to the new charts
            page.goto(f"{url}/#/positions")
            page.goto(f"{url}/#/chart")
            page.wait_for_selector("#viewseg")
            page.wait_for_timeout(1500)
            got[vp]["errs"] = errs + [
                t.strip() for t in page.locator(".error-card").all_inner_texts()
            ]
            ctx.close()
        br.close()
    m, d = got["mobile"], got["desktop"]
    assert m["view"] == "prosty" and d["view"] == "pelny"
    assert 0 < m["pills"] <= 8, m
    assert m["overlaps"] == [] and d["overlaps"] == [], (m, d)
    assert m["render"] is not None and m["render"] < 1000
    assert m["errs"] == [] and d["errs"] == []


STRIP = """() => {
  const l = window.__chartLabels || {}, h = l.htf, bx = l.boxes || [];
  const hit = (b) => b.x + b.w > h.x0 && b.x < h.x0 + h.w;
  const inStrip = h ? bx.filter(hit).map((b) => b.text) : [];
  return { view: l.view, viewBars: l.viewBars, htf: h, inStrip, hl: l.sessionHL || [] };
}"""


def test_htf_strip_session_highs_lows_and_default_range(server: tuple[str, Path]) -> None:
    """D-074 / D-075: on 30m the strip shows 4H + D candles right of the newest candle (wide
    panes up to 4 per set, narrower desktops up to 3), each >= 12 px, the newest of each set
    forming, no text of the pane inside the strip; a phone has no room for it. Session highs /
    lows only from today and yesterday, a taken one unlabelled.
    The 30m chart opens on 3 days (144 bars)."""
    from playwright.sync_api import sync_playwright

    from flowlevels.web.smoke import VIEWPORTS

    url, _ = server
    got = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        for vp in ("wide", "desktop", "mobile"):
            ctx = br.new_context(**VIEWPORTS[vp])
            ctx.add_init_script(
                "localStorage.setItem('symbol','BTCUSDT');localStorage.setItem('tf','30m');"
                "localStorage.setItem('view','pelny');"
                "localStorage.setItem('ind', JSON.stringify({sesje: true, big: true, vrvp: false,"
                " htfc: true, vwap: false, oi: true}));"
            )
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e, a=errs: a.append(str(e)))
            page.goto(f"{url}/#/chart")
            page.wait_for_selector("#viewseg")
            page.wait_for_timeout(2500)
            got[vp] = page.evaluate(STRIP)
            got[vp]["errs"] = errs
            ctx.close()
        br.close()
    for vp, n in (("wide", 4), ("desktop", 3)):
        g = got[vp]
        assert g["errs"] == [] and g["htf"], (vp, g)
        cs = g["htf"]["candles"]
        tfs = [c["tf"] for c in cs]
        assert set(tfs) == {"4H", "D"} and all(0 < tfs.count(x) <= n for x in ("4H", "D")), tfs
        assert all(c["w"] >= 12 for c in cs)
        for x in ("4H", "D"):  # the newest of each set is the forming one
            assert [c["forming"] for c in cs if c["tf"] == x][-1], (x, cs)
        assert g["inStrip"] == [], (vp, g)
        assert g["viewBars"] == 144, g["viewBars"]
        # the fixture's minute history is short (often no finished session in view); the real
        # data check is the D-074 screenshot run (10 lines per BTC / ETH 30m shot)
        hl = g["hl"]
        today = max((x["from"] for x in hl), default=0) // 86400 * 86400
        assert all(x["from"] >= today - 86400 for x in hl), hl
        assert not any(x["taken"] and x["labelled"] for x in hl), hl
    assert got["mobile"]["htf"] is None and got["mobile"]["errs"] == []


ROW = """() => {
  const vis = (e) => e && !e.hidden && e.offsetParent !== null;
  const box = (e) => {
    const r = e.getBoundingClientRect();
    return { x: r.x, y: r.y, w: r.width, h: r.height };
  };
  const groups = [...document.querySelectorAll('#indbar .tgroup')].filter(vis).map((g) => ({
    g: g.dataset.g, title: g.querySelector('.tg-title').innerText, ...box(g),
    chips: [...g.querySelectorAll('.chip')].filter(vis).map((c) => ({
      text: c.innerText.replace('✓', '').trim(),
      key: c.dataset.i || c.dataset.d, title: c.title, ...box(c) })) }));
  const chips = groups.flatMap((g) => g.chips), ov = [];
  for (let i = 0; i < chips.length; i++) for (let j = i + 1; j < chips.length; j++) {
    const a = chips[i], b = chips[j];
    const hx = a.x < b.x + b.w - 0.5 && b.x < a.x + a.w - 0.5;
    if (hx && a.y < b.y + b.h - 0.5 && b.y < a.y + a.h - 0.5) ov.push([a.text, b.text]);
  }
  const bar = document.querySelector('#indbar');
  const sym = (document.querySelector('#syms .chip.active') || {}).dataset?.s;
  return { sym, groups, ov, heights: [...new Set(chips.map((c) => Math.round(c.h)))],
           barBottom: bar.getBoundingClientRect().bottom,
           chartTop: document.querySelector('#chart').getBoundingClientRect().top,
           scroll: bar.scrollWidth > bar.clientWidth + 1, wraps: getComputedStyle(bar).flexWrap };
}"""


@pytest.mark.parametrize(
    ("sym", "tf"), [("BTCUSDT", "15m"), ("ETHUSDT", "15m"), ("BTCUSDT", "30m")]
)
def test_toggle_row_groups(server: tuple[str, Path], sym: str, tf: str) -> None:
    """D-075: the toggle row is four framed groups WIDOK / NAKŁADKI / PANELE / DYWERGENCJE with
    unambiguous names ("Open Interest" pane vs "OI" divergence), a tooltip on every chip, equal
    chip heights, no overlapping chips, nothing over the chart; chips that do not apply are
    hidden (CVD spot / spot vs perp only on BTC, no divergences on 30m, "linie HTF" only with
    "świece HTF"); phones scroll the row sideways instead of wrapping it."""
    from playwright.sync_api import sync_playwright

    from flowlevels.web.smoke import VIEWPORTS

    url, _ = server
    got = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        for vp in ("wide", "desktop", "mobile"):
            ctx = br.new_context(**VIEWPORTS[vp])
            ctx.add_init_script(
                f"localStorage.setItem('symbol','{sym}');localStorage.setItem('tf','{tf}');"
                "localStorage.removeItem('ind');"
            )
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e, a=errs: a.append(str(e)))
            page.goto(f"{url}/#/chart")
            page.wait_for_selector("#indbar")
            page.wait_for_timeout(1500)
            got[vp] = page.evaluate(ROW)
            got[vp]["errs"] = errs
            if vp == "desktop":  # "linie HTF" appears with "świece HTF" (off by default)
                page.click('#indchips [data-i="htfc"]')
                page.wait_for_timeout(300)
                got["htf_on"] = page.evaluate(ROW)
            ctx.close()
        br.close()
    for vp in ("wide", "desktop", "mobile"):
        g = got[vp]
        assert g["errs"] == [] and g["ov"] == [], (vp, g)
        names = [x["g"] for x in g["groups"]]
        assert names[:3] == ["view", "ovl", "panes"], names
        assert ("div" in names) == (tf != "30m"), names
        titles = [x["title"].upper() for x in g["groups"]]
        assert titles[:3] == ["WIDOK", "NAKŁADKI", "PANELE"], titles
        chips = [c for x in g["groups"] for c in x["chips"]]
        assert all(c["title"] for c in chips), chips
        assert len(g["heights"]) == 1, g["heights"]
        assert g["barBottom"] <= g["chartTop"], g
        pane = next(x for x in g["groups"] if x["g"] == "panes")["chips"]
        assert [c["text"] for c in pane] == ["Open Interest"], pane
        ovl = [c["key"] for c in next(x for x in g["groups"] if x["g"] == "ovl")["chips"]]
        assert "htfl" not in ovl and "htfc" in ovl, ovl
        if "div" in names:
            dv = [c["text"] for c in next(x for x in g["groups"] if x["g"] == "div")["chips"]]
            btc = g["sym"] == "BTCUSDT"  # the fixture may offer BTC only: the app falls back
            assert ("CVD spot" in dv) == btc and ("spot vs perp" in dv) == btc, (g["sym"], dv)
            assert "OI" in dv and "CVD perp" in dv, dv
    assert got["mobile"]["wraps"] == "nowrap" and got["mobile"]["scroll"], got["mobile"]
    on = [c["key"] for x in got["htf_on"]["groups"] if x["g"] == "ovl" for c in x["chips"]]
    assert "htfl" in on, on


ZONE_CHECK = """async () => {
  const m = await import('/static/charts.js');
  const poi = (kind, dir, near, far) => ({ kind, dir, near, far, from: 1, to: 9e9,
                                           state: 'fresh' });
  const pois = [poi('zone_30m', -1, 101, 102), poi('zone_1h', -1, 101.5, 103),
                poi('zone_1h', -1, 110, 111), poi('zone_1h', -1, 120, 121),
                poi('zone_1h', 1, 99, 98), poi('zone_1h', 1, 90, 89),
                poi('zone_30m', 1, 97, 96), poi('day_vah', -1, 105, 105),
                poi('zone_1h', -1, 103.5, 104.5)];
  const htf = [{ tf: '4h', dir: -1, low: 102.5, high: 104, created: 3, status: 'fresh' },
               { tf: '1d', dir: -1, low: 130, high: 132, created: 4, status: 'fresh' },
               { tf: '4h', dir: 1, low: 80, high: 81, created: 5, status: 'tested' }];
  const tfs = (zs) => [...new Set(zs.map((z) => z.tf))].sort().join(',');
  const z1h = m.chartZones(pois, htf, '1h', 100, false);
  const z4h = m.chartZones(pois, htf, '4h', 100, false);
  const z1m = m.chartZones(pois, htf, '1m', 100, false);
  const zall = m.chartZones(pois, htf, '1m', 100, true);
  const g1h = m.mergeZones(z1h, 0);
  const merged = g1h.find((g) => g.zones.length === 3);
  const one = m.mergeZones(m.chartZones(pois, [], '30m', 100, false), 0)
    .find((g) => g.zones.length === 1 && g.zones[0].tf === '30m' && g.dir > 0);
  return { t1h: tfs(z1h), t4h: tfs(z4h), t1m: tfs(z1m),
    n1m1h: z1m.filter((z) => z.tf === '1h').length,
    near1h: z1m.filter((z) => z.tf === '1h').map((z) => z.low).sort((a, b) => a - b),
    nall: zall.length, label: merged ? m.htfGroupBand(merged, 0).label : null,
    oneIsPoi: one ? m.htfGroupBand(one, 0).label === m.poiBand(one.zones[0].src, 0).label : false,
    filt1m: m.zoneFilterText('1m'), filt1h: m.zoneFilterText('1h'),
    capped: m.pickHtf(m.mergeZones(zall, 0), 100, false).shown.length };
}"""


@needs_browser
def test_zones_filtered_by_chart_timeframe(server: tuple[str, Path]) -> None:
    """D-076: a chart shows only the zones of its timeframe set (1m / 5m: 30M + the nearest
    1H above and below; 15m / 30m: 30M + 1H; 1h: 1H + 4H; 4h: 4H + D); same-side overlapping
    zones merge into one band "▼ SHORT · 1H+4H · połączone ×3"; at most 3 above / 3 below; a
    lone 30M / 1H zone keeps the POI look; "Fresh POIs" names the filter, and "pokaż
    wszystkie" switches the remembered "wszystkie strefy" toggle on."""
    from playwright.sync_api import sync_playwright

    url, _ = server
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        ctx = br.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script(
            "localStorage.setItem('symbol','BTCUSDT');localStorage.setItem('tf','1h');"
            "localStorage.setItem('view','pelny');localStorage.removeItem('allHtf')"
        )
        page = ctx.new_page()
        errs: list[str] = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto(f"{url}/#/chart")
        page.wait_for_selector("#allhtf")
        page.wait_for_timeout(1500)
        r = page.evaluate(ZONE_CHECK)
        chip = page.inner_text("#allhtf")
        f0 = page.inner_text("#side .zfilter")
        page.click("#zall")
        page.wait_for_timeout(500)
        f1 = page.inner_text("#side .zfilter")
        on = page.evaluate("() => [document.querySelector('#allhtf').getAttribute('aria-pressed'),"
                           " localStorage.getItem('allHtf')]")  # fmt: skip
        br.close()
    assert errs == []
    assert r["t1h"] == "1h,4h" and r["t4h"] == "1d,4h" and r["t1m"] == "1h,30m"
    assert r["n1m1h"] == 2 and r["near1h"] == [98, 101.5]  # nearest 1H below and above only
    assert r["nall"] == 10  # every POI zone + fresh HTF zone; level POIs and used zones out
    assert r["label"] == "▼ SHORT · 1H+4H · połączone ×3"
    assert r["oneIsPoi"] is True
    assert r["filt1h"] == "1H + 4H" and r["filt1m"].startswith("30M + najbliższa 1H")
    assert r["capped"] <= 6
    assert chip.replace("✓", "").strip() == "wszystkie strefy"
    assert f0.startswith("filtr: 1H + 4H") and "pokaż wszystkie" in f0
    assert f1.startswith("wszystkie interwały") and on == ["true", "1"]


SESSION_LEFT = """async () => {
  const m = await import('/static/charts.js');
  const l = window.__chartLabels || {};
  const pt = (y0) => ({ y0, y: y0, w: 60, clampDir: 0 });
  const st = m.stackLeft([pt(100), pt(108), pt(300)], 400, 50, 1000);
  return { session: l.session || [], right: (l.pills || []).map((p) => p.text),
           boxes: [...(l.pills || []), ...(l.boxes || []), ...(l.session || [])],
           stack: st.map((p) => ({ y: p.y, x: p.x, lead: p.lead })) };
}"""


@needs_browser
@pytest.mark.parametrize("vp", ["wide", "mobile"])
def test_session_levels_labelled_at_left(server: tuple[str, Path], vp: str) -> None:
    """D-077: session VAH / POC / VAL lines start at the session anchor and carry their pill at
    the line's left end ("sesja VAH ..."; "VAH s" on phones), pinned to the pane's left edge
    (right of the VRVP histogram) when the anchor is out of view; they are no longer among the
    right-edge pills; pills closer than one pill step stack with a leader; nothing overlaps."""
    from playwright.sync_api import sync_playwright

    from flowlevels.web.smoke import VIEWPORTS

    url, _ = server
    out = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch(args=["--disable-gpu"])
        for vr in (False, True):
            ctx = br.new_context(**VIEWPORTS[vp])
            ind = "true" if vr else "false"
            ctx.add_init_script(
                "localStorage.setItem('symbol','BTCUSDT');localStorage.setItem('tf','5m');"
                "localStorage.setItem('view','pelny');"
                f"localStorage.setItem('ind', JSON.stringify({{sesje: true, vrvp: {ind}}}));"
            )
            page = ctx.new_page()
            errs: list[str] = []
            page.on("pageerror", lambda e, a=errs: a.append(str(e)))
            page.goto(f"{url}/#/chart")
            page.wait_for_selector("#chart canvas")
            page.wait_for_timeout(2000)
            out[vr] = page.evaluate(SESSION_LEFT)
            out[vr]["errs"] = errs
            ctx.close()
        br.close()
    for vr, r in out.items():
        assert r["errs"] == []
        ses = r["session"]
        assert len(ses) == 3, r
        name = (lambda t: t.endswith(" s")) if vp == "mobile" else (lambda t: "sesja " in t)
        assert all(name(s["text"]) for s in ses), ses
        assert not [t for t in r["right"] if "sesja" in t or t.endswith(" s")]
        for s in ses:  # at the line's left end (anchor, or the left edge / right of VRVP)
            assert s["x"] - s["lx"] in (3, 9) or s["x"] < s["lx"], s
            if s["xa"] is not None:
                assert s["lx"] >= s["xa"] - 0.5
        if vr:
            assert all(s["lx"] >= 6 for s in ses)  # right of the VRVP histogram
        bx = r["boxes"]
        ov = [(a["text"], b["text"]) for i, a in enumerate(bx) for b in bx[i + 1 :]
              if a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
              and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]]  # fmt: skip
        assert ov == [], ov
    st = out[False]["stack"]
    assert [p["y"] for p in st] == [100, 116, 300]
    assert [p["lead"] for p in st] == [False, True, False]
    assert {p["x"] for p in st} == {59}
