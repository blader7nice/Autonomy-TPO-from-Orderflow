// Paper Terminal: single-page dashboard (no build step). Data from the read-only API; live
// refresh when the WebSocket reports a database change.
import { token, precision, baseChart, candles, emaSeries, Bands, poiBand, usedBand, htfBand, pickHtf, htfGroupBand, chartZones, mergeZones, zoneTfText, zoneFilterText, VBands, fmtQty, priceLine, sparkline, PaneLabels, stepTo, valueAt, zoneTag, poiTf, labelSpace, Killzones, Bubbles, compactQty, TextMarks, Vrvp, vrvpWidth, SessionLevels, HtfInset, htfStripSpec, htfStripWidth, untilText, Segments } from "./charts.js";

// ------------------------------------------------------------------ icons
const I = {
  chart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M7 17V7M7 9H5M7 14h2M12 20V4M12 7h-2M12 15h2M17 16V9M17 11h-2M17 14h2"/></svg>',
  positions: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l9 5-9 5-9-5 9-5z"/><path d="M3 13l9 5 9-5"/></svg>',
  trades: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/></svg>',
  performance: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 17l6-6 4 4 8-8"/><path d="M15 7h6v6"/></svg>',
  compare: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M8 4v16M16 4v16"/><path d="M4 8h8M12 16h8"/></svg>',
  health: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l3-8 4 16 3-8h4"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7"/></svg>',
  dash: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M7 12h10"/></svg>',
  close: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>',
  inbox: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M4 13l2.5-7h11L20 13v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-5z"/><path d="M4 13h5l1 2h4l1-2h5"/></svg>',
  alert: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9L2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>',
};
const PAGES = [
  { id: "chart", label: "Chart" },
  { id: "positions", label: "Positions" },
  { id: "trades", label: "Trades" },
  { id: "performance", label: "Performance", short: "Perf." },
  { id: "compare", label: "Porównanie", short: "Calle" },
  { id: "health", label: "Health" },
];

// ------------------------------------------------------------------ formatting
const MINUS = "−";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sgn = (x, nd) => (x == null || !isFinite(x) ? "–" : (x >= 0 ? "+" : MINUS) + Math.abs(x).toFixed(nd));
const fR = (x, nd = 2) => (x == null || !isFinite(x) ? "–" : sgn(x, nd) + "R");
const fBps = (x) => (x == null || !isFinite(x) ? "–" : sgn(x, 1) + " bps");
const fPct = (x, nd = 0) => (x == null || !isFinite(x) ? "–" : (100 * x).toFixed(nd) + "%");
const cls = (x) => (x == null || !isFinite(x) || x === 0 ? "" : x > 0 ? "pos" : "neg");
const short = (s) => String(s || "").replace("USDT", "");
function fPx(symbol, x) {
  if (x == null || !isFinite(x)) return "–";
  const p = precision(symbol, x);
  return x.toLocaleString("en-US", { minimumFractionDigits: p, maximumFractionDigits: p });
}
// Full value for the verification readout: price precision + up to `extra` more decimals
// (trailing zeros dropped), so computed values (EMA, VWAP, TPO mid rows) are shown exactly.
function fExact(symbol, x, extra = 3) {
  if (x == null || !isFinite(x)) return "–";
  const p = precision(symbol, x);
  let [ip, dp = ""] = Math.abs(x).toFixed(p + extra).split(".");
  while (dp.length > p && dp.endsWith("0")) dp = dp.slice(0, -1);
  return (x < 0 ? "−" : "") + Number(ip).toLocaleString("en-US") + (dp ? "." + dp : "");
}
const TF_S = { "1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400 };
const TFS = ["1m", "5m", "15m", "30m", "1h", "4h"];
const FINE_TFS = ["1m", "5m"]; // BTC only (D-068): built on demand from the stored 1m candles
const fineOk = (sym) => (S.summary?.fine_symbols || ["BTCUSDT"]).includes(sym);
function fTime(ms, withYear = false) {
  if (!ms) return "–";
  const d = new Date(ms);
  const p = (n) => String(n).padStart(2, "0");
  const s = `${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
  return withYear ? `${d.getUTCFullYear()}-${s} UTC` : s;
}
function fAgo(sec) {
  if (sec == null || !isFinite(sec)) return "–";
  sec = Math.max(0, sec);
  if (sec < 60) return `${Math.round(sec)}s`;
  if (sec < 3600) return `${Math.round(sec / 60)}m`;
  if (sec < 86400) return `${(sec / 3600).toFixed(1)}h`;
  return `${(sec / 86400).toFixed(1)}d`;
}
function fHeld(h) {
  if (h == null || !isFinite(h)) return "–";
  if (h < 1) return `${Math.round(h * 60)}m`;
  if (h < 48) return `${h.toFixed(1)}h`;
  return `${(h / 24).toFixed(1)}d`;
}
const side = (d) => `<span class="badge ${d > 0 ? "long" : "short"}">${d > 0 ? "LONG" : "SHORT"}</span>`;
const vtag = (v, key, color) => `<span class="vtag"><i style="background:${color || "var(--muted)"}"></i>${esc(v)}${key ? ` <code>${esc(key)}</code>` : ""}</span>`;
const exitLabel = (k) => ({ stop: "stop", time: "time stop", "tp1+tp2": "TP1 + TP2", "tp1+stop": "TP1 + stop", "tp1+time": "TP1 + time", "tp1+trail": "TP1 + trail", "tp1+be": "TP1 + break-even" }[k] || k || "open");
function resultBadge(t) {
  if (t.status === "open") return `<span class="badge info">OPEN</span>`;
  return t.net_r > 0 ? `<span class="badge win">WIN</span>` : `<span class="badge loss">LOSS</span>`;
}
const empty = (title, text, compact = false) => (compact
  ? `<div class="empty compact">${esc(text || title)}</div>`
  : `<div class="empty">${I.inbox}<b>${esc(title)}</b><span>${esc(text)}</span></div>`);
const skel = (h, w = "100%") => `<div class="skel" style="height:${h}px;width:${w}"></div>`;

// ------------------------------------------------------------------ state
const S = {
  summary: null,
  page: null,
  pageId: null,
  ws: "connecting",
  flashes: new Map(),
  lastServerSkew: 0,
};
const LS = {
  get(k, d) { try { return localStorage.getItem(k) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
};

async function api(path) {
  const r = await fetch(path, { headers: { Accept: "application/json" } });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try { msg = (await r.json()).detail || msg; } catch { /* not json */ }
    throw new Error(msg);
  }
  return r.json();
}

function flash(root) {
  // value flash on change: elements with data-f="key" and data-v="number"
  root.querySelectorAll("[data-f]").forEach((el) => {
    const k = el.dataset.f, v = parseFloat(el.dataset.v);
    const prev = S.flashes.get(k);
    if (prev != null && isFinite(v) && v !== prev) {
      el.classList.remove("flash-up", "flash-down");
      void el.offsetWidth;
      el.classList.add(v > prev ? "flash-up" : "flash-down");
    }
    if (isFinite(v)) S.flashes.set(k, v);
  });
}

function errorCard(e, retry, title = "Could not load data") {
  const id = "retry-" + Math.random().toString(36).slice(2);
  setTimeout(() => document.getElementById(id)?.addEventListener("click", retry), 0);
  return `<div class="card error-card"><div class="card-head"><span class="warn">${I.alert}</span><h3>${esc(title)}</h3></div>
    <p class="msg">${esc(e.message || e)}</p><button class="btn" id="${id}">Retry</button></div>`;
}

const demoBanner = () => (S.summary?.demo ? `<div class="demo-banner"><b>DEMO DATA</b> Backtest trades of window B replayed through the paper engine to show a populated dashboard. Not the live paper ledger.</div>` : "");

// ------------------------------------------------------------------ shell
function shell() {
  const link = (p, lab) => `<a href="#/${p.id}" data-page="${p.id}">${I[p.id]}<span>${lab}</span></a>`;
  document.getElementById("nav").innerHTML = PAGES.map((p) => link(p, p.label)).join("");
  document.getElementById("tabbar").innerHTML = PAGES.map((p) => link(p, p.short || p.label)).join("");
  document.getElementById("side-foot").innerHTML = `Rules frozen per version · times in UTC<br>Charts by <a href="https://www.tradingview.com/lightweight-charts/" target="_blank" rel="noopener">TradingView Lightweight Charts™</a>`;
}

function statusbar() {
  const s = S.summary;
  const el = document.getElementById("statusbar");
  const page = PAGES.find((p) => p.id === S.pageId)?.label || "";
  if (!s) {
    el.innerHTML = `<div class="title">${page}</div><div class="stat"><span class="dot"></span>Connecting…</div>`;
    return;
  }
  const st = s.engine?.status || "unknown";
  const dot = st === "running" ? "ok" : st === "demo" ? "warn" : st === "unknown" ? "" : "bad";
  const label = { running: "Engine running", stale: "Engine stalled", stopped: "Engine stopped", unknown: "Engine not started", demo: "Demo data" }[st] || st;
  const lag = s.max_lag_s;
  const lagCls = lag == null ? "" : lag <= 90 ? "" : lag <= 300 ? "warn" : "neg";
  const nowMs = Date.now() - S.lastServerSkew;
  const ago = s.last_update_ms ? (nowMs - s.last_update_ms) / 1000 : null;
  const wsWarn = S.ws !== "open" ? `<div class="stat warn"><span class="dot warn"></span>${S.ws === "connecting" ? "Connecting" : "Reconnecting"}…</div>` : "";
  el.innerHTML = `<div class="title">${page}</div>
    <div class="stat"><span class="dot ${dot}"></span><b>${label}</b></div>
    <div class="stat hide-sm">Data lag <b class="num ${lagCls}">${lag == null ? "–" : fAgo(lag)}</b></div>
    <div class="stat">Updated <b class="num" id="ago">${ago == null ? "–" : fAgo(ago) + " ago"}</b></div>
    <div class="stat hide-sm">Open <b class="num">${s.open ?? 0}</b></div>${wsWarn}`;
}

function tickAgo() {
  const s = S.summary, el = document.getElementById("ago");
  if (!s || !el || !s.last_update_ms) return;
  el.textContent = fAgo((Date.now() - S.lastServerSkew - s.last_update_ms) / 1000) + " ago";
}

async function loadSummary() {
  try {
    S.summary = await api("/api/summary");
    S.lastServerSkew = Date.now() - S.summary.server_ms;
  } catch { /* keep previous */ }
  statusbar();
}

// ------------------------------------------------------------------ zones (toggle + tooltip)
// Zone life cycle from /api/chart readout.zones (rule code; cross-checked on the Health page).
// Texts in Polish, like the toggle label. Times UTC, like the rest of the dashboard.
const ZST = { fresh: "świeża", tested: "przetestowana", invalidated: "unieważniona" };
const zName = (dir, tf) => `Strefa ${dir > 0 ? "popytu" : "podaży"} ${tf}`;
function zoneWhy(z) {
  const t = (ms) => `${fTime(ms)} UTC`;
  const test = z.touch ? `pierwszy test ${t(z.touch)}` : "";
  if (z.reason === "broken") return `Przebita ${t(z.broken)}: świeca 30m zamknęła się ${z.dir > 0 ? "poniżej" : "powyżej"} dalszej krawędzi (${test}). Informacyjnie: reguły już wcześniej jej nie używały, bo liczy się tylko pierwszy test.`;
  if (z.reason === "expired") return `Wygasła ${t(z.expires)}: minęło 168 h${test ? ` (${test})` : " bez testu"}.`;
  if (z.reason === "first_test") return `Pierwszy test ${t(z.touch)}: cena dotknęła bliższej krawędzi. Reguły biorą tylko pierwszy test, więc nie jest to już świeży POI.`;
  return `Aktywny POI do ${t(z.expires)}.`;
}
const htfName = (z) => `Strefa ${z.dir > 0 ? "popytu" : "podaży"} ${z.tf === "1d" ? "D" : "4H"}`;
// "61.6–62.2k" (BTC-sized prices in thousands), else both prices at the symbol's precision.
function pxRange(sym, lo, hi) {
  if (lo >= 1000) {
    const d = hi - lo < 200 ? 2 : 1;
    return `${(lo / 1000).toFixed(d)}–${(hi / 1000).toFixed(d)}k`;
  }
  return `${fPx(sym, lo)}–${fPx(sym, hi)}`;
}
function zoneTip(sym, b) {
  if (b.hgroup) { // a zone band of the chart timeframe's filter (D-076): one zone or merged
    const g = b.hgroup, side = g.dir > 0 ? "popytu" : "podaży";
    const st = (z) => (z.state === "testing" ? "w teście" : "świeża");
    const rows = [...g.zones].sort((a, c) => c.high - a.high).map((z) => `<span class="num">${zoneTfText([z])} · ${fPx(sym, z.low)} – ${fPx(sym, z.high)}</span> · ${st(z)} · utworzona ${fTime(z.created)} UTC`).join("<br>");
    const one = g.zones.length === 1 ? g.zones[0] : null;
    const head = one ? `Strefa ${side} ${zoneTfText([one])}` : `Połączone strefy ${side} (${zoneTfText(g.zones)}, ×${g.zones.length})`;
    const onlyHtf = g.zones.every((z) => z.tf === "4h" || z.tf === "1d");
    const why = one && one.src && one.state === "testing" ? "Pierwszy test w ostatnich 3 świecach 30m: okno potwierdzenia T2 trwa. " : one && one.src ? `Aktywny POI do ${fTime(one.src.to * 1000)} UTC. ` : onlyHtf ? "Aktywne do pierwszego dotknięcia. " : "";
    return `<b>${head}</b><span class="st">${one ? st(one) : "połączone"}</span><br>${rows}<br><span class="muted">${why}${g.zones.length > 1 ? "Połączone: nachodzą na siebie (1h / 4h: lub odstęp < 0,25 × ATR(4h)). " : ""}${onlyHtf ? "Tylko podgląd: żadna reguła wariantów a–e jej nie używa." : ""}</span>`;
  }
  if (b.htf) {
    const z = b.htf;
    const why = z.touch
      ? `Zużyta ${fTime(z.touch)} UTC: pierwsze dotknięcie bliższej krawędzi.`
      : "Aktywna do pierwszego dotknięcia (bez limitu 168 h).";
    return `<b>${htfName(z)}</b><span class="st">${z.touch ? "zużyta" : "świeża"}</span><br>
      <span class="num">${fPx(sym, z.low)} – ${fPx(sym, z.high)}</span> · utworzona ${fTime(z.created)} UTC<br>${why}<br><span class="muted">Tylko podgląd: żadna reguła wariantów a–e jej nie używa.</span>`;
  }
  if (b.zone) {
    const z = b.zone;
    return `<b>${zName(z.dir, z.tf)}</b><span class="st">${ZST[z.status] || z.status}</span><br>
      <span class="num">${fPx(sym, z.near)} – ${fPx(sym, z.far)}</span> · utworzona ${fTime(z.created)} UTC<br>${esc(zoneWhy(z))}`;
  }
  const p = b.poi, zone = p.kind.startsWith("zone_");
  const name = zone ? zName(p.dir, p.kind.slice(5)) : `${p.kind.replace("_", " ")} (${p.dir > 0 ? "popyt" : "podaż"})`;
  const st = p.state === "testing" ? "w teście" : "świeża";
  const px = `${fPx(sym, p.near)}${p.near !== p.far ? " – " + fPx(sym, p.far) : ""}`;
  const why = p.state === "testing"
    ? "Pierwszy test w ostatnich 3 świecach 30m: okno potwierdzenia T2 trwa."
    : `Aktywny POI do ${fTime(p.to * 1000)} UTC.`;
  return `<b>${esc(name)}</b><span class="st">${st}</span><br><span class="num">${px}</span>${zone ? ` · utworzona ${fTime(p.from * 1000)} UTC` : ""}<br>${why}`;
}

// ------------------------------------------------------------------ chart page
const LAZY_TFS = ["1m", "5m", "15m", "30m", "1h"]; // timeframes with lazy older history (D-061, D-068)
const XFLOW_SYMBOL = "BTCUSDT"; // multi-exchange CVD lines (D-061)
// CVD lines of the pane: [key, label in the header, short name in the readout, colour token].
// BTC (D-065): spot venues in cool hues, perp venues in warm hues, "Perp suma" (off by
// default) = the perp delta of the venues present in each minute.
function cvdDefaults(symbol) {
  return symbol === XFLOW_SYMBOL
    ? [["spot", "Binance spot", "Binance spot", "--cvd-spot"], ["coinbase_spot", "Coinbase spot", "Coinbase", "--cvd-cb"],
      ["bitfinex_spot", "Bitfinex spot", "Bitfinex", "--cvd-bfx"], ["perp", "Binance perp", "Binance perp", "--cvd-perp"],
      ["bybit_perp", "Bybit perp", "Bybit", "--cvd-bybit"], ["okx_perp", "OKX perp", "OKX", "--cvd-okx"],
      ["perp_sum", "Perp suma", "Perp suma", "--cvd-sum"]]
    : [["spot", "CVD spot", "spot", "--cvd-spot"], ["perp", "CVD perp", "perp", "--cvd-perp"]];
}
const CVD_OPT_IN = new Set(["perp_sum"]); // lines that are off until switched on
const GAP_MIN_MS = 5 * 60000; // missing minutes from this long: shaded band, the line breaks
const fade = (hex, a) => {
  const h = hex.replace("#", "");
  if (h.length !== 6) return hex;
  const n = parseInt(h, 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
};
const covPct = (c) => `${(100 * c).toFixed(1)}%`;
// D-072: view mode, his indicators and divergence types (display only; localStorage per viewer)
// Toggle row (D-075): four framed groups; every chip has a one-sentence Polish tooltip.
const IND = [["sesje", "sesje", "Killzones ICT (UTC): Azja 00:00–07:00, Londyn 07:00–12:00, NY 13:30–20:00, z high / low sesji dziś i wczoraj, dopóki nie zebrane"],
  ["big", "duże transakcje", "Bańki wolumenu agresora Binance perp + Bybit perp na świecę i poziom ceny: wielkość = wolumen, wycinek = udział kupna / sprzedaży, próg = górne 0,5 % z 7 dni"],
  ["vrvp", "VRVP", "Profil wolumenu widocznego zakresu (Binance perp) z POC / VAH / VAL"],
  ["htfc", "świece HTF", "Ostatnie świece dwóch wyższych interwałów obok bieżącej świecy, na tej samej skali ceny, z odliczaniem do zamknięcia"],
  ["htfl", "linie HTF", "Open bieżącej świecy HTF (kropki) i high / low poprzedniej (kreski) przez cały wykres, plus znaczniki CRT"],
  ["vwap", "VWAP", "VWAP od 00:00 UTC z pasmami ±1σ / ±2σ"]];
const PANES = [["oi", "Open Interest", "Open interest Binance perp (5 min) w osobnym panelu pod CVD"]];
const IND_DEFAULT = { sesje: true, big: true, vrvp: false, htfc: false, htfl: true, vwap: false, oi: true };
const DIVT = [["cvd_perp", "CVD perp"], ["cvd_spot", "CVD spot"], ["rsi", "RSI"], ["oi", "OI"], ["spot_perp", "spot vs perp"]];
const DIV_TIP = {
  cvd_perp: "Potwierdzona dywergencja ceny i CVD Binance perp (fraktal 3/3, bez przemalowania)",
  cvd_spot: "Potwierdzona dywergencja ceny i CVD Binance spot (tylko BTC)",
  rsi: "Potwierdzona dywergencja ceny i RSI(14); pokazuje też panel RSI",
  oi: "Potwierdzona dywergencja ceny i open interest Binance perp",
  spot_perp: "Rozjazd CVD spot i CVD perp na pivotach ceny (tylko BTC)",
};
const DIV_TFS = ["1m", "5m", "15m", "1h"]; // timeframes of the divergence detector (shadow.divergence)
const tgChip = (attr, k, l, t, on) => `<button class="chip toggle sm${on ? " active" : ""}" ${attr}="${k}" aria-pressed="${!!on}" title="${esc(t)}"><span class="tick">${on ? "✓" : ""}</span>${l}</button>`;
const DIV_SPOT = new Set(["cvd_spot", "spot_perp"]); // BTC only
const DIV_DEFAULT = "cvd_perp,oi";
const DIV_MAX = 3; // per type in view
// Bars in the initial view per timeframe (D-074); older bars still load lazily on scroll-left.
const VIEW_BARS = { "1m": 360, "5m": 288, "15m": 192, "30m": 144, "1h": 144, "4h": 180 };
// pill text of merged levels: "4H open · pd VAL 58.7k" (one price when alone)
const mergeFmt = (sym) => (its, clampDir) => {
  const names = [...new Set(its.map((i) => i.name))].join(" · ");
  const px = its.length > 1 ? compactPx(sym, its.reduce((a, i) => a + i.price, 0) / its.length) : fPx(sym, its[0].price);
  return `${clampDir < 0 ? "↑ " : clampDir > 0 ? "↓ " : ""}${names} ${px}`;
};
const LV_NAME = (n) => n.replace(/^(pd|pw)(VAH|POC|VAL)$/, "$1 $2");
const compactPx = (sym, x) => (Math.abs(x) >= 1000 ? `${(x / 1000).toFixed(1)}k` : fPx(sym, x));
const dailyBias = (ov) => {
  const c = ((ov || {}).bias || {}).checks || [];
  const x = c.find((q) => /^daily/.test(q.name));
  return x ? (x.long ? 1 : x.short ? -1 : 0) : 0;
};
const unit = (sym) => sym.replace(/USDT$/, "");
const hhmm = (t) => new Date(t * 1000).toISOString().slice(11, 16);
const ymdhm = (t) => new Date(t * 1000).toISOString().slice(0, 16).replace("T", " ");
// hover text of a volume bubble (D-075): time, price bucket, size, buy / sell, venues
function bubbleTip(sym, r, stepS) {
  const [t, px, size, buy, sell, bn, bb] = r, u = unit(sym), share = size > 0 ? Math.round((100 * buy) / size) : 0;
  return `<b>Bańka wolumenu</b> · ${ymdhm(t)}–${hhmm(t + stepS)} UTC<br>cena ≈ ${fPx(sym, px)}<br>`
    + `razem <b>${compactQty(size)} ${u}</b> · kupno ${compactQty(buy)} (${share} %) · sprzedaż ${compactQty(sell)}<br>`
    + `Binance perp ${compactQty(bn)} · Bybit perp ${compactQty(bb)} ${u}`;
}
// HTF sets (D-075 payload: an array); anything else (an older backend) draws nothing
const htfArr = (o) => (Array.isArray(o?.htf) ? o.htf : []);
const serverNow = () => Date.now() - (S.lastServerSkew || 0);
function htfTip(sym, c) {
  const [o, h, l, cl] = c.ohlc;
  const left = c.forming ? `<br>${untilText(c.closeMs - serverNow(), true)}` : "";
  return `<b>${c.tf}</b> · otwarcie ${ymdhm(c.t)} UTC${c.forming ? " · w trakcie" : ""}<br>O ${fPx(sym, o)} · H ${fPx(sym, h)} · L ${fPx(sym, l)} · C ${fPx(sym, cl)}${left}`;
}
function readJson(k, d) { try { return { ...d, ...JSON.parse(LS.get(k, "{}")) }; } catch { return { ...d }; } }

const ChartPage = {
  async mount(el) {
    this.el = el;
    this.symbol = LS.get("symbol", "BTCUSDT");
    this.tf = LS.get("tf", "30m");
    this.used = LS.get("usedZones", "0") === "1";
    this.cvdMode = LS.get("cvdMode", "day") === "24h" ? "24h" : "day";
    this.range4h = LS.get("range4h", "0") === "1";
    this.cvdHidden = new Set(LS.get("cvdHidden", "").split(",").filter(Boolean));
    this.cvdShown = new Set(LS.get("cvdShown", "").split(",").filter(Boolean)); // opt-in lines switched on
    this.cvdBars = LS.get("cvdBars", ""); // "słupki delta": the venue whose per-bar delta is drawn
    this.allHtf = LS.get("allHtf", "0") === "1";
    this.mode = LS.get("view", window.innerWidth < 768 ? "prosty" : "pelny") === "prosty" ? "prosty" : "pelny";
    this.ind = readJson("ind", IND_DEFAULT);
    this.divOn = new Set(LS.get("divOn", DIV_DEFAULT).split(",").filter(Boolean));
    const syms = S.summary?.symbols || ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"];
    if (!syms.includes(this.symbol)) this.symbol = syms[0];
    if (!TFS.includes(this.tf) || (FINE_TFS.includes(this.tf) && !fineOk(this.symbol))) this.tf = "15m";
    el.innerHTML = `<div class="page">${demoBanner()}
      <div class="page-head"><h1>Chart</h1>
        <div class="chips sym" id="syms">${syms.map((s) => `<button class="chip${s === this.symbol ? " active" : ""}" data-s="${s}">${short(s)}</button>`).join("")}</div>
        <div class="seg" id="tfs">${TFS.map((t) => `<button class="${t === this.tf ? "active" : ""}" data-t="${t}"${FINE_TFS.includes(t) ? ` data-fine="1"${fineOk(this.symbol) ? "" : " hidden"}` : ""}>${t}</button>`).join("")}</div>
        <button class="chip toggle${this.used ? " active" : ""}" id="used" aria-pressed="${this.used}" title="Przetestowane i unieważnione strefy z ostatnich dni, wyblakłe; najedź lub dotknij, by zobaczyć powód"><span class="tick">${this.used ? "✓" : ""}</span>pokaż zużyte strefy</button>
        <button class="chip toggle${this.allHtf ? " active" : ""}" id="allhtf" aria-pressed="${this.allHtf}" title="Domyślnie strefy pasujące do interwału wykresu (1m / 5m: 30M + najbliższa 1H, 15m / 30m: 30M + 1H, 1h: 1H + 4H, 4h: 4H + D), połączone i maks. 3 nad i 3 pod ceną. Włączone: strefy wszystkich interwałów, bez limitu"><span class="tick">${this.allHtf ? "✓" : ""}</span>wszystkie strefy</button>
        <div id="bias-badge">${skel(36, "132px")}</div>
      </div>
      <div class="tbar" id="indbar">
        <div class="tgroup" data-g="view"><span class="tg-title">Widok</span><div class="seg" id="viewseg">${[["prosty", "prosty", "Widok prosty: profil sesji, najbliższa strefa nad i pod ceną, 4H EMA, cena"], ["pelny", "pełny", "Widok pełny: wszystkie strefy, poziomy i nakładki"]].map(([v, l, t]) => `<button class="${v === this.mode ? "active" : ""}" data-v="${v}" title="${esc(t)}">${l}</button>`).join("")}</div></div>
        <div class="tgroup" data-g="ovl"><span class="tg-title">Nakładki</span><span class="tg-chips" id="indchips">${IND.map(([k, l, t]) => tgChip("data-i", k, l, t, this.ind[k])).join("")}</span></div>
        <div class="tgroup" data-g="panes"><span class="tg-title">Panele</span><span class="tg-chips" id="panechips">${PANES.map(([k, l, t]) => tgChip("data-i", k, l, t, this.ind[k])).join("")}</span></div>
        <div class="tgroup" data-g="div"><span class="tg-title">Dywergencje</span><span class="tg-chips" id="divchips">${DIVT.map(([k, l]) => tgChip("data-d", k, l, DIV_TIP[k], this.divOn.has(k))).join("")}</span></div>
      </div>
      <div class="split">
        <div style="min-width:0"><div class="readout" id="ohlc"></div><div class="chart-wrap"><div class="chart-el" id="chart"></div><div class="zone-tip" id="ztip" hidden></div><button class="scale-btn r4h-btn${this.range4h ? " active" : ""}" id="r4h" aria-pressed="${this.range4h}" title="Na 1m / 5m / 15m / 30m / 1h zakres ceny jak na widoku 4H: widoczne świece 4H plus najbliższa strefa HTF powyżej i poniżej"${LAZY_TFS.includes(this.tf) ? "" : " hidden"}>zakres 4H</button><button class="scale-btn auto-btn active" id="autobtn" aria-pressed="true" title="Autoskala włączona">AUTO</button></div>
          <div class="cvd-head"><span class="cvd-title">CVD</span><span id="cvd-keys"></span><span id="cvd-bars"></span><span id="cvd-val"></span><span class="spacer"></span><span id="cvd-badge"></span><div class="seg" id="cvdm">${[["day", "dzień UTC"], ["24h", "24h"]].map(([m, l]) => `<button class="${m === this.cvdMode ? "active" : ""}" data-m="${m}">${l}</button>`).join("")}</div></div>
          <div class="cvd-wrap"><div class="chart-el" id="cvd"></div><div class="cvd-tip" id="cvd-tip" hidden></div></div>
          <div id="mrg-block" hidden><div class="cvd-head"><span class="cvd-title">Bitfinex margin L/S</span><span class="key"><i class="bar" style="background:${token("--green")}"></i>Δ longs (w górę)</span><span class="key"><i class="bar" style="background:${token("--red")}"></i>Δ shorts (w dół)</span><span id="mrg-val"></span></div>
          <div class="cvd-wrap mrg-wrap"><div class="chart-el" id="mrg"></div></div></div>
          <div id="oi-block"${this.ind.oi ? "" : " hidden"}><div class="cvd-head"><span class="cvd-title">OI</span><span class="key"><i style="border-color:${token("--oi")}"></i>open interest Binance perp (5 min)</span><span id="oi-val"></span></div>
          <div class="cvd-wrap mrg-wrap"><div class="chart-el" id="oic"></div></div></div>
          <div id="rsi-block"${this.divOn.has("rsi") && DIV_TFS.includes(this.tf) ? "" : " hidden"}><div class="cvd-head"><span class="cvd-title">RSI(14)</span><span id="rsi-val"></span></div>
          <div class="cvd-wrap mrg-wrap"><div class="chart-el" id="rsic"></div></div></div>
          <details class="legend-box" id="legend"${window.innerWidth >= 768 ? " open" : ""}><summary>Legenda</summary>
          <div class="legend"><span><i class="box" style="border-color:${token("--zone-short-edge")};background:${token("--zone-short")}"></i>podaż (SHORT) ▼</span><span><i class="box" style="border-color:${token("--zone-long-edge")};background:${token("--zone-long")}"></i>popyt (LONG) ▲</span><span title="Strefa w kierunku przeciwnym do biasu dziennego (zamknięcie D vs EMA50 D)"><i class="box" style="opacity:.4;border-color:${token("--zone-long-edge")};background:${token("--zone-long")}"></i>przygaszona = przeciw biasowi</span><span title="Etykieta w strefie: kierunek · interwał · stan (świeża / testowana / połączone ×n)">▼ SHORT · 1H · świeża</span><span><i style="border-color:${token("--session-vp")}"></i>sesja VAH / POC / VAL</span><span><i class="dot" style="border-color:${token("--level-pd")}"></i>pd (poprzedni dzień)</span><span><i class="dash" style="border-color:${token("--level-pw")}"></i>pw (poprzedni tydzień)</span><span><i style="border-color:${token("--ema4")}"></i>4H EMA50</span><span><i class="dash" style="border-color:${token("--emad")}"></i>D EMA50</span><span><i style="border-color:${token("--vwap")}"></i>VWAP ±1σ / ±2σ</span><span><i class="box" style="border-color:${token("--killzone")};background:${token("--killzone-bg")}"></i>killzone, - - high / low sesji</span><span title="Binance perp + Bybit perp, wolumen agresora na świecę i poziom ceny; liczba = wolumen w jednostkach bazowych"><i class="box" style="border-color:${token("--red")};background:conic-gradient(${token("--green")} 0 60%, ${token("--red")} 60% 100%);border-radius:50%;width:10px"></i>bańka wolumenu (zielone = kupno, czerwone = sprzedaż)</span><span><i class="dot" style="border-color:${token("--htf-line")}"></i>HTF open, <i class="dash" style="border-color:${token("--htf-line")}"></i>poprz. H / L · CRT ▼▲</span><span title="Linia łączy dwa piwoty ceny i wskaźnika; ciągła = regularna, przerywana = ukryta"><i style="border-color:${token("--red")}"></i>dyw. ▼ / <i class="dash" style="border-color:${token("--green")}"></i>ukryta ▲</span><span>↑↓ poza wykresem</span><span><i class="box" style="border-color:${token("--muted")};border-radius:50%;width:10px"></i>pominięty setup</span><span id="lg-used"${this.used ? "" : " hidden"}><i class="box used" style="border-color:${token("--zone-long-used-edge")};background:${token("--zone-long-used")}"></i>zużyta strefa</span></div></details>
        </div>
        <div class="grid" id="side">${skel(180)}${skel(120)}</div>
      </div></div>`;
    el.querySelector("#syms").addEventListener("click", (e) => {
      const b = e.target.closest("[data-s]");
      if (!b) return;
      this.symbol = b.dataset.s; LS.set("symbol", this.symbol);
      el.querySelectorAll("#syms .chip").forEach((c) => c.classList.toggle("active", c === b));
      const fine = fineOk(this.symbol); // 1m / 5m buttons: BTC only (D-068)
      el.querySelectorAll("#tfs [data-fine]").forEach((x) => { x.hidden = !fine; });
      if (!fine && FINE_TFS.includes(this.tf)) {
        this.tf = "15m"; LS.set("tf", this.tf);
        el.querySelectorAll("#tfs button").forEach((c) => c.classList.toggle("active", c.dataset.t === this.tf));
        el.querySelector("#r4h").hidden = !LAZY_TFS.includes(this.tf);
      }
      this.syncAvail();
      this.fit = true; this.older = null; this.refresh();
    });
    el.querySelector("#tfs").addEventListener("click", (e) => {
      const b = e.target.closest("[data-t]");
      if (!b) return;
      this.tf = b.dataset.t; LS.set("tf", this.tf);
      el.querySelectorAll("#tfs button").forEach((c) => c.classList.toggle("active", c === b));
      el.querySelector("#r4h").hidden = !LAZY_TFS.includes(this.tf);
      this.syncAvail();
      this.fit = true; this.older = null; this.refresh();
    });
    el.querySelector("#used").addEventListener("click", (e) => {
      this.used = !this.used; LS.set("usedZones", this.used ? "1" : "0");
      const b = e.currentTarget;
      b.classList.toggle("active", this.used); b.setAttribute("aria-pressed", String(this.used));
      b.querySelector(".tick").textContent = this.used ? "✓" : "";
      el.querySelector("#lg-used").hidden = !this.used;
      if (this.data) { this.drawBands(); this.side(this.data); }
    });
    el.querySelector("#allhtf").addEventListener("click", (e) => {
      this.allHtf = !this.allHtf; LS.set("allHtf", this.allHtf ? "1" : "0");
      const b = e.currentTarget;
      b.classList.toggle("active", this.allHtf); b.setAttribute("aria-pressed", String(this.allHtf));
      b.querySelector(".tick").textContent = this.allHtf ? "✓" : "";
      if (this.data) this.render(this.data, this.symbol);
    });
    el.querySelector("#viewseg").addEventListener("click", (e) => {
      const b = e.target.closest("[data-v]");
      if (!b || b.dataset.v === this.mode) return;
      this.mode = b.dataset.v; LS.set("view", this.mode);
      el.querySelectorAll("#viewseg button").forEach((c) => c.classList.toggle("active", c === b));
      if (this.data) this.render(this.data, this.symbol);
      this.renderOverlays();
    });
    const chip = (b, on) => { b.classList.toggle("active", on); b.setAttribute("aria-pressed", String(on)); b.querySelector(".tick").textContent = on ? "✓" : ""; };
    el.querySelector("#indbar").addEventListener("click", (e) => {
      const b = e.target.closest("[data-i]");
      if (!b) return;
      const k = b.dataset.i;
      this.ind[k] = !this.ind[k]; LS.set("ind", JSON.stringify(this.ind));
      chip(b, this.ind[k]);
      el.querySelector("#oi-block").hidden = !this.ind.oi;
      this.syncAvail();
      if (k === "htfc" && this.data) this.view(this.data.bars.length); // room for the strip
      this.renderOverlays();
    });
    el.querySelector("#divchips").addEventListener("click", (e) => {
      const b = e.target.closest("[data-d]");
      if (!b) return;
      const k = b.dataset.d;
      if (this.divOn.has(k)) this.divOn.delete(k); else this.divOn.add(k);
      LS.set("divOn", [...this.divOn].join(","));
      chip(b, this.divOn.has(k));
      this.syncAvail();
      this.renderOverlays();
    });
    el.querySelector("#r4h").addEventListener("click", (e) => {
      this.range4h = !this.range4h; LS.set("range4h", this.range4h ? "1" : "0");
      const b = e.currentTarget;
      b.classList.toggle("active", this.range4h); b.setAttribute("aria-pressed", String(this.range4h));
      this.chart?.priceScale("right").applyOptions({ autoScale: true }); // the range applies through autoscale
      this.refresh();
    });
    el.querySelector("#autobtn").addEventListener("click", () => {
      this.chart?.priceScale("right").applyOptions({ autoScale: true });
      this.syncAuto();
    });
    el.querySelector("#cvd-keys").addEventListener("click", (e) => {
      const b = e.target.closest("[data-k]");
      if (!b) return;
      const k = b.dataset.k;
      const set = CVD_OPT_IN.has(k) ? this.cvdShown : this.cvdHidden;
      if (set.has(k)) set.delete(k); else set.add(k);
      LS.set("cvdHidden", [...this.cvdHidden].join(","));
      LS.set("cvdShown", [...this.cvdShown].join(","));
      if (this.cvdData) this.renderCvd(this.cvdData);
    });
    el.querySelector("#cvd-bars").addEventListener("click", (e) => {
      if (!e.target.closest("#cvdbar-on")) return;
      this.cvdBars = this.cvdBars ? "" : (this.cvdBarsLast || "perp");
      LS.set("cvdBars", this.cvdBars);
      if (this.cvdData) this.renderCvd(this.cvdData);
    });
    el.querySelector("#cvd-bars").addEventListener("change", (e) => {
      if (e.target.id !== "cvdbar-src") return;
      this.cvdBars = this.cvdBarsLast = e.target.value;
      LS.set("cvdBars", this.cvdBars);
      if (this.cvdData) this.renderCvd(this.cvdData);
    });
    el.querySelector("#cvdm").addEventListener("click", (e) => {
      const b = e.target.closest("[data-m]");
      if (!b) return;
      this.cvdMode = b.dataset.m; LS.set("cvdMode", this.cvdMode);
      el.querySelectorAll("#cvdm button").forEach((c) => c.classList.toggle("active", c === b));
      this.refreshCvd();
    });
    // Price axis drag / double-click enabled: the AUTO button shows when a drag switched the
    // autoscale off and restores it (D-061).
    this.chart = baseChart(el.querySelector("#chart"), { chart: { handleScale: { axisPressedMouseMove: { time: true, price: true } } } });
    const sync = () => requestAnimationFrame(() => this.syncAuto());
    for (const ev of ["pointerup", "mouseup", "touchend", "wheel", "dblclick"]) el.querySelector("#chart").addEventListener(ev, sync, { passive: true });
    this.initCvd(el.querySelector("#cvd"));
    this.chart.timeScale().subscribeVisibleLogicalRangeChange((r) => { if (r && r.from < 30) this.loadOlder(); });
    this.fit = true;
    this.lines = [];
    this.bands = new Bands();
    this.labels = new PaneLabels();
    // D-077: session VAH / POC / VAL with their pills at the line's left end (not at the right edge)
    this.sv = new SessionLevels();
    this.sv.left = (W) => (this.vp && this.vp.on && this.vp.prof ? Math.ceil(vrvpWidth(W)) + 6 : 0);
    this.sv.reserve = () => Math.max(this.labels.drawnWidth ?? 0, this.stripRoom());
    this.sv.compact = () => (this.el?.querySelector("#chart")?.clientWidth ?? 1000) < 560;
    this.idx = new Map();
    this.chart.subscribeCrosshairMove((p) => { this.ohlc(p); this.tip(p); this.cvdCross(p); });
    this.syncAvail();
    // the HTF countdown ("zamknięcie za ...") ticks between data refreshes (display only)
    this.tick = setInterval(() => { if (this.inset?.on) this.inset.update(); }, 30000);
    await this.refresh();
  },
  // Chips that do not apply to this symbol / timeframe are hidden, not dead (D-075): killzones
  // only intraday (<= 1h), divergences on 1m / 5m / 15m / 1h (CVD spot, spot vs perp: BTC
  // only), "linie HTF" only with "świece HTF" on.
  syncAvail() {
    const el = this.el, btc = this.symbol === XFLOW_SYMBOL, divTf = DIV_TFS.includes(this.tf);
    if (!el.querySelector("#indbar")) return;
    el.querySelector('#indchips [data-i="sesje"]').hidden = TF_S[this.tf] > 3600;
    el.querySelector('#indchips [data-i="htfl"]').hidden = !this.ind.htfc;
    el.querySelectorAll("#divchips [data-d]").forEach((x) => { x.hidden = DIV_SPOT.has(x.dataset.d) && !btc; });
    el.querySelector('[data-g="div"]').hidden = !divTf;
    el.querySelector("#rsi-block").hidden = !(divTf && this.divOn.has("rsi"));
  },
  usedZones() {
    const z = (this.data?.readout || {}).zones || [];
    return z.filter((x) => x.status !== "fresh");
  },
  drawBands() {
    try { this.drawBandsInner(); } catch (e) {
      console.error("zones:", e);
      this.bands.set([], []);
    }
  },
  drawBandsInner() {
    const d = this.data, times = d.bars.map((b) => b[0]), bias = this.bias || 0;
    const reserve = () => Math.max(this.labels.drawnWidth ?? this.labels.maxWidth(), this.stripRoom()); // zone tags end left of the HTF strip
    if (this.mode === "prosty") { // the nearest zone above and below only (D-072)
      const near = [this.near?.up, this.near?.dn].filter(Boolean);
      this.bands.set(near.map((g) => htfGroupBand(g, bias)), times, reserve);
      return;
    }
    // used zones (tested / invalidated): no label in the chart body (D-074); hover shows why
    const used = this.used ? this.usedZones().map((z) => ({ ...usedBand(z, bias), label: "" })) : [];
    // D-076: the zone bands are the timeframe-filtered, merged groups (htfPick); the level POIs
    // (pd / pw VAH ...) are drawn as before
    const live = d.overlay.pois.filter((p) => !p.kind.startsWith("zone_")).map((p) => ({ ...poiBand(p, bias), tip: true }));
    for (const b of used) b.tip = true;
    const usedHtf = this.used ? ((d.htf || {}).zones || []).filter((z) => z.status !== "fresh").map((z) => ({ ...htfBand(z, bias), label: "" })) : [];
    const shown = this.htfPick?.shown || [];
    const htf = shown.filter((g) => g.htf).map((g) => htfGroupBand(g, bias));
    const pz = shown.filter((g) => !g.htf).map((g) => htfGroupBand(g, bias));
    // HTF first (lowest), D over 4H; then used zones, then the H1 / M30 zones and levels on top
    htf.sort((a, b) => a.lw - b.lw);
    this.bands.set([...usedHtf, ...htf, ...used, ...pz, ...live], times, reserve);
  },
  // Every text drawn on the price pane in the last paint (pills + primitives' labels), media px.
  labelBoxes() {
    const sp = this.cs ? labelSpace(this.cs) : null;
    return { view: this.mode, pills: this.labels.drawn || [], boxes: sp ? sp.last : [], levels: (this.labels.drawn || []).length,
      session: this.sv ? this.sv.drawn || [] : [], vrvpW: this.vp && this.vp.on && this.vp.prof ? vrvpWidth(this.paneW() || 0) : 0,
      htf: this.inset && this.inset.on ? this.inset.info : null, viewBars: this.viewBars ?? null, sessionHL: this.kz && this.kz.on ? this.kz.hl || [] : [] };
  },
  // px from the HTF strip's left edge to the pane's right edge (0 when off or not drawn)
  stripRoom() {
    const s = this.inset;
    return s && s.on && s.info ? s.info.W - s.info.x0 + 6 : 0;
  },
  // The HTF strip is drawn only if the candles keep >= 40 % of the pane (and >= 160 px) beside
  // it and the price pills; a 390 px phone does not, as with the old inset (D-074).
  stripFits(W) {
    const pills = Math.min(this.labels.maxWidth(this.paneH()) + 26, 0.4 * W);
    return W - pills - htfStripWidth(htfStripSpec(W)) - 10 >= Math.max(0.4 * W, 160);
  },
  // The nearest zone band above and below the price, from the chart timeframe's filtered and
  // merged zones (D-076; a band holding the price counts on its side: supply above, demand below).
  nearestZones(px) {
    const p = this.pickHtfBands(px);
    return { up: p.up, dn: p.dn };
  },
  async refreshOverlays() {
    const sym = this.symbol, tf = this.tf;
    const start = this.data && this.data.off ? `?start=${this.data.bars[0][0]}` : "";
    const seq = (this.ovSeq = (this.ovSeq || 0) + 1);
    let o;
    try { o = await api(`/api/overlays/${sym}/${tf}${start}`); } catch (e) { console.warn("overlays:", e); return; }
    if (seq !== this.ovSeq || sym !== this.symbol || tf !== this.tf || !this.chart || o.empty) return;
    const bars = this.data ? this.data.bars : [];
    if (o.times.length !== bars.length || o.times[0] !== bars[0]?.[0]) return; // outdated reply
    this.ov = o;
    this.ovIdx = new Map(o.times.map((t, i) => [t, i]));
    try { this.renderOverlays(); } catch (e) { console.error("overlays render:", e); }
  },
  initPane(id) {
    const host = this.el.querySelector(id);
    const c = baseChart(host, { timeScale: { visible: false } });
    c.applyOptions({ rightPriceScale: { scaleMargins: { top: 0.12, bottom: 0.12 } }, handleScale: false, handleScroll: false });
    const r = this.chart.timeScale().getVisibleLogicalRange();
    if (r) c.timeScale().setVisibleLogicalRange(r);
    return c;
  },
  ensureOverlaySeries() {
    if (this.ovSym === this.symbol && this.kz) return;
    this.kz = new Killzones(); this.bub = new Bubbles(); this.vp = new Vrvp(); this.inset = new HtfInset(); this.inset.now = serverNow; this.segP = new Segments(); this.crt = new TextMarks();
    this.inset.fits = (W) => this.stripFits(W);
    this.kz.limit = () => (this.inset.on && this.inset.info ? this.inset.info.x0 : null);
    for (const x of [this.kz, this.vp, this.bub, this.inset, this.segP, this.crt]) this.cs.attachPrimitive(x);
    const ln = (tok, w, style, a = 1) => this.chart.addLineSeries({ color: a < 1 ? fade(token(tok), a) : token(tok), lineWidth: w, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, autoscaleInfoProvider: () => null });
    this.vw = [ln("--vwap", 1.5, 0), ln("--vwap", 1, 2, 0.55), ln("--vwap", 1, 2, 0.55), ln("--vwap", 1, 1, 0.35), ln("--vwap", 1, 1, 0.35)];
    this.ovSym = this.symbol;
  },
  renderOverlays() {
    const o = this.ov, d = this.data;
    if (!o || !d || !this.cs || o.times.length !== d.bars.length) return;
    this.ensureOverlaySeries();
    const times = d.bars.map((b) => b[0]), lastT = times[times.length - 1] + TF_S[this.tf];
    const on = this.ind;
    this.kz.on = !!on.sesje && TF_S[this.tf] <= 3600; // killzones are intraday (none on 4h)
    this.kz.set(o.sessions, times, lastT);
    const bub = o.bub || {}, bm = bub.meta || {}, narrow = this.el.querySelector("#chart").clientWidth < 560;
    this.bub.on = !!on.big; this.bub.set(bub.rows, times, narrow ? bm.max_mobile || 12 : bm.max || 30);
    this.vp.on = !!on.vrvp; this.vp.set(d.bars, o.vol);
    this.inset.on = !!on.htfc; this.inset.set(htfArr(o), () => this.labels.drawnWidth ?? 0, times);
    this.crt.on = this.htfShown(); this.crt.set(Array.isArray(o.crt) ? o.crt : [], times);
    this.htfLines(o);
    const w = (k) => times.map((t, i) => (o.vwap[i] == null || o.vwap_sd[i] == null ? { time: t } : { time: t, value: o.vwap[i] + k * o.vwap_sd[i] }));
    [0, 1, -1, 2, -2].forEach((k, j) => this.vw[j].setData(on.vwap ? w(k) : []));
    this.renderOi(o, times);
    this.renderRsi(o, times);
    this.updateDivs();
    this.alignScales();
    this.drawBands(); // zone tags keep clear of the HTF strip
    this.fitLabels(); // room for the HTF strip right of the newest candle
    // layout test hook again: the HTF strip and session lines exist only from here on
    requestAnimationFrame(() => requestAnimationFrame(() => { window.__chartLabels = this.labelBoxes(); }));
  },
  // HTF projection lines (D-075, "linie HTF"): for each strip set, the forming candle's open
  // (dotted) and the previous candle's high / low (thin dashed) across the chart, with small
  // pills ("4H open", "4H poprz. H"); merged with the other pills like any level.
  // lines and CRT marks belong to the strip: shown with it (pełny view, room on the pane)
  htfShown() {
    return !!this.ind.htfc && !!this.ind.htfl && this.mode === "pelny" && this.stripFits(this.paneW() || 0);
  },
  clearHtfLines() {
    for (const l of this.htfPl || []) { try { this.cs.removePriceLine(l); } catch { /* old series */ } }
    this.htfPl = []; this.htfItems = [];
  },
  htfLines(o) {
    this.clearHtfLines();
    const sym = this.symbol, col = token("--htf-line");
    if (this.htfShown()) {
      for (const g of htfArr(o)) {
        const c = g.candles || [];
        if (!c.length) continue;
        const f = c[c.length - 1], pv = c.length > 1 ? c[c.length - 2] : null;
        const add = (price, name, style) => {
          this.htfPl.push(priceLine(this.cs, price, col, "", style, false, 1));
          this.htfItems.push({ price, name, text: fPx(sym, price), fmt: mergeFmt(sym), bg: token("--surface-3"), fg: col, lc: col, group: "htfl", mergePx: 14, prio: 1 });
        };
        add(f[1], `${g.label} open`, 1);
        if (pv) { add(pv[2], `${g.label} poprz. H`, 2); add(pv[3], `${g.label} poprz. L`, 2); }
      }
    }
    this.pushLabels();
  },
  pushLabels() {
    const el = this.el.querySelector("#chart");
    this.labels.set([...(this.baseItems || []), ...(this.htfItems || [])], !!el && el.clientWidth < 560);
  },
  renderOi(o, times) {
    const block = this.el.querySelector("#oi-block");
    if (!block || block.hidden) return;
    if (!this.oiC) {
      this.oiC = this.initPane("#oic");
      this.oiS = this.oiC.addLineSeries({ color: token("--oi"), lineWidth: 2, priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false, priceFormat: this.cvdFmt });
      this.segO = new Segments(); this.oiS.attachPrimitive(this.segO);
    }
    this.oiS.setData(times.map((t, i) => (o.oi[i] == null ? { time: t } : { time: t, value: o.oi[i] })));
    const last = [...o.oi].reverse().find((v) => v != null);
    this.el.querySelector("#oi-val").innerHTML = last == null ? `<span class="muted">brak danych${o.oi_first ? "" : " (zbieranie)"}</span>` : `<span class="muted">teraz</span> <b>${fmtQty(last).replace("+", "")}</b> ${esc(short(this.symbol))}`;
  },
  renderRsi(o, times) {
    const block = this.el.querySelector("#rsi-block");
    if (!block || block.hidden) return;
    if (!this.rsiC) {
      this.rsiC = this.initPane("#rsic");
      this.rsiS = this.rsiC.addLineSeries({ color: token("--rsi"), lineWidth: 1.5, priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false, autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }) });
      for (const v of [30, 70]) this.rsiS.createPriceLine({ price: v, color: token("--border-strong"), lineWidth: 1, lineStyle: 2, axisLabelVisible: false });
      this.segR = new Segments(); this.rsiS.attachPrimitive(this.segR);
    }
    this.rsiS.setData(times.map((t, i) => (o.rsi[i] == null ? { time: t } : { time: t, value: o.rsi[i] })));
  },
  // Confirmed divergences in view: the newest DIV_MAX per switched-on type whose pivots are in
  // the visible range; in "widok prosty" only those whose second pivot lies in or near a drawn
  // zone. Lines join the two pivots on the price pane and on the indicator's pane.
  updateDivs() {
    const o = this.ov, d = this.data;
    if (!o || !d || !this.segP) return;
    const r = this.chart.timeScale().getVisibleRange();
    const from = r ? r.from : 0;
    const bands = this.bands.bands || [];
    const nearZone = (x) => bands.some((b) => x.p2 >= b.bottom - 0.002 * x.p2 && x.p2 <= b.top + 0.002 * x.p2);
    const shown = [];
    for (const [k] of DIVT) {
      if (!this.divOn.has(k)) continue;
      const xs = (o.div || []).filter((x) => x.type === k && x.t1 >= from && (this.mode !== "prosty" || nearZone(x)));
      shown.push(...xs.sort((a, b) => a.confirmed - b.confirmed).slice(-DIV_MAX));
    }
    const lab = Object.fromEntries(DIVT);
    const col = (x) => token(x.dir > 0 ? "--green" : "--red");
    const seg = (x, v1, v2, label) => ({ t1: x.t1, t2: x.t2, v1, v2, color: col(x), dash: x.kind === "hidden", label, up: x.dir < 0 });
    const name = (x) => `dyw.${x.kind === "hidden" ? " ukr." : ""} ${lab[x.type]} ${x.dir < 0 ? "▼" : "▲"}`;
    this.segP.set(shown.map((x) => seg(x, x.p1, x.p2, name(x))), d.bars.map((b) => b[0]));
    this.divShown = shown;
    // indicator panes: CVD pane (its plotted lines), OI and RSI panes
    const c = this.cvdData, ci = this.cvdIdx;
    const at = (arr, idx, t) => (arr && idx && idx.has(t) ? arr[idx.get(t)] : null);
    const times = d.bars.map((b) => b[0]);
    if (this.segC && c) {
      const line = (x) => (x.type === "cvd_perp" ? (this.cvdOn("perp") ? c.perp : null) : x.type === "cvd_spot" || x.type === "spot_perp" ? (this.cvdOn("spot") ? c.spot : null) : null);
      this.segC.set(shown.filter((x) => line(x)).map((x) => seg(x, at(line(x), ci, x.t1), at(line(x), ci, x.t2), name(x))).filter((q) => q.v1 != null && q.v2 != null), c.times);
    }
    if (this.segO) this.segO.set(shown.filter((x) => x.type === "oi").map((x) => seg(x, at(o.oi, this.ovIdx, x.t1), at(o.oi, this.ovIdx, x.t2), name(x))).filter((q) => q.v1 != null && q.v2 != null), times);
    if (this.segR) this.segR.set(shown.filter((x) => x.type === "rsi").map((x) => seg(x, at(o.rsi, this.ovIdx, x.t1), at(o.rsi, this.ovIdx, x.t2), name(x))).filter((q) => q.v1 != null && q.v2 != null), times);
    window.__chartDivs = shown.length;
  },
  // Zone tooltip under the crosshair (mouse hover or tap).
  tip(param) {
    const box = this.el.querySelector("#ztip");
    if (!box) return;
    const pt = param && param.point;
    const hb = pt && this.bub ? this.bub.hit(pt.x, pt.y) : null;
    const hc = pt && !hb && this.inset ? this.inset.hit(pt.x, pt.y) : null;
    const b = pt && !hb && !hc ? this.bands.hit(pt.x, pt.y) : null;
    if (!b && !hb && !hc) { box.hidden = true; return; }
    box.innerHTML = hb ? bubbleTip(this.symbol, hb.row, TF_S[this.tf]) : hc ? htfTip(this.symbol, hc) : zoneTip(this.symbol, b);
    box.hidden = false;
    const wrap = box.parentElement, W = wrap.clientWidth, H = wrap.clientHeight;
    const bw = box.offsetWidth, bh = box.offsetHeight;
    let x = pt.x + 14, y = pt.y + 14;
    if (x + bw > W - 8) x = Math.max(8, pt.x - bw - 14);
    if (y + bh > H - 8) y = Math.max(8, pt.y - bh - 14);
    box.style.left = `${x}px`; box.style.top = `${y}px`;
  },
  paneH() {
    const el = this.el.querySelector("#chart");
    return el && this.chart ? el.clientHeight - this.chart.timeScale().height() : null;
  },
  // Readout of the hovered bar (the newest bar when not hovering): OHLC plus the exact values
  // the rules saw at that bar's close. EMA50s come from the engine payload; the TPO levels of
  // that UTC day and the session VWAP come from /api/chart readout (rule code, same candles).
  ohlc(param) {
    const box = this.el.querySelector("#ohlc");
    const d = this.data;
    if (!box) return;
    if (!d || !d.bars.length) { box.innerHTML = ""; return; }
    let i = d.bars.length - 1;
    if (param && param.time != null && this.idx.has(param.time)) i = this.idx.get(param.time);
    const b = d.bars[i];
    const sym = this.symbol;
    const tc = Math.min(b[0] + TF_S[this.tf], d.overlay.end);
    const f = (x) => fPx(sym, x), fx = (x) => fExact(sym, x);
    const ch = (b[4] - b[1]) / b[1];
    const rd = d.readout || {};
    const lv = (rd.levels || {})[String(Math.floor(b[0] / 86400) * 86400)] || [];
    const e4 = valueAt(d.ema4, tc), ed = valueAt(d.emad, tc);
    const vw = rd.vwap ? rd.vwap[i - (d.off || 0)] ?? null : null; // readout covers the engine's bars
    const H = this.paneH();
    const off = (v) => {
      const y = v == null || !this.cs ? null : this.cs.priceToCoordinate(v);
      if (y == null || !H) return "";
      return y < 0 ? '<span class="off">▲ above chart</span>' : y > H ? '<span class="off">▼ below chart</span>' : "";
    };
    const kv = (k, v, extra = "") => `<span class="kvp"><span class="k">${k}</span>${v}${extra}</span>`;
    const tri = (a, b2, c) => (a == null ? "–" : `${fx(a)} / ${fx(b2)} / ${fx(c)}`);
    box.innerHTML = `<div class="rl"><b>${short(sym)}/USDT · ${this.tf}</b><span class="muted">${fTime(b[0] * 1000)}${i === d.bars.length - 1 ? " · forming" : ""}</span>
        ${kv("O", f(b[1]))}${kv("H", f(b[2]))}${kv("L", f(b[3]))}${kv("C", `<b>${f(b[4])}</b>`)}<span class="${cls(ch)}">${sgn(100 * ch, 2)}%</span></div>
      <div class="rl">${kv("4H EMA50", fx(e4), off(e4))}${kv("D EMA50", fx(ed), off(ed))}${kv("VWAP", fx(vw))}</div>
      <div class="rl">${kv("pd VAH/POC/VAL", tri(lv[0], lv[1], lv[2]))}${kv("pw VAH/POC/VAL", tri(lv[3], lv[4], lv[5]))}</div>`;
  },
  // Initial view: readable bar spacing and free room on the right for the price labels.
  paneW() {
    const el = this.el.querySelector("#chart");
    return el ? el.clientWidth - (this.chart.priceScale("right").width() || 70) : 0;
  },
  view(n) {
    const W = this.paneW();
    if (!W) return;
    // default range (D-074): 1m 6 h, 5m 1 day, 15m 2 days, 30m 3 days, 1h 6 days, 4h 30 days;
    // phones keep at least 2 px per bar
    let nv = Math.min(n, VIEW_BARS[this.tf] || 150);
    if (W < 560) nv = Math.min(nv, Math.max(40, Math.floor(W / 2)));
    this.viewBars = nv;
    const px = this.labelRoom(W);
    const extra = Math.ceil((px * nv) / Math.max(W - px, 80));
    this.chart.timeScale().setVisibleLogicalRange({ from: n - nv - 0.5, to: n - 1 + extra });
    this.fitLabels(3);
  },
  // Room for the price labels right of the newest candle (+ leader lines), at most 40 % of the
  // pane: on 1m / 5m most levels are off-scale and their clamped pills merge into one long pill,
  // which must not push the candles out of view (D-068).
  // With "świece HTF" on, the HTF strip sits between the newest candle and the pills (D-074).
  labelRoom(W) {
    const strip = this.ind.htfc && this.stripFits(W) ? htfStripWidth(htfStripSpec(W)) + 10 : 0;
    return Math.min(this.labels.maxWidth(this.paneH()) + 26, 0.4 * W) + strip;
  },
  // Keep the newest candle left of the price labels while the latest bars are in view: the
  // labels' width depends on the price scale, which follows the visible bars, so re-measure
  // after drawing and shift the view (zoom unchanged) until it fits.
  fitLabels(tries = 2) {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (!this.chart || !this.data) return;
      const ts = this.chart.timeScale(), r = ts.getVisibleLogicalRange(), W = this.paneW();
      const n = this.data.bars.length;
      if (!r || !W || r.to < n - 1) return; // scrolled back in history: leave the view alone
      const bs = W / (r.to - r.from);
      const need = this.labelRoom(W) / bs;
      const have = r.to - (n - 1);
      if (Math.abs(need - have) < 1) return;
      ts.setVisibleLogicalRange({ from: r.from + need - have, to: r.to + need - have });
      if (tries > 1) this.fitLabels(tries - 1);
    }));
  },
  async refresh() {
    const sym = this.symbol, tf = this.tf;
    let d;
    try {
      d = await api(`/api/chart/${sym}/${tf}`);
    } catch (e) {
      this.el.querySelector("#side").innerHTML = errorCard(e, () => this.refresh());
      return;
    }
    if (sym !== this.symbol || tf !== this.tf) return; // a newer selection is loading
    if (!this.chart || !this.el?.isConnected) return; // the page was left meanwhile
    const tArrive = performance.now();
    if (d.empty) {
      this.el.querySelector("#side").innerHTML = `<div class="card">${empty("No chart data yet", "The engine writes the first chart after its first computation.")}</div>`;
      return;
    }
    this.raw = d;
    try {
      await this.fillGap(sym, tf, d);
      if (this.range4h && LAZY_TFS.includes(tf)) await this.load4h(sym);
    } catch (e) { console.warn("chart extras:", e); }
    if (sym !== this.symbol || tf !== this.tf || !this.chart || !this.el?.isConnected) return;
    if (this.fit) this.chart.priceScale("right").applyOptions({ autoScale: true }); // new symbol / timeframe
    d = this.mergeOlder(d);
    this.data = d;
    try {
      this.render(d, sym);
    } catch (e) { // a panel error shows a card; the page and the other panels keep working
      console.error("chart render:", e);
      this.el.querySelector("#side").innerHTML = errorCard(e, () => this.refresh(), "Błąd wykresu");
    }
    // render time after the data arrived (smoke test reads it; < 1 s on mobile, D-068)
    requestAnimationFrame(() => { window.__chartRender = { tf, bars: d.bars.length, ms: performance.now() - tArrive }; });
    this.refreshCvd();
    this.refreshOverlays();
  },
  render(d, sym) {
    const last = d.bars.length ? d.bars[d.bars.length - 1][4] : null;
    if (!this.cs || this.csSym !== sym) {
      if (this.cs) { this.chart.removeSeries(this.cs); this.chart.removeSeries(this.e4); this.chart.removeSeries(this.ed); }
      for (const x of this.vw || []) this.chart.removeSeries(x);
      this.vw = null; this.kz = null; this.ov = null; // overlay primitives belong to the old series
      for (const c of [this.chart, this.cvd]) c?.applyOptions({ rightPriceScale: { minimumWidth: 0 } }); // re-measured by alignScales
      this.cs = candles(this.chart, sym, last, () => this.nearValues(), () => this.fixedRange());
      this.cs.attachPrimitive(this.bands);
      this.cs.attachPrimitive(this.labels);
      this.cs.attachPrimitive(this.sv);
      this.e4 = emaSeries(this.chart, "4h");
      this.ed = emaSeries(this.chart, "d");
      this.csSym = sym;
      this.lines = [];
    }
    const bars = d.bars.map((b) => ({ time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] }));
    this.cs.setData(bars); // autoscale is the user's: kept across refreshes, reset on symbol / timeframe change
    const times = bars.map((b) => b.time);
    this.idx = new Map(times.map((x, i) => [x, i]));
    const lastT = times[times.length - 1];
    this.e4.setData(stepTo(d.ema4, lastT)); // value in force until the next 4H / daily close
    this.ed.setData(stepTo(d.emad, lastT));
    for (const l of this.lines) this.cs.removePriceLine(l);
    this.lines = [];
    // Lines carry no axis label (it would cover the axis ticks). Names and prices are drawn
    // as pills at the pane's right edge (PaneLabels: merged or offset, never overlapping).
    const items = [];
    const prosty = this.mode === "prosty";
    this.bias = dailyBias(d.overlay);
    // Level families (D-072): session VAH / POC / VAL sky blue solid, previous day grey dotted,
    // previous week light grey dashed. Labels of pd / pw levels closer than 14 px merge into one
    // right-edge pill: "pd VAL · pw VAL 58.7k". The session levels are drawn by SessionLevels
    // from their anchor, labelled at the line's left end (D-077).
    const lvFmt = (its, clampDir) => {
      const names = [...new Set(its.map((i) => i.name))].join(" · ");
      const px = its.length > 1 ? compactPx(sym, its.reduce((a, i) => a + i.price, 0) / its.length) : fPx(sym, its[0].price);
      return `${clampDir < 0 ? "↑ " : clampDir > 0 ? "↓ " : ""}${names} ${px}`;
    };
    const level = (price, name, tok, style) => {
      this.lines.push(priceLine(this.cs, price, token(tok), "", style, false, 1));
      items.push({ price, name, text: fPx(sym, price), fmt: lvFmt, bg: token("--surface-3"), fg: token(tok), lc: token(tok), group: "lv", mergePx: 14, prio: 1, clamp: true });
    };
    const svp = (d.readout || {}).session_vp; // session profile from 13:30 UTC of the previous UTC day (D-068)
    this.sv.set(svp || null, times, (x) => fPx(sym, x));
    if (!prosty) {
      for (const lv of d.overlay.levels) {
        const pd = lv.name.startsWith("pd");
        level(lv.price, LV_NAME(lv.name), pd ? "--level-pd" : "--level-pw", pd ? 1 : 2);
      }
    }
    const cur = (pts) => (pts.length ? pts[pts.length - 1][1] : null);
    const e4v = cur(d.ema4), edv = cur(d.emad);
    this.ed.applyOptions({ visible: !prosty });
    if (e4v != null) items.push({ price: e4v, name: "4H EMA", text: fPx(sym, e4v), bg: token("--ema4"), fg: token("--bg"), clamp: true, prio: 2 });
    if (edv != null && !prosty) items.push({ price: edv, name: "D EMA", text: fPx(sym, edv), bg: token("--emad"), fg: token("--bg"), clamp: true, prio: 2 });
    for (const p of prosty ? [] : d.positions) {
      const add = (price, name, color, style) => {
        this.lines.push(priceLine(this.cs, price, color, "", style, false, 1));
        items.push({ price, tag: p.variant, name, text: fPx(sym, price), bg: color, fg: token("--bg"), prio: 3, group: "pos-" + name, exact: true });
      };
      add(p.entry, "entry", token("--text"), 0);
      add(p.stop, "stop", token("--red"), 0);
      // D-076: the stop in force now (trail / break-even), dashed, when it moved
      if (p.eff && p.eff.kind !== "initial") add(p.eff.stop_now, p.eff.kind === "be" ? "BE stop" : "trail", token("--amber"), 2);
      if (!p.tp1_hit) add(p.tp1, "TP1", token("--green"), 0);
      if (p.tp2 != null && p.exit2 !== "trail") add(p.tp2, "TP2", token("--green"), 2);
    }
    const lb = d.bars[d.bars.length - 1];
    this.htfPick = lb ? this.pickHtfBands(lb[4]) : null;
    this.near = lb ? this.nearestZones(lb[4]) : { up: null, dn: null };
    const zfmt = (its, clampDir) => {
      const z = its[0].z;
      return `${clampDir < 0 ? "↑ " : clampDir > 0 ? "↓ " : ""}${z.dir > 0 ? "▲" : "▼"} ${zoneTfText(z.zones)} ${pxRange(sym, z.low, z.high)}`; // the band's own tag says the rest
    };
    if (prosty) { // the nearest zone above and below the price, with its direction
      for (const z of [this.near.up, this.near.dn].filter(Boolean)) {
        const side = z.dir > 0 ? "long" : "short";
        items.push({ price: (z.low + z.high) / 2, span: [z.low, z.high], z, fmt: zfmt, name: "", text: "", bg: token("--surface-3"), fg: token(`--zone-${side}-text`), lc: token(`--zone-${side}-edge`), clamp: true, prio: 1, group: "nz" + z.dir });
      }
    } else if (this.htfPick) {
      // one label per HTF band at the right edge; labels closer than 14 px merge ("▼ 4H ×2 ·
      // 61.6–62.2k"); only the nearest band on each side keeps an edge pill when off-screen
      const fmt = (its, clampDir, compact) => {
        const zs = its.flatMap((i) => i.band.zones);
        const lo = Math.min(...its.map((i) => i.band.low)), hi = Math.max(...its.map((i) => i.band.high));
        const arrow = clampDir < 0 ? "↑ " : clampDir > 0 ? "↓ " : "";
        return `${arrow}${its[0].band.dir > 0 ? "▲" : "▼"} ${zoneTfText(zs)}${compact && !clampDir ? "" : ` · ${pxRange(sym, lo, hi)}`}`;
      };
      for (const g of this.htfPick.shown) {
        const k = g.d ? "d" : "4h", side = g.dir > 0 ? "long" : "short";
        items.push({ price: (g.low + g.high) / 2, span: [g.low, g.high], band: g, fmt, name: "", text: "", bg: token("--surface-3"), fg: token(`--zone-${side}-text`), lc: token(g.htf ? `--zone-htf-${k}-${side}-edge` : `--zone-${side}-edge`), clamp: g === this.htfPick.up || g === this.htfPick.dn, prio: 1, group: "htf" + g.dir, mergePx: 14 });
      }
    }
    if (lb) items.push({ price: lb[4], name: "", text: fPx(sym, lb[4]), bg: token("--text"), fg: token("--bg"), prio: 9, price_always: true }); // neutral: candle direction is not a meaning (D-066)
    this.baseItems = items;
    this.clearHtfLines(); // re-added by renderOverlays for this symbol / timeframe
    this.pushLabels();
    this.drawBands();
    const t0 = times[0] || 0;
    const seenSig = new Set();
    const mk = d.markers.filter((m) => m.time >= t0).filter((m) => {
      if (m.kind !== "signal") return true;
      const k = m.time + ":" + m.position;
      if (seenSig.has(k)) return false;
      seenSig.add(k);
      return true;
    }).map((m) => {
      if (m.kind === "entry") return { time: m.time, position: m.position, shape: m.shape, color: m.dir > 0 ? token("--green") : token("--red"), text: m.variant, size: 1.2 };
      if (m.kind === "exit") return { time: m.time, position: m.position, shape: "circle", color: m.win ? token("--green") : token("--red"), text: "", size: 0.9 };
      return { time: m.time, position: m.position, shape: "circle", color: token("--muted"), text: "", size: 0.5 };
    });
    this.cs.setMarkers(mk);
    if (this.fit) { this.view(bars.length); this.fit = false; } else this.fitLabels();
    this.ohlc(null);
    this.side(d);
    this.syncAuto();
    if (this.ov && this.ov.times.length === d.bars.length) this.renderOverlays();
    // layout test hook: the pills and zone tags as drawn (media px of the price pane)
    requestAnimationFrame(() => requestAnimationFrame(() => { window.__chartLabels = this.labelBoxes(); }));
  },
  // ---------------------------------------------------------------- price range (D-061)
  // AUTO button: lit while the price scale autoscales; a drag on the price axis switches it off
  // (visibly), a click or a double-click on the axis restores it.
  syncAuto() {
    const b = this.el?.querySelector("#autobtn");
    if (!b || !this.chart) return;
    const on = this.chart.priceScale("right").options().autoScale !== false;
    b.classList.toggle("active", on);
    b.setAttribute("aria-pressed", String(on));
    b.title = on ? (this.fixedRange() ? "Autoskala: zakres widoku 4H" : "Autoskala włączona: zakres ceny podąża za świecami")
      : "Autoskala wyłączona (przesunięto oś ceny). Kliknij, by przywrócić; dwuklik na osi ceny też przywraca.";
    const w = this.chart.priceScale("right").width(), h = this.chart.timeScale().height();
    if (w && h) {
      b.style.width = `${w}px`; b.style.height = `${h}px`;
      const r = this.el.querySelector("#r4h");
      if (r) { r.style.right = `${w}px`; r.style.height = `${h}px`; }
    }
  },
  // "zakres 4H": on 15m / 30m / 1h the price range of the 4H view (its visible 4H candles plus
  // the nearest fresh HTF zone above and below the price).
  fixedRange() {
    if (!this.range4h || !LAZY_TFS.includes(this.tf) || !this.h4 || this.h4.sym !== this.symbol) return null;
    return this.h4.range;
  },
  async load4h(sym) {
    const W = this.paneW();
    if (this.h4 && this.h4.sym === sym && this.h4.W === W && Date.now() - this.h4.at < 300000) return;
    const d = await api(`/api/chart/${sym}/4h`);
    if (d.empty || !d.bars || !d.bars.length) { this.h4 = null; return; }
    const n = d.bars.length, nv = Math.min(n, VIEW_BARS["4h"]); // as view() on 4h
    const vis = d.bars.slice(n - nv);
    let lo = Math.min(...vis.map((b) => b[3])), hi = Math.max(...vis.map((b) => b[2]));
    const px = d.bars[n - 1][4];
    const z = ((d.htf || {}).zones || []).filter((x) => x.status === "fresh");
    const up = z.filter((x) => x.low > px).sort((a, b) => a.low - b.low)[0];
    const dn = z.filter((x) => x.high < px).sort((a, b) => b.high - a.high)[0];
    if (up) hi = Math.max(hi, up.high);
    if (dn) lo = Math.min(lo, dn.low);
    this.h4 = { sym, W, at: Date.now(), range: { minValue: lo, maxValue: hi } };
  },
  // ---------------------------------------------------------------- lazy history (D-061)
  // Older bars on scroll-left (15m / 30m / 1h), built by the server from the stored 1m candles
  // with the engine's bar builder, back to the 4H chart's first bar.
  addOlder(sym, tf, r) {
    let o = this.older;
    if (!o || o.sym !== sym || o.tf !== tf) o = this.older = { sym, tf, bars: [], ema4: [], emad: [], done: false };
    const uniq = (rows) => [...new Map(rows.map((x) => [x[0], x])).values()].sort((a, b) => a[0] - b[0]);
    o.bars = uniq([...(r.bars || []), ...o.bars]);
    o.ema4 = uniq([...(r.ema4 || []), ...o.ema4]);
    o.emad = uniq([...(r.emad || []), ...o.emad]);
    if (r.done) o.done = true;
  },
  mergeOlder(raw) {
    const o = this.older;
    if (!o || o.sym !== this.symbol || o.tf !== this.tf || !o.bars.length || !raw.bars.length) return { ...raw, off: 0 };
    const t0 = raw.bars[0][0];
    const ob = o.bars.filter((b) => b[0] < t0);
    const e = (k) => [...o[k].filter((p) => p[0] < (raw[k].length ? raw[k][0][0] : t0)), ...raw[k]];
    return { ...raw, bars: [...ob, ...raw.bars], ema4: e("ema4"), emad: e("emad"), off: ob.length };
  },
  // The engine's window moved on by a bar: load the bars between the older ones and it.
  async fillGap(sym, tf, raw) {
    const o = this.older;
    if (!o || o.sym !== sym || o.tf !== tf || !o.bars.length || !raw.bars.length) return;
    const step = TF_S[tf], t0 = raw.bars[0][0], last = o.bars[o.bars.length - 1][0];
    if (last + step >= t0) return;
    const r = await api(`/api/bars/${sym}/${tf}?before=${t0}&limit=${Math.min(2000, Math.ceil((t0 - last) / step))}`);
    this.addOlder(sym, tf, { ...r, done: false });
  },
  async loadOlder() {
    const sym = this.symbol, tf = this.tf, d = this.data;
    if (this.loadingOlder || !d || !d.bars.length || !this.raw || !LAZY_TFS.includes(tf)) return;
    if (this.older && this.older.sym === sym && this.older.tf === tf && this.older.done) return;
    this.loadingOlder = true;
    try {
      const r = await api(`/api/bars/${sym}/${tf}?before=${d.bars[0][0]}&limit=400`);
      if (sym !== this.symbol || tf !== this.tf || !this.chart || !this.el?.isConnected) return;
      if (!r.bars || !r.bars.length) { this.addOlder(sym, tf, { done: true }); return; }
      this.addOlder(sym, tf, r);
      this.data = this.mergeOlder(this.raw);
      this.render(this.data, sym);
      this.refreshCvd();
      this.refreshOverlays();
    } catch (e) {
      console.warn("older bars:", e);
    } finally {
      this.loadingOlder = false;
    }
  },
  // EMA values in force over the visible bars: candidates for the price scale (only those near
  // the candles count, see nearRange); zones and levels never widen the scale.
  nearValues() {
    const d = this.data, r = this.chart?.timeScale().getVisibleRange();
    if (!d || !r) return [];
    const out = [];
    for (const pts of [d.ema4, d.emad]) {
      let prev = null;
      for (const [t, v] of pts) {
        if (t <= r.from) { prev = v; continue; }
        if (t > r.to) break;
        out.push(v);
      }
      if (prev != null) out.push(prev);
    }
    return out;
  },
  // Fresh HTF zones as displayed bands (D-065): merged per side when they overlap or lie
  // closer than 0.25 x ATR(4h); the nearest 3 above and 3 below the price unless "wszystkie
  // strefy HTF" is on.
  // D-076: zones of the chart timeframe only (ZONE_TFS) unless "wszystkie strefy"; same-side
  // zones merged when they overlap (on 1h / 4h and with all timeframes also when closer than
  // 0.25 x ATR(4h), as the D-065 HTF bands); the nearest 3 above and 3 below unless all.
  pickHtfBands(px) {
    const d = this.data || {}, h = d.htf || {};
    const zs = chartZones((d.overlay || {}).pois, h.zones, this.tf, px, this.allHtf);
    const wide = this.allHtf || this.tf === "1h" || this.tf === "4h";
    const groups = mergeZones(zs, wide && h.atr4h ? 0.25 * h.atr4h : 0);
    return pickHtf(groups, px, this.allHtf);
  },
  // ---------------------------------------------------------------- CVD pane (D-058, D-065)
  initCvd(host) {
    this.cvd = baseChart(host, { timeScale: { visible: false } });
    this.cvd.applyOptions({ rightPriceScale: { scaleMargins: { top: 0.12, bottom: 0.12 } }, handleScale: false, handleScroll: false });
    this.cvdFmt = { type: "custom", minMove: 1e-9, formatter: fmtQty };
    // base series: 0 at every bar (transparent) - the time points of the price chart (so the
    // logical ranges line up), the zero line, and the crosshair anchor
    this.cvdBase = this.cvd.addLineSeries({ color: "rgba(0,0,0,0)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, priceFormat: this.cvdFmt });
    this.cvdBase.createPriceLine({ price: 0, color: token("--border-strong"), lineWidth: 1, lineStyle: 2, axisLabelVisible: false });
    this.gapBands = new VBands(); // minutes missing at a source: shaded, with a tooltip
    this.cvdBase.attachPrimitive(this.gapBands);
    this.segC = new Segments(); // divergence lines on the CVD pane (D-072)
    this.cvdBase.attachPrimitive(this.segC);
    this.cvdPool = {};
    this.cvdLbl = {}; // per line: a one-point series carrying the axis label in the full colour
    // "słupki delta": per-bar delta of one venue on its own (hidden) scale at the pane bottom,
    // so it never changes the CVD axis
    this.cvdHist = this.cvd.addHistogramSeries({ priceScaleId: "bd", priceLineVisible: false, lastValueVisible: false, priceFormat: this.cvdFmt });
    this.cvd.priceScale("bd").applyOptions({ scaleMargins: { top: 0.7, bottom: 0.02 }, visible: false });
    this.cvd.subscribeCrosshairMove((p) => { if (p.sourceEvent) this.cvdCross(p.point ? p : null, true); });
    let busy = false;
    this.chart.timeScale().subscribeVisibleLogicalRangeChange((r) => {
      if (!r || busy || !this.cvd) return;
      busy = true;
      this.cvd.timeScale().setVisibleLogicalRange(r);
      if (this.mrg) this.mrg.timeScale().setVisibleLogicalRange(r);
      for (const c of [this.oiC, this.rsiC]) if (c) c.timeScale().setVisibleLogicalRange(r);
      busy = false;
      if (!this.divRaf) this.divRaf = requestAnimationFrame(() => { this.divRaf = null; this.updateDivs(); });
    });
  },
  // Bitfinex margin longs / shorts change pane (BTC only, D-061): created on first data. Bars
  // (D-065): Δ longs green upwards, Δ shorts red downwards (a growing short book points down);
  // where both point the same way the smaller bar is drawn in front of the larger one.
  initMargin() {
    const host = this.el.querySelector("#mrg");
    if (this.mrg || !host) return;
    this.mrg = baseChart(host, { timeScale: { visible: false } });
    this.mrg.applyOptions({ rightPriceScale: { scaleMargins: { top: 0.1, bottom: 0.1 } }, handleScale: false, handleScroll: false });
    this.mrgBase = this.mrg.addLineSeries({ color: "rgba(0,0,0,0)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, priceFormat: this.cvdFmt });
    this.mrgBase.createPriceLine({ price: 0, color: token("--border-strong"), lineWidth: 1, lineStyle: 0, axisLabelVisible: false });
    const h = { priceLineVisible: false, lastValueVisible: false, priceFormat: this.cvdFmt };
    this.mrgBack = this.mrg.addHistogramSeries(h);
    this.mrgFront = this.mrg.addHistogramSeries(h);
  },
  cvdOn(k) {
    return CVD_OPT_IN.has(k) ? this.cvdShown.has(k) : !this.cvdHidden.has(k);
  },
  // "HH:MM" today, else "MM-DD HH:MM" (UTC)
  hhmm(ms) {
    const s = fTime(ms);
    return Math.floor(ms / 86400000) === Math.floor(Date.now() / 86400000) ? s.slice(6) : s;
  },
  cvdKeys(lines) {
    return lines.map((l) => {
      const on = this.cvdOn(l.key);
      const wait = l.has ? "" : `<span class="collect">${l.first ? `zbieranie danych od ${this.hhmm(l.first)}` : "zbieranie danych"}</span>`;
      const since = l.first ? ` Dane od ${fTime(l.first)} UTC.` : "";
      return `<button class="key${on ? "" : " off"}" data-k="${l.key}" aria-pressed="${on}" title="${on ? "Ukryj" : "Pokaż"} linię ${esc(l.label)}.${since}"><i style="border-color:${l.color}${l.width > 2 ? ";border-top-width:3px" : ""}"></i>${esc(l.label)}${wait}</button>`;
    }).join("");
  },
  cvdBarsCtl(lines) {
    const src = lines.filter((l) => l.bd);
    if (!src.length) return "";
    const on = !!this.cvdBars && src.some((l) => l.key === this.cvdBars);
    const opts = on ? `<select id="cvdbar-src" aria-label="Giełda słupków delta">${src.map((l) => `<option value="${l.key}"${l.key === this.cvdBars ? " selected" : ""}>${esc(l.label)}</option>`).join("")}</select>` : "";
    return `<button class="key${on ? "" : " off"}" id="cvdbar-on" aria-pressed="${on}" title="Delta każdej świecy (taker buy − sell) jednej giełdy, w jej kolorze"><i class="bar" style="background:${on ? src.find((l) => l.key === this.cvdBars).color : token("--muted")}"></i>słupki delta</button>${opts}`;
  },
  // The lines of a CVD payload: values, share of minutes behind each, day-end totals, live
  // value, gaps, per-bar delta. BTC: Binance spot / perp plus the multi-exchange lines.
  cvdDefs(c) {
    if (!c.x) return cvdDefaults("");
    return cvdDefaults(XFLOW_SYMBOL).filter((d) => d[0] === "spot" || d[0] === "perp" || c.x[d[0]]);
  },
  cvdLines(c) {
    const x = c.x || {};
    return this.cvdDefs(c).map(([key, label, shortName, col]) => {
      const base = { key, label, short: shortName, color: token(col), width: key === "perp_sum" ? 2.5 : 2 };
      const l = key === "spot" || key === "perp"
        ? { v: c[key], cov: c[`${key}_cov`], eod: c[`${key}_eod`], now: c[`${key}_now`], end: c[`${key}_end`], gaps: c[`${key}_gaps`], bd: c[`${key}_bd`] }
        : { ...(x[key] || {}), v: (x[key] || {}).v || [], cov: (x[key] || {}).cov || [] };
      return { ...base, ...l, has: l.now != null || (l.v || []).some((v) => v != null) };
    });
  },
  async refreshCvd() {
    const sym = this.symbol, tf = this.tf, mode = this.cvdMode;
    const start = this.data && this.data.off ? `&start=${this.data.bars[0][0]}` : ""; // lazily loaded bars
    const seq = (this.cvdSeq = (this.cvdSeq || 0) + 1); // only the newest request draws
    let c;
    try {
      c = await api(`/api/cvd/${sym}/${tf}?mode=${mode}${start}`);
    } catch (e) {
      this.el.querySelector("#cvd-badge").innerHTML = `<span class="cvd-badge warn"><i></i>CVD: błąd (${esc(e.message)})</span>`;
      return;
    }
    if (!this.cvd || seq !== this.cvdSeq || sym !== this.symbol || tf !== this.tf || mode !== this.cvdMode || c.empty) return;
    // one CVD point per chart bar (logical ranges are shared); a mismatch is an outdated reply
    const bars = this.data ? this.data.bars : [];
    if (c.times.length !== bars.length || c.times[0] !== bars[0]?.[0]) return;
    try { this.renderCvd(c); } catch (e) {
      console.error("cvd:", e);
      this.el.querySelector("#cvd-badge").innerHTML = `<span class="cvd-badge warn"><i></i>CVD: błąd (${esc(e.message || e)})</span>`;
    }
  },
  renderCvd(c) {
    this.cvdData = c;
    const lines = this.cvdLines(c);
    this.el.querySelector("#cvd-keys").innerHTML = this.cvdKeys(lines);
    this.el.querySelector("#cvd-bars").innerHTML = this.cvdBarsCtl(lines);
    this.cvdBase.setData(c.times.map((t) => ({ time: t, value: 0 })));
    const minCov = c.min_coverage ?? 0.98;
    for (const k of Object.keys(this.cvdPool)) { // lines of another symbol
      if (!lines.some((l) => l.key === k)) {
        for (const sr of this.cvdPool[k]) this.cvd.removeSeries(sr);
        delete this.cvdPool[k];
        if (this.cvdLbl[k]) { this.cvd.removeSeries(this.cvdLbl[k]); delete this.cvdLbl[k]; }
      }
    }
    for (const l of lines) this.cvdLine(l, c, minCov);
    // gaps of the lines drawn: shaded bands (the tooltip names them)
    this.cvdGaps = lines.filter((l) => this.cvdOn(l.key)).flatMap((l) => (l.gaps || []).map(([a, b]) => ({ from: a / 1000, to: b / 1000, label: l.label })));
    const union = []; // one even shade where gaps of several lines overlap
    for (const g of [...this.cvdGaps].sort((a, b) => a.from - b.from)) {
      const u = union[union.length - 1];
      if (u && g.from <= u.to) u.to = Math.max(u.to, g.to); else union.push({ from: g.from, to: g.to });
    }
    this.gapBands.set(union, c.times);
    const bl = lines.find((l) => l.bd && l.key === this.cvdBars);
    this.cvdHist.setData(bl ? c.times.map((t, i) => {
      const v = bl.bd[i];
      return v == null ? { time: t } : { time: t, value: v, color: v >= 0 ? bl.color : fade(bl.color, 0.55) };
    }) : []);
    this.cvdIdx = new Map(c.times.map((t, i) => [t, i]));
    this.renderMargin(c);
    this.updateDivs();
    const r = this.chart.timeScale().getVisibleLogicalRange();
    if (r) { this.cvd.timeScale().setVisibleLogicalRange(r); if (this.mrg && c.margin?.end != null) this.mrg.timeScale().setVisibleLogicalRange(r); }
    this.alignScales();
    this.cvdCross(null);
    // badge: Coinbase vs all perps for BTC when both cover the last hour, else Binance spot vs perp
    const xb = c.xbadge && c.xbadge.state ? c.xbadge : null;
    const b = xb || c.badge || {};
    const pct = (v) => `${v >= 0 ? "+" : MINUS}${Math.abs(100 * v).toFixed(1)}%`;
    const names = { spot: "Binance spot", perp: "Binance perp", perp_all: "Perp (Binance+Bybit+OKX)", ...Object.fromEntries(lines.map((l) => [l.key, l.label])) };
    let tipTxt = "";
    if (b.state) {
      const pair = xb ? "Coinbase spot vs perp (Binance+Bybit+OKX)" : c.x ? "Binance spot vs Binance perp" : "spot vs perp";
      tipTxt = `Ostatnie ${b.minutes} min do ${fTime(b.end)} UTC, ${pair}. ${xb ? "Coinbase" : "Spot"}: delta ${fmtQty(b.spot_delta)} (${pct(b.spot_imb)} wolumenu), perp: delta ${fmtQty(b.perp_delta)} (${pct(b.perp_imb)}).`;
    }
    const src = (c.xbadge || {}).sources;
    if (src) tipTxt += " " + Object.entries(src).filter(([, v]) => v).map(([k, v]) => `${names[k] || k}: ${fmtQty(v.delta)} (${pct(v.imb)})${v.cov < 1 ? `, niepełne dane (${covPct(v.cov)})` : ""}`).join("; ") + ".";
    const partial = lines.filter((l) => l.now && l.now.cov != null && l.now.cov < 1).map((l) => `${l.label}: niepełne dane (${covPct(l.now.cov)})`);
    if (partial.length) tipTxt += ` Bieżące okno CVD: ${partial.join("; ")}.`;
    tipTxt += " Tylko podgląd, nie wpływa na reguły.";
    const dotTok = { "spot prowadzi": "--cvd-spot", "perp prowadzi": xb ? "--cvd-sum" : "--cvd-perp", "Coinbase prowadzi": "--cvd-cb" }[b.state];
    const label = b.state && !xb && c.x && b.state !== "zgodne" && b.state !== "rozbieżne" ? `Binance: ${b.state}` : b.state;
    const cov = (ms) => (ms ? `${fTime(ms - 60000)} UTC` : "brak");
    const covTxt = `Dane do: ${lines.filter((l) => l.has).map((l) => `${l.short} ${cov(l.end)}`).join(", ")}.`;
    const newest = Math.max(...lines.map((l) => l.end || 0));
    const stale = lines.filter((l) => this.cvdOn(l.key) && l.has && (l.end ? newest - l.end > 5 * 60000 : l.key === "spot" || l.key === "perp")).map((l) => l.short);
    this.el.querySelector("#cvd-badge").innerHTML = (b.state
      ? `<span class="cvd-badge${b.state === "rozbieżne" ? " warn" : ""}" title="${esc(tipTxt + " " + covTxt)}"><i${dotTok ? ` style="background:${token(dotTok)}"` : ""}></i>60 min: ${esc(label)}</span>`
      : `<span class="cvd-badge" title="${esc("Za mało danych w ostatniej godzinie. " + tipTxt + " " + covTxt)}"><i></i>60 min: brak danych</span>`)
      + (stale.length ? ` <span class="cov" title="${esc(covTxt)}">opóźnione: ${esc(stale.join(", "))}</span>` : "");
  },
  // Runs of one line: a v4 line would bridge a data gap with a straight segment, and a line has
  // a single style. A run breaks at a missing value, at a gap of >= GAP_MIN_MS between two
  // points (never connected across), at a day start (day mode: every UTC day starts at exactly
  // 0 at 00:00 and the previous day's run ends there with the day total) and where the value
  // switches between complete (>= minCov of the window's minutes) and partial (D-065: solid,
  // lower opacity). A partial run starts at the last complete point so they join.
  cvdRuns(times, vals, covs, eod, mode, minCov, gaps = []) {
    const runs = [];
    let cur = null, prev = null, g = 0;
    const gs = [...gaps].sort((a, b) => a[0] - b[0]);
    times.forEach((t, i) => {
      if (mode === "day" && t % 86400 === 0) {
        if (cur && eod && eod[i] != null) cur.pts.push({ time: t, value: eod[i] });
        cur = null; prev = null;
      }
      if (prev) { // a gap between the previous point and this one: no connecting segment
        while (g < gs.length && gs[g][1] <= prev.time * 1000) g++;
        if (g < gs.length && gs[g][0] < t * 1000) { cur = null; prev = null; }
      }
      const v = vals[i];
      if (v == null) { cur = null; prev = null; return; }
      const part = covs ? (covs[i] ?? 1) < minCov : false;
      if (!cur || cur.part !== part) {
        cur = { part, pts: prev ? [prev] : [] };
        runs.push(cur);
      }
      prev = { time: t, value: v };
      cur.pts.push(prev);
    });
    return runs;
  },
  drawRuns(chart, pool, runs, color, width = 2) {
    while (pool.length < runs.length) pool.push(chart.addLineSeries({ color, lineWidth: width, priceLineVisible: false, lastValueVisible: false, crosshairMarkerRadius: 3, priceFormat: this.cvdFmt }));
    while (pool.length > runs.length) chart.removeSeries(pool.pop());
    runs.forEach((r, i) => {
      pool[i].setData(r.pts);
      pool[i].applyOptions({ color: r.part ? fade(color, 0.45) : color, lineStyle: 0, lineWidth: width });
    });
  },
  cvdLine(l, c, minCov) {
    const pool = (this.cvdPool[l.key] ||= []);
    const on = this.cvdOn(l.key);
    const runs = on ? this.cvdRuns(c.times, l.v, l.cov, l.eod, c.mode, minCov, l.gaps || []) : [];
    this.drawRuns(this.cvd, pool, runs, l.color, l.width);
    // axis label of the newest value in the line's full colour (a partial run is dimmed)
    const last = runs.length ? runs[runs.length - 1].pts.slice(-1) : [];
    let lbl = this.cvdLbl[l.key];
    if (!lbl) lbl = this.cvdLbl[l.key] = this.cvd.addLineSeries({ color: l.color, lineVisible: false, lineWidth: 1, priceLineVisible: false, lastValueVisible: true, crosshairMarkerVisible: false, pointMarkersVisible: false, priceFormat: this.cvdFmt });
    lbl.applyOptions({ color: l.color });
    lbl.setData(last);
  },
  renderMargin(c) {
    const block = this.el.querySelector("#mrg-block");
    const m = c.margin;
    if (!block) return;
    block.hidden = !m || m.end == null; // no margin samples (feed not running): no pane
    if (block.hidden) return;
    this.initMargin();
    this.mrgBase.setData(c.times.map((t) => ({ time: t, value: 0 })));
    const gr = token("--green"), rd = token("--red"), back = [], front = [];
    c.times.forEach((t, i) => {
      const its = [];
      if (m.long[i] != null) its.push({ value: m.long[i], color: gr });
      if (m.short[i] != null) its.push({ value: -m.short[i], color: rd });
      if (its.length === 2 && Math.sign(its[0].value) === Math.sign(its[1].value) && Math.abs(its[1].value) > Math.abs(its[0].value)) its.reverse();
      back.push(its[0] ? { time: t, ...its[0] } : { time: t });
      front.push(its[1] ? { time: t, ...its[1] } : { time: t });
    });
    this.mrgBack.setData(back);
    this.mrgFront.setData(front);
  },
  // The CVD pane's price axis as wide as the main chart's, so the two time axes line up.
  alignScales() {
    requestAnimationFrame(() => {
      if (!this.cvd || !this.chart) return;
      const charts = [this.chart, this.cvd, ...(this.mrg && this.cvdData?.margin?.end != null ? [this.mrg] : []), ...[this.oiC, this.rsiC].filter(Boolean)];
      const w = Math.max(...charts.map((ch) => ch.priceScale("right").width()));
      if (!w) return;
      for (const ch of charts) ch.applyOptions({ rightPriceScale: { minimumWidth: w } });
      this.syncAuto();
    });
  },
  // Readout (and crosshair) of the CVD pane: the hovered bar from the price chart or from the
  // pane itself (`own`), else the live values. A hovered gap shows "brak danych HH:MM–HH:MM".
  cvdCross(param, own = false) {
    const c = this.cvdData, box = this.el.querySelector("#cvd-val");
    if (!c || !box || !this.cvd) return;
    const lines = this.cvdLines(c).filter((l) => this.cvdOn(l.key) && l.has);
    const t = param && param.time != null ? param.time : null;
    const hover = t != null && this.cvdIdx.has(t);
    let at, vals;
    const step = TF_S[this.tf] || 900;
    const inGap = (l) => (l.gaps || []).find(([a, b]) => a < (t + step) * 1000 && b > t * 1000);
    const span2 = (a, b) => `${this.hhmm(a)}–${Math.floor(a / 86400000) === Math.floor((b - 1) / 86400000) ? fTime(b).slice(6) : fTime(b)}`;
    if (hover) { // value at the hovered bar's open time
      const i = this.cvdIdx.get(t);
      vals = lines.map((l) => [l, l.v[i], l.cov ? l.cov[i] : 1, l.n ? l.n[i] : null, inGap(l)]);
      at = t * 1000;
      const first = vals.find(([, v]) => v != null);
      if (!own) this.cvd.setCrosshairPosition(first ? first[1] : 0, t, this.cvdBase);
    } else { // live: up to the newest stored minute of each source
      this.cvd.clearCrosshairPosition();
      vals = lines.map((l) => [l, l.now?.value, l.now?.cov, l.n ? l.n_now : null, null]);
      at = Math.min(...lines.map((l) => l.now?.to ?? Infinity));
      if (!isFinite(at)) { box.textContent = ""; this.gapTip(null); this.marginCross(null); return; }
    }
    const hm = fTime(at).slice(6); // HH:MM (UTC)
    const span = c.mode === "day" ? `od 00:00 do ${hm} UTC` : `24 h do ${hm} UTC`;
    box.innerHTML = `<span class="muted">${span}:</span> ` + vals.map(([l, v, cv, n, gap]) => {
      const venues = n != null && l.n_max && n < l.n_max ? ` <span class="partial">${n}/${l.n_max} giełd</span>` : "";
      const part = v != null && cv != null && cv < 1 ? ` <span class="partial">niepełne dane (${covPct(cv)})</span>` : "";
      const miss = gap ? ` <span class="partial">brak danych ${span2(gap[0], gap[1])}</span>` : "";
      return `<span class="rk" style="border-color:${l.color}"></span>${esc(l.short)} <b>${fmtQty(v)}</b>${venues}${part}${miss}`;
    }).join(" · ");
    this.gapTip(hover ? vals.filter((x) => x[4]).map(([l, , , , g]) => `brak danych ${span2(g[0], g[1])} UTC · ${l.label}`) : null, param);
    this.marginCross(hover ? this.cvdIdx.get(t) : null);
  },
  gapTip(rows, param) {
    const tip = this.el.querySelector("#cvd-tip");
    if (!tip) return;
    if (!rows || !rows.length || !param || !param.point) { tip.hidden = true; return; }
    tip.innerHTML = rows.map(esc).join("<br>");
    tip.hidden = false;
    const W = tip.parentElement.clientWidth, x = param.point.x;
    tip.style.top = "6px";
    tip.style.left = `${Math.max(4, Math.min(W - tip.offsetWidth - 70, x + 12))}px`;
  },
  marginCross(i) {
    const c = this.cvdData, box = this.el.querySelector("#mrg-val"), m = c && c.margin;
    if (!box || !m || m.end == null || !this.mrg) return;
    let lo, sh;
    if (i != null) {
      lo = m.long[i]; sh = m.short[i];
      this.mrg.setCrosshairPosition(lo ?? 0, c.times[i], this.mrgBase);
    } else {
      this.mrg.clearCrosshairPosition();
      lo = m.long_now; sh = m.short_now;
    }
    const lvl = (v) => (v == null ? "" : ` <span class="muted">(${Math.round(v).toLocaleString("en-US")})</span>`);
    const span = c.mode === "day" ? "od 00:00" : "24 h";
    box.innerHTML = `<span class="muted">${span}${i == null && m.end ? ` do ${fTime(m.end).slice(6)} UTC` : ""}:</span> longs <b>${fmtQty(lo)}</b>${i == null ? lvl(m.long_level) : ""} · shorts <b>${fmtQty(sh)}</b>${i == null ? lvl(m.short_level) : ""}`;
  },
  side(d) {
    try { this.sideInner(d); } catch (e) {
      console.error("side panels:", e);
      this.el.querySelector("#side").innerHTML = errorCard(e, () => this.refresh(), "Błąd panelu");
    }
  },
  sideInner(d) {
    const ov = d.overlay, b = ov.bias || {};
    const dir = b.dir || 0;
    this.el.querySelector("#bias-badge").innerHTML = `<span class="bias ${dir > 0 ? "long" : dir < 0 ? "short" : ""}">${dir > 0 ? "LONG BIAS" : dir < 0 ? "SHORT BIAS" : "NO BIAS"}</span>`;
    const ck = (ok) => `<span class="check ${ok ? "ok" : "no"}">${ok ? I.check : I.dash}</span>`;
    const want = dir >= 0 ? "long" : "short";
    const checks = (b.checks || []).map((c) => {
      const ok = dir === 0 ? (c.long || c.short) : c[want];
      const s = c.long ? "long" : c.short ? "short" : "flat";
      return `<div class="row">${ck(dir === 0 ? false : ok)}<span class="grow">${esc(c.name)}</span><span class="badge ${s === "long" ? "long" : s === "short" ? "short" : ""}">${s.toUpperCase()}</span></div>`;
    }).join("");
    const vals = b.ready ? `<div class="kv" style="margin-top:16px">
        <div><span class="label">Last</span><span class="v">${fPx(this.symbol, b.last)}</span></div>
        <div><span class="label">4H EMA50</span><span class="v">${fPx(this.symbol, b.ema4)}</span></div>
        <div><span class="label">Daily close</span><span class="v">${fPx(this.symbol, b.close_d)}</span></div>
        <div><span class="label">Daily EMA50</span><span class="v">${fPx(this.symbol, b.emad)}</span></div></div>` : "";
    const pos = d.positions.length
      ? d.positions.map((p) => `<div class="row">${vtag(p.variant, "", p.color)}${side(p.dir)}<span class="grow muted num">${fPx(this.symbol, p.entry)}</span><span class="right num ${cls(p.net_r)}" data-f="cp${p.id}" data-v="${p.net_r}">${fR(p.net_r)}</span></div>`).join("")
      : empty("No open position", `No paper position on ${short(this.symbol)}.`, true);
    // the same tags as inside the chart's bands (D-072); against the daily bias: dimmed
    const bias = dailyBias(ov);
    const tagRow = (dir, tf, state, px, extra = "", title = "") => {
      const against = bias !== 0 && dir !== bias;
      return `<div class="row poi-row${against ? " against" : ""}"${title ? ` title="${esc(title)}"` : ""}><div class="grow"><div class="ztag ${dir > 0 ? "long" : "short"}">${esc(zoneTag(dir, tf, state, against))}</div><div class="num muted px">${px}</div></div>${extra}</div>`;
    };
    const lastPx = d.bars.length ? d.bars[d.bars.length - 1][4] : null;
    // D-076: the same zone bands as the chart (filtered by the chart timeframe, merged, max 3
    // above / 3 below unless "wszystkie strefy"), nearest first; then the level POIs
    const gd = (g) => (lastPx == null ? 0 : g.low > lastPx ? g.low - lastPx : g.high < lastPx ? lastPx - g.high : 0);
    const groups = (this.htfPick?.shown || []).slice().sort((a, b2) => gd(a) - gd(b2));
    const gState = (g) => (g.zones.length > 1 ? `połączone ×${g.zones.length}` : g.zones[0].state === "testing" ? "testowana" : "świeża");
    const gRows = groups.map((g) => tagRow(g.dir, zoneTfText(g.zones), gState(g), `${fPx(this.symbol, g.low)} – ${fPx(this.symbol, g.high)}`, `<span class="right num muted">${lastPx ? (gd(g) === 0 ? "w strefie" : (g.low > lastPx ? "+" : MINUS) + ((100 * gd(g)) / lastPx).toFixed(1) + "%") : ""}</span>`));
    const lvRows = ov.pois.filter((p) => !p.kind.startsWith("zone_")).map((p) => tagRow(p.dir, poiTf(p.kind), p.state === "testing" ? "testowana" : "świeża", fPx(this.symbol, p.near)));
    const pois = gRows.length + lvRows.length ? [...gRows, ...lvRows].slice(0, 10).join("") : empty("No fresh POI", "Brak świeżych stref tego interwału.", true);
    const zf = this.allHtf ? `wszystkie interwały · <a href="#" id="zall">pokaż filtrowane</a>` : `filtr: ${esc(zoneFilterText(this.tf))} · <a href="#" id="zall">pokaż wszystkie</a>`;
    const hz = ((d.htf || {}).zones || []).filter((z) => z.status === "fresh");
    const dist = (z) => (lastPx == null ? 0 : z.low > lastPx ? z.low - lastPx : z.high < lastPx ? lastPx - z.high : 0);
    const hrows = hz.slice().sort((a, b2) => dist(a) - dist(b2)).slice(0, 8).map((z) => tagRow(z.dir, z.tf === "1d" ? "D" : "4H", "świeża", `${fPx(this.symbol, z.low)} – ${fPx(this.symbol, z.high)} · od ${fTime(z.created)}`, `<span class="right num muted">${lastPx ? (z.low > lastPx ? "+" : MINUS) + ((100 * dist(z)) / lastPx).toFixed(1) + "%" : ""}</span>`)).join("");
    const htfCard = `<div class="card"><div class="card-head"><h3>Strefy HTF (4H / D)</h3><span class="spacer muted" style="font-size:12px">świeże z ${Math.round((d.htf || {}).lookback_days || 150)} dni · najbliższe</span></div><div class="rows">${(d.htf || {}).error ? empty("", "Strefy HTF niedostępne.", true) : hrows || empty("", "Brak świeżych stref 4H / D.", true)}</div><p class="muted note" style="margin:8px 0 0">Tylko podgląd (D-058): bez limitu 168 h, do pierwszego dotknięcia. Reguły wariantów a–e ich nie używają.</p></div>`;
    let usedCard = "";
    if (this.used) {
      const uz = this.usedZones().slice().sort((a, b2) => b2.changed - a.changed);
      const days = Math.round(((d.readout || {}).zones_days) || 7);
      const rows = uz.slice(0, 12).map((z) => tagRow(z.dir, String(z.tf).toUpperCase(), z.status === "invalidated" ? "unieważniona" : "testowana", `${fPx(this.symbol, z.near)} – ${fPx(this.symbol, z.far)} · od ${fTime(z.created)} · ${z.reason === "broken" ? "przebita" : z.reason === "expired" ? "wygasła" : "test"} ${fTime(z.changed)}`, "", zoneWhy(z))).join("");
      usedCard = `<div class="card"><div class="card-head"><h3>Zużyte strefy</h3><span class="spacer muted" style="font-size:12px">${uz.length} z ostatnich ${days} dni · UTC</span></div><div class="rows">${rows || empty("", "Brak przetestowanych ani unieważnionych stref.", true)}</div>${uz.length > 12 ? `<div class="muted" style="font-size:12px;padding-top:8px">+${uz.length - 12} starszych: na wykresie lub <code>flowlevels zones</code></div>` : ""}</div>`;
    }
    const sv = (d.readout || {}).session_vp;
    const svpCard = sv ? `<div class="card"><div class="card-head"><h3>Profil sesji</h3><span class="spacer muted" style="font-size:12px">od ${fTime(sv.anchor * 1000)} UTC (NY open)</span></div><div class="kv">
        <div><span class="label">VAH</span><span class="v">${fPx(this.symbol, sv.vah)}</span></div>
        <div><span class="label">POC</span><span class="v">${fPx(this.symbol, sv.poc)}</span></div>
        <div><span class="label">VAL</span><span class="v">${fPx(this.symbol, sv.val)}</span></div>
        <div><span class="label">Kształt</span><span class="v">${sv.shape === "b" ? "b (POC w dolnej połowie)" : sv.shape === "P" ? "P (POC w górnej połowie)" : "D"}</span></div></div>
        <p class="muted note" style="margin:8px 0 0">Wariant g: shorty tylko nad POC przy profilu b, longi pod POC przy profilu P.</p></div>` : "";
    this.el.querySelector("#side").innerHTML = `
      <div class="card"><div class="card-head"><h3>Bias at the last close</h3></div><div class="rows">${checks || empty("Not enough data", "", true)}</div>${vals}</div>
      <div class="card"><div class="card-head"><h3>Open positions</h3><span class="spacer badge">${d.positions.length}</span></div><div class="rows">${pos}</div></div>
      <div class="card"><div class="card-head"><h3>Fresh POIs</h3><span class="spacer muted zfilter" style="font-size:12px">${zf}</span></div><div class="rows">${pois}</div></div>${svpCard}${htfCard}${usedCard}`;
    this.el.querySelector("#zall")?.addEventListener("click", (e) => { e.preventDefault(); this.el.querySelector("#allhtf")?.click(); });
    flash(this.el);
  },
  destroy() { clearInterval(this.tick); this.chart?.remove(); this.cvd?.remove(); this.mrg?.remove(); this.oiC?.remove(); this.rsiC?.remove(); this.chart = null; this.cvd = null; this.mrg = null; this.oiC = null; this.rsiC = null; this.cs = null;
    // overlay series / primitives belonged to the removed charts (D-072)
    this.vw = null; this.kz = null; this.ovSym = null; this.ov = null; this.oiS = null; this.rsiS = null; this.segO = null; this.segR = null; },
};

// ------------------------------------------------------------------ positions page
function rail(t) {
  const d = t.direction, r = t.r_unit, e = t.eff;
  const R = (x) => (x == null ? null : (d * (x - t.entry)) / r);
  const tp1 = R(t.tp1), tp2 = t.exit2 !== "trail" ? R(t.tp2) : null, cur = R(t.last_px);
  // D-076: the stop in force now (trail / break-even) when it is no longer the initial stop
  const eff = e && e.kind !== "initial" ? e.stop_r : null;
  const hi = Math.max(tp1 || 1, tp2 || 0, cur || 0, eff || 0) * 1.08, lo = Math.min(-1, cur || 0) * 1.04;
  const pct = (x) => (100 * (x - lo)) / (hi - lo);
  const mk = (x, col, lab, tip = "") => (x == null ? "" : `<span class="mk" style="left:${pct(x)}%;background:${col}"${tip ? ` title="${esc(tip)}"` : ""}><span>${lab}</span></span>`);
  const curCol = (cur || 0) >= 0 ? token("--green") : token("--red");
  const effTip = e ? `Stop teraz: ${e.name} ${fPx(t.symbol, e.stop_now)} (${sgn(e.stop_r, 2)}R od wejścia)` : "";
  return `<div class="rail">${mk(-1, token("--red"), "stop", eff != null ? "Stop początkowy" : "")}${mk(0, token("--text-2"), "entry")}${mk(tp1, token("--green"), t.tp1_hit ? "TP1 ✓" : "TP1")}${mk(tp2, token("--green"), "TP2")}${mk(eff, token("--amber"), e && e.kind === "be" ? "BE" : "trail", effTip)}
    ${cur == null ? "" : `<span class="now" style="left:${pct(cur)}%;background:${curCol}" title="now"></span>`}</div>`;
}

// D-076: "zabezpiecza +0.84R" when the stop in force locks a profit, else "ryzyko −0.50R"
// (net R of the whole trade, after costs, if that stop is hit now).
function lockText(e) {
  if (!e || e.locked_r == null) return "";
  return e.locked_r > 0 ? `zabezpiecza <b class="pos">${fR(e.locked_r)}</b>` : `ryzyko <b class="neg">${fR(e.locked_r)}</b>`;
}

function positionCard(t) {
  const sym = t.symbol, f = (x) => fPx(sym, x);
  const second = t.exit2 === "be" ? (t.tp2 != null ? f(t.tp2) : "time stop") + " · BE after TP1" : t.exit2 === "lvl" ? (t.tp2 != null ? f(t.tp2) : "stop/time") : "1.5 ATR trail";
  const e = t.eff;
  const effTip = e ? (e.kind === "trail" ? `Trail: najlepsza cena od TP1 ${f(e.best)} ${t.direction > 0 ? "−" : "+"} 1.5 × ATR(1h) ${f(e.trail_dist)} (ATR z chwili wejścia), liczony z zamkniętych świec 1m.` : e.kind === "be" ? "Po TP1 stop reszty na break-even (wejście + koszty)." : t.exit2 === "lvl" ? "Ten wariant trzyma stop początkowy do końca (bez BE i trailu)." : t.tp1_hit ? "Trail jeszcze za stopem początkowym." : "Do TP1 obowiązuje stop początkowy.") + " Wynik netto całej transakcji, gdyby stop zadziałał teraz." : "";
  return `<div class="card tile">
    <div class="tile-top"><div style="display:flex;flex-direction:column;gap:8px;min-width:0">
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><b style="font-size:16px">${short(sym)}</b>${side(t.direction)}${t.tp1_hit ? '<span class="badge win">TP1 HIT</span>' : ""}${t.detected_late ? '<span class="badge warn">LATE</span>' : ""}</div>
        <span class="muted num" style="font-size:12px">${fTime(t.entry_ts)} UTC · held ${fHeld(t.held_h)}</span></div>
      <div style="text-align:right;flex:none"><div class="label">If closed now</div><div class="kpi-value ${cls(t.net_r)}" data-f="p${t.id}" data-v="${t.net_r}">${fR(t.net_r)}</div><div class="kpi-sub num">${fBps(t.net_bps)}</div></div></div>
    ${rail(t)}
    <div class="kv">
      <div><span class="label">Entry</span><span class="v">${f(t.entry)}</span></div>
      <div><span class="label">Now</span><span class="v">${f(t.last_px)}</span></div>
      ${e ? `<div title="${esc(effTip)}"><span class="label">Stop (teraz)</span><span class="v ${e.locked_r > 0 ? "pos" : "neg"}">${f(e.stop_now)} <span class="muted" style="font-size:12px">${esc(e.name)}</span></span><span class="kpi-sub num">${lockText(e)}</span></div>` : ""}
      <div><span class="label">${e ? "Stop (początkowy)" : "Stop"}</span><span class="v neg">${f(t.stop)}</span></div>
      <div><span class="label">TP1 · ${t.tp1_r != null ? t.tp1_r.toFixed(2) + "R" : ""}</span><span class="v pos">${f(t.tp1)}</span></div>
      <div><span class="label">2nd half</span><span class="v">${second}</span></div>
    </div></div>`;
}

const PositionsPage = {
  async mount(el) {
    this.el = el;
    el.innerHTML = `<div class="page">${demoBanner()}<div class="page-head"><h1>Open positions</h1></div><div class="grid grid-2">${skel(220)}${skel(220)}</div></div>`;
    await this.refresh();
  },
  async refresh() {
    let d;
    try { d = await api("/api/positions"); } catch (e) {
      this.el.querySelector(".page").innerHTML = demoBanner() + errorCard(e, () => this.refresh());
      return;
    }
    const byV = new Map(d.variants.map((v) => [v.id, []]));
    for (const p of d.positions) (byV.get(p.variant) || byV.set(p.variant, []).get(p.variant)).push(p);
    const total = d.positions.reduce((a, p) => a + (p.net_r || 0), 0);
    let html = `${demoBanner()}<div class="page-head"><h1>Open positions</h1><span class="badge">${d.positions.length} open</span><span class="badge ${total > 0 ? "win" : total < 0 ? "loss" : ""}">${fR(total)} unrealized</span></div>`;
    if (!d.variants.length) html += `<div class="card">${empty("Engine not started", "Start flowlevels-paper to create the ledgers.")}</div>`;
    let cols = "";
    for (const v of d.variants) {
      const ps = byV.get(v.id) || [];
      const sum = ps.reduce((a, p) => a + (p.net_r || 0), 0);
      cols += `<section class="vcol"><div class="vhead">${vtag(v.id, v.key, v.color)}<span class="spacer" style="margin-left:auto"></span><span class="muted num" style="font-size:12px">${ps.length} open${ps.length ? " · " + fR(sum) : ""}</span></div>
        ${ps.length ? ps.map(positionCard).join("") : `<div class="card">${empty("", "No open position. Waiting for the next setup.", true)}</div>`}</section>`;
    }
    if (d.variants.length) html += `<div class="vcols">${cols}</div>`;
    this.el.querySelector(".page").innerHTML = html;
    flash(this.el);
  },
  destroy() {},
};

// ------------------------------------------------------------------ trades page + sheet
const TradesPage = {
  async mount(el, arg) {
    this.el = el;
    this.f = { variant: LS.get("tf_v", ""), symbol: LS.get("tf_s", ""), result: LS.get("tf_r", "") };
    const syms = S.summary?.symbols || [];
    const vs = S.summary?.variants || [];
    el.innerHTML = `<div class="page">${demoBanner()}
      <div class="page-head"><h1>Trades</h1>
        <select class="select" id="fv" aria-label="Variant"><option value="">All variants</option>${vs.map((v) => `<option value="${v.id}">${v.id} · ${esc(v.key)}</option>`).join("")}</select>
        <select class="select" id="fs" aria-label="Symbol"><option value="">All symbols</option>${syms.map((s) => `<option value="${s}">${short(s)}</option>`).join("")}</select>
        <div class="seg" id="fr">${[["", "All"], ["win", "Win"], ["loss", "Loss"], ["open", "Open"]].map(([k, l]) => `<button data-r="${k}">${l}</button>`).join("")}</div>
      </div><div class="card" id="list" style="padding:8px 16px">${skel(44)}<div style="height:8px"></div>${skel(44)}<div style="height:8px"></div>${skel(44)}</div></div>`;
    el.querySelector("#fv").value = this.f.variant;
    el.querySelector("#fs").value = this.f.symbol;
    const mark = () => el.querySelectorAll("#fr button").forEach((b) => b.classList.toggle("active", b.dataset.r === this.f.result));
    mark();
    el.querySelector("#fv").addEventListener("change", (e) => { this.f.variant = e.target.value; LS.set("tf_v", this.f.variant); this.refresh(); });
    el.querySelector("#fs").addEventListener("change", (e) => { this.f.symbol = e.target.value; LS.set("tf_s", this.f.symbol); this.refresh(); });
    el.querySelector("#fr").addEventListener("click", (e) => {
      const b = e.target.closest("[data-r]"); if (!b) return;
      this.f.result = b.dataset.r; LS.set("tf_r", this.f.result); mark(); this.refresh();
    });
    el.querySelector("#list").addEventListener("click", (e) => {
      const r = e.target.closest("[data-id]");
      if (r) location.hash = `#/trades/${r.dataset.id}`;
    });
    await this.refresh();
    if (arg) Sheet.open(arg);
  },
  async refresh() {
    const q = new URLSearchParams(this.f).toString();
    let d;
    try { d = await api(`/api/trades?${q}`); } catch (e) {
      this.el.querySelector("#list").innerHTML = errorCard(e, () => this.refresh());
      return;
    }
    const list = this.el.querySelector("#list");
    if (!d.trades.length) {
      const any = this.f.variant || this.f.symbol || this.f.result;
      list.innerHTML = any ? empty("No trades match these filters", "Clear a filter to see more.") : empty("No trades yet", "Waiting for the first setup. Entries appear here within about a minute.");
      return;
    }
    const shown = d.trades.slice(0, this.limit || 40);
    const rows = shown.map((t) => {
      const f = (x) => fPx(t.symbol, x);
      return `<tr class="click" data-id="${t.id}"><td class="num">${fTime(t.entry_ts)}</td><td>${vtag(t.variant, "", t.color)}</td><td><b>${short(t.symbol)}</b></td><td>${side(t.direction)}</td>
        <td class="muted">${t.trigger}${t.pattern && t.trigger === "T2" ? " · " + esc(t.pattern) : ""}</td><td class="r num">${f(t.entry)}</td><td class="r num">${f(t.stop)}</td><td class="r num">${f(t.tp1)}</td>
        <td class="text-2">${t.status === "open" ? (t.tp1_hit ? "TP1 hit, open" : "open") : exitLabel(t.exit_kind)}</td><td class="r num">${fHeld(t.held_h)}</td>
        <td class="r num ${cls(t.net_r)}" data-f="t${t.id}" data-v="${t.net_r}"><b>${fR(t.net_r)}</b></td><td class="r num muted">${fBps(t.net_bps)}</td><td>${resultBadge(t)}${t.detected_late ? ' <span class="badge warn">LATE</span>' : ""}</td></tr>`;
    }).join("");
    const cards = shown.map((t) => `<div class="tcard" data-id="${t.id}"><div class="tcard-top"><b>${short(t.symbol)}</b>${side(t.direction)}${vtag(t.variant, "", t.color)}<span class="tcard-r ${cls(t.net_r)}">${fR(t.net_r)}</span></div>
      <div class="tcard-sub"><span>${fTime(t.entry_ts)} UTC</span><span>${t.status === "open" ? (t.tp1_hit ? "TP1 hit, open" : "open") : exitLabel(t.exit_kind)}</span><span>${fHeld(t.held_h)}</span><span>${fBps(t.net_bps)}</span>${resultBadge(t)}${t.detected_late ? '<span class="badge warn">LATE</span>' : ""}</div></div>`).join("");
    list.innerHTML = `<div class="only-desktop table-wrap" style="padding-top:12px"><table><thead><tr><th>Entry (UTC)</th><th>Var.</th><th>Symbol</th><th>Side</th><th>Trigger</th><th class="r">Entry</th><th class="r">Stop</th><th class="r">TP1</th><th>Exit</th><th class="r">Held</th><th class="r">Net R</th><th class="r">Net bps</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="only-mobile" style="margin:0 -16px">${cards}</div>
      ${d.trades.length > shown.length ? `<div class="more"><button class="btn" id="more">Show ${Math.min(40, d.trades.length - shown.length)} more · ${d.trades.length - shown.length} hidden</button></div>` : ""}`;
    list.querySelector("#more")?.addEventListener("click", (e) => { e.stopPropagation(); this.limit = (this.limit || 40) + 40; this.refresh(); });
    flash(list);
  },
  destroy() { Sheet.close(true); },
};

const Sheet = {
  async open(id) {
    const sh = document.getElementById("sheet"), sc = document.getElementById("scrim");
    sh.hidden = false; sc.hidden = false;
    sh.innerHTML = `<div class="sheet-head"><div class="grab"></div><b>Trade #${esc(id)}</b><span class="spacer" style="margin-left:auto"></span><button class="icon-btn" id="sheet-close" aria-label="Close">${I.close}</button></div><div class="sheet-body">${skel(320)}${skel(120)}</div>`;
    requestAnimationFrame(() => { sh.classList.add("open"); sc.classList.add("open"); });
    const close = () => { location.hash = "#/trades"; };
    sh.querySelector("#sheet-close").onclick = close;
    sc.onclick = close;
    this.id = id;
    await this.render(id);
  },
  async render(id) {
    const sh = document.getElementById("sheet");
    let t;
    try { t = await api(`/api/trades/${id}`); } catch (e) {
      sh.querySelector(".sheet-body").innerHTML = errorCard(e, () => this.render(id));
      return;
    }
    if (this.id !== id) return;
    const f = (x) => fPx(t.symbol, x);
    const head = sh.querySelector(".sheet-head");
    head.innerHTML = `<div class="grab"></div><b style="font-size:16px">${short(t.symbol)}</b>${side(t.direction)}${vtag(t.variant, t.config, t.color)}${resultBadge(t)}<span style="margin-left:auto"></span><button class="icon-btn" id="sheet-close" aria-label="Close">${I.close}</button>`;
    head.querySelector("#sheet-close").onclick = () => { location.hash = "#/trades"; };
    const second = t.exit2 === "be" ? (t.tp2 != null ? f(t.tp2) : "24 h time stop") + " · stop → break-even after TP1"
      : t.exit2 === "lvl" ? (t.tp2 != null ? f(t.tp2) : "none → stop/time") : "1.5 × ATR trail";
    const reasons = t.reasons.map((r) => `<li><span class="check ${r.ok ? "ok" : "no"}">${r.ok ? I.check : I.dash}</span><span class="rule">${esc(r.rule)}</span><span class="txt num">${esc(r.text)}</span></li>`).join("");
    sh.querySelector(".sheet-body").innerHTML = `
      <div class="readout compact"><div class="rl"><b>${short(t.symbol)}/USDT · <span id="ttf-name">${t.chart?.tf || ""}</span></b><span class="muted">entry ${fTime(t.entry_ts, true)}</span>${fineOk(t.symbol) && t.chart ? `<span class="spacer" style="margin-left:auto"></span><div class="seg" id="ttf">${[...new Set([t.chart.tf, ...FINE_TFS])].map((x) => `<button data-t="${x}" class="${x === t.chart.tf ? "active" : ""}">${x}</button>`).join("")}</div>` : ""}</div></div>
      <div class="trade-chart"><div class="chart-el" id="tchart"></div></div>
      <div class="legend" style="padding-top:0;margin-top:-8px"><span><i class="box" style="border-color:${token("--amber")};background:${token("--amber")}"></i>${t.trigger === "P1M" ? "1m sweep → 1m structure shift → limit" : t.trigger === "SFP" ? "15m SFP → 5m structure shift" : t.trigger === "SFP2" ? "15m SFP (liquidity) → 15m structure shift" : (t.trigger === "T1" ? "sweep, close-back" : "touch, " + esc(t.pattern || "confirmation")) + " (30m)"}</span>${t.trigger === "P1M" ? `<span><i class="dash" style="border-color:${token("--session-vp")}"></i>sesja VAH / POC / VAL</span>` : ""}<span>${t.direction > 0 ? "▲" : "▼"} entry</span><span>● exits (x1 half, x2 rest)</span><span><i class="box" style="border-color:${token(t.direction > 0 ? "--zone-long-edge" : "--zone-short-edge")};background:${token(t.direction > 0 ? "--zone-long" : "--zone-short")}"></i>POI</span></div>
      <div class="card"><div class="kv">
        <div><span class="label">Net result</span><span class="v ${cls(t.net_r)}"><b>${fR(t.net_r)}</b></span></div>
        <div><span class="label">Net bps</span><span class="v ${cls(t.net_bps)}">${fBps(t.net_bps)}</span></div>
        <div><span class="label">Gross / cost</span><span class="v">${fR(t.gross_r)} / ${t.cost_r != null ? t.cost_r.toFixed(2) + "R" : "–"}</span></div>
        <div><span class="label">Entry</span><span class="v">${f(t.entry)}</span></div>
        <div><span class="label">Stop · 1R</span><span class="v">${f(t.stop)} · ${((t.r_unit / t.entry) * 1e4).toFixed(0)} bps</span></div>
        <div><span class="label">TP1 · ${t.tp1_r?.toFixed(2)}R</span><span class="v">${f(t.tp1)}</span></div>
        <div><span class="label">2nd half</span><span class="v">${second}</span></div>
        <div><span class="label">Exit 1</span><span class="v">${t.x1_px != null ? f(t.x1_px) + " · " + fTime(t.x1_ts) : "–"}</span></div>
        <div><span class="label">Exit 2</span><span class="v">${t.x2_px != null ? f(t.x2_px) + " · " + fTime(t.x2_ts) : "open"}</span></div>
        <div><span class="label">Exit</span><span class="v">${t.status === "open" ? "open" : exitLabel(t.exit_kind)}</span></div>
        <div><span class="label">Held</span><span class="v">${fHeld(t.held_h)}</span></div>
        <div><span class="label">MFE / MAE</span><span class="v">${t.mfe_r?.toFixed(2)}R / ${t.mae_r?.toFixed(2)}R</span></div>
        <div><span class="label">Maker entry</span><span class="v">${fR(t.net_r_maker)}</span></div>
        <div><span class="label">OKX 2 / 4 tick</span><span class="v">${fR(t.net_r_2tick)} / ${fR(t.net_r_4tick)}</span></div>
      </div></div>
      <div class="card"><div class="card-head"><h3>Why it was taken</h3><span class="spacer muted" style="font-size:12px">rules version ${esc(t.version)}</span></div><ul class="reasons">${reasons}</ul></div>
      <div class="muted" style="font-size:12px">Detected ${fTime(t.detected_ts, true)}${t.detected_late ? " (late: found after downtime from backfilled data)" : ""}. ${t.has_png ? `<a href="/api/trades/${t.id}/png" target="_blank" rel="noopener">Static chart (PNG)</a>` : ""}</div>`;
    this.chart(t);
    const seg = sh.querySelector("#ttf");
    if (seg) seg.addEventListener("click", async (e) => { // the same trade on 1m / 5m (BTC, D-068)
      const b = e.target.closest("[data-t]");
      if (!b || b.classList.contains("active")) return;
      const tf = b.dataset.t;
      seg.querySelectorAll("button").forEach((x) => x.classList.toggle("active", x === b));
      sh.querySelector("#ttf-name").textContent = tf;
      let c = t.chart;
      if (tf !== t.chart.tf) {
        try { c = { ...t.chart, tf, bars: (await api(`/api/trades/${t.id}/bars?tf=${tf}`)).bars }; } catch (err) {
          console.warn("trade bars:", err); return;
        }
      }
      if (this.id === id) this.chart(t, c);
    });
  },
  chart(t, cc = null) {
    const c = cc || t.chart;
    const el = document.getElementById("tchart");
    if (!c || !el) return;
    if (this.ch) this.ch.remove();
    const ch = baseChart(el);
    this.ch = ch;
    const bars = c.bars.map((b) => ({ time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] }));
    const s = candles(ch, t.symbol, t.entry);
    s.applyOptions({ priceLineVisible: false }); // a past trade: no "last price" line
    s.setData(bars);
    const e4 = emaSeries(ch, "4h"), ed = emaSeries(ch, "d");
    const ts = bars.map((b) => b.time);
    e4.setData(stepTo(c.ema4, ts[ts.length - 1]));
    ed.setData(stepTo(c.emad, ts[ts.length - 1]));
    const bands = new Bands();
    s.attachPrimitive(bands);
    const labels = new PaneLabels();
    s.attachPrimitive(labels);
    const items = [];
    const add = (price, name, color, style, prio = 3) => {
      priceLine(s, price, color, "", style, false, 1);
      items.push({ price, name, text: fPx(t.symbol, price), bg: color, fg: token("--bg"), prio });
    };
    add(t.entry, "entry", token("--text"), 0);
    add(t.stop, "stop", token("--red"), 0);
    add(t.tp1, "TP1", token("--green"), 0);
    if (t.tp2 != null && t.exit2 !== "trail") add(t.tp2, "TP2", token("--green"), 2);
    if (c.swing != null && t.trigger === "T1") add(c.swing, "15m swing", token("--muted"), 1, 1);
    if (t.trigger === "P1M") { // g: the swept 1m swing, the broken level and the session profile
      if (c.swing != null) add(c.swing, "1m swing", token("--muted"), 1, 1);
      for (const [k, name, st] of [["vah", "sesja VAH", 2], ["poc", "sesja POC", 0], ["val", "sesja VAL", 2]]) {
        if (c[k] == null) continue;
        priceLine(s, c[k], token("--session-vp"), "", st, false, 1);
        items.push({ price: c[k], name, text: fPx(t.symbol, c[k]), bg: token("--surface-3"), fg: token("--session-vp"), lc: token("--session-vp"), prio: 1, clamp: true });
      }
    }
    for (const [pts, name, col] of [[c.ema4, "4H EMA", "--ema4"], [c.emad, "D EMA", "--emad"]]) {
      const v = valueAt(pts, ts[ts.length - 1]);
      if (v != null) items.push({ price: v, name, text: fPx(t.symbol, v), bg: token(col), fg: token("--bg"), clamp: true, prio: 2 });
    }
    labels.set(items, el.clientWidth < 560);
    bands.set(c.pois.map((p) => ({ ...poiBand({ ...p, dir: t.direction, state: "fresh", from: c.a_ts - 6 * 1800, to: null }), label: "" })), ts);
    const step = TF_S[c.tf] || 1800;
    const snap = (ms) => Math.floor(ms / 1000 / step) * step;
    const snapS = (sec) => Math.floor(sec / step) * step;
    const d = t.direction;
    const mk = [
      { time: snapS(c.a_ts), position: d > 0 ? "belowBar" : "aboveBar", shape: "square", color: token("--amber"), text: "", size: 0.7 },
      { time: snapS(c.b_ts), position: d > 0 ? "belowBar" : "aboveBar", shape: "square", color: token("--amber"), text: "", size: 0.7 },
      { time: snap(t.entry_ts), position: d > 0 ? "belowBar" : "aboveBar", shape: d > 0 ? "arrowUp" : "arrowDown", color: d > 0 ? token("--green") : token("--red"), text: "", size: 1.3 },
    ];
    if (t.x1_ts) mk.push({ time: snap(t.x1_ts), position: d > 0 ? "aboveBar" : "belowBar", shape: "circle", color: t.x1_px != null && d * (t.x1_px - t.entry) > 0 ? token("--green") : token("--red"), text: "x1", size: 0.9 });
    if (t.x2_ts && t.x2_ts !== t.x1_ts) mk.push({ time: snap(t.x2_ts), position: d > 0 ? "aboveBar" : "belowBar", shape: "circle", color: d * (t.x2_px - t.entry) > 0 ? token("--green") : token("--red"), text: "x2", size: 0.9 });
    const uniq = new Map();
    for (const m of mk.sort((a, b) => a.time - b.time)) { const k = m.time + m.shape + m.position; if (!uniq.has(k)) uniq.set(k, m); }
    s.setMarkers([...uniq.values()]);
    // zoom to the trade: 50 bars before the touch to 20 bars after the exit (or the last bar)
    const endT = t.x2_ts ? snap(t.x2_ts) : ts[ts.length - 1];
    const i0 = Math.max(0, ts.findIndex((x) => x >= snapS(c.a_ts)) - 50);
    let i1 = ts.findIndex((x) => x >= endT);
    i1 = i1 < 0 ? ts.length - 1 : Math.min(ts.length - 1, i1 + 20);
    const to = Math.max(i1, i0 + 60), W = el.clientWidth - 70, px = labels.maxWidth() + 10;
    ch.timeScale().setVisibleLogicalRange({ from: i0, to: to + Math.ceil((px * (to - i0)) / Math.max(W - px, 80)) });
  },
  close(silent) {
    const sh = document.getElementById("sheet"), sc = document.getElementById("scrim");
    if (this.ch) { this.ch.remove(); this.ch = null; }
    this.id = null;
    sh.classList.remove("open"); sc.classList.remove("open");
    setTimeout(() => { if (!sh.classList.contains("open")) { sh.hidden = true; sc.hidden = true; sh.innerHTML = ""; } }, silent ? 0 : 230);
  },
};

// ------------------------------------------------------------------ performance page
// D-076: shadow exit comparison E0-E7 per variant (research only, shadow database). N = closed
// simulated exits; open ones are counted apart and left out of every statistic.
function exitCard(ex) {
  const note = `<p class="muted note" style="margin:0 0 12px">Symulacja wyjść, nie zmienia reguł; ocena przy przeglądzie po 30 transakcjach. To samo wejście, stop i TP1, te same koszty; w obrębie świecy 1m najpierw stop. E0 = faktyczne wyjście wariantu.</p>`;
  if (!ex || ex.error || !ex.variants) {
    return `<div class="card"><div class="card-head"><h3>Porównanie wyjść (shadow)</h3></div>${note}${empty("", ex && ex.error ? "Tabela exit_shadow jeszcze nie istnieje (restart flowlevels-shadow)." : "Brak danych.", true)}</div>`;
  }
  const f2 = (x) => (x == null ? "–" : sgn(x, 2));
  const tables = ex.variants.map((v) => {
    const ms = v.methods, n0 = ms.E0.n, op = ms.E0.open;
    if (!n0 && !op) return `<div class="exit-var"><div class="card-head">${vtag(v.variant, v.key, v.color)}<span class="spacer"></span><span class="exit-n">N = 0</span></div><p class="muted" style="margin:0">Brak transakcji w tym ledgerze.</p></div>`;
    const ok = Object.entries(ms).filter(([, x]) => x.n && x.mean_r != null);
    const best = ok.length ? ok.reduce((a, b) => (b[1].mean_r > a[1].mean_r ? b : a))[0] : null;
    const rows = Object.entries(ms).map(([k, x]) => {
      const tag = k === "E0" ? " · faktyczne" : k === v.own ? " · = E0" : "";
      return `<tr${k === "E0" ? ' class="strong"' : ""} title="${esc(ex.names[k] || k)}"><td><b>${k}</b><span class="muted">${tag}</span>${k === best ? ' <span class="badge win" title="najwyższy średni R">max</span>' : ""}</td>
        <td class="r num">${x.n}${x.open ? `<span class="muted"> +${x.open}</span>` : ""}</td><td class="r num">${fPct(x.win_rate)}</td>
        <td class="r num ${cls(x.mean_r)}">${f2(x.mean_r)}</td><td class="r num ${cls(x.median_r)}">${f2(x.median_r)}</td>
        <td class="r num ${cls(x.n ? x.total_r : null)}">${x.n ? f2(x.total_r) : "–"}</td><td class="r num">${x.n ? (x.max_dd_r ? MINUS + x.max_dd_r.toFixed(2) : "0.00") : "–"}</td></tr>`;
    }).join("");
    return `<div class="exit-var"><div class="card-head" style="margin-bottom:6px">${vtag(v.variant, v.key, v.color)}<span class="spacer"></span><span class="exit-n" title="zamknięte transakcje wariantu (E0)">N = ${n0}${op ? ` <span class="muted">+${op} otw.</span>` : ""}</span></div>
      <div class="table-wrap"><table class="exit-t"><thead><tr><th>Metoda</th><th class="r">N</th><th class="r">Traf.</th><th class="r">Śr. R</th><th class="r">Med. R</th><th class="r">Suma R</th><th class="r">Max DD</th></tr></thead><tbody>${rows}</tbody></table></div></div>`;
  }).join("");
  const legend = Object.entries(ex.names).map(([k, t]) => `<span><b>${k}</b> ${esc(t)}</span>`).join("");
  return `<div class="card"><div class="card-head"><h3>Porównanie wyjść (shadow)</h3><span class="spacer muted" style="font-size:12px">${ex.updated_ts ? "przeliczone " + fTime(ex.updated_ts) + " UTC" : ""}</span></div>${note}
    <div class="exit-legend muted">${legend}</div><div class="grid grid-2 exit-grid">${tables}</div></div>`;
}

const PerformancePage = {
  async mount(el) {
    this.el = el;
    el.innerHTML = `<div class="page">${demoBanner()}<div class="page-head"><h1>Performance</h1></div><div class="grid grid-4">${skel(230)}${skel(230)}${skel(230)}${skel(230)}</div>${skel(320)}</div>`;
    await this.refresh();
  },
  async refresh() {
    let d, ex = null;
    try { [d, ex] = await Promise.all([api("/api/performance"), api("/api/exits").catch(() => null)]); } catch (e) {
      this.el.querySelector(".page").innerHTML = demoBanner() + errorCard(e, () => this.refresh());
      return;
    }
    const th = S.summary?.thresholds || { freeze: 30, decision: 50, ci_lower_min_r: -0.1, ci_min: 10 };
    const L = d.ledgers;
    if (!L.length) {
      this.el.querySelector(".page").innerHTML = demoBanner() + `<div class="card">${empty("No ledgers yet", "Start the paper engine to create one ledger per variant.")}</div>`;
      return;
    }
    const tiles = L.map((x) => {
      const s = x.stats, n = s.n_closed;
      const pct = Math.min(100, (100 * n) / th.decision);
      const ciCls = n < th.decision ? "text-2" : s.ci && s.ci.lo > th.ci_lower_min_r ? "pos" : "neg";
      const ci = s.ci ? `90% CI <b class="num ${ciCls}">[${sgn(s.ci.lo, 2)}, ${sgn(s.ci.hi, 2)}]R</b>` : `90% CI from ${th.ci_min} closed trades`;
      const status = n < th.freeze ? `<span class="badge">FROZEN ${n}/${th.freeze}</span>` : s.progress.decision_rule_met ? `<span class="badge win">RULE MET</span>` : n >= th.decision ? `<span class="badge loss">RULE NOT MET</span>` : `<span class="badge info">REVIEW OK</span>`;
      return `<div class="card tile">
        <div class="tile-top"><div style="display:flex;flex-direction:column;gap:6px;min-width:0">${vtag(x.variant, x.key, x.color)}<span class="muted" style="font-size:11px">version ${esc(x.version)} · since ${fTime(x.paper_start)}</span></div>${status}</div>
        <div class="tile-top" style="align-items:flex-end"><div><div class="label">Cumulative</div><div class="kpi-value ${cls(s.sum_r)}" data-f="cum${x.variant}" data-v="${s.sum_r}">${fR(s.sum_r)}</div></div>${sparkline(s.equity, x.color)}</div>
        <div class="mini">
          <div><div class="label">Trades</div><div class="v">${n}${s.n_open ? `<span class="muted" style="font-weight:500"> +${s.n_open}</span>` : ""}</div></div>
          <div><div class="label">Win</div><div class="v">${fPct(s.win_rate)}</div></div>
          <div><div class="label">Exp</div><div class="v ${cls(s.exp_r)}">${fR(s.exp_r)}</div></div>
          <div><div class="label">Max DD</div><div class="v">${s.max_dd_r ? s.max_dd_r.toFixed(1) + "R" : "–"}</div></div>
        </div>
        <div><div class="progress"><div class="fill" style="width:${pct}%"></div><div class="tick" style="left:${(100 * th.freeze) / th.decision}%"></div></div>
          <div class="progress-legend"><span>${n} / ${th.decision} closed</span><span class="at" style="left:${(100 * th.freeze) / th.decision}%">${th.freeze}</span><span class="end">${th.decision}</span></div></div>
        <div class="kpi-sub">${ci}${s.exp_bps != null ? ` · ${fBps(s.exp_bps)}` : ""}</div></div>`;
    }).join("");
    const cmp = L.map((x) => {
      const s = x.stats, b = x.backtest || {};
      const diff = s.exp_r != null && b.exp_r != null ? s.exp_r - b.exp_r : null;
      return `<tr><td>${vtag(x.variant, x.key, x.color)}</td><td class="r num">${s.n_closed}</td><td class="r num ${cls(s.exp_r)}">${fR(s.exp_r, 3)}</td><td class="r num">${fBps(s.exp_bps)}</td><td class="r num">${fPct(s.win_rate)}</td>
        <td class="r num muted">${b.n ?? "–"}</td><td class="r num ${cls(b.exp_r)}">${fR(b.exp_r, 3)}</td><td class="r num">${fBps(b.exp_bps)}</td><td class="r num">${fPct(b.win_rate)}</td><td class="r num ${cls(diff)}">${fR(diff, 3)}</td></tr>`;
    }).join("");
    const weeks = d.weeks.slice(0, 12);
    const wk = weeks.length ? weeks.map((w) => `<tr><td class="num">${w}</td>${L.map((x) => {
      const r = x.stats.weekly.find((y) => y.week === w);
      return r ? `<td class="r num"><span class="muted">${r.n} ·</span> <span class="${cls(r.sum_r)}">${fR(r.sum_r)}</span></td>` : `<td class="r muted">–</td>`;
    }).join("")}</tr>`).join("") : "";
    const anyEq = L.some((x) => x.stats.equity.length);
    this.el.querySelector(".page").innerHTML = `${demoBanner()}<div class="page-head"><h1>Performance</h1><span class="muted" style="font-size:12px">net of OKX default costs · R and bps</span></div>
      <div class="grid grid-4">${tiles}</div>
      <div class="card"><div class="card-head"><h3>Equity (cumulative net R, closed trades)</h3><span class="spacer"></span><div class="chips">${L.map((x) => vtag(x.variant, "", x.color)).join("")}</div></div>
        ${anyEq ? `<div class="trade-chart" style="height:300px"><div class="chart-el" id="eq"></div></div>` : empty("No closed trades yet", "The equity curves start with the first closed trade.")}</div>
      <div class="grid grid-2">
        <div class="card"><div class="card-head"><h3>Paper vs backtest expectation</h3><span class="spacer muted" style="font-size:12px">backtest = A+B in-sample</span></div>
          <div class="table-wrap"><table><thead><tr><th>Variant</th><th class="r">N</th><th class="r">Exp</th><th class="r">bps</th><th class="r">Win</th><th class="r">BT N</th><th class="r">BT exp</th><th class="r">BT bps</th><th class="r">BT win</th><th class="r">Δ exp</th></tr></thead><tbody>${cmp}</tbody></table></div></div>
        <div class="card"><div class="card-head"><h3>Weekly (entry week, UTC)</h3></div>
          ${wk ? `<div class="table-wrap"><table><thead><tr><th>Week</th>${L.map((x) => `<th class="r">${esc(x.variant)}</th>`).join("")}</tr></thead><tbody>${wk}</tbody></table></div>` : empty("No closed trades yet", "Weekly rows appear after the first exit.", true)}</div>
      </div>
      ${exitCard(ex)}
      <div class="card"><div class="card-head"><h3>Decision rules (fixed before the first paper trade)</h3></div>
        <div class="rows">
          <div class="row"><span class="badge">1</span><span class="grow text-2">No rule changes before a variant has ≥ ${th.freeze} closed trades; weekly reviews are for bugs and visual checks only.</span></div>
          <div class="row"><span class="badge">2</span><span class="grow text-2">Real money is only considered after ≥ ${th.decision} closed trades with positive net expectancy and a 90% CI lower bound above ${sgn(th.ci_lower_min_r, 1)}R, and only by the owner's explicit decision.</span></div>
        </div></div>`;
    if (anyEq) this.equity(L);
    flash(this.el);
  },
  equity(L) {
    if (this.ch) this.ch.remove();
    const el = this.el.querySelector("#eq");
    const ch = baseChart(el, { timeScale: { timeVisible: false }, chart: { rightPriceScale: { borderColor: token("--border"), scaleMargins: { top: 0.15, bottom: 0.15 } } } });
    this.ch = ch;
    for (const x of L) {
      if (!x.stats.equity.length) continue;
      const pts = [];
      let lastT = 0;
      for (const [t, v] of x.stats.equity) { const tt = t <= lastT ? lastT + 1 : t; pts.push({ time: tt, value: v }); lastT = tt; }
      const s = ch.addLineSeries({ color: x.color, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, title: x.variant, crosshairMarkerRadius: 4, priceFormat: { type: "custom", formatter: (v) => fR(v) } });
      s.setData(pts);
      s.createPriceLine({ price: 0, color: token("--border-strong"), lineWidth: 1, lineStyle: 2, axisLabelVisible: false });
    }
    ch.timeScale().fitContent();
  },
  destroy() { this.ch?.remove(); this.ch = null; },
};

// ------------------------------------------------------------------ health page
// Independent cross-check (flowlevels.paper.verify): engine values vs a separate implementation.
const CHECK_COLS = [
  ["candles_vs_rest", "Candles vs REST"], ["bars", "Bars"], ["ema50_4h", "4H EMA50"], ["ema50_1d", "D EMA50"],
  ["tpo_now", "TPO now"], ["tpo_history", "TPO history"], ["zones_now", "Zones now"],
  ["zones_history", "Zone history"], ["bias", "Bias"],
];
function verifyCard(v) {
  v = v || {};
  const r = v.result;
  const badge = r == null ? `<span class="badge pending">${v.running ? "RUNNING" : "PENDING"}</span>`
    : r.ok === true ? '<span class="badge win">PASS</span>' : r.ok === false ? '<span class="badge loss">FAIL</span>' : '<span class="badge">NO DATA</span>';
  const cell = (c) => {
    if (!c) return '<td class="c muted">–</td>';
    const tip = `n=${c.n} · max rel. diff ${c.max_rel.toExponential(1)}${c.detail ? " · " + c.detail : ""}`;
    if (c.ok == null) return `<td class="c muted" title="${esc(tip)}">–</td>`;
    return `<td class="c" title="${esc(tip)}"><span class="check ${c.ok ? "ok" : "bad"}">${c.ok ? I.check : I.close}</span></td>`;
  };
  const rows = r ? r.symbols.map((x) => {
    const by = Object.fromEntries((x.checks || []).map((c) => [c.name, c]));
    return `<tr><td><b>${short(x.symbol)}</b></td>${CHECK_COLS.map(([k]) => cell(by[k])).join("")}</tr>`;
  }).join("") : "";
  const fails = r ? r.symbols.flatMap((x) => [
    ...(x.note ? [`<b>${short(x.symbol)}</b> ${esc(x.note)}`] : []),
    ...(x.checks || []).filter((c) => c.ok === false).map((c) => `<b>${short(x.symbol)}</b> ${esc(c.name)}: ${esc(c.detail)}`),
  ]) : [];
  const mx = r ? Math.max(0, ...r.symbols.flatMap((x) => (x.checks || []).map((c) => c.max_rel))) : null;
  const ago = r ? fAgo((Date.now() - r.ts) / 1000) + " ago" : "–";
  return `<div class="card" id="verify"><div class="card-head"><h3>Independent cross-check</h3>${badge}<span class="spacer muted" style="font-size:12px">${r ? ago : ""}</span><button class="btn small" id="verify-run"${v.running ? " disabled" : ""}>Run now</button></div>
    <p class="muted note">Bars, 4H/daily EMA50, prior-day/week TPO levels, the H1/M30 zones (creation, bounds, first test, break, expiry) and the bias are recomputed from the stored candles by a separate implementation (not the strategy code) and compared with what the engine computed and this dashboard shows; the newest stored candles are compared with Binance REST. Runs every ${v.every_min || 15} min; CLI: <code>flowlevels verify</code>, zone list: <code>flowlevels zones</code>.</p>
    ${r ? `<div class="table-wrap"><table class="verify"><thead><tr><th>Symbol</th>${CHECK_COLS.map(([, n]) => `<th class="c">${n}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></div>
    <div class="kv" style="margin-top:12px"><div><span class="label">Last run (UTC)</span><span class="v">${fTime(r.ts)}</span></div>
      <div><span class="label">Max rel. difference</span><span class="v num">${mx.toExponential(1)}</span></div>
      <div><span class="label">Tolerance</span><span class="v num">${r.rel_tol.toExponential(0)}</span></div>
      <div><span class="label">REST check</span><span class="v">${r.rest ? "on" : "off (demo)"}</span></div></div>
    ${fails.length ? `<div class="rows" style="margin-top:12px">${fails.map((x) => `<div class="row"><span class="badge loss">FAIL</span><span class="grow text-2" style="font-size:13px">${x}</span></div>`).join("")}</div>` : ""}`
    : empty("First check pending", "The first run starts about a minute after the dashboard starts.", true)}</div>`;
}
const HealthPage = {
  async mount(el) {
    this.el = el;
    el.innerHTML = `<div class="page">${demoBanner()}<div class="page-head"><h1>Health</h1></div><div class="grid grid-3">${skel(160)}${skel(160)}${skel(160)}</div>${skel(300)}</div>`;
    await this.refresh();
  },
  async refresh() {
    let d;
    try { d = await api("/api/health"); } catch (e) {
      this.el.querySelector(".page").innerHTML = demoBanner() + errorCard(e, () => this.refresh());
      return;
    }
    const e = d.engine || {};
    const st = e.status || "unknown";
    const dot = st === "running" ? "ok" : st === "demo" ? "warn" : st === "unknown" ? "" : "bad";
    const stallS = (d.stall_minutes || 5) * 60;
    const lagCls = (x) => (x == null ? "muted" : x <= 90 ? "pos" : x <= stallS ? "warn" : "neg");
    const sym = d.symbols.length ? d.symbols.map((x) => {
      const b = x.bias || {};
      const bias = b.dir > 0 ? '<span class="badge long">LONG</span>' : b.dir < 0 ? '<span class="badge short">SHORT</span>' : '<span class="badge">NONE</span>';
      return `<tr><td><b>${short(x.symbol)}</b></td><td class="num">${fTime(x.last_minute_ts)}</td><td class="r num ${lagCls(x.lag_s)}" data-f="lag${x.symbol}" data-v="${x.lag_s}">${fAgo(x.lag_s)}</td><td class="r num muted">${x.compute_ms != null ? Math.round(x.compute_ms) + " ms" : "–"}</td><td>${bias}</td><td class="num muted">${fTime(x.updated_ts)}</td></tr>`;
    }).join("") : "";
    const nt = d.notifications || {};
    const ev = d.events.length ? d.events.map((x) => `<div class="row"><span class="badge ${x.level === "error" ? "loss" : x.level === "warning" ? "warn" : ""}">${x.level.toUpperCase()}</span><span class="num muted" style="font-size:12px;white-space:nowrap">${fTime(x.ts)}</span><span class="grow text-2" style="font-size:13px;overflow:hidden;text-overflow:ellipsis">${x.symbol ? `<b>${short(x.symbol)}</b> ` : ""}${esc(x.kind)}: ${esc(x.message)}</span></div>`).join("") : empty("No events", "", true);
    const disk = d.disk || {};
    const vers = (d.versions || []).map((v) => `<div class="row" style="padding:8px 0"><div class="grow" style="display:flex;flex-direction:column;gap:2px">${vtag(v.id, v.key, v.color)}<span class="muted num" style="font-size:12px">paper start ${fTime(v.paper_start, true)}</span></div><span class="mono muted">${esc(v.version)}</span></div>`).join("");
    this.el.querySelector(".page").innerHTML = `${demoBanner()}<div class="page-head"><h1>Health</h1></div>
      <div class="grid grid-3">
        <div class="card"><div class="card-head"><span class="dot ${dot}"></span><h3>Engine ${esc(st)}</h3></div>
          <div class="kv"><div><span class="label">Heartbeat</span><span class="v">${e.heartbeat_age_s != null ? fAgo(e.heartbeat_age_s) + " ago" : "–"}</span></div>
            <div><span class="label">Up since</span><span class="v">${fTime(e.started)}</span></div>
            <div><span class="label">Loops</span><span class="v">${e.loops ?? "–"}</span></div>
            <div><span class="label">Commit</span><span class="v mono">${esc((e.commit || "–").slice(0, 12))}</span></div>
            <div><span class="label">Config</span><span class="v mono">${esc((e.config || "–").slice(0, 12))}</span></div>
            <div><span class="label">Telegram</span><span class="v ${e.telegram ? "pos" : "warn"}">${e.telegram ? "enabled" : "not set"}</span></div></div></div>
        <div class="card"><div class="card-head"><h3>Disk</h3><span class="spacer num ${disk.pct > disk.limit_pct ? "neg" : "muted"}">${disk.pct?.toFixed(1)}%</span></div>
          <div class="progress"><div class="fill" style="width:${Math.min(100, disk.pct || 0)}%;background:${disk.pct > disk.limit_pct ? token("--red") : token("--accent")}"></div><div class="tick" style="left:${disk.limit_pct}%;background:${token("--amber")}"></div></div>
          <div class="progress-legend"><span>${disk.free_gb?.toFixed(1)} GB free of ${disk.total_gb?.toFixed(0)} GB</span><span class="warn end">alert at ${disk.limit_pct}%</span></div></div>
        <div class="card"><div class="card-head"><h3>Notifications</h3></div>
          <div class="kv"><div><span class="label">Sent</span><span class="v ${nt.sent ? "pos" : ""}">${nt.sent || 0}</span></div><div><span class="label">Pending</span><span class="v ${nt.pending ? "warn" : ""}">${nt.pending || 0}</span></div>
            <div><span class="label">Failed</span><span class="v ${nt.failed ? "neg" : ""}">${nt.failed || 0}</span></div><div><span class="label">Not sent (no token)</span><span class="v muted">${nt.disabled || 0}</span></div>
            <div><span class="label">Last sent</span><span class="v">${fTime(d.last_sent_ms)}</span></div></div></div>
      </div>
      ${verifyCard(d.verify)}
      <div class="split">
        <div class="card"><div class="card-head"><h3>Data feed (Binance USD-M 1m klines)</h3><span class="spacer muted" style="font-size:12px">stall alert after ${d.stall_minutes} min</span></div>
          ${sym ? `<div class="table-wrap"><table><thead><tr><th>Symbol</th><th>Last closed (UTC)</th><th class="r">Lag</th><th class="r">Compute</th><th>Bias</th><th>Updated</th></tr></thead><tbody>${sym}</tbody></table></div>` : empty("No data yet", "The engine has not written any symbol state.")}</div>
        <div class="card"><div class="card-head"><h3>Rule versions</h3></div><div class="rows">${vers || empty("No versions", "", true)}</div></div>
      </div>
      <div class="card"><div class="card-head"><h3>Recent events</h3></div><div class="rows">${ev}</div></div>`;
    flash(this.el);
    const btn = this.el.querySelector("#verify-run");
    if (btn) btn.onclick = async () => {
      btn.disabled = true; btn.textContent = "Running…";
      try { await fetch("/api/verify/run", { method: "POST" }); } finally { this.refresh(); }
    };
  },
  destroy() {},
};

// ------------------------------------------------------------------ Profesor calls vs variants (D-057)
const HIS = { stop: "SL", target: "TP", open: "otwarty", "not filled": "bez wejścia", invalid: "błędne poziomy" };
const ComparePage = {
  async mount(el) {
    this.el = el;
    this.v = LS.get("cmp_v", "e");
    el.innerHTML = `<div class="page"><div class="page-head"><h1>Porównanie</h1></div>${skel(120)}${skel(320)}</div>`;
    await this.refresh();
  },
  async refresh() {
    let d;
    try { d = await api("/api/compare"); } catch (e) {
      this.el.querySelector(".page").innerHTML = errorCard(e, () => this.refresh());
      return;
    }
    const V = d.variants;
    if (!V.some((x) => x.id === this.v) && V.length) this.v = V[V.length - 1].id;
    const head = `<div class="page-head"><h1>Porównanie</h1><span class="muted" style="font-size:12px">calle Profesora (wpisane ręcznie) vs sygnały wariantów · czasy UTC</span></div>`;
    const tiles = V.map((x) => `<div class="card tile"><div class="tile-top">${vtag(x.label || x.id, "", x.color)}</div>
      <div><div class="label">Zgodność z callami</div><div class="kpi-value">${x.rate == null ? "–" : fPct(x.rate)}</div></div>
      <div class="kpi-sub">${x.matched} / ${x.total} calli · ${(d.unmatched[x.id] || []).length} naszych sygnałów bez calla</div></div>`).join("");
    const pct = (x) => (x == null ? "–" : fPct(x));
    const trows = (d.table || []).map((r) => r.inactive
      ? `<tr><td>${vtag(r.label || r.id, "", r.color)}</td><td colspan="7" class="muted">jeszcze nie działa (silnik nie uruchomiony ponownie)</td></tr>`
      : `<tr><td>${vtag(r.label || r.id, "", r.color)}</td><td class="r num">${r.match ? `${r.match.matched}/${r.match.total} (${pct(r.match.rate)})` : "–"}</td><td class="r num">${r.trades} <span class="muted">(${r.closed} zamkn.)</span></td>
        <td class="r num">${pct(r.win)}</td><td class="r num">${pct(r.be)}</td><td class="r num ${cls(r.mean_r)}">${fR(r.mean_r)}</td><td class="r num">${r.cost_r == null ? "–" : r.cost_r.toFixed(2) + "R"}</td>
        <td class="r num">${r.id === "g" ? (r.fill ? `${r.fill.filled}/${r.fill.placed} (${pct(r.fill.rate)})` : "–") : '<span class="muted">rynek</span>'}</td></tr>`).join("");
    const table = trows ? `<div class="card"><div class="card-head"><h3>Warianty Profesora obok siebie</h3><span class="spacer muted" style="font-size:12px">zamknięte transakcje, netto po kosztach</span></div>
      <div class="table-wrap"><table><thead><tr><th>Wariant</th><th class="r">Zgodność z callami</th><th class="r">Transakcje</th><th class="r">Trafność</th><th class="r">Udział BE</th><th class="r">Śr. R netto</th><th class="r">Koszt / transakcję</th><th class="r">Wypełnienie limitów</th></tr></thead><tbody>${trows}</tbody></table></div></div>` : "";
    const rule = `<div class="muted" style="font-size:12px">Dopasowanie: ten sam symbol i kierunek, nasz sygnał w ±6 h od calla, nasze wejście lub ekstremum sweepu w strefie calla ± 0,25 × ATR(1h). Wynik calla: odtworzony na świecach 1m (brutto, bez kosztów); nasz wynik netto po kosztach.</div>`;
    if (!d.calls.length) {
      this.el.querySelector(".page").innerHTML = `${head}<div class="grid grid-4">${tiles}</div>${table}
        <div class="card">${empty("Brak zapisanych calli", "Dodaj call: flowlevels calls add --ts 2026-11-27T15:07 --symbol BTC --side short --zone 97000-97400 --note \"...\"")}</div>${rule}`;
      return;
    }
    const his = (c) => (c.his ? `${HIS[c.his.status] || esc(c.his.status)}${c.his.r != null ? ` <b class="${cls(c.his.r)}">${fR(c.his.r)}</b>` : ""}` : `<span class="muted">–</span>`);
    const ours = (t) => (t ? `<span class="badge win" title="trade #${t.id}">✓</span> <span class="${cls(t.net_r)}">${t.status === "open" ? "otwarty" : fR(t.net_r)}</span>` : `<span class="muted">–</span>`);
    const rows = d.calls.slice().reverse().map((c) => {
      const f = (x) => fPx(c.symbol, x);
      const plan = c.kind === "plan" ? ' <span class="badge plan" title="Plan: strefa ogłoszona, zanim cena tam doszła (dopasowanie: nasze wejście do 48 h po planie; nie liczy się do zgodności)">plan</span>' : "";
      const ovl = c.overlap ? `<div class="ovl ${c.overlap.counterpart ? "" : "none"}" title="Jego strefa vs nasze strefy / poziomy w chwili calla (świece sprzed calla)">${esc(c.overlap.badge)}</div>` : "";
      return `<tr class="click call-row" data-cid="${c.id}" aria-expanded="false" title="Rozwiń kartę calla"><td class="num"><span class="caret">▸</span> ${fTime(c.ts_utc)}${plan}</td><td><b>${short(c.symbol)}</b></td><td>${side(c.side === "long" ? 1 : -1)}</td>
        <td class="num">${f(c.zone_low)} – ${f(c.zone_high)}${ovl}</td><td class="r num">${f(c.entry)}</td><td class="r num">${f(c.sl)}</td><td class="r num">${f(c.tp)}</td><td>${his(c)}</td>
        ${V.map((x) => `<td class="r num">${ours(c.match[x.id])}</td>`).join("")}<td class="text-2">${esc(c.note || "")}${c.source ? ` <span class="muted">· ${esc(c.source)}</span>` : ""}</td></tr>
        <tr class="call-card" data-for="${c.id}" hidden><td colspan="${9 + V.length}"><div class="call-body"></div></td></tr>`;
    }).join("");
    const pairs = d.calls.filter((c) => c.match[this.v] && c.kind !== "plan").map((c) => {
      const t = c.match[this.v];
      return `<tr><td class="num">${fTime(c.ts_utc)}</td><td><b>${short(c.symbol)}</b></td><td>${side(t.direction)}</td><td>${his(c)}</td>
        <td class="num">${fTime(t.entry_ts)}</td><td class="r num">${fPx(c.symbol, t.entry)}</td><td class="r num ${cls(t.net_r)}"><b>${t.status === "open" ? "otwarty" : fR(t.net_r)}</b></td></tr>`;
    }).join("");
    const um = (d.unmatched[this.v] || []).slice().reverse().map((t) => `<tr class="click" data-id="${t.id}"><td class="num">${fTime(t.entry_ts)}</td><td><b>${short(t.symbol)}</b></td><td>${side(t.direction)}</td>
      <td class="r num">${fPx(t.symbol, t.entry)}</td><td class="text-2">${t.status === "open" ? "otwarty" : exitLabel(t.exit_kind)}</td><td class="r num ${cls(t.net_r)}">${t.status === "open" ? "–" : fR(t.net_r)}</td></tr>`).join("");
    const sel = `<select class="select" id="cv" aria-label="Wariant">${V.map((x) => `<option value="${x.id}">${esc(x.label)}</option>`).join("")}</select>`;
    this.destroy();
    this.el.querySelector(".page").innerHTML = `${head}<div class="grid grid-4">${tiles}</div>${table}
      <div class="card"><div class="card-head"><h3>Calle (${d.calls.length})</h3><span class="spacer muted" style="font-size:12px">kliknij wiersz: karta calla i wykres 1m</span></div>
        <div class="table-wrap"><table><thead><tr><th>Call (UTC)</th><th>Symbol</th><th>Strona</th><th>Strefa</th><th class="r">Wejście</th><th class="r">SL</th><th class="r">TP</th><th>Wynik calla</th>${V.map((x) => `<th class="r">${vtag(x.id, "", x.color)}</th>`).join("")}<th>Notatka</th></tr></thead><tbody>${rows}</tbody></table></div></div>
      <div class="card"><div class="card-head"><h3>Wariant</h3><span class="spacer"></span>${sel}</div>
        <div class="grid grid-2">
          <div><h3 style="margin:0 0 8px">Pary dopasowane</h3>${pairs ? `<div class="table-wrap"><table><thead><tr><th>Call</th><th>Symbol</th><th>Strona</th><th>Wynik calla</th><th>Nasze wejście</th><th class="r">Cena</th><th class="r">Nasz wynik</th></tr></thead><tbody>${pairs}</tbody></table></div>` : empty("", "Brak dopasowanych par dla tego wariantu.", true)}</div>
          <div><h3 style="margin:0 0 8px">Nasze sygnały bez calla</h3>${um ? `<div class="table-wrap"><table><thead><tr><th>Wejście</th><th>Symbol</th><th>Strona</th><th class="r">Cena</th><th>Wyjście</th><th class="r">Wynik</th></tr></thead><tbody>${um}</tbody></table></div>` : empty("", "Brak.", true)}</div>
        </div></div>${rule}`;
    const cv = this.el.querySelector("#cv");
    cv.value = this.v;
    cv.addEventListener("change", (e) => { this.v = e.target.value; LS.set("cmp_v", this.v); this.refresh(); });
    this.el.querySelectorAll("tr[data-id]").forEach((r) => r.addEventListener("click", () => { location.hash = `#/trades/${r.dataset.id}`; }));
    this.el.querySelectorAll("tr.call-row").forEach((r) => r.addEventListener("click", () => this.toggleCard(r)));
    for (const cid of this.openCards || []) {
      const r = this.el.querySelector(`tr.call-row[data-cid="${cid}"]`);
      if (r) this.toggleCard(r, true);
    }
    flash(this.el);
  },
  // Expandable call card (D-068 Part A): the annotator's features at the call time and a 1m
  // chart 3 h before / after it (POIs, session VAH / POC / VAL, sweep, entry / SL / TP, 1m CVD).
  async toggleCard(row, force = false) {
    const cid = Number(row.dataset.cid);
    const tr = this.el.querySelector(`tr.call-card[data-for="${cid}"]`);
    if (!tr) return;
    this.openCards = this.openCards || new Set();
    const open = force || tr.hidden;
    tr.hidden = !open;
    row.setAttribute("aria-expanded", String(open));
    row.querySelector(".caret").textContent = open ? "▾" : "▸";
    if (!open) { this.openCards.delete(cid); this.dropCharts(cid); return; }
    this.openCards.add(cid);
    const body = tr.querySelector(".call-body");
    body.innerHTML = skel(260);
    let d;
    try { d = await api(`/api/calls/${cid}/chart`); } catch (e) {
      body.innerHTML = errorCard(e, () => this.toggleCard(row, true));
      return;
    }
    if (tr.hidden || !this.el?.isConnected) return;
    // the card spans the visible table width (the table itself may scroll sideways)
    const wrap = tr.closest(".table-wrap");
    const off = body.getBoundingClientRect().left - wrap.getBoundingClientRect().left + wrap.scrollLeft; // natural left inside the table
    const pad = parseFloat(getComputedStyle(tr.firstElementChild).paddingLeft);
    body.style.left = `${pad}px`; // sticky: stays in view while the table scrolls sideways
    body.style.width = `${Math.max(260, wrap.clientWidth - Math.max(off, pad) - pad)}px`;
    body.innerHTML = callCardHtml(d) + `<div class="call-chart"><div class="chart-el" id="cc${cid}"></div></div><div class="cvd-head"><span class="cvd-title">CVD 1m (Binance perp)</span><span class="muted" style="font-size:12px">od pierwszej świecy wykresu</span></div><div class="cvd-wrap call-cvd"><div class="chart-el" id="cv${cid}"></div></div>`;
    this.drawCall(cid, d);
  },
  drawCall(cid, d) {
    this.dropCharts(cid);
    const el = this.el.querySelector(`#cc${cid}`), ev = this.el.querySelector(`#cv${cid}`);
    if (!el || !d.bars.length) return;
    const c = d.call, card = d.card || {}, sym = c.symbol, dir = c.side === "long" ? 1 : -1;
    const ch = baseChart(el);
    const s = candles(ch, sym, c.entry ?? c.zone_high);
    s.applyOptions({ priceLineVisible: false });
    const bars = d.bars.map((b) => ({ time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] }));
    s.setData(bars);
    const ts = bars.map((b) => b.time);
    const bands = new Bands(), labels = new PaneLabels();
    s.attachPrimitive(bands); s.attachPrimitive(labels);
    const items = [];
    const line = (price, name, color, style, prio = 3, fg = token("--bg"), bg = color) => {
      if (price == null) return;
      priceLine(s, price, color, "", style, false, 1);
      items.push({ price, name, text: fPx(sym, price), bg, fg, lc: color, prio, clamp: true });
    };
    line(c.entry, "wejście", token("--text"), 0);
    line(c.sl, "SL", token("--red"), 0);
    line(c.tp, "TP", token("--green"), 0);
    const sp = card.session_profile || d.session_vp;
    if (sp) for (const [k, name, st] of [["vah", "sesja VAH", 2], ["poc", "sesja POC", 0], ["val", "sesja VAL", 2]]) line(sp[k], name, token("--session-vp"), st, 1, token("--session-vp"), token("--surface-3"));
    const sw = (card.sweeps || {})["1m"] || (card.sweeps || {})["5m"];
    if (sw) line(sw.swing, `swing ${sw.tf}`, token("--muted"), 1, 1, token("--text-2"), token("--surface-3"));
    labels.set(items, el.clientWidth < 560);
    const tsec = (str) => (str ? Math.floor(Date.parse(str.replace(" ", "T") + ":00Z") / 1000) : null);
    const zoneBands = [{ ...poiBand({ kind: "call", dir, near: dir < 0 ? c.zone_low : c.zone_high, far: dir < 0 ? c.zone_high : c.zone_low, state: "fresh", from: ts[0], to: null }), label: "strefa calla" }];
    // POIs within 0.5 ATR at the call: fresh ones as zones, touched ones faded (to the touch)
    for (const z of (card.pois_near || []).filter((x) => x.low != null).slice(0, 8)) {
      const zd = z.side === "demand" ? 1 : -1, near = zd > 0 ? z.high : z.low, far = zd > 0 ? z.low : z.high;
      const from = Math.max(ts[0], tsec(z.created) || ts[0]);
      zoneBands.push(z.fresh
        ? { ...poiBand({ kind: z.kind, dir: zd, near, far, state: "fresh", from, to: null }) }
        : usedBand({ dir: zd, near, far, created: from * 1000, changed: (tsec(z.first_touch) || ts[ts.length - 1]) * 1000 }));
    }
    bands.set(zoneBands, ts);
    const mk = [{ time: Math.floor(d.t / 60) * 60, position: dir > 0 ? "belowBar" : "aboveBar", shape: dir > 0 ? "arrowUp" : "arrowDown", color: dir > 0 ? token("--green") : token("--red"), text: "call", size: 1.3 }];
    if (sw && tsec(sw.extreme_ts)) mk.push({ time: tsec(sw.extreme_ts), position: dir > 0 ? "belowBar" : "aboveBar", shape: "square", color: token("--amber"), text: "sweep", size: 0.8 });
    s.setMarkers(mk.filter((m) => m.time >= ts[0] && m.time <= ts[ts.length - 1]).sort((a, b) => a.time - b.time));
    const cv = baseChart(ev, { timeScale: { visible: false } });
    cv.applyOptions({ handleScale: false, handleScroll: false });
    const base = cv.addLineSeries({ color: "rgba(0,0,0,0)", lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false });
    base.setData(ts.map((t) => ({ time: t, value: 0 })));
    const ln = cv.addLineSeries({ color: token("--cvd-perp"), lineWidth: 2, priceLineVisible: false, priceFormat: { type: "custom", minMove: 1e-9, formatter: fmtQty } });
    ln.setData(d.cvd.map(([t, v]) => ({ time: t, value: v })));
    ch.timeScale().subscribeVisibleLogicalRangeChange((r) => { if (r) cv.timeScale().setVisibleLogicalRange(r); });
    const i0 = Math.max(0, ts.findIndex((x) => x >= d.t) - 90);
    ch.timeScale().setVisibleLogicalRange({ from: i0, to: Math.min(ts.length - 1, i0 + 240) + 40 });
    this.charts = this.charts || {};
    this.charts[cid] = [ch, cv];
  },
  dropCharts(cid) {
    for (const c of (this.charts || {})[cid] || []) c.remove();
    if (this.charts) delete this.charts[cid];
  },
  destroy() {
    for (const k of Object.keys(this.charts || {})) this.dropCharts(k);
  },
};

// Which CVD source x method agrees with the reading he wrote in the note (D-070).
const CVD_SRC = { binance_spot: "Binance spot", binance_perp: "Binance perp", bybit_perp: "Bybit perp", okx_perp: "OKX perp", coinbase_spot: "Coinbase spot", perp_sum: "perp suma" };
function cvdAgree(cd) {
  const cs = cd.cvd_sources || {}, st = cs.stated || {};
  if (!st.text) return "brak odczytu CVD w notatce";
  if (!cs.agree) return `${esc(st.text)} · brak sweepu 1m`;
  const ok = Object.entries(cs.agree).filter(([, v]) => v).map(([k]) => { const [s, m] = k.split("|"); return `${CVD_SRC[s] || s} ${m === "tv" ? "TV" : "agresor"}`; });
  return `${esc(st.text)} → ${ok.length ? esc(ok.join(", ")) : "żadne źródło"}`;
}

// The annotator card of a call (docs/research/calls, `flowlevels calls annotate`).
function callCardHtml(d) {
  const cd = d.card;
  if (!cd) return `<p class="muted note">Brak karty: uruchom <code>flowlevels calls annotate --id ${d.call.id}</code>.</p>`;
  const sym = cd.symbol, f = (x) => (x == null ? "–" : fPx(sym, x));
  const b = cd.bias || {}, vp = cd.session_profile || {}, pd = cd.premium_discount || {}, rk = cd.risk || {};
  const sw = Object.values(cd.sweeps || {}).filter(Boolean);
  const dv = (cd.cvd_divergence || []).map((x) => `${x.res} Δ ${x.delta_sum == null ? "–" : fmtQty(x.delta_sum)} → ${x.divergence ? "dywergencja" : "brak"}`).join(" · ");
  const dl = cd.deltas_before || {};
  const dRow = (k, name) => (dl[k] ? `${name} ${["15m", "30m", "60m"].map((w) => (dl[k][w] ? fmtQty(dl[k][w].delta) : "–")).join(" / ")}` : "");
  const vres = (v) => {
    const rows = (cd.variants || {})[v];
    if (!Array.isArray(rows) || !rows.length) return "–";
    const oc = rows.filter((r) => r.outcome).map((r) => (r.outcome === "taken" ? `wejście${r.fill ? " " + r.fill : ""}` : r.outcome));
    if (oc.length) return esc(oc.join(", "));
    const last = rows[rows.length - 1];
    return esc(last.first_fail ? `blokuje ${last.first_fail}` : "brak potwierdzenia");
  };
  const oc = cd.outcome_after || {};
  const so = cd.sweep_order, pa = cd.plan_after;
  const kv = (k, v) => `<div><span class="label">${k}</span><span class="v">${v}</span></div>`;
  return `<div class="kv call-kv">
    ${kv("Sesja", `${esc(cd.session)} · ${cd.min_after_london_open_end} min po końcu otwarcia Londynu · ${cd.min_after_ny_open} min od otwarcia NY`)}
    ${kv("Bias D / 4H", `${b.daily_b1 > 0 ? "long" : b.daily_b1 < 0 ? "short" : "brak"} / ${b.h4_b1 > 0 ? "long" : b.h4_b1 < 0 ? "short" : "brak"}${b.h4_counter_move ? " (4H przeciw: setup)" : ""}`)}
    ${kv("Zakres 1H", `${f(pd.range_low)} – ${f(pd.range_high)} · ${pd.zone === "premium" ? "premium" : pd.zone === "discount" ? "discount" : "–"} (${pd.entry_pos == null ? "–" : fPct(pd.entry_pos)})`)}
    ${kv("Profil sesji", `VAH ${f(vp.vah)} · POC ${f(vp.poc)} · VAL ${f(vp.val)} · kształt ${esc(vp.shape || "–")} · cena ${vp.price_vs_poc === "above" ? "nad" : "pod"} POC`)}
    ${kv("POI w ±0,5 ATR", `${(cd.pois_near || []).length} (świeże ${(cd.pois_near || []).filter((z) => z.fresh).length}) · unieważnione pominięte ${cd.zones_invalidated_near ?? 0}`)}
    ${kv("Sweep (30 min)", sw.length ? sw.map((x) => `${x.tf} ${f(x.swing)} → ${f(x.extreme)} (${x.size_bps} bps, ${esc((x.sweep_ts || "").slice(11))})`).join(" · ") : "brak")}
    ${kv("CVD przy sweepie", dv || "–")}
    ${kv("Delta 15/30/60 min", [dRow("binance_perp", "Binance perp"), dRow("perp_sum", "perp suma"), dRow("coinbase_spot", "Coinbase")].filter(Boolean).join(" · ") || "–")}
    ${kv("Absorpcja", esc(cd.absorption || "brak"))}
    ${kv("Stop / cel", rk.stop_bps == null ? "–" : `${rk.stop_bps.toFixed(0)} bps = ${rk.stop_atr?.toFixed(2)} × ATR · cel ${rk.target_r?.toFixed(2)}R`)}
    ${kv("Koszt w R", rk.cost_r ? `taker/taker ${rk.cost_r.taker_taker.toFixed(2)} · maker/taker ${rk.cost_r.maker_taker.toFixed(2)} · maker/maker ${rk.cost_r.maker_maker.toFixed(2)}` : "–")}
    ${kv("Warianty e / f / g", `${vres("e")} · ${vres("f")} · ${vres("g")}`)}
    ${kv("Pokrycie stref", cd.overlap ? `${esc(cd.overlap.badge)} · strefy po tej samej stronie pokrywają ${fPct(cd.overlap.zone_cover)}` : "–")}
    ${kv("Sweep wejścia", so ? `${so.ordinal === 1 ? "pierwszy" : so.ordinal === 2 ? "drugi" : so.ordinal + "."} w 60 min${so.minutes_between != null ? ` · ${so.minutes_between} min po poprzednim` : ""}` : "–")}
    ${kv("CVD jak jego odczyt", cvdAgree(cd))}
    ${pa ? kv("Plan: dojście do strefy (48 h)", pa.reached ? `tak, ${esc(pa.reach_ts)} (${pa.hours_to_reach} h) · MFE ${pa.mfe_atr} ATR · MAE ${pa.mae_atr} ATR${pa.far_broken ? ` · przebita ${esc(pa.far_broken)}` : ""} · warianty: ${Object.keys(pa.variants || {}).join(", ") || "brak"}` : "nie") : ""}
    ${kv("Wynik (po callu)", `${esc(HIS[oc.status] || oc.status || "–")}${oc.mae_r != null ? ` · MAE ${oc.mae_r.toFixed(2)}R` : ""}${oc.minutes_to_tp != null ? ` · TP po ${oc.minutes_to_tp} min` : ""}${oc.be_touch_after_1r ? " · powrót do wejścia po +1R" : ""}`)}
  </div>`;
}

// ------------------------------------------------------------------ router + live updates
const PAGE_OBJ = { chart: ChartPage, positions: PositionsPage, trades: TradesPage, performance: PerformancePage, compare: ComparePage, health: HealthPage };

async function route() {
  const h = location.hash.replace(/^#\/?/, "");
  const [id, arg] = h.split("/");
  const pageId = PAGE_OBJ[id] ? id : "chart";
  document.querySelectorAll("[data-page]").forEach((a) => a.classList.toggle("active", a.dataset.page === pageId));
  if (pageId === S.pageId && pageId === "trades") {
    if (arg) Sheet.open(arg); else Sheet.close();
    return;
  }
  S.page?.destroy();
  S.pageId = pageId;
  statusbar();
  S.page = PAGE_OBJ[pageId];
  window.scrollTo(0, 0);
  // A fresh host per navigation: a refresh still in flight from the previous page writes into
  // its own detached host, never into (or against) the page now shown.
  const host = document.createElement("div");
  host.className = "view-host";
  host.dataset.page = pageId;
  document.getElementById("view").replaceChildren(host);
  try {
    await S.page.mount(host, arg);
  } catch (e) { // one failing page must never blank the app: show the error, keep the shell
    if (!host.isConnected) return; // navigated away meanwhile
    console.error(`page ${pageId}:`, e);
    host.innerHTML = `<div class="page">${errorCard(e, () => { S.pageId = null; route(); }, "Błąd wyświetlania strony")}</div>`;
  }
}

let refreshTimer = null;
function scheduleRefresh() {
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(async () => {
    const host = S.page?.el;
    try {
      await loadSummary();
      if (S.page?.el === host) await S.page?.refresh();
      if (Sheet.id) await Sheet.render(Sheet.id);
    } catch (e) {
      if (!host?.isConnected) return; // the page was left while it refreshed
      console.error("refresh:", e);
      const pg = host.querySelector(".page");
      if (pg) pg.innerHTML = errorCard(e, () => scheduleRefresh(), "Błąd odświeżania");
    }
  }, 250);
}

function connect(delay = 1000) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  let ws;
  try { ws = new WebSocket(`${proto}://${location.host}/ws`); } catch { setTimeout(() => connect(Math.min(delay * 2, 15000)), delay); return; }
  let lastDv = null;
  ws.onopen = () => { S.ws = "open"; statusbar(); delay = 1000; };
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    S.lastServerSkew = Date.now() - msg.server_ms;
    if (msg.dv !== lastDv) { lastDv = msg.dv; scheduleRefresh(); }
  };
  ws.onclose = () => { S.ws = "reconnecting"; statusbar(); setTimeout(() => connect(Math.min(delay * 2, 15000)), delay); };
  ws.onerror = () => ws.close();
}

async function main() {
  shell(); // navigation first: nothing below may leave the app without its shell
  window.__booted = true; // the boot guard in index.html stands down
  // charts draw text on canvas: give the vendored Inter faces a moment to load, never more
  // than 1.5 s (a font promise that never settles must not block the app)
  try {
    const fonts = Promise.all(["400", "500", "600", "700"].map((w) => document.fonts.load(`${w} 12px Inter`)));
    await Promise.race([fonts, new Promise((r) => setTimeout(r, 1500))]);
  } catch { /* fallback font */ }
  try { await loadSummary(); } catch (e) { console.error("summary:", e); }
  window.addEventListener("hashchange", route);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && Sheet.id) location.hash = "#/trades"; });
  await route();
  connect();
  setInterval(tickAgo, 1000);
  setInterval(() => { if (S.ws !== "open") scheduleRefresh(); }, 30000); // fallback polling
}
main();
