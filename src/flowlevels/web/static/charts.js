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
    priceLineStyle: 1, // dotted: dashed lines are previous-period levels only (D-073)
    lastValueVisible: false, // the last price is a pane label (PaneLabels): the axis keeps only ticks
  });
  watchThinBars(chart, s);
  return s;
}

export function emaSeries(chart, kind) {
  return chart.addLineSeries({
    color: kind === "4h" ? token("--ema4") : token("--emad"),
    lineWidth: 2, // 2 px only for the EMAs and the last price (D-073)
    lineStyle: 0,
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
              ctx.font = `600 ${Math.round(11 * vr)}px ${token("--font")}`;
              const tw = b.label ? ctx.measureText(b.label).width / hr : 0;
              const reserve = typeof self.reserve === "function" ? self.reserve() : self.reserve || 0;
              const xr = Math.min(x2, width - reserve - 6) - 6;
              const fits = xr - tw >= Math.max(x1, 0) + 4 && ly > 6 && ly < H - 6;
              const box = { x: xr - tw, y: ly - 7, w: tw, h: 14, text: b.label };
              if (b.label && h >= 12 && fits && labelSpace(self.series).claim(ctx, width, H, box)) {
                labels.push({ ...box, color: b.text, alpha: b.alpha ?? 1, ly });
              }
              ctx.globalAlpha = 1;
            }
            self.tags = labels; // tags (media px), read by the layout test; drawn in the top view
          });
        },
      }),
    }, { // the tags are labels: drawn above the candles, VRVP and lines (D-073), on a plate
      zOrder: () => "top",
      renderer: () => ({
        draw(target) {
          target.useMediaCoordinateSpace(({ context: ctx }) => {
            ctx.save();
            ctx.font = `600 11px ${token("--font")}`;
            ctx.textBaseline = "middle";
            for (const t of self.tags || []) {
              ctx.globalAlpha = 0.8;
              ctx.fillStyle = token("--surface");
              ctx.fillRect(t.x - 4, t.ly - 8, t.w + 8, 16);
              ctx.globalAlpha = t.alpha;
              ctx.fillStyle = t.color;
              ctx.fillText(t.text, t.x, t.ly);
            }
            ctx.restore();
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

// A displayed HTF band: D styling (stronger fill, 2px border) when it holds a daily zone,
// else 4H (lighter fill, 1px border); drawn from its oldest zone to the right edge, no label
// inside the chart (the right-edge label names it).
export function htfGroupBand(g, bias = 0) {
  const long = g.dir > 0, k = g.d ? "d" : "4h", against = bias !== 0 && g.dir !== bias;
  const n = g.zones.length;
  return {
    top: g.high, bottom: g.low, from: Math.floor(g.created / 1000), to: null, dir: g.dir,
    fill: token(`--zone-htf-${k}-${long ? "long" : "short"}`), edge: token(`--zone-htf-${k}-${long ? "long" : "short"}-edge`),
    text: long ? token("--zone-long-text") : token("--zone-short-text"),
    label: zoneTag(g.dir, htfTfs(g.zones), n > 1 ? `połączone ×${n}` : "świeża", against),
    outline: true, lw: g.d ? 2 : 1, minPx: 4, hgroup: g, tip: true, alpha: against ? BIAS_DIM : 1,
  };
}

// Zones as displayed bands (D-073): H1 / M30 POIs and fresh HTF zones of one side merged
// where they overlap (HTF with HTF also when closer than `gap`), so each price area is one
// band with one tag ("▼ SHORT · 1H + 4H · połączone ×2"). Tested zones lighter than fresh,
// against the daily bias at BIAS_DIM.
export const TESTED_DIM = 0.55;
export function groupZones(cands, gap = 0) {
  const out = [];
  for (const dir of [-1, 1]) {
    let cur = null;
    for (const z of cands.filter((x) => x.dir === dir).sort((a, b) => a.lo - b.lo)) {
      const htfOnly = (g) => !g.pois.length;
      if (cur && (z.lo <= cur.hi || (htfOnly(cur) && htfOnly(z) && z.lo - cur.hi < gap))) {
        cur.hi = Math.max(cur.hi, z.hi);
        cur.from = Math.min(cur.from, z.from);
        cur.pois.push(...z.pois); cur.htf.push(...z.htf); cur.n += 1;
        cur.fresh = cur.fresh || z.fresh;
        for (const t of z.tfs) if (!cur.tfs.includes(t)) cur.tfs.push(t);
      } else {
        cur = { ...z, pois: [...z.pois], htf: [...z.htf], tfs: [...z.tfs], n: 1 };
        out.push(cur);
      }
    }
  }
  const order = ["30M", "1H", "4H", "D"];
  for (const g of out) {
    g.tfs.sort((a, b) => (order.indexOf(a) + 1 || 9) - (order.indexOf(b) + 1 || 9));
    g.d = g.htf.some((z) => z.tf === "1d");
  }
  return out;
}
// The nearest `n` groups above and `n` below the price (a group holding the price counts on
// its side: supply above, demand below); n = Infinity: all.
export function pickZones(groups, px, n = 3) {
  const above = (g) => g.lo > px || (g.hi >= px && g.dir < 0);
  const up = groups.filter(above).sort((a, b) => a.lo - b.lo);
  const dn = groups.filter((g) => !above(g)).sort((a, b) => b.hi - a.hi);
  return { shown: [...dn.slice(0, n).reverse(), ...up.slice(0, n)], up: up[0] || null, dn: dn[0] || null };
}
export function zoneBand(g, bias = 0) {
  const long = g.dir > 0, side = long ? "long" : "short", against = bias !== 0 && g.dir !== bias;
  const htf = g.htf.length > 0, k = g.d ? "d" : "4h";
  const state = g.n > 1 ? `połączone ×${g.n}` : g.fresh ? "świeża" : "testowana";
  return {
    top: g.hi, bottom: g.lo, from: g.from, to: null, dir: g.dir,
    fill: token(htf ? `--zone-htf-${k}-${side}` : `--zone-${side}`),
    edge: token(htf ? `--zone-htf-${k}-${side}-edge` : `--zone-${side}-edge`),
    text: token(`--zone-${side}-text`),
    label: zoneTag(g.dir, g.tfs.join(" + "), state, against),
    outline: htf, lw: g.d ? 2 : 1, minPx: 4, tip: true, zgroup: g, hgroup: htf ? { zones: g.htf, dir: g.dir } : undefined,
    alpha: (against ? BIAS_DIM : 1) * (g.fresh ? 1 : TESTED_DIM),
  };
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
  constructor() { this.boxes = []; this.last = []; this.fixed = []; this.open = false; this.seed = null; }
  claim(ctx, W, H, b, pad = 2) {
    if (!this.open) {
      this.open = true;
      this.boxes = [];
      ctx.save();
      try { this.fixed = this.seed ? this.seed(ctx, W, H) : []; } finally { ctx.restore(); }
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
    labelSpace(series).seed = (ctx, W, H) => this.rects(ctx, W, H).map((g) => ({ x: g.x, y: g.yi - PH / 2, w: g.w, h: PH, text: g.s, pill: true }));
  }
  detached() {}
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
  // Items merged into label groups (y0 = their mean y; y = y0 before spacing).
  groupsOf(H) {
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
    return groups;
  }
  layout(H) {
    const groups = this.groupsOf(H);
    const cap = Math.max(1, Math.floor((H - 2) / (PH + GAP)));
    while (groups.length > cap) { // drop the least important labels until they fit
      let k = 0;
      groups.forEach((g, i) => { if (g.prio < groups[k].prio) k = i; });
      groups.splice(k, 1);
    }
    return this.place(groups, H);
  }
  // Push the groups apart (one label height + gap) inside the pane.
  place(groups, H) {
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

// ---------------------------------------------------------------- D-072 / D-073: overlays
//
// Layer order on the price pane, bottom -> top (D-073): killzone shading, zone bands, VRVP,
// VWAP band fill, level lines (all "bottom" primitives, drawn in the order they are attached),
// candles, EMA / VWAP lines (series), divergence lines, big-trade bubbles, HTF candle strip
// ("top" primitives), price-axis labels (AxisLabels, on the axis itself).

export const LABEL_PX = 11; // one type scale: axis and in-chart labels 11 px (D-073)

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

export function rgba(hex, a) {
  const h = String(hex).replace("#", "");
  if (h.length !== 6) return hex;
  const n = parseInt(h, 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

// A pane-wide primitive with media-space drawing; subclasses implement draw(ctx, W, H).
class MediaPrimitive {
  constructor(z = "bottom") { this.z = z; this.on = true; }
  attached({ chart, series, requestUpdate }) { this.chart = chart; this.series = series; this.req = requestUpdate; }
  detached() {}
  update() { if (this.req) this.req(); }
  updateAllViews() {}
  // draw `text` with its top-left at (x, y) (media px) when its box is free
  label(ctx, W, H, text, x, y, color) {
    const w = ctx.measureText(text).width, h = LABEL_PX + 3;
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

// ---------------------------------------------------------------- price-axis labels (D-073)

// Labels ON the price axis, TradingView style (series-primitive axis views; the library widens
// the axis to the longest text). Same items, merging and clamping as PaneLabels, plus a budget:
// at most `budget` labels, the lowest `prio` dropped first (equal prio: the farthest from the
// last price); items with `hoverOnly` (and dropped ones) show only while the crosshair is on
// their price. The library does not keep primitive axis labels apart, so the layout does.
export const AXIS_LABEL_H = 16; // drawn height of an axis label at 11 px (media px)
export class AxisLabels extends PaneLabels {
  constructor() { super(); this.budget = 10; this.hoverY = null; this.drawn = []; this.priceY = null; }
  attached({ chart, series, requestUpdate }) { this.chart = chart; this.series = series; this.req = requestUpdate; }
  // compact (phones): the label is the price only, its colour names the level (TradingView
  // style); the hovered label shows its name
  set(items, budget, priceY = null, compact = false) { this.items = items; this.budget = budget; this.priceY = priceY; this.compact = compact; if (this.req) this.req(); }
  hover(y) {
    const v = y == null ? null : Math.round(y);
    if (v === this.hoverY) return;
    this.hoverY = v;
    if (this.req) this.req();
  }
  paneViews() { return []; }
  // Widest label any item can produce (the axis width is fixed to it, so a hover label never
  // makes the chart jump).
  // (A merged label is at most two names, else "first +n": its width stays bounded.)
  widest() {
    let w = 0;
    for (const i of this.items) w = Math.max(w, textWidth(this.compact ? `↑ ${i.text}` : i.fmt ? i.fmt([i, i, i], -1, false) : `↑ ${i.tag || ""} ${i.name} +9 ${i.text}`));
    return Math.ceil(w) + 14;
  }
  text(g) {
    if (this.compact) {
      const it = g.clampDir ? [...g.items].sort((a, b) => (a.price - b.price) * -g.clampDir)[0] : g.items[0];
      return `${g.clampDir < 0 ? "↑ " : g.clampDir > 0 ? "↓ " : ""}${it.text}`;
    }
    const names = [...new Set(g.items.map((i) => i.name).filter(Boolean))];
    if (g.items[0].fmt || names.length < 2) return super.text(g);
    const it = g.clampDir ? [...g.items].sort((a, b) => (a.price - b.price) * -g.clampDir)[0] : g.items[0];
    return `${g.clampDir < 0 ? "↑ " : g.clampDir > 0 ? "↓ " : ""}${names[0]} +${names.length - 1} ${it.text}`;
  }
  layout(H) {
    const all = this.groupsOf(H);
    const py = this.priceY != null ? this.series.priceToCoordinate(this.priceY) : null;
    const base = all.filter((g) => !g.items.every((i) => i.hoverOnly));
    const drop = (arr) => {
      let k = 0;
      arr.forEach((g, i) => {
        const a = arr[k];
        if (g.prio < a.prio || (g.prio === a.prio && py != null && Math.abs(g.y0 - py) > Math.abs(a.y0 - py))) k = i;
      });
      arr.splice(k, 1);
    };
    while (base.length > this.budget) drop(base);
    const hov = (g) => this.hoverY != null && !g.clampDir && Math.abs(g.y0 - this.hoverY) <= 6;
    let gs = [...base, ...all.filter((g) => !base.includes(g) && hov(g))].sort((a, b) => a.y0 - b.y0);
    const cap = Math.max(1, Math.floor((H - 2) / (PH + GAP)));
    while (gs.length > cap) drop(gs);
    gs = gs.map((g) => ({ ...g, y: g.y0 }));
    return this.place(gs, H);
  }
  priceAxisViews() {
    if (!this.series || !this.chart || !this.items.length) { this.drawn = []; return []; }
    const H = this.chart.paneSize().height;
    if (!H) return [];
    const gs = this.layout(H).map((g) => ({ y: g.y, s: this.text(g), bg: g.bg, fg: g.fg }));
    this.drawn = gs.map((g) => ({ axis: true, x: 0, y: g.y - AXIS_LABEL_H / 2, w: textWidth(g.s) + 10, h: AXIS_LABEL_H, text: g.s }));
    return gs.map((g) => ({
      coordinate: () => g.y, text: () => g.s, textColor: () => g.fg, backColor: () => g.bg,
      visible: () => true, tickVisible: () => false,
    }));
  }
}

// ---------------------------------------------------------------- level lines (D-073)

// Horizontal level lines drawn BELOW the candles (price lines of a series are drawn above
// them): [{ price, color, width, dash }]. 1 px for levels; dashed only for previous periods.
export class Levels extends MediaPrimitive {
  constructor() { super("bottom"); this.lines = []; }
  set(lines) { this.lines = lines || []; this.update(); }
  draw(ctx, W, H) {
    for (const l of this.lines) {
      const y = this.series.priceToCoordinate(l.price);
      if (y == null || y < -1 || y > H + 1) continue;
      const w = l.width || 1, yy = Math.round(y) + (w % 2 ? 0.5 : 0);
      ctx.strokeStyle = l.color; ctx.lineWidth = w; ctx.setLineDash(l.dash || []);
      ctx.beginPath(); ctx.moveTo(0, yy); ctx.lineTo(W, yy); ctx.stroke();
    }
    ctx.setLineDash([]);
  }
}

// ---------------------------------------------------------------- sessions (D-073)

export const SESSION_NAMES = { asia: "Azja", london: "Londyn", ny: "NY" };
export const SESSION_TOK = { asia: "--kz-asia", london: "--kz-london", ny: "--kz-ny" };

// ICT killzones: a very light fill per session in its own muted hue and the session's name once
// at the top of its band (muted text after a small square in the hue). Session high / low
// lines (`lines`: { name, price, from, to, dash }) run from the session's end until the candle
// that takes them (`to`) or the right edge; they carry no in-chart label.
export class Killzones extends MediaPrimitive {
  constructor() { super("bottom"); this.s = []; this.lines = []; this.times = []; this.lastT = 0; }
  set(sessions, lines, times, lastT) { this.s = sessions || []; this.lines = lines || []; this.times = times; this.lastT = lastT; this.update(); }
  draw(ctx, W, H) {
    ctx.font = `500 ${LABEL_PX}px ${token("--font")}`;
    for (const s of this.s) {
      const a = xAt(this.chart, this.times, s.from), b = xAt(this.chart, this.times, Math.min(s.to, this.lastT));
      const x1 = a ?? (s.to > this.times[0] ? 0 : null);
      if (x1 == null || b == null || b <= x1) continue;
      ctx.fillStyle = token(SESSION_TOK[s.name] + "-bg");
      ctx.fillRect(x1, 0, b - x1, H);
      const name = SESSION_NAMES[s.name] || s.name;
      if (b - x1 > ctx.measureText(name).width + 18 && this.label(ctx, W, H, name, x1 + 13, 5, token("--muted"))) {
        ctx.fillStyle = token(SESSION_TOK[s.name]);
        ctx.fillRect(x1 + 5, 8, 6, 6);
      }
    }
    for (const l of this.lines) {
      const y = this.series.priceToCoordinate(l.price);
      if (y == null || y < 0 || y > H) continue;
      const xe = xAt(this.chart, this.times, l.from) ?? (l.from <= this.times[0] ? 0 : null);
      const xt = l.to ? xAt(this.chart, this.times, l.to) : W;
      if (xe == null || xt == null || xt <= xe) continue;
      ctx.strokeStyle = token(SESSION_TOK[l.name]); ctx.lineWidth = 1; ctx.setLineDash(l.dash ? [4, 4] : []);
      ctx.beginPath(); ctx.moveTo(xe, Math.round(y) + 0.5); ctx.lineTo(xt, Math.round(y) + 0.5); ctx.stroke();
    }
    ctx.setLineDash([]);
  }
}

// ---------------------------------------------------------------- big trades (D-073)

// Bubbles at (time, price): radius from the notional (3..14 px), green buy / red sell at 60 %
// opacity with a surface ring; only the `n` largest prints in view. `hit(x, y)` -> the print.
export const BUBBLE_R = [3, 14];
export class Bubbles extends MediaPrimitive {
  constructor() { super("top"); this.rows = []; this.times = []; this.min = 1; this.n = 30; this.hits = []; this.shown = 0; }
  set(rows, times, minUsd, n, rmax = BUBBLE_R[1]) { this.rows = rows || []; this.times = times; this.min = minUsd || 1; this.n = n || 30; this.rmax = rmax; this.update(); }
  draw(ctx, W, H) {
    const vis = [];
    for (const row of this.rows) {
      const x = xAt(this.chart, this.times, row[0]), y = this.series.priceToCoordinate(row[1]);
      if (x == null || y == null || x < 0 || x > W || y < 0 || y > H) continue;
      vis.push({ x, y, row });
    }
    const keep = vis.sort((a, b) => b.row[2] - a.row[2]).slice(0, this.n); // largest first: small ones stay on top
    this.hits = [];
    this.shown = keep.length;
    const ring = token("--surface");
    for (const v of keep) {
      const r = Math.max(BUBBLE_R[0], Math.min(this.rmax || BUBBLE_R[1], BUBBLE_R[0] * Math.sqrt(v.row[2] / this.min)));
      ctx.beginPath(); ctx.arc(v.x, v.y, r, 0, 2 * Math.PI);
      ctx.globalAlpha = 1; ctx.strokeStyle = ring; ctx.lineWidth = 2; ctx.stroke();
      ctx.globalAlpha = 0.6; ctx.fillStyle = token(v.row[3] === "B" ? "--green" : "--red"); ctx.fill();
      this.hits.push({ x: v.x, y: v.y, r, row: v.row });
    }
    ctx.globalAlpha = 1;
  }
  hit(x, y) {
    for (let i = this.hits.length - 1; i >= 0; i--) {
      const h = this.hits[i];
      if ((x - h.x) ** 2 + (y - h.y) ** 2 <= (h.r + 3) ** 2) return h.row;
    }
    return null;
  }
}

// ---------------------------------------------------------------- VRVP (D-073)

// Visible-range volume profile: each visible bar's volume spread evenly over its high-low range
// in ROWS price rows; POC and the 70 % value area.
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

// Right-aligned histogram against the price axis (max 15 % of the pane), translucent, behind
// the candles; POC / VAH / VAL as short ticks at the axis edge with a small name. `right()`:
// px kept free at the right edge (the HTF strip, when shown).
export const VRVP_MAX = 0.15;
export class Vrvp extends MediaPrimitive {
  constructor() { super("bottom"); this.bars = []; this.vol = []; this.prof = null; this.right = () => 0; }
  set(bars, vol, right) { this.bars = bars; this.vol = vol || []; if (right) this.right = right; this.update(); }
  draw(ctx, W, H) {
    const r = this.chart.timeScale().getVisibleLogicalRange();
    if (!r || !this.bars.length) return;
    const p = (this.prof = vrvp(this.bars, this.vol, r.from, r.to));
    if (!p) return;
    const xr = W - (this.right() || 0), wmax = VRVP_MAX * W;
    for (let k = 0; k < p.v.length; k++) {
      const ya = this.series.priceToCoordinate(p.lo + (k + 1) * p.h), yb = this.series.priceToCoordinate(p.lo + k * p.h);
      if (ya == null || yb == null) continue;
      const pr = p.lo + (k + 0.5) * p.h, len = (p.v[k] / p.max) * wmax;
      ctx.fillStyle = token(pr >= p.val && pr <= p.vah ? "--vrvp-va" : "--vrvp");
      ctx.fillRect(xr - len, Math.min(ya, yb) + 0.5, len, Math.max(1, Math.abs(yb - ya) - 1));
    }
    ctx.font = `500 ${LABEL_PX}px ${token("--font")}`;
    for (const [px, name, w] of [[p.poc, "POC", 2], [p.vah, "VAH", 1], [p.val, "VAL", 1]]) {
      const y = this.series.priceToCoordinate(px);
      if (y == null || y < 0 || y > H) continue;
      ctx.fillStyle = token("--vrvp-line");
      ctx.fillRect(xr - 10, Math.round(y) - (w > 1 ? 1 : 0), 10, w);
      const tw = ctx.measureText(name).width;
      this.label(ctx, W, H, name, xr - 14 - tw, y - (LABEL_PX + 3) / 2, token("--vrvp-line"));
    }
  }
}

// ---------------------------------------------------------------- VWAP fill (D-073)

// The current session's VWAP +-1 / +-2 sigma as very light fills (the VWAP itself is a line
// series): pts [{ time, v, sd }].
export class VwapFill extends MediaPrimitive {
  constructor() { super("bottom"); this.pts = []; }
  set(pts) { this.pts = pts || []; this.update(); }
  draw(ctx) {
    const sc = this.chart.timeScale(), col = token("--vwap");
    const xy = this.pts.map((p) => ({ x: sc.timeToCoordinate(p.time), p })).filter((q) => q.x != null);
    if (xy.length < 2) return;
    for (const [k, a] of [[2, 0.045], [1, 0.07]]) {
      ctx.beginPath();
      xy.forEach((q, i) => { const y = this.series.priceToCoordinate(q.p.v + k * q.p.sd); if (i) ctx.lineTo(q.x, y); else ctx.moveTo(q.x, y); });
      for (let i = xy.length - 1; i >= 0; i--) ctx.lineTo(xy[i].x, this.series.priceToCoordinate(xy[i].p.v - k * xy[i].p.sd));
      ctx.closePath();
      ctx.fillStyle = rgba(col, a);
      ctx.fill();
    }
  }
}

// ---------------------------------------------------------------- HTF candle strip (D-073)

// The last n4 4H and nd 1D candles in a strip right of the newest candle, on the chart's own
// price scale; monochrome like the main candles; under each candle its timeframe and open time
// (UTC, "4H 08:00", "D 02.12"); the forming candle outlined; the forming 4H and D candle's
// open as a short dotted line from where it opened to the strip.
export const HTF_CW = 12;
// Strip size per pane width (D-073): wide panes 4 x 4H + 3 x D; narrower desktop panes (side
// panel open) 3 + 2; phones 2 + 1. pitch: px per candle; fs: label font; pad / gap: px.
export function htfStripSpec(W) {
  if (W >= 1100) return { n4: 4, nd: 3, pitch: 36, fs: LABEL_PX, pad: 16, gap: 10 };
  if (W >= 560) return { n4: 3, nd: 2, pitch: 32, fs: 10, pad: 12, gap: 8 };
  return { n4: 2, nd: 1, pitch: 28, fs: 10, pad: 6, gap: 6 };
}
export function htfStripWidth(k, n4 = k.n4, nd = k.nd) {
  return k.pad + (n4 + nd) * k.pitch + (n4 && nd ? k.gap : 0);
}
const two = (x) => String(x).padStart(2, "0");
export class HtfStrip extends MediaPrimitive {
  constructor() { super("top"); this.c = null; this.times = []; this.k = htfStripSpec(2000); this.info = null; }
  attached(p) { // in-pane labels keep out of the strip's column
    super.attached(p);
    labelSpace(p.series).seed = (ctx, W, H) => (this.on && this.info ? [{ x: this.info.x0, y: 0, w: W - this.info.x0, h: H, text: "HTF" }] : []);
  }
  set(c, times, spec) { this.c = c; this.times = times; this.k = spec; this.update(); }
  draw(ctx, W, H) {
    this.info = null;
    const n = this.times.length;
    if (!this.c || !n) return;
    const sc = this.chart.timeScale(), xl = sc.timeToCoordinate(this.times[n - 1]);
    if (xl == null || xl > W || xl < 0) return; // the newest candle is out of view
    const k = this.k;
    const groups = [["4H", (this.c["4h"] || []).slice(-k.n4)], ["D", (this.c["1d"] || []).slice(-k.nd)]].filter((g) => g[1].length);
    if (!groups.length) return;
    const pitch = k.pitch, w = htfStripWidth(k, groups[0][0] === "4H" ? groups[0][1].length : 0, (groups.find((g) => g[0] === "D") || [0, []])[1].length);
    const x0 = Math.min(xl + sc.options().barSpacing / 2 + 8, W - w);
    // backdrop: the strip reads as its own column even over older candles when zoomed out
    ctx.fillStyle = token("--htf-strip-bg"); ctx.fillRect(x0, 0, w, H);
    ctx.fillStyle = token("--border"); ctx.fillRect(Math.round(x0), 0, 1, H);
    const fs = k.fs;
    ctx.font = `500 ${fs}px ${token("--font")}`; ctx.textBaseline = "top"; ctx.textAlign = "center";
    const y = (v) => this.series.priceToCoordinate(v);
    const info = { x0, w, W, cw: HTF_CW, candles: [] };
    let x = x0 + k.pad / 2;
    groups.forEach(([tf, cs], gi) => {
      if (gi) x += k.gap;
      // the group's timeframe once, centred above its open times ("4H" / "D")
      ctx.fillStyle = token("--muted"); ctx.fillText(tf, x + (cs.length * pitch) / 2, H - 2 * fs - 9);
      cs.forEach((b, i) => {
        const cx = Math.round(x + pitch / 2), bx = cx - HTF_CW / 2;
        const yo = y(b[1]), yh = y(b[2]), yl = y(b[3]), yc = y(b[4]);
        if ([yo, yh, yl, yc].every((v) => v != null)) {
          ctx.fillStyle = token("--candle-wick");
          ctx.fillRect(cx - 0.5, Math.min(yh, yl), 1, Math.max(1, Math.abs(yl - yh)));
          const top = Math.min(yo, yc), hb = Math.max(1, Math.abs(yc - yo)), up = b[4] >= b[1];
          ctx.fillStyle = token(up ? "--candle-up" : "--candle-down");
          ctx.fillRect(bx, top, HTF_CW, hb);
          if (!up) { ctx.strokeStyle = token("--candle-down-border"); ctx.lineWidth = 1; ctx.strokeRect(bx + 0.5, top + 0.5, HTF_CW - 1, Math.max(0, hb - 1)); }
          if (i === cs.length - 1) { // forming: outlined
            ctx.strokeStyle = token("--accent-strong"); ctx.lineWidth = 1; ctx.setLineDash([2, 2]);
            ctx.strokeRect(bx - 3.5, Math.min(yh, yl) - 3.5, HTF_CW + 7, Math.abs(yl - yh) + 7);
            ctx.setLineDash([]);
            // its open: a short dotted line from where the candle opened to the strip
            const xo = Math.max(0, xAt(this.chart, this.times, b[0]) ?? 0);
            if (xo < x0 && yo >= 0 && yo <= H) {
              ctx.strokeStyle = rgba(token("--text-2"), 0.7); ctx.setLineDash([1, 3]);
              ctx.beginPath(); ctx.moveTo(xo, Math.round(yo) + 0.5); ctx.lineTo(x0, Math.round(yo) + 0.5); ctx.stroke();
              ctx.setLineDash([]);
            }
          }
        }
        const d = new Date(b[0] * 1000);
        let t = tf === "4H" ? `${two(d.getUTCHours())}:00` : `${two(d.getUTCDate())}.${two(d.getUTCMonth() + 1)}`;
        if (ctx.measureText(t).width > pitch - 5) t = tf === "4H" ? `${two(d.getUTCHours())}h` : two(d.getUTCDate()); // short form when it would touch the next
        ctx.fillStyle = token("--text-2"); ctx.fillText(t, cx, H - fs - 5);
        info.candles.push({ tf, x: bx, w: HTF_CW, label: `${tf} ${t}` });
        x += pitch;
      });
    });
    ctx.textAlign = "start";
    this.info = info;
  }
}

// ---------------------------------------------------------------- divergences

// Divergence segments between two pivots on any pane: {t1, v1, t2, v2, color, dash, label}:
// thin (1 px) lines with a small label beside the second pivot.
export class Segments extends MediaPrimitive {
  constructor() { super("top"); this.segs = []; this.times = []; }
  set(segs, times) { this.segs = segs || []; this.times = times; this.update(); }
  draw(ctx, W, H) {
    ctx.font = `500 ${LABEL_PX}px ${token("--font")}`;
    for (const s of this.segs) {
      const x1 = xAt(this.chart, this.times, s.t1), x2 = xAt(this.chart, this.times, s.t2);
      const y1 = this.series.priceToCoordinate(s.v1), y2 = this.series.priceToCoordinate(s.v2);
      if (x1 == null || x2 == null || y1 == null || y2 == null) continue;
      ctx.strokeStyle = s.color; ctx.lineWidth = 1; ctx.setLineDash(s.dash ? [4, 3] : []);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); ctx.setLineDash([]);
      if (s.label) { // beside the second pivot, away from the price; else on the other side
        const tw = ctx.measureText(s.label).width, x = Math.min(x2 + 4, W - tw - 2), yy = s.up ? y2 - LABEL_PX - 5 : y2 + 3;
        if (!this.label(ctx, W, H, s.label, x, yy, s.color)) this.label(ctx, W, H, s.label, x2 - tw - 4, yy, s.color);
      }
    }
  }
}
