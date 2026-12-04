// Chart helpers on TradingView Lightweight Charts v4.2 (vendored). Colors come only from the
// CSS tokens in theme.css, so charts, tables and badges share one palette.
/* global LightweightCharts */

export function token(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

const PREC = { BTCUSDT: 1, ETHUSDT: 2, SOLUSDT: 2, BNBUSDT: 2, XRPUSDT: 4, DOGEUSDT: 5 };
export function precision(symbol, price) {
  if (symbol in PREC) return PREC[symbol];
  const a = Math.abs(price || 0);
  return a >= 1000 ? 1 : a >= 10 ? 2 : a >= 0.1 ? 4 : 6;
}

export function fmtPrice(symbol, x) {
  const p = precision(symbol, x);
  return Number(x).toLocaleString("en-US", { minimumFractionDigits: p, maximumFractionDigits: p });
}

export function baseChart(el, opts = {}) {
  const chart = LightweightCharts.createChart(el, {
    autoSize: true,
    layout: {
      background: { type: "solid", color: token("--surface") },
      textColor: token("--muted"),
      fontFamily: token("--font"),
      fontSize: 11,
    },
    grid: { vertLines: { color: token("--grid") }, horzLines: { color: token("--grid") } },
    rightPriceScale: { borderColor: token("--border"), scaleMargins: { top: 0.12, bottom: 0.1 } },
    timeScale: {
      borderColor: token("--border"),
      timeVisible: true,
      secondsVisible: false,
      rightOffset: 6,
      ...(opts.timeScale || {}),
    },
    crosshair: {
      mode: LightweightCharts.CrosshairMode.Normal,
      vertLine: { color: token("--border-strong"), labelBackgroundColor: token("--surface-3"), width: 1, style: 3 },
      horzLine: { color: token("--border-strong"), labelBackgroundColor: token("--surface-3"), width: 1, style: 3 },
    },
    localization: { locale: "en-US" },
    // The price axis is not draggable by default: a drag switches the scale's autoscale off,
    // which is only acceptable where an AUTO button shows that state and restores it (the main
    // chart, D-061 - it passes its own handleScale).
    handleScale: { axisPressedMouseMove: { time: true, price: false } },
    ...opts.chart,
  });
  return chart;
}

// An indicator value joins the price scale only when it lies within this share of the visible
// candles' range beyond it; anything farther (HTF zones, levels, a distant daily EMA) is shown
// as an edge label instead of squeezing the candles.
export const NEAR_SHARE = 0.15;

// Autoscale range: the visible candles, widened by the indicator values near them.
export function nearRange(lo, hi, values, share = NEAR_SHARE) {
  const pad = share * (hi - lo);
  let a = lo, b = hi;
  for (const v of values) {
    if (v == null || !isFinite(v) || v < lo - pad || v > hi + pad) continue;
    a = Math.min(a, v); b = Math.max(b, v);
  }
  return { minValue: a, maxValue: b };
}

// `near()` returns the indicator values in the visible range (e.g. the 4H EMA); see nearRange.
// `fixed()` may return a { minValue, maxValue } range that replaces the autoscale range (the
// "zakres 4H" view, D-061); null = follow the visible candles.
//
// Candles are monochrome (D-066): up = light body and border, down = black body with a light
// 1px border, one light-grey wick colour. Green / red stay for meaning (side, P&L, zones).
export const THIN_BAR_PX = 5;
export function candleColors(thin = false) {
  return {
    upColor: token("--candle-up"),
    downColor: token("--candle-down"),
    borderVisible: true,
    borderUpColor: token("--candle-up-border"),
    // Zoomed far out (bar spacing < THIN_BAR_PX) a bar is mostly wick, and one too narrow for a
    // border inside its body is drawn whole in the border colour by the library: a light down
    // border and wick would read as an up bar, so thin down bars (border and wick) are mid grey.
    borderDownColor: token(thin ? "--candle-down-thin" : "--candle-down-border"),
    wickVisible: true,
    wickUpColor: token("--candle-wick"),
    wickDownColor: token(thin ? "--candle-down-thin" : "--candle-wick"),
  };
}

// Bar spacing in CSS px from the visible logical range (zoom, scroll and resize all move it).
function watchThinBars(chart, series) {
  let thin = null;
  const check = () => {
    const r = chart.timeScale().getVisibleLogicalRange();
    const w = chart.timeScale().width();
    if (!r || !w) return;
    const t = w / Math.max(r.to - r.from, 1) < THIN_BAR_PX;
    if (t === thin) return;
    thin = t;
    const c = candleColors(t);
    series.applyOptions({ borderDownColor: c.borderDownColor, wickDownColor: c.wickDownColor });
  };
  chart.timeScale().subscribeVisibleLogicalRangeChange(check);
}

export function candles(chart, symbol, lastPrice, near = () => [], fixed = () => null) {
  const p = precision(symbol, lastPrice);
  const s = chart.addCandlestickSeries({
    autoscaleInfoProvider: (base) => {
      const f = fixed();
      const r = base();
      if (f) return { ...(r || {}), priceRange: f };
      if (!r || !r.priceRange) return r;
      return { ...r, priceRange: nearRange(r.priceRange.minValue, r.priceRange.maxValue, near()) };
    },
    ...candleColors(),
    priceFormat: { type: "custom", minMove: Math.pow(10, -p), formatter: (x) => fmtPrice(symbol, x) },
    priceLineColor: token("--text-2"),
    priceLineStyle: 2,
    lastValueVisible: false, // the last price is a pane label (PaneLabels): the axis keeps only ticks
  });
  watchThinBars(chart, s);
  return s;
}

export function emaSeries(chart, kind) {
  return chart.addLineSeries({
    color: kind === "4h" ? token("--ema4") : token("--emad"),
    lineWidth: kind === "4h" ? 2 : 1.5,
    lineStyle: kind === "4h" ? 0 : 2,
    lineType: 1, // steps: the value in force from each closed bar on
    priceLineVisible: false,
    lastValueVisible: false,
    crosshairMarkerVisible: false,
    autoscaleInfoProvider: () => null, // the price scale follows the candles only
  });
}

// Translucent POI bands (series primitive; drawn below the candles).
export class Bands {
  constructor() {
    this.bands = [];
    this.times = [];
    this.hits = [];
  }
  // The band under a pane point (the last drawn wins: active POIs are drawn over used zones).
  hit(x, y) {
    for (let i = this.hits.length - 1; i >= 0; i--) {
      const r = this.hits[i];
      if (x >= r.x1 && x <= r.x2 && y >= r.top && y <= r.bottom) return r.band;
    }
    return null;
  }
  attached({ chart, series, requestUpdate }) {
    this.chart = chart;
    this.series = series;
    this.req = requestUpdate;
  }
  detached() {}
  set(bands, barTimes, reserveRight = 0) {
    this.bands = bands;
    this.times = barTimes;
    this.reserve = reserveRight; // px kept free for the right-edge labels
    if (this.req) this.req();
  }
  updateAllViews() {}
  _x(t, width, isEnd) {
    const ts = this.times;
    if (!ts.length) return null;
    if (t == null) return isEnd ? width : 0;
    if (t <= ts[0]) return isEnd ? null : 0;
    if (t > ts[ts.length - 1]) return isEnd ? width : null;
    let lo = 0, hi = ts.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (ts[mid] < t) lo = mid + 1; else hi = mid;
    }
    return this.chart.timeScale().timeToCoordinate(ts[lo]);
  }
  paneViews() {
    const self = this;
    return [{
      zOrder: () => "bottom",
      renderer: () => ({
        draw(target) {
          target.useBitmapCoordinateSpace((scope) => {
            const ctx = scope.context, hr = scope.horizontalPixelRatio, vr = scope.verticalPixelRatio;
            const width = scope.mediaSize.width;
            const labels = [];
            self.hits = []; // media-space rectangles of bands with a tooltip (hit test)
            for (const b of self.bands) {
              const y1 = self.series.priceToCoordinate(b.top), y2 = self.series.priceToCoordinate(b.bottom);
              if (y1 == null || y2 == null) continue;
              const x1 = self._x(b.from, width, false);
              let x2 = self._x(b.to, width, true);
              if (x1 == null || x2 == null) continue;
              if (b.minPx && x2 - x1 < b.minPx) x2 = Math.min(width, x1 + b.minPx);
              if (x2 <= x1) continue;
              const top = Math.min(y1, y2), h = Math.max(Math.abs(y2 - y1), 1.5);
              if (b.tip) self.hits.push({ x1, x2, top: top - 2, bottom: top + h + 2, band: b });
              ctx.globalAlpha = b.alpha ?? 1; // against the daily bias: dimmed (D-072)
              ctx.fillStyle = b.fill;
              ctx.fillRect(Math.round(x1 * hr), Math.round(top * vr), Math.round((x2 - x1) * hr), Math.round(h * vr));
              ctx.fillStyle = b.edge;
              const ny = b.dir > 0 ? top : top + h; // near edge line (where price arrives)
              if (b.outline && h >= 4) { // HTF zone: border all round (D 2px, 4H 1px; dashed when used)
                const lw = Math.max(b.lw ?? 2, Math.round((b.lw ?? 2) * hr));
                ctx.strokeStyle = b.edge;
                ctx.lineWidth = lw;
                ctx.setLineDash(b.dash ? [5 * hr, 4 * hr] : []);
                ctx.strokeRect(Math.round(x1 * hr) + lw / 2, Math.round(top * vr) + lw / 2, Math.round((x2 - x1) * hr) - lw, Math.round(h * vr) - lw);
                ctx.setLineDash([]);
              } else if (b.dash) {
                ctx.strokeStyle = b.edge;
                ctx.lineWidth = Math.max(1, Math.round(vr));
                ctx.setLineDash([4 * hr, 3 * hr]);
                ctx.beginPath();
                ctx.moveTo(Math.round(x1 * hr), Math.round(ny * vr) + 0.5);
                ctx.lineTo(Math.round(x2 * hr), Math.round(ny * vr) + 0.5);
                ctx.stroke();
                ctx.setLineDash([]);
              } else {
                ctx.fillRect(Math.round(x1 * hr), Math.round(ny * vr) - Math.round(hr / 2), Math.round((x2 - x1) * hr), Math.max(1, Math.round(vr)));
              }
              // tag inside the band at its right end (left of the price-label column): the
              // visible part's middle, never over another tag (D-072)
              const H = scope.mediaSize.height;
              const ly = (Math.max(top, 0) + Math.min(top + h, H)) / 2;
              ctx.font = `600 ${Math.round(10 * vr)}px ${token("--font")}`;
              const tw = b.label ? ctx.measureText(b.label).width / hr : 0;
              const reserve = typeof self.reserve === "function" ? self.reserve() : self.reserve || 0;
              const xr = Math.min(x2, width - reserve - 6) - 6;
              const fits = xr - tw >= Math.max(x1, 0) + 4 && ly > 6 && ly < H - 6;
              const box = { x: xr - tw, y: ly - 6, w: tw, h: 12, text: b.label };
              if (b.label && h >= 11 && fits && labelSpace(self.series).claim(ctx, width, H, box)) {
                labels.push(box);
                ctx.fillStyle = b.text;
                ctx.textBaseline = "middle";
                ctx.fillText(b.label, Math.round((xr - tw) * hr), Math.round(ly * vr));
              }
              ctx.globalAlpha = 1;
            }
            self.tags = labels; // drawn tags (media px), read by the layout test
          });
        },
      }),
    }];
  }
}

// Zone tags (D-072): "▼ SHORT · 1H · świeża" / "▲ LONG · 4H · testowana"; supply red, demand
// green everywhere; a zone against the daily bias is dimmed and tagged "przeciw biasowi".
export const BIAS_DIM = 0.4;
export function zoneTag(dir, tf, state, against = false) {
  return `${dir > 0 ? "▲ LONG" : "▼ SHORT"} · ${tf} · ${state}${against ? " · przeciw biasowi" : ""}`;
}
export const LEVEL_NAMES = { day_vah: "pd VAH", day_val: "pd VAL", day_poc: "pd POC", week_vah: "pw VAH", week_val: "pw VAL", week_poc: "pw POC" };
export function poiTf(kind) {
  return kind.startsWith("zone_") ? kind.slice(5).toUpperCase() : LEVEL_NAMES[kind] || kind.replace("_", " ");
}

export function poiBand(p, bias = 0) {
  const testing = p.state === "testing";
  const long = p.dir > 0, against = bias !== 0 && p.dir !== bias;
  const top = Math.max(p.near, p.far), bottom = Math.min(p.near, p.far);
  return {
    top, bottom, from: p.from, to: p.to, dir: p.dir, poi: p,
    fill: long ? token("--zone-long") : token("--zone-short"),
    edge: long ? token("--zone-long-edge") : token("--zone-short-edge"),
    text: long ? token("--zone-long-text") : token("--zone-short-text"),
    label: zoneTag(p.dir, poiTf(p.kind), testing ? "testowana" : "świeża", against),
    alpha: against ? BIAS_DIM : 1,
  };
}

// A zone that is no longer an active POI (tested / invalidated): faded fill, dashed near
// edge; drawn from its creation to its last status change, tagged with its state.
export function usedBand(z, bias = 0) {
  const long = z.dir > 0, against = bias !== 0 && z.dir !== bias;
  return {
    top: Math.max(z.near, z.far), bottom: Math.min(z.near, z.far),
    from: Math.floor(z.created / 1000), to: Math.floor(z.changed / 1000), dir: z.dir,
    fill: token(long ? "--zone-long-used" : "--zone-short-used"),
    edge: token(long ? "--zone-long-used-edge" : "--zone-short-used-edge"),
    text: token("--muted"), label: z.tf ? zoneTag(z.dir, String(z.tf).toUpperCase(), z.status === "invalidated" ? "unieważniona" : "testowana", against) : "",
    dash: true, minPx: 4, zone: z, alpha: against ? BIAS_DIM : 1,
  };
}

// HTF (4H / daily) zone, display only (D-058): 2px border. Mitigated (toggle) = faded with a
// dashed border, from its creation to the touch.
export function htfBand(z, bias = 0) {
  const long = z.dir > 0, used = z.status !== "fresh", against = bias !== 0 && z.dir !== bias;
  return {
    top: z.high, bottom: z.low, from: Math.floor(z.created / 1000), to: used ? Math.floor(z.touch / 1000) : null, dir: z.dir,
    fill: token(used ? (long ? "--zone-long-used" : "--zone-short-used") : (long ? "--zone-htf-long" : "--zone-htf-short")),
    edge: token(used ? (long ? "--zone-htf-long-used-edge" : "--zone-htf-short-used-edge") : (long ? "--zone-htf-long-edge" : "--zone-htf-short-edge")),
    text: token("--muted"), label: zoneTag(z.dir, z.tf === "1d" ? "D" : "4H", used ? "testowana" : "świeża", against),
    outline: true, dash: used, minPx: 4, htf: z, tip: true, alpha: against ? BIAS_DIM : 1,
  };
}

// HTF zones on the price chart (display only, D-065). Zones of one side (supply / demand)
// that overlap or lie closer than `gap` (0.25 x ATR(4h)) form one displayed band.
export function mergeHtf(zones, gap) {
  const out = [];
  for (const dir of [-1, 1]) {
    let cur = null;
    for (const z of zones.filter((x) => x.dir === dir).sort((a, b) => a.low - b.low)) {
      if (cur && z.low - cur.high < gap) {
        cur.zones.push(z);
        cur.high = Math.max(cur.high, z.high);
        cur.created = Math.min(cur.created, z.created);
      } else {
        cur = { dir, low: z.low, high: z.high, created: z.created, zones: [z] };
        out.push(cur);
      }
    }
  }
  for (const g of out) g.d = g.zones.some((z) => z.tf === "1d");
  return out;
}

// The bands to draw: by default the nearest `n` above and `n` below the price (a band holding
// the price counts on its side: supply above, demand below), else all. `up` / `dn` are the
// nearest band on each side (they keep an edge pill when off-screen).
export function pickHtf(groups, px, all = false, n = 3) {
  const above = (g) => g.low > px || (g.high >= px && g.dir < 0);
  const up = groups.filter(above).sort((a, b) => a.low - b.low);
  const dn = groups.filter((g) => !above(g)).sort((a, b) => b.high - a.high);
  return { shown: all ? [...dn.reverse(), ...up] : [...dn.slice(0, n).reverse(), ...up.slice(0, n)], up: up[0] || null, dn: dn[0] || null };
}

// "D ×2 + 4H" (the timeframes and counts of a band or of several merged labels).
export function htfTfs(zones) {
  const n = (tf) => zones.filter((z) => z.tf === tf).length;
  return [["D", n("1d")], ["4H", n("4h")]].filter(([, k]) => k).map(([t, k]) => (k > 1 ? `${t} ×${k}` : t)).join(" + ");
}

// A displayed zone band (D-065, D-076). With a 4H / D zone: D styling (stronger fill, 2px
// border) when it holds a daily zone, else 4H (lighter fill, 1px border), outlined. Only 30M /
// 1H zones: the H1 / M30 POI look (a lone zone is drawn exactly as `poiBand`). Drawn from its
// oldest zone to the right edge; tag "▼ SHORT · 1H+4H · połączone ×3".
export function htfGroupBand(g, bias = 0) {
  const n = g.zones.length;
  if (g.htf === false && n === 1 && g.zones[0].src) return { ...poiBand(g.zones[0].src, bias), tip: true, hgroup: g };
  const long = g.dir > 0, k = g.d ? "d" : "4h", against = bias !== 0 && g.dir !== bias;
  const one = n === 1 ? g.zones[0] : null;
  const state = n > 1 ? `połączone ×${n}` : one && one.state === "testing" ? "testowana" : "świeża";
  const base = {
    top: g.high, bottom: g.low, from: Math.floor(g.created / 1000), to: null, dir: g.dir,
    text: long ? token("--zone-long-text") : token("--zone-short-text"),
    label: zoneTag(g.dir, zoneTfText(g.zones), state, against),
    hgroup: g, tip: true, alpha: against ? BIAS_DIM : 1,
  };
  if (g.htf === false) return { ...base, fill: long ? token("--zone-long") : token("--zone-short"), edge: long ? token("--zone-long-edge") : token("--zone-short-edge") };
  return { ...base, fill: token(`--zone-htf-${k}-${long ? "long" : "short"}`), edge: token(`--zone-htf-${k}-${long ? "long" : "short"}-edge`), outline: true, lw: g.d ? 2 : 1, minPx: 4 };
}

// ---------------------------------------------------------------- zones by chart timeframe (D-076)
// Zone timeframes shown on each chart timeframe; on 1m / 5m also the nearest 1H zone above
// and below the price. "wszystkie strefy" shows every timeframe.
export const ZONE_TFS = { "1m": ["30m"], "5m": ["30m"], "15m": ["30m", "1h"], "30m": ["30m", "1h"], "1h": ["1h", "4h"], "4h": ["4h", "1d"] };
export const ZONE_NEAR_1H = ["1m", "5m"];
const Z_ORDER = ["30m", "1h", "4h", "1d"];
const Z_LABEL = { "30m": "30M", "1h": "1H", "4h": "4H", "1d": "D" };
export const zoneTfLabel = (tf) => Z_LABEL[tf] || String(tf).toUpperCase();
// "1H+4H": the distinct timeframes of a merged band, shortest first
export function zoneTfText(zones) {
  return Z_ORDER.filter((tf) => zones.some((z) => z.tf === tf)).map(zoneTfLabel).join("+");
}
// The filter's note: "1H + 4H" (and "+ najbliższa 1H" on 1m / 5m)
export function zoneFilterText(tf) {
  const tfs = (ZONE_TFS[tf] || Z_ORDER).map(zoneTfLabel).join(" + ");
  return ZONE_NEAR_1H.includes(tf) ? `${tfs} + najbliższa 1H nad / pod ceną` : tfs;
}
// a zone holding the price counts on its side: supply above, demand below
const zAbove = (z, px) => z.low > px || (z.high >= px && z.dir < 0);
// Candidate zones of a chart: H1 / M30 POI zones (fresh or in test) and fresh 4H / D zones,
// filtered by the chart timeframe unless `all`.
export function chartZones(pois, htfZones, tf, px, all = false) {
  const zs = [];
  for (const p of pois || []) {
    if (!p.kind.startsWith("zone_")) continue;
    zs.push({ tf: p.kind.slice(5), dir: p.dir, low: Math.min(p.near, p.far), high: Math.max(p.near, p.far), created: p.from * 1000, state: p.state, src: p });
  }
  for (const z of htfZones || []) {
    if (z.status !== "fresh") continue;
    zs.push({ tf: z.tf, dir: z.dir, low: z.low, high: z.high, created: z.created, state: "fresh", src: null, htfSrc: z });
  }
  if (all || !ZONE_TFS[tf]) return zs;
  const ok = ZONE_TFS[tf];
  const out = zs.filter((z) => ok.includes(z.tf));
  if (ZONE_NEAR_1H.includes(tf) && px != null) {
    const h1 = zs.filter((z) => z.tf === "1h");
    const up = h1.filter((z) => zAbove(z, px)).sort((a, b) => a.low - b.low)[0];
    const dn = h1.filter((z) => !zAbove(z, px)).sort((a, b) => b.high - a.high)[0];
    for (const z of [up, dn]) if (z) out.push(z);
  }
  return out;
}
// Same-side zones merged into one band when they overlap or lie closer than `gap`.
export function mergeZones(zones, gap) {
  const out = [];
  for (const dir of [-1, 1]) {
    let cur = null;
    for (const z of zones.filter((x) => x.dir === dir).sort((a, b) => a.low - b.low)) {
      if (cur && (z.low <= cur.high || z.low - cur.high < gap)) {
        cur.zones.push(z);
        cur.high = Math.max(cur.high, z.high);
        cur.created = Math.min(cur.created, z.created);
      } else {
        cur = { dir, low: z.low, high: z.high, created: z.created, zones: [z] };
        out.push(cur);
      }
    }
  }
  for (const g of out) {
    g.d = g.zones.some((z) => z.tf === "1d");
    g.htf = g.zones.some((z) => z.tf === "4h" || z.tf === "1d");
  }
  return out;
}

// Shaded vertical bands over the whole pane (CVD data gaps, D-065): `ranges` in seconds,
// placed between the bar coordinates (a gap inside one bar still gets 3 px).
export class VBands {
  constructor() { this.ranges = []; this.times = []; }
  attached({ chart, requestUpdate }) { this.chart = chart; this.req = requestUpdate; }
  detached() {}
  set(ranges, times) { this.ranges = ranges; this.times = times; if (this.req) this.req(); }
  updateAllViews() {}
  x(t) {
    const ts = this.times, n = ts.length, sc = this.chart.timeScale();
    if (!n) return null;
    if (t <= ts[0]) return sc.timeToCoordinate(ts[0]);
    let lo = 0, hi = n - 1;
    while (lo < hi) { const m = (lo + hi + 1) >> 1; if (ts[m] <= t) lo = m; else hi = m - 1; }
    const x0 = sc.timeToCoordinate(ts[lo]);
    if (x0 == null) return null;
    const x1 = lo + 1 < n ? sc.timeToCoordinate(ts[lo + 1]) : null;
    const w = x1 != null ? x1 - x0 : sc.options().barSpacing;
    const span = lo + 1 < n ? ts[lo + 1] - ts[lo] : (n > 1 ? ts[n - 1] - ts[n - 2] : 1);
    return x0 + ((t - ts[lo]) / span) * w;
  }
  paneViews() {
    const self = this;
    return [{
      zOrder: () => "bottom",
      renderer: () => ({
        draw(target) {
          target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
            if (!self.chart) return;
            ctx.fillStyle = token("--gap-band");
            for (const r of self.ranges) {
              let a = self.x(r.from), b = self.x(r.to);
              if (a == null || b == null) continue;
              if (b - a < 3) { const m = (a + b) / 2; a = m - 1.5; b = m + 1.5; }
              ctx.fillRect(a, 0, b - a, mediaSize.height);
            }
          });
        },
      }),
    }];
  }
}

// Compact signed quantity (base asset) for the CVD pane: 1 234 -> 1.23k, 5e6 -> 5.00M.
export function fmtQty(x) {
  if (x == null || !isFinite(x)) return "–";
  const a = Math.abs(x), s = x < 0 ? "−" : x > 0 ? "+" : "";
  const [d, u] = a >= 1e9 ? [1e9, "B"] : a >= 1e6 ? [1e6, "M"] : a >= 1e3 ? [1e3, "k"] : [1, ""];
  const v = a / d;
  return s + v.toFixed(v >= 100 || d === 1 && v >= 10 ? 0 : v >= 10 ? 1 : 2) + u;
}

export function priceLine(series, price, color, title, style = 0, axis = true, width = 1) {
  return series.createPriceLine({
    price, color, lineWidth: width, lineStyle: style, axisLabelVisible: axis, title,
    axisLabelColor: color, axisLabelTextColor: token("--bg"),
  });
}

// Small inline SVG sparkline (equity) - no chart instance per tile.
export function sparkline(points, color) {
  if (!points || points.length < 2) {
    return `<svg class="spark" viewBox="0 0 112 40" aria-hidden="true"><line x1="0" y1="20" x2="112" y2="20" stroke="${token("--border-strong")}" stroke-dasharray="3 3"/></svg>`;
  }
  const ys = [0, ...points.map((p) => p[1])];
  const lo = Math.min(...ys), hi = Math.max(...ys);
  const span = hi - lo || 1;
  const n = ys.length - 1;
  const xy = ys.map((y, i) => [(i / n) * 108 + 2, 36 - ((y - lo) / span) * 32]);
  const d = xy.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
  const zero = 36 - ((0 - lo) / span) * 32;
  const last = xy[xy.length - 1];
  return `<svg class="spark" viewBox="0 0 112 40" aria-hidden="true">
    <line x1="2" x2="110" y1="${zero.toFixed(1)}" y2="${zero.toFixed(1)}" stroke="${token("--border-strong")}" stroke-dasharray="2 3"/>
    <path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="2.5" fill="${color}"/></svg>`;
}

// ---------------------------------------------------------------- step values (EMA)

// EMA points sit at each closed bar's close: the rules use that value until the next close.
// Carry the last value to `tEnd` so the line reaches the newest candle.
export function stepTo(points, tEnd) {
  const out = points.map((x) => ({ time: x[0], value: x[1] }));
  const last = out[out.length - 1];
  if (last && tEnd > last.time) out.push({ time: tEnd, value: last.value });
  return out;
}

// Value in force at time t (seconds): the last point with time <= t.
export function valueAt(points, t) {
  let lo = 0, hi = points.length - 1, k = -1;
  while (lo <= hi) {
    const m = (lo + hi) >> 1;
    if (points[m][0] <= t) { k = m; lo = m + 1; } else hi = m - 1;
  }
  return k < 0 ? null : points[k][1];
}

// ---------------------------------------------------------------- right-edge labels

const PH = 18, GAP = 2, FONT_PX = 11;
let measureCtx = null;
function textWidth(s) {
  if (!measureCtx) measureCtx = document.createElement("canvas").getContext("2d");
  measureCtx.font = `600 ${FONT_PX}px ${token("--font")}`;
  return measureCtx.measureText(s).width;
}

// Price labels drawn inside the pane at its right edge - never on the price axis, so they
// cannot cover the axis tick labels. Labels closer than one pill height are merged (same
// `group`; with `exact` only at the identical price) or pushed apart with a leader to their price. Items with `clamp` (EMAs) stay
// visible when their price is off-scale: pinned to the top/bottom edge with an arrow. When
// there is no room, the labels with the lowest `prio` are dropped.
// One label space per series pane (D-072): every text a primitive draws on the pane claims a
// media-px box first and is skipped when it would overlap a box already claimed in this paint
// or a right-edge pill (the pills are seeded first, so they always win). A paint's boxes are
// kept in `last` for the layout test.
const SPACES = new WeakMap();
class LabelSpace {
  // seeds: owner -> (ctx, W, H) => boxes always kept free (right-edge pills, left session pills)
  constructor() { this.boxes = []; this.last = []; this.fixed = []; this.open = false; this.seeds = new Map(); }
  claim(ctx, W, H, b, pad = 2) {
    if (!this.open) {
      this.open = true;
      this.boxes = [];
      ctx.save();
      try { this.fixed = [...this.seeds.values()].flatMap((f) => f(ctx, W, H)); } finally { ctx.restore(); }
      queueMicrotask(() => { this.open = false; this.last = this.boxes; });
    }
    if (b.x < 0 || b.y < 0 || b.x + b.w > W || b.y + b.h > H) return false;
    const hit = (o) => b.x < o.x + o.w + pad && o.x < b.x + b.w + pad && b.y < o.y + o.h + pad && o.y < b.y + b.h + pad;
    if (this.fixed.some(hit) || this.boxes.some(hit)) return false;
    this.boxes.push(b);
    return true;
  }
}
export function labelSpace(series) {
  let sp = SPACES.get(series);
  if (!sp) { sp = new LabelSpace(); SPACES.set(series, sp); }
  return sp;
}

export class PaneLabels {
  constructor() { this.items = []; this.compact = false; }
  attached({ series, requestUpdate }) {
    this.series = series; this.req = requestUpdate;
    labelSpace(series).seeds.set(this, (ctx, W, H) => this.rects(ctx, W, H).map((g) => ({ x: g.x, y: g.yi - PH / 2, w: g.w, h: PH, text: g.s, pill: true })));
  }
  detached() { if (this.series) labelSpace(this.series).seeds.delete(this); }
  set(items, compact) { this.items = items; this.compact = compact; if (this.req) this.req(); }
  // The pills as they will be drawn (media px).
  rects(ctx, W, H) {
    if (!this.items.length) return [];
    ctx.font = `600 ${FONT_PX}px ${token("--font")}`;
    return this.layout(H).map((g) => {
      const s = this.text(g);
      const w = Math.ceil(ctx.measureText(s).width) + 10;
      return { ...g, s, w, x: W - w - 2, yi: Math.round(g.y) };
    });
  }
  updateAllViews() {}
  text(g) {
    if (g.items[0].fmt) { // own formatter (HTF bands): edge pills show the nearest item only
      const its = g.clampDir ? [...g.items].sort((a, b) => (a.price - b.price) * -g.clampDir).slice(0, 1) : g.items;
      return its[0].fmt(its, g.clampDir, this.compact);
    }
    // merged position labels read "a·b entry"; other merged labels "pdVAL · pwVAL"
    const tags = [...new Set(g.items.map((i) => i.tag).filter(Boolean))];
    const base = [...new Set(g.items.map((i) => i.name).filter(Boolean))].join(" · ");
    const names = tags.length ? `${tags.join("·")} ${base}` : base;
    if (this.compact && !g.clampDir && !g.items.some((i) => i.price_always)) return names;
    let its = g.items;
    if (g.clampDir && its.length > 1) { // an edge pill shows the nearest price only
      its = [...its].sort((a, b) => (a.price - b.price) * -g.clampDir).slice(0, 1);
    }
    const prices = [...new Set(its.map((i) => i.text))].join(" / ");
    return `${g.clampDir < 0 ? "↑ " : g.clampDir > 0 ? "↓ " : ""}${names} ${prices}`.trim();
  }
  // Width the labels need: from the real layout once the chart has a price scale (merged
  // labels are wider than single ones), else an estimate from the single labels.
  maxWidth(H) {
    let w = 0;
    if (H && this.series && this.series.priceToCoordinate(this.items[0]?.price ?? 0) != null) {
      for (const g of this.layout(H)) w = Math.max(w, textWidth(this.text(g)));
    } else {
      for (const i of this.items) w = Math.max(w, textWidth(i.fmt ? i.fmt([i], -1, this.compact) : this.compact && !i.price_always ? `${i.tag || ""} ${i.name}` : `↑ ${i.tag || ""} ${i.name} ${i.text}`));
    }
    return Math.ceil(w) + 12;
  }
  layout(H) {
    const pts = [];
    for (const it of this.items) {
      let y0 = this.series.priceToCoordinate(it.price);
      if (y0 == null) continue;
      if (it.span) { // a band: the label sits at the middle of its visible part
        const ya = this.series.priceToCoordinate(it.span[1]), yb = this.series.priceToCoordinate(it.span[0]);
        if (ya != null && yb != null && yb >= 0 && ya <= H) y0 = (Math.max(ya, 0) + Math.min(yb, H)) / 2;
      }
      let clampDir = 0;
      if (y0 < 0 || y0 > H) {
        if (!it.clamp) continue;
        clampDir = y0 < 0 ? -1 : 1;
      }
      pts.push({ it, y: Math.min(Math.max(y0, PH / 2 + 1), H - PH / 2 - 1), clampDir });
    }
    pts.sort((a, b) => a.y - b.y);
    const groups = [];
    for (const p of pts) {
      const g = groups[groups.length - 1];
      const near = p.it.mergePx ?? PH; // closer than this: one label; else offset with a leader
      const same = g && p.it.group && g.group === p.it.group && (p.clampDir
        ? g.clampDir === p.clampDir // off-range labels of one group: one edge pill
        : !g.clampDir && p.y - g.ys[g.ys.length - 1] < near);
      if (same && (!p.it.exact || g.items.every((i) => i.text === p.it.text))) {
        g.items.push(p.it); g.ys.push(p.y);
        g.prio = Math.max(g.prio, p.it.prio || 0);
      } else {
        groups.push({ items: [p.it], ys: [p.y], clampDir: p.clampDir, group: p.it.group, prio: p.it.prio || 0, bg: p.it.bg, fg: p.it.fg });
      }
    }
    for (const g of groups) { g.y0 = g.ys.reduce((a, b) => a + b, 0) / g.ys.length; g.y = g.y0; }
    const cap = Math.max(1, Math.floor((H - 2) / (PH + GAP)));
    while (groups.length > cap) { // drop the least important labels until they fit
      let k = 0;
      groups.forEach((g, i) => { if (g.prio < groups[k].prio) k = i; });
      groups.splice(k, 1);
    }
    for (let i = 0; i < groups.length; i++) {
      const lo = i ? groups[i - 1].y + PH + GAP : PH / 2 + 1;
      groups[i].y = Math.max(groups[i].y, lo);
    }
    for (let i = groups.length - 1; i >= 0; i--) {
      const hi = i < groups.length - 1 ? groups[i + 1].y - PH - GAP : H - PH / 2 - 1;
      groups[i].y = Math.min(groups[i].y, hi);
    }
    return groups;
  }
  paneViews() {
    const self = this;
    return [{
      zOrder: () => "top",
      renderer: () => ({
        draw(target) {
          target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
            if (!self.series) return;
            const W = mediaSize.width, H = mediaSize.height;
            const gs = self.rects(ctx, W, H);
            ctx.textBaseline = "middle";
            const widest = gs.reduce((m, g) => Math.max(m, g.w + 2), 0);
            const xl = W - widest; // left edge of the label column
            // leaders first (pills are drawn over them): price level -> column -> pill
            for (const g of gs) {
              if (Math.abs(g.y - g.y0) <= 1.5 || g.clampDir) continue;
              const yt = Math.round(g.y0) + 0.5;
              ctx.strokeStyle = g.items[0].lc || g.bg; ctx.lineWidth = 1;
              ctx.beginPath(); ctx.moveTo(xl - 14, yt); ctx.lineTo(xl - 8, yt); ctx.lineTo(xl - 2, g.yi + 0.5); ctx.lineTo(g.x, g.yi + 0.5); ctx.stroke();
            }
            for (const g of gs) {
              ctx.fillStyle = g.bg;
              ctx.beginPath();
              if (ctx.roundRect) ctx.roundRect(g.x, g.yi - PH / 2, g.w, PH, 4); else ctx.rect(g.x, g.yi - PH / 2, g.w, PH);
              ctx.fill();
              ctx.fillStyle = g.fg;
              ctx.fillText(g.s, g.x + 5, g.yi + 0.5);
            }
            self.drawnWidth = widest; // the POI band labels keep clear of this
            self.drawn = gs.map((g) => ({ x: g.x, y: g.yi - PH / 2, w: g.w, h: PH, text: g.s }));
          });
        },
      }),
    }];
  }
}

// ---------------------------------------------------------------- D-072: his indicators

// x of a time (s) on a pane: the bar holding it, interpolated inside the bar (killzones,
// session lines and big trades fall inside bars).
function xAt(chart, times, t) {
  const n = times.length, sc = chart.timeScale();
  if (!n) return null;
  if (t < times[0]) return null;
  let lo = 0, hi = n - 1;
  while (lo < hi) { const m = (lo + hi + 1) >> 1; if (times[m] <= t) lo = m; else hi = m - 1; }
  const x0 = sc.timeToCoordinate(times[lo]);
  if (x0 == null) return null;
  const span = lo + 1 < n ? times[lo + 1] - times[lo] : (n > 1 ? times[n - 1] - times[n - 2] : 60);
  const x1 = lo + 1 < n ? sc.timeToCoordinate(times[lo + 1]) : x0 + sc.options().barSpacing;
  return x0 + Math.min(1, (t - times[lo]) / span) * ((x1 ?? x0) - x0);
}

// A pane-wide primitive with media-space drawing; subclasses implement draw(ctx, W, H).
class MediaPrimitive {
  constructor(z = "bottom") { this.z = z; this.on = true; }
  attached({ chart, series, requestUpdate }) { this.chart = chart; this.series = series; this.req = requestUpdate; }
  detached() {}
  update() { if (this.req) this.req(); }
  updateAllViews() {}
  // draw `text` at (x, y) (top-left of its box, media px) when its box is free
  label(ctx, W, H, text, x, y, color) {
    const w = ctx.measureText(text).width, h = 12;
    if (!labelSpace(this.series).claim(ctx, W, H, { x, y, w, h, text })) return false;
    ctx.fillStyle = color; ctx.textBaseline = "top"; ctx.fillText(text, x, y);
    return true;
  }
  paneViews() {
    const self = this;
    return [{
      zOrder: () => self.z,
      renderer: () => ({
        draw(target) {
          target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
            if (!self.chart || !self.series || !self.on) return;
            ctx.save();
            try { self.draw(ctx, mediaSize.width, mediaSize.height); } finally { ctx.restore(); }
          });
        },
      }),
    }];
  }
}

// ICT killzones: shaded columns with the session name at the top, and each finished session's
// high / low as a dashed line from its end until the first minute beyond it ("taken").
export class Killzones extends MediaPrimitive {
  constructor() { super("bottom"); this.s = []; this.times = []; this.lastT = 0; this.limit = () => null; }
  set(sessions, times, lastT) { this.s = sessions || []; this.times = times; this.lastT = lastT; this.update(); }
  draw(ctx, W, H) {
    const col = token("--killzone"), fill = token("--killzone-bg");
    const names = { asia: "Azja", london: "Londyn", ny: "NY" };
    ctx.font = `600 10px ${token("--font")}`;
    ctx.textBaseline = "top";
    const n = this.times.length, drawn = [], xmax = this.limit() ?? W; // labels end left of the HTF strip
    const yday = n ? Math.floor(this.times[n - 1] / 86400) * 86400 - 86400 : 0;
    for (const s of this.s) {
      const a = xAt(this.chart, this.times, s.from), b = xAt(this.chart, this.times, Math.min(s.to, this.lastT));
      const x1 = a ?? (s.to > this.times[0] ? 0 : null);
      if (x1 != null && b != null && b > x1) {
        ctx.fillStyle = fill;
        ctx.fillRect(x1, 0, b - x1, H);
        if (b - x1 > 30) { ctx.globalAlpha = 0.8; this.label(ctx, W, H, names[s.name] || s.name, x1 + 4, 4, col); ctx.globalAlpha = 1; }
      }
      // session high / low (D-074): only sessions of today and yesterday (UTC days of the
      // newest bar); an untaken one runs to the right edge with its label, a taken one ends at
      // the taking candle without a label
      if (!s.done || s.from < yday) continue;
      const xe = xAt(this.chart, this.times, s.to) ?? (s.to <= this.times[0] ? 0 : null);
      if (xe == null) continue;
      for (const [px, taken, tag] of [[s.high, s.high_taken, "H"], [s.low, s.low_taken, "L"]]) {
        const y = this.series.priceToCoordinate(px);
        if (y == null || y < 0 || y > H) continue;
        const xt = taken ? xAt(this.chart, this.times, taken) : W;
        if (xt == null || xt <= xe) continue;
        ctx.strokeStyle = col; ctx.lineWidth = 1; ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(xe, Math.round(y) + 0.5); ctx.lineTo(xt, Math.round(y) + 0.5); ctx.stroke();
        ctx.setLineDash([]);
        const name = `${names[s.name] || s.name} ${tag}`;
        const labelled = !taken && xt - xe > 60 && xe + 3 + ctx.measureText(name).width < xmax - 4 && this.label(ctx, W, H, name, xe + 3, tag === "H" ? y - 13 : y + 1, col);
        drawn.push({ name, from: s.from, taken: taken || null, labelled: !!labelled });
      }
    }
    this.hl = drawn; // the session highs / lows drawn (layout test)
  }
}

// Big trades: bubbles at (time, price), area proportional to the notional, green buys / red sells.
// Volume bubbles (D-075): one circle per bar x price bucket at the bucket's price, area by the
// taker volume of Binance + Bybit perp, a pie of the buy (green) vs sell (red) share, the size
// (base units, compact) inside when the circle is big enough. Only the `max` largest in the
// visible range are drawn (largest first, the smaller on top). rows: [t s, price, size, buy,
// sell, binance, bybit].
export const compactQty = (v) => {
  const a = Math.abs(v);
  if (a >= 1e9) return `${(v / 1e9).toFixed(a >= 1e10 ? 0 : 1)}B`;
  if (a >= 1e6) return `${(v / 1e6).toFixed(a >= 1e7 ? 0 : 1)}M`;
  if (a >= 1e3) return `${(v / 1e3).toFixed(a >= 1e4 ? 0 : 1)}k`;
  if (a >= 100) return v.toFixed(0);
  if (a >= 10) return v.toFixed(1).replace(/\.0$/, "");
  return v.toFixed(2).replace(/0$/, "").replace(/\.0$/, "");
};
export class Bubbles extends MediaPrimitive {
  constructor() { super("top"); this.rows = []; this.times = []; this.max = 30; this.shown = []; }
  set(rows, times, max) { this.rows = rows || []; this.times = times; if (max) this.max = max; this.update(); }
  draw(ctx, W, H) {
    const vis = [];
    for (const row of this.rows) {
      const x = xAt(this.chart, this.times, row[0]), y = this.series.priceToCoordinate(row[1]);
      if (x == null || y == null || x < 0 || x > W || y < 0 || y > H) continue;
      vis.push({ x, y, row });
    }
    vis.sort((a, b) => b.row[2] - a.row[2]);
    const top = vis.length ? vis[0].row[2] : 1, small = W < 560;
    const r0 = small ? 5 : 7, r1 = small ? 12 : 18;
    const g = token("--green"), rd = token("--red"), ring = token("--bg");
    // largest first; a bubble whose centre would sit inside a larger one already kept is
    // skipped (a long timeframe packs several in one bar), so none hides another's number
    const keep = [];
    for (const b of vis) {
      if (keep.length >= this.max) break;
      b.r = r0 + (r1 - r0) * Math.sqrt(b.row[2] / top);
      if (keep.some((k) => Math.hypot(k.x - b.x, k.y - b.y) < k.r + 2)) continue;
      keep.push(b);
    }
    for (const b of keep) { // largest first: the smaller ones stay visible on top
      const { x, y, r, row } = b, share = row[2] > 0 ? row[3] / row[2] : 0;
      ctx.beginPath(); ctx.arc(x, y, r + 1.5, 0, 2 * Math.PI); ctx.fillStyle = ring; ctx.globalAlpha = 0.85; ctx.fill();
      ctx.globalAlpha = 0.88;
      ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI); ctx.fillStyle = rd; ctx.fill();
      if (share > 0) {
        ctx.beginPath(); ctx.moveTo(x, y); ctx.arc(x, y, r, -Math.PI / 2, -Math.PI / 2 + share * 2 * Math.PI); ctx.closePath();
        ctx.fillStyle = g; ctx.fill();
      }
      ctx.globalAlpha = 1;
      if (r >= 9) {
        const t = compactQty(row[2]);
        ctx.font = `700 ${r >= 13 ? 10 : 9}px ${token("--font")}`; ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.lineWidth = 3; ctx.strokeStyle = "rgba(0, 0, 0, 0.65)"; ctx.strokeText(t, x, y + 0.5);
        ctx.fillStyle = "#ffffff"; ctx.fillText(t, x, y + 0.5);
        ctx.textAlign = "start";
      }
    }
    this.shown = keep;
  }
  // the bubble under (x, y), the smallest first (drawn on top)
  hit(x, y) {
    if (!this.on) return null;
    let best = null;
    for (const b of this.shown) if (Math.hypot(b.x - x, b.y - y) <= b.r + 3 && (!best || b.r < best.r)) best = b;
    return best;
  }
}

// CRT marks (D-075): "CRT ▼" above the bar that closed back below the previous HTF candle's
// high after sweeping it, "CRT ▲" below the bar that closed back above its low.
export class TextMarks extends MediaPrimitive {
  constructor() { super("top"); this.marks = []; this.times = []; }
  set(marks, times) { this.marks = marks || []; this.times = times; this.update(); }
  draw(ctx, W, H) {
    ctx.font = `600 10px ${token("--font")}`;
    for (const m of this.marks) {
      const x = xAt(this.chart, this.times, m.t), y = this.series.priceToCoordinate(m.price);
      if (x == null || y == null || x < 0 || x > W || y < -12 || y > H + 12) continue;
      const t = `CRT ${m.dir < 0 ? "▼" : "▲"} ${m.tf}`, w = ctx.measureText(t).width;
      this.label(ctx, W, H, t, Math.round(x - w / 2), m.dir < 0 ? y - 16 : y + 4, token(m.dir < 0 ? "--red" : "--green"));
    }
  }
}

// Visible-range volume profile at the pane's left edge: each visible bar's volume spread
// evenly over its high-low range in ROWS price rows; POC (solid) and the 70 % value area
// VAH / VAL (dashed) across the pane.
export const VRVP_ROWS = 48;
export function vrvp(bars, vol, from, to, rows = VRVP_ROWS) {
  const i0 = Math.max(0, Math.floor(from)), i1 = Math.min(bars.length - 1, Math.ceil(to));
  let lo = Infinity, hi = -Infinity;
  for (let i = i0; i <= i1; i++) { if (vol[i] == null) continue; lo = Math.min(lo, bars[i][3]); hi = Math.max(hi, bars[i][2]); }
  if (!(hi > lo)) return null;
  const h = (hi - lo) / rows, v = new Array(rows).fill(0);
  for (let i = i0; i <= i1; i++) {
    const q = vol[i];
    if (q == null || !(q > 0)) continue;
    const a = Math.min(rows - 1, Math.floor((bars[i][3] - lo) / h)), b = Math.min(rows - 1, Math.floor((bars[i][2] - lo) / h));
    for (let k = a; k <= b; k++) v[k] += q / (b - a + 1);
  }
  let poc = 0;
  v.forEach((x, k) => { if (x > v[poc]) poc = k; });
  const total = v.reduce((s, x) => s + x, 0);
  let a = poc, b = poc, acc = v[poc];
  while (acc < 0.7 * total && (a > 0 || b < rows - 1)) {
    const up = b < rows - 1 ? v[b + 1] : -1, dn = a > 0 ? v[a - 1] : -1;
    if (up >= dn) { b++; acc += v[b]; } else { a--; acc += v[a]; }
  }
  return { lo, h, v, poc: lo + (poc + 0.5) * h, vah: lo + (b + 1) * h, val: lo + a * h, max: v[poc] };
}
export const vrvpWidth = (W) => Math.min(0.22 * W, 180); // widest histogram row (media px)
export class Vrvp extends MediaPrimitive {
  constructor() { super("bottom"); this.bars = []; this.vol = []; this.prof = null; }
  set(bars, vol) { this.bars = bars; this.vol = vol || []; this.update(); }
  draw(ctx, W, H) {
    const r = this.chart.timeScale().getVisibleLogicalRange();
    if (!r || !this.bars.length) return;
    const p = (this.prof = vrvp(this.bars, this.vol, r.from, r.to));
    if (!p) return;
    const wmax = vrvpWidth(W), col = token("--vrvp"), va = token("--vrvp-va");
    for (let k = 0; k < p.v.length; k++) {
      const ya = this.series.priceToCoordinate(p.lo + (k + 1) * p.h), yb = this.series.priceToCoordinate(p.lo + k * p.h);
      if (ya == null || yb == null) continue;
      const pr = p.lo + (k + 0.5) * p.h;
      ctx.fillStyle = pr >= p.val && pr <= p.vah ? va : col;
      ctx.fillRect(0, Math.min(ya, yb) + 0.5, (p.v[k] / p.max) * wmax, Math.max(1, Math.abs(yb - ya) - 1));
    }
    ctx.font = `600 10px ${token("--font")}`; ctx.textBaseline = "bottom";
    for (const [px, name, dash] of [[p.poc, "VRVP POC", []], [p.vah, "VRVP VAH", [2, 3]], [p.val, "VRVP VAL", [2, 3]]]) {
      const y = this.series.priceToCoordinate(px);
      if (y == null || y < 0 || y > H) continue;
      ctx.strokeStyle = token("--vrvp-line"); ctx.lineWidth = 1; ctx.setLineDash(dash);
      ctx.beginPath(); ctx.moveTo(0, Math.round(y) + 0.5); ctx.lineTo(wmax + 40, Math.round(y) + 0.5); ctx.stroke(); ctx.setLineDash([]);
      this.label(ctx, W, H, name, 4, y - 13, token("--vrvp-line"));
    }
  }
}

// Session VAH / POC / VAL (D-077): each line runs from the session anchor (13:30 UTC of the
// previous UTC day, the profile's start) to the right edge; its name and price sit in a small
// sky-blue pill at the line's LEFT end, inside the pane ("sesja VAH 53,650"; "VAH s" on phones).
// An anchor left of the visible range (or of the loaded bars) pins the pill to the pane's left
// edge, right of the VRVP histogram when that is on (`left(W)`). Pills closer than one pill
// step are stacked with a thin leader to their price; an off-scale level is pinned to the top /
// bottom edge with an arrow and no line. The pills are seeded into the pane's label space (no
// other text is drawn over them) and stay left of the right-edge pills / HTF strip (`reserve`).
export const SL_PH = 14, SL_STEP = 16; // pill height; min distance of two pill centres
// Left pills of levels at y0 (pts: {y0, w, clampDir, y = y0 clamped to the pane}): sorted by
// price, pushed apart to SL_STEP px (stacked), at x = the line's left end `lx` (+9 px with a
// leader when any is stacked), never right of `xmax`. Pure (layout test).
export function stackLeft(pts, H, lx, xmax) {
  pts.sort((a, b) => a.y - b.y);
  for (let i = 1; i < pts.length; i++) pts[i].y = Math.max(pts[i].y, pts[i - 1].y + SL_STEP);
  for (let i = pts.length - 1; i >= 0; i--) {
    const hi = i < pts.length - 1 ? pts[i + 1].y - SL_STEP : H - SL_PH / 2 - 1;
    pts[i].y = Math.min(pts[i].y, hi);
  }
  const stacked = pts.some((p) => !p.clampDir && Math.abs(p.y - p.y0) > 1.5);
  for (const p of pts) {
    p.y = Math.round(p.y);
    p.lx = lx; p.x = Math.max(0, Math.min(lx + (stacked ? 9 : 3), xmax - p.w));
    p.lead = !p.clampDir && Math.abs(p.y - p.y0) > 1.5;
  }
  return pts;
}
export class SessionLevels extends MediaPrimitive {
  constructor() {
    super("top"); this.lv = null; this.times = []; this.fmt = String; this.drawn = [];
    this.left = () => 0; this.reserve = () => 0; this.compact = () => false;
  }
  attached(p) {
    super.attached(p);
    labelSpace(p.series).seeds.set(this, (ctx, W, H) => this.rects(ctx, W, H).map((r) => ({ x: r.x, y: r.y - SL_PH / 2, w: r.w, h: SL_PH, text: r.s, pill: true })));
  }
  detached() { if (this.series) labelSpace(this.series).seeds.delete(this); }
  // lv: {vah, poc, val, anchor (s)}; times: bar open times (s); fmt: price -> text
  set(lv, times, fmt) { this.lv = lv; this.times = times || []; if (fmt) this.fmt = fmt; this.update(); }
  // anchor x (media px): -Infinity when it lies before the loaded bars, null when right of the pane
  anchorX(W) {
    const t = this.lv.anchor, n = this.times.length;
    if (!n || t < this.times[0]) return -Infinity;
    const x = xAt(this.chart, this.times, t);
    return x == null || x > W ? null : x;
  }
  rects(ctx, W, H) {
    if (!this.on || !this.lv || !this.series || !this.chart) return [];
    const xa = this.anchorX(W);
    if (xa == null) return [];
    ctx.font = `600 10px ${token("--font")}`;
    const compact = this.compact();
    const pts = [];
    for (const [k, name] of [["vah", "VAH"], ["poc", "POC"], ["val", "VAL"]]) {
      const price = this.lv[k], y0 = price == null ? null : this.series.priceToCoordinate(price);
      if (y0 == null) continue;
      const clampDir = y0 < 0 ? -1 : y0 > H ? 1 : 0;
      const s = `${clampDir < 0 ? "↑ " : clampDir > 0 ? "↓ " : ""}${compact ? `${name} s` : `sesja ${name} ${this.fmt(price)}`}`;
      pts.push({ k, price, y0, clampDir, s, w: Math.ceil(ctx.measureText(s).width) + 10,
        y: Math.min(Math.max(y0, SL_PH / 2 + 1), H - SL_PH / 2 - 1) });
    }
    return stackLeft(pts, H, Math.max(xa, this.left(W), 0), W - this.reserve() - 4);
  }
  draw(ctx, W, H) {
    const pts = this.rects(ctx, W, H), col = token("--session-vp");
    const xa = pts.length ? this.anchorX(W) : null;
    ctx.lineWidth = 1; ctx.strokeStyle = col;
    for (const p of pts) { // the level line, from the anchor (or the pane's left edge)
      if (p.clampDir) continue;
      const y = Math.round(p.y0) + 0.5;
      ctx.beginPath(); ctx.moveTo(Math.max(xa, 0), y); ctx.lineTo(W, y); ctx.stroke();
    }
    for (const p of pts) { // leaders of stacked pills: price -> pill
      if (!p.lead) continue;
      ctx.beginPath(); ctx.moveTo(p.lx, Math.round(p.y0) + 0.5); ctx.lineTo(p.x - 3, p.y + 0.5); ctx.lineTo(p.x, p.y + 0.5); ctx.stroke();
    }
    ctx.textBaseline = "middle";
    for (const p of pts) {
      ctx.fillStyle = token("--surface-3");
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(p.x, p.y - SL_PH / 2, p.w, SL_PH, 4); else ctx.rect(p.x, p.y - SL_PH / 2, p.w, SL_PH);
      ctx.fill();
      ctx.strokeStyle = col; ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(p.x + 0.5, p.y - SL_PH / 2 + 0.5, p.w - 1, SL_PH - 1, 4); else ctx.rect(p.x + 0.5, p.y - SL_PH / 2 + 0.5, p.w - 1, SL_PH - 1);
      ctx.stroke();
      ctx.fillStyle = col; ctx.fillText(p.s, p.x + 5, p.y + 0.5);
    }
    // layout test: the pills as drawn (media px) and where each line starts
    this.drawn = pts.map((p) => ({ x: p.x, y: p.y - SL_PH / 2, w: p.w, h: SL_PH, text: p.s, y0: p.y0, lx: p.lx, xa: Number.isFinite(xa) ? xa : null, clamp: p.clampDir, lead: p.lead }));
  }
}

// The last 4H and 1D candles, small, in an inset at the pane's top right (left of the label
// column), each group on its own price scale.
// HTF candle strip (D-074, upgraded D-075 after the trader's "ICT HTF Candles"): two sets of
// higher-timeframe candles right of the newest candle on the chart's own price scale (per chart
// timeframe: 1m -> 15m + 4H, 5m -> 1H + 4H, 15m-1h -> 4H + D, 4h -> D + W), the last 4 of each
// (3 on narrower panes), the forming one outlined; monochrome bodies with light borders >= 12 px
// wide, wicks; under each set its timeframe and the countdown to the forming candle's close.
// Open time / OHLC on hover (`hit`). `reserve()`: px of the right-edge price pills; the strip
// stays left of them. Hidden while the newest candle is out of view, and when `fits(W)` says the
// candles would get too little room (phones).
export function htfStripSpec(W) {
  if (W >= 1100) return { n: 4, cw: 14, pitch: 30, fs: 10, pad: 12, gap: 14 };
  if (W >= 560) return { n: 3, cw: 12, pitch: 26, fs: 10, pad: 10, gap: 10 };
  return { n: 3, cw: 12, pitch: 22, fs: 10, pad: 6, gap: 8 };
}
export function htfStripWidth(k, sets = 2) { return k.pad + sets * k.n * k.pitch + (sets - 1) * k.gap; }
const two = (x) => String(x).padStart(2, "0");
export function untilText(ms, long) {
  if (!(ms > 0)) return long ? "zamknięcie teraz" : "teraz";
  const m = Math.ceil(ms / 60000), d = Math.floor(m / 1440), h = Math.floor((m % 1440) / 60), mm = m % 60;
  const t = d ? `${d}d ${h}h` : h ? `${h}h ${mm}m` : `${mm}m`;
  return long ? `zamknięcie za ${t}` : `za ${t}`;
}
export class HtfInset extends MediaPrimitive {
  constructor() {
    super("top"); this.sets = []; this.times = []; this.reserve = () => 0; this.fits = () => true; this.info = null;
    this.now = () => Date.now(); // the app passes the server clock (countdown: display only)
  }
  set(sets, reserve, times) { this.sets = sets || []; if (reserve) this.reserve = reserve; if (times) this.times = times; this.update(); }
  draw(ctx, W, H) {
    this.info = null;
    const n = this.times.length;
    if (!this.sets.length || !n || !this.fits(W)) return;
    const k = htfStripSpec(W);
    const groups = this.sets.map((g) => ({ ...g, cs: (g.candles || []).slice(-k.n) })).filter((g) => g.cs.length);
    if (!groups.length) return;
    const sc = this.chart.timeScale(), xl = sc.timeToCoordinate(this.times[n - 1]);
    if (xl == null || xl < 0 || xl > W) return; // scrolled back in history
    const w = k.pad + groups.reduce((a, g) => a + g.cs.length * k.pitch, 0) + (groups.length - 1) * k.gap;
    const x0 = Math.max(0, Math.min(xl + sc.options().barSpacing / 2 + 6, W - this.reserve() - w - 4));
    ctx.fillStyle = token("--inset-bg"); ctx.fillRect(x0, 0, w, H);
    ctx.fillStyle = token("--border"); ctx.fillRect(Math.round(x0), 0, 1, H);
    const y = (v) => this.series.priceToCoordinate(v);
    ctx.textBaseline = "top"; ctx.textAlign = "center";
    const info = { x0, w, W, cw: k.cw, candles: [] }, now = this.now(); // countdown: display only
    let x = x0 + k.pad / 2;
    groups.forEach((g, gi) => {
      if (gi) {
        ctx.fillStyle = token("--border"); ctx.fillRect(Math.round(x + k.gap / 2), 8, 1, H - 16);
        x += k.gap;
      }
      const gw = g.cs.length * k.pitch, gx = x + gw / 2;
      const last = g.cs[g.cs.length - 1], closeMs = (last[0] + g.step) * 1000;
      ctx.font = `700 ${k.fs + 1}px ${token("--font")}`; ctx.fillStyle = token("--text-2");
      ctx.fillText(g.label, gx, H - 2 * k.fs - 12);
      ctx.font = `500 ${k.fs}px ${token("--font")}`;
      let cd = untilText(closeMs - now, true);
      if (ctx.measureText(cd).width > gw - 2) cd = untilText(closeMs - now, false);
      ctx.fillStyle = token("--muted"); ctx.fillText(cd, gx, H - k.fs - 6);
      g.cs.forEach((b, i) => {
        const cx = Math.round(x + k.pitch / 2), bx = cx - k.cw / 2;
        const yo = y(b[1]), yh = y(b[2]), yl = y(b[3]), yc = y(b[4]);
        const forming = i === g.cs.length - 1;
        if ([yo, yh, yl, yc].every((v) => v != null)) {
          const up = b[4] >= b[1], top = Math.min(yo, yc), hb = Math.max(1, Math.abs(yc - yo));
          ctx.fillStyle = token("--candle-wick");
          ctx.fillRect(cx - 0.75, Math.min(yh, yl), 1.5, Math.max(1, Math.abs(yl - yh)));
          ctx.fillStyle = token(up ? "--candle-up" : "--candle-down");
          ctx.fillRect(bx, top, k.cw, hb);
          ctx.strokeStyle = token("--candle-down-border"); ctx.lineWidth = 1; // light border on both
          ctx.strokeRect(bx + 0.5, top + 0.5, k.cw - 1, Math.max(0, hb - 1));
          if (forming) {
            ctx.strokeStyle = token("--accent"); ctx.setLineDash([2, 2]);
            ctx.strokeRect(bx - 3.5, Math.min(yh, yl) - 3.5, k.cw + 7, Math.abs(yl - yh) + 7);
            ctx.setLineDash([]);
          }
          info.candles.push({ tf: g.label, x: bx, w: k.cw, y0: Math.min(yh, yl), y1: Math.max(yh, yl), t: b[0], step: g.step, ohlc: b.slice(1), forming, closeMs });
        }
        x += k.pitch;
      });
    });
    ctx.textAlign = "start";
    this.info = info;
  }
  // the strip candle under (x, y), for the hover tooltip
  hit(x, y) {
    if (!this.on || !this.info) return null;
    return this.info.candles.find((c) => x >= c.x - 5 && x <= c.x + c.w + 5 && y >= c.y0 - 6 && y <= c.y1 + 6) || null;
  }
}

// Divergence segments between two pivots on any pane: {t1, v1, t2, v2, color, dash, label}.
export class Segments extends MediaPrimitive {
  constructor() { super("top"); this.segs = []; this.times = []; }
  set(segs, times) { this.segs = segs || []; this.times = times; this.update(); }
  draw(ctx, W, H) {
    ctx.font = `600 10px ${token("--font")}`;
    for (const s of this.segs) {
      const x1 = xAt(this.chart, this.times, s.t1), x2 = xAt(this.chart, this.times, s.t2);
      const y1 = this.series.priceToCoordinate(s.v1), y2 = this.series.priceToCoordinate(s.v2);
      if (x1 == null || x2 == null || y1 == null || y2 == null) continue;
      ctx.strokeStyle = s.color; ctx.lineWidth = 1.5; ctx.setLineDash(s.dash ? [4, 3] : []);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); ctx.setLineDash([]);
      if (s.label) { // beside the second pivot, away from the price; else on the other side
        const tw = ctx.measureText(s.label).width, x = Math.min(x2 + 4, W - tw - 2);
        if (!this.label(ctx, W, H, s.label, x, s.up ? y2 - 15 : y2 + 3, s.color)) this.label(ctx, W, H, s.label, x2 - tw - 4, s.up ? y2 - 15 : y2 + 3, s.color);
      }
    }
  }
}
