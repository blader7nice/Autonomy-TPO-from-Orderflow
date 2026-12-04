# Call #1 — BTCUSDT short 2026-12-01 11:10 UTC

Zone 61,300.0 – 61,480.0; entry 61330.0, SL 61480.0, TP 60370.0. Note: SFP nad VAH i LO high, CVD czerwone, TS 15m, HTF POI; bias D short przy 4H long

All features are computed from 1m candles **before** the call time (no lookahead); the variant diagnostics and the outcome replay use later candles and are labelled.

## Context at the call

- Session `london`; 70 min after the London-open end (10:00 UTC), -140 min after the NY open (13:30 UTC); ATR(1h) 503.4.
- Bias: daily b1 -1 (close 59,586.7 vs EMA50 69,770.6), 4H b1 +0 (close 60,670.0 vs EMA50 60,346.6); daily with the call: True, 4H counter-move: False.
- 1H dealing range 57,831.0 – 59,898.9; entry at 169% → premium.
- Session profile from 2026-11-30 13:30: VAH 60,320.0, POC 58,895.0, VAL 57,850.0; range 57,831.0 – 61,479.0; POC at 29% of the range → shape b (g's halves rule: b); last close above POC.

## POIs within ± 0.5 × ATR(1h) of the entry

Zones invalidated (close beyond the far edge) before the call and left out: 4.

| kind | side | level / zone | known from | fresh | first touch |
|---|---|---|---|---|---|
| zone_30m | supply | 61,394.4 – 61,494.9 | 2026-11-27 15:30 | False | 2026-12-01 11:05 |
| zone_1h | supply | 61,434.2 – 61,607.6 | 2026-11-27 16:00 | False | 2026-12-01 11:05 |
| pw_vah |  | 61,240.0 | 2026-11-30 00:00 | False | 2026-12-01 09:33 |
| london_hi |  | 61,479.0 | 2026-12-01 11:10 | True | – |

## Sweep, orderflow, structure (30 min before the call)

| tf | swing | swing time | sweep | extreme | size bps |
|---|---|---|---|---|---|
| 1m | 61,220.0 | 2026-12-01 09:50 | 2026-12-01 10:40 | 61,479.0 | 42.3 |
| 5m | 61,270.0 | 2026-12-01 09:30 | 2026-12-01 10:43 | 61,479.0 | 34.1 |
| 15m | 61,270.0 | 2026-12-01 09:30 | 2026-12-01 10:43 | 61,479.0 | 34.1 |

CVD at the sweep vs the swing (Binance perp): 1m Δ +516.1 → divergence False; 5m Δ +626.1 → divergence False. Absorption bar: 2026-12-01 11:06.

Structure shift after the sweep (first close beyond the leg's swing, before the call): 1m 60,888.3 → none; 5m 60,888.3 → none; 15m 60,888.3 → none

Deltas before the call (base asset; minutes present):

| venue | 15m | 30m | 60m |
|---|---|---|---|
| binance_perp | +323.6 (15) | +627.5 (30) | +919.8 (60) |
| bybit_perp | +220.0 (15) | +286.2 (30) | +460.2 (60) |
| okx_perp | +249.2 (15) | +440.1 (30) | +716.9 (60) |
| perp_sum | +792.8 (15) | +1,353.9 (30) | +2,097.0 (60) |
| coinbase_spot | – | – | – |
| bitfinex_spot | – | – | – |

Risk: stop 24.5 bps = 0.30 × ATR(1h); target 6.40 R; round-trip cost taker/taker 0.542 R, maker/taker 0.353 R, maker/maker 0.164 R.

## His zone vs ours (at the call, candles before it)

**pokrycie 48% · strefa 30m** — our same-side zones cover 48% of his zone; counterpart (zone ≥ 30 % or level inside): True.

| type | covered | best of ours | overlap | distance ATR | fresh |
|---|---|---|---|---|---|
| H1/M30 | True | strefa 30m | 48% | – | False |
| HTF 4H/D | False | strefa 4H | 0% | 0.3 | True |
| sesja VAH/POC/VAL | False | VAH sesji | 0% | 1.95 | None |
| pd/pw VAH/VAL/POC | False | pwVAH | 0% | 0.12 | False |
| nPOC | False | nPOC | 0% | 0.29 | True |
| sesje high/low | False | high Azji | 0% | 1.11 | False |

| ours | type | level / zone | known from | overlap | distance ATR | fresh | first touch |
|---|---|---|---|---|---|---|---|
| high Londynu | sesje high/low | 61,479.0 | rozwijający się | 100% | – | None | – |
| strefa 30m | H1/M30 | 61,394.4 – 61,494.9 | 2026-11-27 15:30 | 48% | – | False | 2026-12-01 11:05 |
| strefa 1H | H1/M30 | 61,434.2 – 61,607.6 | 2026-11-27 16:00 | 25% | – | False | 2026-12-01 11:05 |
| pwVAH | pd/pw VAH/VAL/POC | 61,240.0 | 2026-11-30 00:00 | 0% | 0.12 | False | 2026-12-01 09:33 |
| nPOC | nPOC | 61,625.0 | 2026-12-01 00:00 | 0% | 0.29 | True | – |
| strefa 4H | HTF 4H/D | 61,629.4 – 62,206.9 | 2026-11-27 20:00 | 0% | 0.3 | True | – |
| strefa D | HTF 4H/D | 61,959.3 – 64,056.0 | 2026-11-22 00:00 | 0% | 0.95 | False | 2026-11-23 13:56 |
| high Azji | sesje high/low | 60,742.4 | 2026-12-01 07:00 | 0% | 1.11 | False | 2026-12-01 08:02 |
| high Azji (wczoraj) | sesje high/low | 60,631.5 | 2026-11-30 07:00 | 0% | 1.33 | False | 2026-12-01 05:19 |
| low Londynu | sesje high/low | 60,434.4 | rozwijający się | 0% | 1.72 | None | – |
| VAH sesji | sesja VAH/POC/VAL | 60,320.0 | przy callu | 0% | 1.95 | None | – |
| pdVAH | pd/pw VAH/VAL/POC | 60,100.0 | 2026-12-01 00:00 | 0% | 2.38 | False | 2026-12-01 02:19 |
| high Londynu (wczoraj) | sesje high/low | 60,082.7 | 2026-11-30 12:00 | 0% | 2.42 | False | 2026-12-01 02:19 |
| pwPOC | pd/pw VAH/VAL/POC | 59,935.0 | 2026-11-30 00:00 | 0% | 2.71 | False | 2026-11-30 00:01 |

## Zone reuse: touch history (1m candles before the call)

A touch = 1m candles meeting the zone with gaps under 15 min; depth from the near edge as a share of the zone's width (> 100 % = a wick beyond the far edge); closes beyond = 1m closes beyond the far edge (the zone's own-timeframe close beyond it would have invalidated it).

- His zone, last 7 days: 11-26 00:16–00:18 (3 min, depth 169%); 11-27 02:07–03:16 (40 min, depth 310%, 29 closes beyond); 11-27 03:43–05:03 (67 min, depth 186%, 26 closes beyond); 11-27 07:43–07:44 (2 min, depth 139%, 1 closes beyond); 11-27 11:07–11:07 (1 min, depth 155%, 1 closes beyond); 11-27 11:47–11:51 (5 min, depth 135%, 3 closes beyond); 11-27 12:48–14:30 (80 min, depth 178%, 30 closes beyond); 12-01 10:45–11:09 (11 min, depth 99%, at the call).
- strefa 30m 61,394.4 – 61,494.9 (known from 2026-11-27 15:30, overlap 48%): 0 touch(es) before the call — 12-01 11:05–11:09 (5 min, depth 84%, at the call).
- strefa 1H 61,434.2 – 61,607.6 (known from 2026-11-27 16:00, overlap 25%): 0 touch(es) before the call — 12-01 11:05–11:09 (3 min, depth 26%, at the call).

## Binance perp CVD as he sees it (method × unit × anchor)

His reading: cvd czerwone. Aggressor and TV 1m: Binance perp 1m klines with taker-buy volume from 2026-11-30 13:30; TV 1s: 1s bars from aggTrades 2026-12-01 10:20 → 2026-12-01 11:50 (5,348 s), TV 1m outside that window; USDT on 1m klines = base × typical price. Swing minute 2026-12-01 09:50, sweep minute 2026-12-01 11:05. Chart: [charts/call-1-cvd.png](charts/call-1-cvd.png).

| method | unit | anchor | CVD swing → sweep | divergence | move after (min) | czerwone / zielone | agrees |
|---|---|---|---|---|---|---|---|
| agresor | BTC | 00:00 UTC | +1,369.1 → +1,885.2 | ✗ | -65.3 (4) | ✓ | ✓ |
| agresor | BTC | 20:00 UTC | +3,406.5 → +3,922.6 | ✗ | -65.3 (4) | ✓ | ✓ |
| agresor | BTC | 13:30 UTC | +1,847.9 → +2,364.1 | ✗ | -65.3 (4) | ✓ | ✓ |
| agresor | BTC | okno 6h | -279.9 → +236.2 | ✗ | -65.3 (4) | ✓ | ✓ |
| TV 1m | BTC | 00:00 UTC | +18,933.0 → +19,891.4 | ✗ | +18.9 (4) | ✗ | ✗ |
| TV 1m | BTC | 20:00 UTC | +28,182.0 → +29,140.4 | ✗ | +18.9 (4) | ✗ | ✗ |
| TV 1m | BTC | 13:30 UTC | +13,405.9 → +14,364.3 | ✗ | +18.9 (4) | ✗ | ✗ |
| TV 1m | BTC | okno 6h | +6,072.3 → +7,030.6 | ✗ | +18.9 (4) | ✗ | ✗ |
| agresor | USDT | 00:00 UTC | +83,774,095.2 → +115,485,603.5 | ✗ | -4,006,271.6 (4) | ✓ | ✓ |
| agresor | USDT | 20:00 UTC | +203,720,487.4 → +235,431,995.8 | ✗ | -4,006,271.6 (4) | ✓ | ✓ |
| agresor | USDT | 13:30 UTC | +112,480,561.5 → +144,192,069.8 | ✗ | -4,006,271.6 (4) | ✓ | ✓ |
| agresor | USDT | okno 6h | -16,091,184.8 → +15,620,323.6 | ✗ | -4,006,271.6 (4) | ✓ | ✓ |
| TV 1m | USDT | 00:00 UTC | +1,144,130,806.4 → +1,202,826,363.5 | ✗ | +1,172,491.2 (4) | ✗ | ✗ |
| TV 1m | USDT | 20:00 UTC | +1,690,963,703.0 → +1,749,659,260.2 | ✗ | +1,172,491.2 (4) | ✗ | ✗ |
| TV 1m | USDT | 13:30 UTC | +826,661,821.1 → +885,357,378.3 | ✗ | +1,172,491.2 (4) | ✗ | ✗ |
| TV 1m | USDT | okno 6h | +369,951,095.7 → +428,646,652.9 | ✗ | +1,172,491.2 (4) | ✗ | ✗ |
| TV 1s | BTC | 00:00 UTC | +18,933.0 → +20,028.7 | ✗ | -112.6 (4) | ✓ | ✓ |
| TV 1s | BTC | 20:00 UTC | +28,182.0 → +29,277.7 | ✗ | -112.6 (4) | ✓ | ✓ |
| TV 1s | BTC | 13:30 UTC | +13,405.9 → +14,501.6 | ✗ | -112.6 (4) | ✓ | ✓ |
| TV 1s | BTC | okno 6h | +6,072.3 → +7,167.9 | ✗ | -112.6 (4) | ✓ | ✓ |
| TV 1s | USDT | 00:00 UTC | +1,144,130,806.4 → +1,211,220,148.2 | ✗ | -6,906,970.4 (4) | ✓ | ✓ |
| TV 1s | USDT | 20:00 UTC | +1,690,963,703.0 → +1,758,053,044.9 | ✗ | -6,906,970.4 (4) | ✓ | ✓ |
| TV 1s | USDT | 13:30 UTC | +826,661,821.1 → +893,751,163.0 | ✗ | -6,906,970.4 (4) | ✓ | ✓ |
| TV 1s | USDT | okno 6h | +369,951,095.7 → +437,040,437.6 | ✗ | -6,906,970.4 (4) | ✓ | ✓ |

## Session profile under different anchors (Binance perp 1m, to the call)

His drawn VAH: 61160 (± 20). Distances to his zone in ATR(1h), 0 = inside.

| anchor | from | VAH | POC | VAL | VAH − his VAH | in ATR | within ± | VAH / POC / VAL to his zone ATR |
|---|---|---|---|---|---|---|---|---|
| 20:00 UTC | 2026-11-30 20:00 | 61,440.0 | 60,475.0 | 59,490.0 | +280.0 | 0.56 | ✗ | 0.0 / 1.64 / 3.6 |
| 00:00 UTC | 2026-12-01 00:00 | 61,080.0 | 60,475.0 | 60,110.0 | -80.0 | -0.16 | ✗ | 0.44 / 1.64 / 2.36 |
| 13:30 UTC | 2026-11-30 13:30 | 60,320.0 | 58,895.0 | 57,850.0 | -840.0 | -1.67 | ✗ | 1.95 / 4.78 / 6.85 |
| 22:00 UTC | 2026-11-30 22:00 | 61,440.0 | 60,475.0 | 59,770.0 | +280.0 | 0.56 | ✗ | 0.0 / 1.64 / 3.04 |
| 24h kroczące | 2026-11-30 11:10 | 60,240.0 | 59,375.0 | 57,850.0 | -920.0 | -1.83 | ✗ | 2.11 / 3.82 / 6.85 |

## Volume bubbles around the call (Binance + Bybit perp, 1m, 2026-12-01 10:10 – 2026-12-01 11:40 UTC)

Bubble = 1m bar x 25.0 price bucket with taker volume ≥ the day's threshold (top 0.5 % of the previous 7 days; 2026-12-01: 454.5). Rows at or after the call time are outcome (later candles).


No bubble in the window.

## CVD at the sweep by source and method (secondary reference)

His reading (note): cvd czerwone → divergence None, red / green after the sweep True.
Entry sweep: **first** within 60 min (pushes beyond the swept level in 60 min: 1, starting 10:40).

Swing minute 2026-12-01 09:50, sweep minute 2026-12-01 11:05; CVD from the session anchor 2026-11-30 13:30. TV method sub-bars: Binance spot 1s, others 1m (Bybit / OKX: the Binance perp candle's direction; Coinbase: the Binance spot candle's).

| source | method | CVD swing → sweep | leg Δ | divergence | Δ 5 min after (min) | red / green | agrees |
|---|---|---|---|---|---|---|---|
| Binance spot | aggressor | +1,325.3 → +1,380.3 | +55.0 | False | +18.3 (4) | False | False |
| Binance perp | aggressor | +1,847.9 → +2,364.1 | +516.1 | False | -65.3 (4) | True | True |
| Bybit perp | aggressor | +2,108.0 → +2,351.8 | +243.8 | False | -4.6 (4) | True | True |
| OKX perp | aggressor | +786.1 → +1,407.7 | +621.6 | False | -65.1 (4) | True | True |
| Coinbase spot | aggressor | – → – | – | None | – (0) | None | None |
| Binance spot | tv | +1,710.0 → +1,884.1 | +174.0 | False | -6.4 (4) | True | True |
| Binance perp | tv | +13,405.9 → +14,364.3 | +958.4 | False | +18.9 (4) | False | False |
| Bybit perp | tv | +6,692.7 → +7,095.2 | +402.5 | False | +48.6 (4) | False | False |
| OKX perp | tv | +5,349.1 → +6,284.9 | +935.7 | False | +36.0 (4) | False | False |
| Coinbase spot | tv | – → – | – | None | – (0) | None | None |
| perp suma | aggressor | +4,742.1 → +6,123.6 | +1,381.5 | False | -135.0 (4) | True | True |
| perp suma | tv | +25,447.8 → +27,744.3 | +2,296.6 | False | +103.4 (4) | False | False |

## Variant rules around the call (diagnostics, later candles)

- **e** (15m bars): 10:15 blocked by bias; 10:30 blocked by bias; 10:45 blocked by bias; 11:00 blocked by bias; 11:15 blocked by bias
- **f** (15m bars): 10:15 blocked by sfp; 10:30 no confirmation; 10:45 blocked by poi; 11:00 no confirmation; 11:15 blocked by poi
- **g** (1m sweeps): 10:12 swing 61,020.0 → blocked by poi_vah; 10:32 swing 61,130.2 → blocked by poi_vah; 10:40 swing 61,224.2 → blocked by poi_vah; 10:58 swing 61,324.6 → blocked by poi_vah; 11:02 swing 61,340.7 → blocked by poi_vah

## Outcome replay (after the call; not a feature)

status target, fill 2026-12-01 11:11, mae_r 0.399, tp_r 6.4, tp_hit True, be_touch_after_1r True, minutes_to_tp 170

