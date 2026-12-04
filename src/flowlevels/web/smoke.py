"""Dashboard smoke test: load every tab on a mobile (iPhone) and a desktop viewport and report
console errors, uncaught exceptions, failed requests (network errors, HTTP >= 400, wrong MIME
type for scripts / styles) and pages whose content stayed empty; then switch tabs rapidly
(navigation races).

Usage: `uv run python -m flowlevels.web.smoke --url http://127.0.0.1:8080 [--engine chromium]`.
Exit 1 on any problem. Chromium (and WebKit when installed) come from PLAYWRIGHT_BROWSERS_PATH.
Used by `tests/test_web_smoke.py` against an in-process app.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from typing import Any

from playwright.sync_api import Request, Response, sync_playwright

TABS = ["chart", "positions", "trades", "trade", "performance", "compare", "health"]
VIEWPORTS = {
    # iPhone 14 class: Safari UA, touch, DPR 3
    "mobile": {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 3,
               "is_mobile": True, "has_touch": True,
               "user_agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
                             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 "
                             "Mobile/15E148 Safari/604.1"},
    "desktop": {"viewport": {"width": 1440, "height": 900}, "device_scale_factor": 1},
    "wide": {"viewport": {"width": 2560, "height": 1440}, "device_scale_factor": 1},
}  # fmt: skip
MIME = {"script": "javascript", "stylesheet": "text/css"}
# the page hosts in the view (one per navigation): [page id, text length]
HOSTS = """() => [...document.querySelectorAll('#view > .view-host')]
  .map((h) => [h.dataset.page, h.innerText.trim().length])"""


# layout: horizontal scroll, and overlapping header / CVD-head / tab-bar labels (D-061)
LAYOUT = """() => {
  const out = [], doc = document.documentElement;
  if (doc.scrollWidth > window.innerWidth + 1)
    out.push(`horizontal scroll ${doc.scrollWidth} > ${window.innerWidth}`);
  // labels within one bar must not overlap (the fixed tab bar over scrolled content is fine)
  for (const bar of document.querySelectorAll(".page-head, .cvd-head, .tabbar, .statusbar")) {
    const els = [...bar.querySelectorAll(":scope > *, #cvd-keys > *")].filter((e) => {
      const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
      return r.width > 0 && r.height > 0 && cs.display !== "contents"
        && cs.visibility !== "hidden";
    });
    for (let i = 0; i < els.length; i++) for (let j = i + 1; j < els.length; j++) {
      const a = els[i], b = els[j];
      if (a.contains(b) || b.contains(a)) continue;
      const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
      const w = Math.min(p.right, q.right) - Math.max(p.left, q.left);
      const h = Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top);
      const name = (e) => e.id || e.className || e.tagName;
      if (w > 1 && h > 1) out.push(`overlap: ${name(a)} / ${name(b)}`);
    }
  }
  return out;
}"""


def first_trade_id(url: str) -> int | None:
    try:
        with urllib.request.urlopen(f"{url}/api/trades", timeout=10) as r:
            ts = json.load(r).get("trades", [])
    except Exception:
        return None
    return int(ts[0]["id"]) if ts else None


def run(url: str, engine: str = "chromium", settle_ms: int = 1500) -> list[str]:
    """Problems found (empty = pass)."""
    problems: list[str] = []
    tid = first_trade_id(url)
    with sync_playwright() as pw:
        br = getattr(pw, engine).launch(args=["--disable-gpu"] if engine == "chromium" else [])
        for vp, opts in VIEWPORTS.items():
            ctx = br.new_context(**opts)
            page = ctx.new_page()
            cur: dict[str, str] = {"tab": ""}

            def add(msg: str, _vp: str = vp, _cur: dict[str, str] = cur) -> None:
                problems.append(f"[{engine}/{_vp}/{_cur['tab']}] {msg}")

            page.on("pageerror", lambda e, a=add: a(f"uncaught: {e}"))
            page.on("console", lambda m, a=add: a(f"console.{m.type}: {m.text}")
                    if m.type == "error" else None)  # fmt: skip
            page.on("requestfailed", lambda r, a=add: a(f"request failed: {r.url} "
                                                         f"({r.failure})"))  # fmt: skip

            def on_response(r: Response, a: Any = add) -> None:
                req: Request = r.request
                if r.status >= 400:
                    a(f"HTTP {r.status}: {r.url}")
                want = MIME.get(req.resource_type)
                ctype = r.headers.get("content-type", "")
                if want and r.status < 300 and want not in ctype:
                    a(f"wrong MIME {ctype!r} for {req.resource_type}: {r.url}")

            page.on("response", on_response)
            for tab in TABS:
                if tab == "trade" and tid is None:
                    continue
                cur["tab"] = tab
                page.goto(f"{url}/#/{'trades/' + str(tid) if tab == 'trade' else tab}")
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(settle_ms)
                n = page.evaluate("() => (document.querySelector('#view')?.innerText || '')"
                                  ".trim().length")  # fmt: skip
                if not n:
                    add("empty page: #view has no text")
                for msg in page.evaluate(LAYOUT):
                    add(msg)
                if vp == "mobile":
                    tabs = page.evaluate("() => document.querySelectorAll('#tabbar a').length")
                    if not tabs:
                        add("bottom tab bar not rendered")
            # rapid tab switching: refreshes still in flight from a page just left must not
            # error or write into the page now shown
            cur["tab"] = "rapid-switch"
            for tab in [t for t in TABS if t != "trade"] * 2:
                page.evaluate(f"location.hash = '#/{tab}'")
                page.wait_for_timeout(60)
            page.evaluate("location.hash = '#/health'")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(settle_ms)
            shown = page.evaluate(HOSTS)
            if len(shown) != 1 or shown[0][0] != "health" or not shown[0][1]:
                add(f"after rapid switching the view shows {shown}, not the health page")
            ctx.close()
        br.close()
    return problems


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--engine", default="chromium", choices=["chromium", "webkit"])
    a = ap.parse_args()
    probs = run(a.url, a.engine)
    for p in probs:
        print(p)
    print(f"{a.engine}: {'PASS' if not probs else f'FAIL ({len(probs)} problems)'}")
    sys.exit(1 if probs else 0)


if __name__ == "__main__":
    main()
