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
| okx_perp | – | – | – |
| perp_sum | +543.6 (15) | +913.7 (30) | +1,380.0 (60) |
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

## CVD at the sweep by source and method

His reading (note): cvd czerwone → divergence None, red / green after the sweep True.
Entry sweep: **first** within 60 min (pushes beyond the swept level in 60 min: 1, starting 10:40).

Swing minute 2026-12-01 09:50, sweep minute 2026-12-01 11:05; CVD from the session anchor 2026-11-30 13:30. TV method sub-bars: Binance spot 1s, others 1m (Bybit / OKX: the Binance perp candle's direction; Coinbase: the Binance spot candle's).

| source | method | CVD swing → sweep | leg Δ | divergence | Δ 5 min after (min) | red / green | agrees |
|---|---|---|---|---|---|---|---|
| Binance spot | aggressor | +1,325.3 → +1,380.3 | +55.0 | False | +18.3 (4) | False | False |
| Binance perp | aggressor | – → – | +516.1 | False | -65.3 (4) | True | True |
| Bybit perp | aggressor | +2,108.0 → +2,351.8 | +243.8 | False | -4.6 (4) | True | True |
| OKX perp | aggressor | – → – | – | None | – (0) | None | None |
| Coinbase spot | aggressor | – → – | – | None | – (0) | None | None |
| Binance spot | tv | +1,710.0 → +1,884.1 | +174.0 | False | -6.4 (4) | True | True |
| Binance perp | tv | – → – | +958.4 | False | +18.9 (4) | False | False |
| Bybit perp | tv | +6,692.7 → +7,095.2 | +402.5 | False | +48.6 (4) | False | False |
| OKX perp | tv | – → – | – | None | – (0) | None | None |
| Coinbase spot | tv | – → – | – | None | – (0) | None | None |
| perp suma | aggressor | – → – | – | None | – (0) | None | None |
| perp suma | tv | – → – | – | None | – (0) | None | None |

## Variant rules around the call (diagnostics, later candles)

- **e** (15m bars): 10:15 blocked by bias; 10:30 blocked by bias; 10:45 blocked by bias; 11:00 blocked by bias; 11:15 blocked by bias
- **f** (15m bars): 10:15 blocked by sfp; 10:30 no confirmation; 10:45 blocked by poi; 11:00 no confirmation; 11:15 blocked by poi
- **g** (1m sweeps): 10:12 swing 61,020.0 → blocked by poi_vah; 10:32 swing 61,130.2 → blocked by poi_vah; 10:40 swing 61,224.2 → blocked by poi_vah; 10:58 swing 61,324.6 → blocked by poi_vah; 11:02 swing 61,340.7 → blocked by poi_vah

## Outcome replay (after the call; not a feature)

status target, fill 2026-12-01 11:11, mae_r 0.399, tp_r 6.4, tp_hit True, be_touch_after_1r True, minutes_to_tp 170

