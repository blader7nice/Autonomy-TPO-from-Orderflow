# Call #4 — BTCUSDT short 2026-12-03 16:13 UTC

Zone 54,750.0 – 55,050.0; entry 54800.0, SL 55000.0, TP 48900.0. Note: gaszenie odbitki US: sweep NY high ~55k, CVD perp spada przez cale odbicie, cel plynnosc pod 49k

All features are computed from 1m candles **before** the call time (no lookahead); the variant diagnostics and the outcome replay use later candles and are labelled.

## Context at the call

- Session `ny`; 373 min after the London-open end (10:00 UTC), 163 min after the NY open (13:30 UTC); ATR(1h) 1,410.6.
- Bias: daily b1 -1 (close 58,900.2 vs EMA50 68,967.2), 4H b1 -1 (close 54,645.5 vs EMA50 59,548.5); daily with the call: True, 4H counter-move: False.
- 1H dealing range 50,818.9 – 59,618.1; entry at 45% → discount.
- Session profile from 2026-12-02 13:30: VAH 56,450.0, POC 52,925.0, VAL 50,940.0; range 50,818.9 – 60,177.8; POC at 22% of the range → shape b (g's halves rule: b); last close above POC.

## POIs within ± 0.5 × ATR(1h) of the entry

Zones invalidated (close beyond the far edge) before the call and left out: 0.

| kind | side | level / zone | known from | fresh | first touch |
|---|---|---|---|---|---|
| zone_30m | supply | 55,371.0 – 55,992.1 | 2026-12-03 10:30 | True | – |
| ny_hi |  | 55,029.4 | 2026-12-03 16:13 | True | – |

## Sweep, orderflow, structure (30 min before the call)

| tf | swing | swing time | sweep | extreme | size bps |
|---|---|---|---|---|---|
| 1m | 54,413.9 | 2026-12-03 15:44 | 2026-12-03 15:48 | 55,029.4 | 113.1 |
| 5m | 54,466.0 | 2026-12-03 15:30 | 2026-12-03 15:48 | 55,029.4 | 103.4 |
| 15m | – | – | none | – | – |

CVD at the sweep vs the swing (Binance perp): 1m Δ +617.2 → divergence False; 5m Δ -171.4 → divergence True. Absorption bar: none.

Structure shift after the sweep (first close beyond the leg's swing, before the call): 1m 54,210.0 → none; 5m 54,210.0 → none; 15m 54,210.0 → none

Deltas before the call (base asset; minutes present):

| venue | 15m | 30m | 60m |
|---|---|---|---|
| binance_perp | -837.6 (15) | -809.7 (30) | +443.4 (60) |
| bybit_perp | -631.3 (15) | -532.5 (30) | +2,103.5 (60) |
| okx_perp | +15.9 (15) | +250.8 (30) | +1,201.5 (60) |
| perp_sum | -1,452.9 (15) | -1,091.3 (30) | +3,748.4 (60) |
| coinbase_spot | +102.6 (15) | +342.2 (30) | +474.4 (60) |
| bitfinex_spot | -0.1 (15) | -9.1 (30) | -112.0 (60) |

Risk: stop 36.5 bps = 0.14 × ATR(1h); target 29.50 R; round-trip cost taker/taker 0.374 R, maker/taker 0.242 R, maker/maker 0.110 R.

## His zone vs ours (at the call, candles before it)

**brak odpowiednika** — our same-side zones cover 0% of his zone; counterpart (zone ≥ 30 % or level inside): False. Chart: [charts/call-4-5m.png](charts/call-4-5m.png).

| type | covered | best of ours | overlap | distance ATR | fresh |
|---|---|---|---|---|---|
| H1/M30 | False | strefa 30m | 0% | 0.23 | True |
| HTF 4H/D | False | strefa 4H | 0% | 0.77 | True |
| sesja VAH/POC/VAL | False | VAH sesji | 0% | 0.99 | None |
| pd/pw VAH/VAL/POC | False | pwVAL | 0% | 2.61 | False |
| nPOC | – | none within 3 ATR | – | – | – |
| sesje high/low | False | low Azji | 0% | 0.7 | False |

| ours | type | level / zone | known from | overlap | distance ATR | fresh | first touch |
|---|---|---|---|---|---|---|---|
| high NY | sesje high/low | 55,029.4 | rozwijający się | 100% | – | None | – |
| strefa 30m | H1/M30 | 55,371.0 – 55,992.1 | 2026-12-03 10:30 | 0% | 0.23 | True | – |
| strefa 30m | H1/M30 | 55,878.0 – 56,245.4 | 2026-12-03 10:00 | 0% | 0.59 | True | – |
| strefa 1H | H1/M30 | 55,878.0 – 56,445.7 | 2026-12-03 11:00 | 0% | 0.59 | True | – |
| low Azji | sesje high/low | 56,038.6 | 2026-12-03 07:00 | 0% | 0.7 | False | 2026-12-03 07:26 |
| strefa 30m | H1/M30 | 56,094.5 – 56,445.7 | 2026-12-03 09:30 | 0% | 0.74 | True | – |
| strefa 4H | HTF 4H/D | 56,142.8 – 59,436.3 | 2026-12-03 16:00 | 0% | 0.77 | True | – |
| VAH sesji | sesja VAH/POC/VAL | 56,450.0 | przy callu | 0% | 0.99 | None | – |
| POC sesji | sesja VAH/POC/VAL | 52,925.0 | przy callu | 0% | 1.29 | None | – |
| strefa 30m | H1/M30 | 56,971.2 – 57,611.4 | 2026-12-03 08:00 | 0% | 1.36 | True | – |
| high Londynu | sesje high/low | 57,113.5 | 2026-12-03 12:00 | 0% | 1.46 | True | – |
| low Londynu | sesje high/low | 52,058.1 | 2026-12-03 12:00 | 0% | 1.91 | False | 2026-12-03 12:08 |
| low NY | sesje high/low | 51,515.0 | rozwijający się | 0% | 2.29 | None | – |
| strefa 30m | H1/M30 | 58,661.8 – 59,183.7 | 2026-12-03 06:00 | 0% | 2.56 | True | – |
| strefa 1H | H1/M30 | 58,661.8 – 59,436.3 | 2026-12-03 07:00 | 0% | 2.56 | True | – |
| pwVAL | pd/pw VAH/VAL/POC | 58,730.0 | 2026-11-30 00:00 | 0% | 2.61 | False | 2026-11-30 14:53 |
| VAL sesji | sesja VAH/POC/VAL | 50,940.0 | przy callu | 0% | 2.7 | None | – |
| strefa 4H | HTF 4H/D | 58,900.2 – 59,618.1 | 2026-12-03 12:00 | 0% | 2.73 | True | – |
| low NY (wczoraj) | sesje high/low | 59,168.4 | 2026-12-02 20:00 | 0% | 2.92 | False | 2026-12-02 21:34 |
| strefa 30m | H1/M30 | 59,177.2 – 59,436.3 | 2026-12-03 05:30 | 0% | 2.93 | True | – |

## Zone reuse: touch history (1m candles before the call)

A touch = 1m candles meeting the zone with gaps under 15 min; depth from the near edge as a share of the zone's width (> 100 % = a wick beyond the far edge); closes beyond = 1m closes beyond the far edge (the zone's own-timeframe close beyond it would have invalidated it).

- His zone, last 7 days: 12-03 09:36–09:39 (4 min, depth 161%, 1 closes beyond); 12-03 15:58–16:07 (8 min, depth 93%, at the call).
- No zone of ours overlaps his zone.

## Binance perp CVD as he sees it (method × unit × anchor)

His reading: none written. Aggressor and TV 1m: Binance perp 1m klines with taker-buy volume from 2026-12-02 13:30; TV 1s: 1s bars from aggTrades 2026-12-03 15:20 → 2026-12-03 16:50 (0 s), TV 1m outside that window; USDT on 1m klines = base × typical price; 1s fetch over 10 min: TV 1s skipped. Swing minute 2026-12-03 15:44, sweep minute 2026-12-03 16:05. Chart: [charts/call-4-cvd.png](charts/call-4-cvd.png).

| method | unit | anchor | CVD swing → sweep | divergence | move after (min) | czerwone / zielone | agrees |
|---|---|---|---|---|---|---|---|
| agresor | BTC | 00:00 UTC | -32,107.1 → -31,489.8 | ✗ | -1,117.7 (5) | ✓ | – |
| agresor | BTC | 20:00 UTC | -31,652.8 → -31,035.5 | ✗ | -1,117.7 (5) | ✓ | – |
| agresor | BTC | 13:30 UTC | -1,295.2 → -678.0 | ✗ | -1,117.7 (5) | ✓ | – |
| agresor | BTC | okno 6h | -7,230.7 → -6,613.5 | ✗ | -1,117.7 (5) | ✓ | – |
| TV 1m | BTC | 00:00 UTC | -90,811.5 → -89,961.7 | ✗ | -2,276.2 (5) | ✓ | – |
| TV 1m | BTC | 20:00 UTC | -96,471.0 → -95,621.3 | ✗ | -2,276.2 (5) | ✓ | – |
| TV 1m | BTC | 13:30 UTC | +14,230.4 → +15,080.1 | ✗ | -2,276.2 (5) | ✓ | – |
| TV 1m | BTC | okno 6h | -20,915.7 → -20,066.0 | ✗ | -2,276.2 (5) | ✓ | – |
| agresor | USDT | 00:00 UTC | -1,765,144,604.6 → -1,731,294,653.1 | ✗ | -61,084,348.2 (5) | ✓ | – |
| agresor | USDT | 20:00 UTC | -1,737,796,563.2 → -1,703,946,611.7 | ✗ | -61,084,348.2 (5) | ✓ | – |
| agresor | USDT | 13:30 UTC | -65,662,913.5 → -31,812,962.0 | ✗ | -61,084,348.2 (5) | ✓ | – |
| agresor | USDT | okno 6h | -376,405,281.8 → -342,555,330.4 | ✗ | -61,084,348.2 (5) | ✓ | – |
| TV 1m | USDT | 00:00 UTC | -5,001,247,026.3 → -4,954,798,586.9 | ✗ | -124,473,029.7 (5) | ✓ | – |
| TV 1m | USDT | 20:00 UTC | -5,336,293,523.2 → -5,289,845,083.8 | ✗ | -124,473,029.7 (5) | ✓ | – |
| TV 1m | USDT | 13:30 UTC | +754,759,015.1 → +801,207,454.5 | ✗ | -124,473,029.7 (5) | ✓ | – |
| TV 1m | USDT | okno 6h | -1,067,079,998.2 → -1,020,631,558.8 | ✗ | -124,473,029.7 (5) | ✓ | – |

## Session profile under different anchors (Binance perp 1m, to the call)

His drawn VAH: not recorded. Distances to his zone in ATR(1h), 0 = inside.

| anchor | from | VAH | POC | VAL | VAH − his VAH | in ATR | within ± | VAH / POC / VAL to his zone ATR |
|---|---|---|---|---|---|---|---|---|
| 20:00 UTC | 2026-12-02 20:00 | 56,130.0 | 52,925.0 | 50,940.0 | – | – | – | 0.77 / 1.29 / 2.7 |
| 00:00 UTC | 2026-12-03 00:00 | 55,910.0 | 52,925.0 | 50,940.0 | – | – | – | 0.61 / 1.29 / 2.7 |
| 13:30 UTC | 2026-12-02 13:30 | 56,450.0 | 52,925.0 | 50,940.0 | – | – | – | 0.99 / 1.29 / 2.7 |
| 22:00 UTC | 2026-12-02 22:00 | 56,050.0 | 52,925.0 | 50,940.0 | – | – | – | 0.71 / 1.29 / 2.7 |
| 24h kroczące | 2026-12-02 16:13 | 56,250.0 | 52,925.0 | 50,940.0 | – | – | – | 0.85 / 1.29 / 2.7 |

## Volume bubbles around the call (Binance + Bybit perp, 1m, 2026-12-03 15:13 – 2026-12-03 16:43 UTC)

Bubble = 1m bar x 25.0 price bucket with taker volume ≥ the day's threshold (top 0.5 % of the previous 7 days; 2026-12-03: 446.3). Rows at or after the call time are outcome (later candles).

- Binance z barów 1s (VWAP sekundy; archiwum dnia jeszcze niedostępne)
- bybit: brak danych w oknie (archiwum dnia publikowane T+1)

| time UTC | min vs call | price | size | buy % | Binance | Bybit | × threshold | at sweep | |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-03 15:18 | -55 | 53,587.50 | 522.2 | 72 | 522.2 | 0.0 | 1.17 |  |  |
| 2026-12-03 15:33 | -40 | 54,212.50 | 696.7 | 73 | 696.7 | 0.0 | 1.56 |  |  |
| 2026-12-03 15:34 | -39 | 54,387.50 | 476.8 | 64 | 476.8 | 0.0 | 1.07 |  |  |
| 2026-12-03 15:49 | -24 | 54,512.50 | 480.2 | 59 | 480.2 | 0.0 | 1.08 |  |  |
| 2026-12-03 16:05 | -8 | 54,987.50 | 497.1 | 52 | 497.1 | 0.0 | 1.11 | yes |  |
| 2026-12-03 16:12 | -1 | 54,337.50 | 479.0 | 46 | 479.0 | 0.0 | 1.07 |  |  |

## CVD at the sweep by source and method (secondary reference)

His reading (note): none written → divergence None, red / green after the sweep None.
Entry sweep: **second** within 60 min, 14 min after the previous (pushes beyond the swept level in 60 min: 2, starting 15:34, 15:48; the swept swing was made by a sweep of 54,360.8 at 2026-12-03 15:34).

Swing minute 2026-12-03 15:44, sweep minute 2026-12-03 16:05; CVD from the session anchor 2026-12-02 13:30. TV method sub-bars: Binance spot 1s, others 1m (Bybit / OKX: the Binance perp candle's direction; Coinbase: the Binance spot candle's).

| source | method | CVD swing → sweep | leg Δ | divergence | Δ 5 min after (min) | red / green | agrees |
|---|---|---|---|---|---|---|---|
| Binance spot | aggressor | -626.5 → -70.6 | +555.9 | False | -61.3 (5) | True | None |
| Binance perp | aggressor | -31,062.7 → -30,445.5 | +617.2 | False | -1,117.7 (5) | True | None |
| Bybit perp | aggressor | – → – | +81.2 | False | -444.7 (5) | True | None |
| OKX perp | aggressor | – → – | +900.1 | False | -531.2 (5) | True | None |
| Coinbase spot | aggressor | – → – | +420.4 | False | -67.8 (5) | True | None |
| Binance spot | tv | -7,202.6 → -6,362.0 | +840.6 | False | -96.4 (5) | True | None |
| Binance perp | tv | -100,169.7 → -99,320.0 | +849.8 | False | -2,276.2 (5) | True | None |
| Bybit perp | tv | – → – | +341.3 | False | -653.0 (5) | True | None |
| OKX perp | tv | – → – | +531.4 | False | -1,213.1 (5) | True | None |
| Coinbase spot | tv | – → – | +298.7 | False | -201.1 (5) | True | None |
| perp suma | aggressor | – → – | +1,598.5 | False | -2,093.6 (5) | True | None |
| perp suma | tv | – → – | +1,722.4 | False | -4,142.2 (5) | True | None |

## Variant rules around the call (diagnostics, later candles)

- **e** (15m bars): 15:15 blocked by premium; 15:30 blocked by premium; 15:45 blocked by premium; 16:00 blocked by premium; 16:15 blocked by premium
- **f** (15m bars): 15:15 blocked by premium; 15:30 blocked by premium; 15:45 blocked by premium; 16:00 blocked by premium; 16:15 blocked by premium
- **g** (1m sweeps): 15:17 swing 53,148.7 → blocked by inside_poi; 15:18 swing 53,762.0 → blocked by inside_poi; 15:28 swing 53,941.9 → blocked by inside_poi; 15:32 swing 53,995.7 → blocked by inside_poi; 15:48 swing 54,466.0 → blocked by inside_poi; 15:58 swing 54,684.2 → blocked by inside_poi

## Outcome replay (after the call; not a feature)

status not filled, horizon_h 24

