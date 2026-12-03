# Chart UI audit (D-073, 2026-12-03)

Owner request 2026-12-03: the chart worked but was visually overloaded (BTC / ETH 30m at
2560 px). Display only: no rule, hash (a–g), ledger or shadow log changed.

**Method.** `audit.py` (scratchpad tool, Playwright) opened the chart page for every case: BTC 1m,
5m and 15m / 30m / 1h / 4h for all six symbols (26 cases), at desktop 1440×900, wide 2560×1440
and mobile 390×844 (DPR 2), in "widok prosty" and "pełny" with every indicator on = 156
screenshots per run. Per shot it recorded the price labels, every in-pane text box, overlaps
between boxes of the same space, the render time and page errors. Full sets (≈ 50 MB each) are
kept out of git in `data/research/ui-audit/{before,after}/` (+ `metrics.jsonl`); a curated
before / after subset is in `docs/screens/ui-v2/`.

## Before (live dashboard at 941e0e6, D-072)

Metrics over the 156 shots: 0 overlapping boxes (the D-072 label space worked) and no page
errors, but far too much text. "pełny" had 11.5–12.6 right-edge price pills on average (max
14) and up to 48 in-pane texts per shot (XRP 30m wide: 48 session names and session H/L labels).
Render 146–545 ms (mobile max 545 ms).

| # | Problem | Where (screenshot in `before/`) |
|---|---|---|
| 1 | Session name + "H"/"L" label for every past day: up to 48 texts per shot, a row of "Azja · Londyn · NY" over the whole top edge, orange "Azja H / NY L" tags inside the candles | `xrp-30m-wide-prosty`, `btc-30m-desktop-pelny` |
| 2 | One orange hue for all three sessions; their dashed high / low lines look like the dashed pd / pw levels | `xrp-30m-wide-prosty` |
| 3 | Spaghetti: VWAP drawn as 5 lines (VWAP, ±1σ dashed, ±2σ dotted) for the whole history, plus 4H / D EMAs, pd dotted / pw dashed, session lines, position lines, all at the same weight | `doge-15m-mobile-pelny`, `btc-1m-desktop-pelny` |
| 4 | VRVP anchored at the left edge, over the oldest candles, with "VRVP VAH/POC/VAL" text in the candle area | `btc-1m-desktop-pelny`, `doge-15m-mobile-pelny` |
| 5 | "świece HTF" inset: a small black box with 6 tiny candles; unreadable, and not drawn at all in most shots (no room left by the pills) | every `*-pelny` (absent) |
| 6 | Price pills inside the pane's right edge: 12–14 pills with leader lines take a 150–190 px column of the candle area; on mobile half the pane | `btc-30m-wide-pelny`, `doge-15m-mobile-pelny` |
| 7 | Redundant labels: the same zone named in the band tag, an edge pill ("▼ 4H · 58.9–59.6k") and the side panel; "↑ D EMA" / "↑ sesja VAH" pinned to the top edge though far off-scale | `btc-1m-desktop-pelny` |
| 8 | Zone clutter: every H1 / M30 POI drawn (8+ overlapping red bands near price), HTF bands on top, testing and fresh alike | `btc-30m-wide-pelny`, `doge-15m-mobile-pelny` |
| 9 | Big-trade bubbles: up to max(20, W/10) (≈ 190 on wide) bubbles of radius 2.5–12 px with 90 % outlines, clusters covering the candles; no tooltip | `doge-15m-mobile-pelny`, `btc-1m-desktop-pelny` |
| 10 | Toggle bar: 6 indicator chips + 5 divergence chips + 2 head toggles = 13 controls in one wrapping row (two rows at 1440, bias badge pushed to its own row) | `btc-1m-desktop-pelny` |
| 11 | Default range: ~760 bars on wide (30m = 16 days), candles 1–2 px wide | `btc-30m-wide-pelny`, `xrp-30m-wide-prosty` |
| 12 | CVD head: line toggles, "słupki delta", the readout with inline "niepełne dane (97.3%)" / "brak danych" text, badge and mode switch wrap into 2–3 rows | `doge-15m-mobile-pelny` |
| 13 | Bug: session profile "sesja POC 5.0000 / VAL 0.0000" on XRP and DOGE (48 of 48 XRP / DOGE shots): the dashboard applied variant g's BTC profile row (10 USD) to every symbol | `xrp-30m-wide-prosty`, `doge-15m-mobile-pelny` |
| 14 | Mixed type sizes: band tags 10 px, pills 11 px, killzone labels 10 px, card headings 14 px | all |

## Changes (D-073)

- **Layers**, bottom → top: killzone shading, zone bands, VRVP, VWAP band fill, level lines
  (all below the candles), candles, EMA / VWAP lines, divergence lines, big-trade bubbles, HTF
  strip, labels (zone tags are drawn last, on a small plate, so the VRVP never covers them).
- **Price labels on the axis** (TradingView style) instead of pills in the pane: at most 10 in
  "pełny", 6 in "prosty", by priority (price 9, session VAH/POC/VAL 8, nearest zone above / below
  7, 4H EMA 6, VWAP 5.5, pd / pw 5); D EMA, other zones, positions and untaken session highs /
  lows show only while the crosshair is on their price. Merged labels show at most two names
  ("pd VAH +3 72.5"). Phones show the price only, coloured by family. The axis width is fixed to
  the widest possible label, so hover never makes the chart jump.
- **Lines**: levels 1 px; session solid, pd dashed 3/3, pw dashed 6/4 (dashed = previous
  period only); EMAs 2 px solid (D EMA no longer dashed); last price dotted; positions solid.
- **Sessions**: today + yesterday (option "wszystkie dni"); one muted hue each (Azja #9d174d,
  Londyn #a16207, NY #fb923c; chosen by search: normal ΔE×100 ≥ 16.6, CVD ≥ 8.3 vs every price-pane
  colour); the name once at the top of the band; high / low of finished sessions today /
  yesterday until taken (the line stops at the taking candle), no in-pane label.
- **VWAP**: current UTC session only, one 1.5 px line, ±1σ / ±2σ as 7 % / 4.5 % fills, label
  "VWAP" on the axis.
- **VRVP**: right-aligned against the axis (left of the HTF strip), ≤ 15 % of the pane width,
  10 % / 20 % (value area) grey, behind the candles; POC / VAH / VAL as short ticks with 11 px
  names.
- **HTF strip** (replaces the inset): last 4H and D candles right of the newest candle on the
  chart's own price scale, 12 px bodies, monochrome like the main candles, forming candle
  outlined, the timeframe once per group and the UTC open time under each candle ("08:00",
  "02.12"; "08h" / "02" when the pitch is too narrow), dotted open line of the forming 4H and D
  candle. Wide panes 4 + 3; narrower desktop panes 3 + 2; phones 2 + 1 (deviation, see D-073).
- **Zones**: H1 / M30 POI zones and fresh 4H / D zones of one side merged where they overlap
  (one band, one tag "▼ SHORT · 30M + 4H · połączone ×2"); at most the nearest 3 above and 3
  below (prosty: 1); tested 55 %, against the daily bias 40 %.
- **Big trades**: the 30 largest prints in view (phones 12), radius 3–14 px (phones 8), 60 %
  opacity with a surface ring, tooltip (side, USD, price, UTC time).
- **Divergences**: 1 px lines, 11 px labels, ≤ 3 per type in view.
- **Controls**: one "Wskaźniki (n) ▾" panel with sections Struktura / Wolumen / Orderflow /
  HTF (+ divergence types) and preset chips Profesor / Czysty / Orderflow; state in
  localStorage `ind2` / `preset` (try / catch).
- **Default range**: 1m 6 h, 5m 1 day, 15m 2 days, 30m 3 days, 1h 6 days, 4h 30 days (phones at
  least 2 px per bar); older bars still load on scroll-left.
- **CVD pane**: one row "dot · venue · value" with a ⚠-style "!" icon (tooltip) for incomplete
  data / missing venues / gaps; the line switches and "słupki delta" in a small "linie" menu;
  the CVD switch hides the CVD and margin panes.
- **Type**: axis and in-chart labels 11 px, panel headings 13 px; side-panel zone rows tag left,
  numbers right.
- **Bug fix**: the session profile of a symbol variant g does not trade uses a row of the same
  price share (1e-4 × price on the tick grid) — display only; g's own config and hash unchanged.

## After

Re-audit of the same 156 cases against the new code (`after/`), every indicator on in "pełny":

| Viewport · view | Axis labels (mean / max) | Before: pills (mean / max) | Overlaps | HTF strip drawn, min candle | Render max |
|---|---|---|---|---|---|
| desktop · pełny | 9.8 / 10 | 11.5 / 13 | 0 | 26 / 26, 12 px | 301 ms |
| desktop · prosty | 5.9 / 6 | 6.2 / 7 | 0 | 26 / 26, 12 px | 256 ms |
| wide · pełny | 9.9 / 10 | 12.6 / 14 | 0 | 26 / 26, 12 px | 265 ms |
| wide · prosty | 6.0 / 6 | 6.1 / 7 | 0 | 26 / 26, 12 px | 397 ms |
| mobile · pełny | 9.8 / 10 | 11.6 / 13 | 0 | 26 / 26, 12 px | 187 ms |
| mobile · prosty | 5.9 / 6 | 6.3 / 7 | 0 | 26 / 26, 12 px | 91 ms |

No page errors and no error cards in any shot; budgets (≤ 10 / ≤ 6) hold in all 156; the axis
labels are on the axis, so the candle area holds no price label at all. In-pane texts are now
only zone tags (≤ 3 + 3), session names (≤ 6: today and yesterday), the VRVP's POC / VAH / VAL
and divergence labels (≤ 3 per type); the busiest wide shot has 18 (ETH 15m: 6 session names,
3 zone tags, 3 VRVP, 6 divergence labels). *Caveat on the "before" in-pane counts:* the D-072
test hook was refreshed only after the bars, before the overlays loaded, so most "before" rows
undercount session / divergence texts (the screenshots show them; XRP 30m wide had 48). The
same flaw was fixed for "after" (the hook is refreshed after the overlays too).

Before / after pairs in `docs/screens/ui-v2/` (`before-*.png` / `after-*.png`):

| Pair | What changed |
|---|---|
| `eth-30m-wide-pelny`, `btc-30m-wide-pelny` | the owner's case: 3 days instead of ~16, labels on the axis, sessions only today / yesterday, VWAP one line + fills for today, VRVP at the axis, HTF strip right of the price |
| `xrp-30m-wide-prosty` | 48 session texts → 3 + 3; session profile 0.8522 / 0.8781 / 0.9055 instead of 0 / 5 / 10 |
| `btc-1m-desktop-pelny` | VRVP no longer over the oldest candles; zone bands merged; bubbles top 30 |
| `sol-15m-desktop-pelny` | 3 + 2 HTF strip on a 1440 px pane with the side panel |
| `doge-15m-mobile-pelny`, `sol-15m-mobile-prosty` | phone: price-only axis labels, 2 × 4H + 1 × D strip, bubbles ≤ 8 px |
| `btc-4h-desktop-prosty` | 4h: 30 days, no killzones |
| `after-panel-desktop`, `after-cvdmenu-mobile` | the "Wskaźniki" panel; the CVD "linie" menu |

Open points (not changed, noted): with every indicator on, a phone in "pełny" is still dense
(10 axis labels, divergences, bubbles); phones open in "prosty" and the "Czysty" preset is the
calm view. Session level lines (VAH / POC / VAL) span the whole pane like any horizontal level.
