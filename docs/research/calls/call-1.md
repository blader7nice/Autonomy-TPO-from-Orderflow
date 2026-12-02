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

## Variant rules around the call (diagnostics, later candles)

- **e** (15m bars): 10:15 blocked by bias; 10:30 blocked by bias; 10:45 blocked by bias; 11:00 blocked by bias; 11:15 blocked by bias
- **f** (15m bars): 10:15 blocked by sfp; 10:30 no confirmation; 10:45 blocked by poi; 11:00 no confirmation; 11:15 blocked by poi
- **g** (1m sweeps): 10:12 swing 61,020.0 → blocked by poi_vah; 10:32 swing 61,130.2 → blocked by poi_vah; 10:40 swing 61,224.2 → blocked by poi_vah; 10:58 swing 61,324.6 → blocked by poi_vah; 11:02 swing 61,340.7 → blocked by poi_vah

## Outcome replay (after the call; not a feature)

status target, fill 2026-12-01 11:11, mae_r 0.399, tp_r 6.4, tp_hit True, be_touch_after_1r True, minutes_to_tp 170

