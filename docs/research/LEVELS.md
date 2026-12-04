# Level families on the chart (D-077)

How the dashboard computes the horizontal levels today. All of them come from the rule code
(no separate dashboard maths), from **Binance USD-M perpetual 1m klines** (`/fapi/v1/klines`;
the research store `data/klines`, the engine's live store `data/paper/klines`, and a REST tail
for minutes not yet flushed, newest REST row dropped as forming). None of them depends on the
chart timeframe: the chart endpoint takes the session profile and pd / pw levels from the
symbol's engine state at `overlay.end` (the engine's last closed minute), the same for 1m … 4h.
Checked live on 2026-12-04: for every symbol the session VAH / POC / VAL, anchor and pd / pw
values were identical on every timeframe the symbol has (BTC 1m, 5m, 15m, 30m, 1h, 4h; others
15m, 30m, 1h, 4h).

## Session VAH / POC / VAL (sky blue, label at the line's left end)

| | |
|---|---|
| Kind | **volume** profile (not TPO) |
| Code | `strategies/method9.session_vp_df` → `profile_of` (rule R4 of variant g, D-068); web: `web/app.py session_profile` |
| Input | 1m klines, `volume` = base-asset volume per candle; each candle's volume spread evenly over the rows from its low to its high |
| Anchor | **13:30 UTC of the previous UTC day** (`iteration9.profile_anchor_min: 810`) to the last closed minute (`overlay.end`); the window is 10 h 30 min (at 00:00 UTC) to 34 h 30 min (at 23:59 UTC) long |
| Row size | BTC: `iteration9.profile_row` = **10 USD** (the BTC footprint bucket; g trades BTC only). Other symbols (display only, D-073): last 1m close × 1e-4 rounded to the exchange tick, at least one tick. Values on 2026-12-04: ETH 0.15, SOL 0.01, BNB 0.05, XRP 0.0001, DOGE 0.00001 (these move slightly with the price) |
| Value area | **70 %** (`levels.value_area_pct`) |
| Output | POC = middle of the highest row (ties: the one nearest the profile's middle); value area grows from the POC two rows at a time towards the larger side; VAH = top edge of the highest row in the area, VAL = bottom edge of the lowest; shape b / P / D for the side panel |

Note: 13:30 UTC is the US cash open during US daylight time (9:30 EDT). In winter (EST, now)
the open is 14:30 UTC, so the anchor sits one hour before it. This is g's pre-registered rule and
is unchanged here.

## pd VAH / POC / VAL (grey dotted) and pw VAH / POC / VAL (light grey dashed)

| | pd (previous day) | pw (previous week) |
|---|---|---|
| Kind | **TPO** profile | **TPO** profile |
| Code | `strategies/method4.static_levels` → `va_of` → `levels/profile.tpo_profile`, `value_area`; dashboard values from the engine's chart overlay (`paper/charts.overlay`) | same |
| Window | previous **UTC day** 00:00–24:00; needs ≥ 1380 of its 1440 minutes and the current day's first minute | previous **week Monday 00:00 – Monday 00:00 UTC**; needs ≥ 7 × 1380 minutes |
| TPO period | 30 min (`levels.tpo_period_minutes`): each period adds one count to every row from its low to its high | same |
| Row size (`symbols.<S>.tpo_tick`) | BTC 10, ETH 0.5, SOL 0.03, BNB 0.11, XRP 0.0004, DOGE 0.00003 (alt values: 1.5 bps × the median close of window A rounded up to the tick, D-044) | same |
| Value area | 70 % (`levels.value_area_pct`), same expansion and edges as above | same |

The readout line above the chart ("pd VAH/POC/VAL …") and the hover readout of older days use
`web/readout.rule_levels`, the same `static_levels` per UTC day of the bar.

## VRVP (toggle, grey histogram at the left)

Not a rule level: the visible bars' volume (Binance perp, from the overlay) spread over 48 rows
between the visible low and high, 70 % value area. It follows the visible range, so it changes
with zoom and timeframe by design.
