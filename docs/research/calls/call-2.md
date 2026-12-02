# Call #2 — BTCUSDT short 2026-12-02 12:22 UTC

Zone 60,075.0 – 60,160.0; entry 60075.0, SL 60150.0, TP 59575.0. Note: POI w VAH sesji (b-profil), sweep lokalnego high, CVD bearish div 1m, TS 1m, TP1 SSL, potem BE

All features are computed from 1m candles **before** the call time (no lookahead); the variant diagnostics and the outcome replay use later candles and are labelled.

## Context at the call

- Session `off`; 142 min after the London-open end (10:00 UTC), -68 min after the NY open (13:30 UTC); ATR(1h) 453.3.
- Bias: daily b1 -1 (close 59,668.0 vs EMA50 69,376.8), 4H b1 -1 (close 60,008.0 vs EMA50 60,340.7); daily with the call: True, 4H counter-move: False.
- 1H dealing range 59,475.1 – 60,732.7; entry at 48% → discount.
- Session profile from 2026-12-01 13:30: VAH 60,640.0, POC 59,735.0, VAL 59,570.0; range 59,475.1 – 61,294.5; POC at 14% of the range → shape b (g's halves rule: b); last close above POC.

## POIs within ± 0.5 × ATR(1h) of the entry

Zones invalidated (close beyond the far edge) before the call and left out: 22.

| kind | side | level / zone | known from | fresh | first touch |
|---|---|---|---|---|---|
| zone_30m | supply | 60,264.0 – 60,373.0 | 2026-12-01 23:30 | False | 2026-12-02 04:35 |
| zone_30m | supply | 60,156.8 – 60,732.7 | 2026-12-02 09:30 | True | – |
| zone_30m | supply | 60,064.6 – 60,359.2 | 2026-12-02 10:00 | False | 2026-12-02 11:57 |
| zone_30m | supply | 59,816.2 – 60,064.7 | 2026-12-02 10:30 | False | 2026-12-02 11:04 |
| zone_1h | supply | 60,064.6 – 60,732.7 | 2026-12-02 11:00 | False | 2026-12-02 11:57 |
| pd_val |  | 60,190.0 | 2026-12-02 00:00 | False | 2026-12-02 04:23 |
| pw_poc |  | 59,935.0 | 2026-11-30 00:00 | False | 2026-11-30 00:01 |
| pd_ny_lo |  | 60,111.8 | 2026-12-01 20:00 | False | 2026-12-01 22:37 |
| asia_hi |  | 60,264.8 | 2026-12-02 07:00 | False | 2026-12-02 08:00 |

## Sweep, orderflow, structure (30 min before the call)

| tf | swing | swing time | sweep | extreme | size bps |
|---|---|---|---|---|---|
| 1m | 60,046.2 | 2026-12-02 12:07 | 2026-12-02 12:12 | 60,138.2 | 15.3 |
| 5m | 60,083.2 | 2026-12-02 11:55 | 2026-12-02 12:17 | 60,138.2 | 9.2 |
| 15m | – | – | none | – | – |

CVD at the sweep vs the swing (Binance perp): 1m Δ +101.9 → divergence False; 5m Δ +128.0 → divergence False. Absorption bar: 2026-12-02 12:19.

Structure shift after the sweep (first close beyond the leg's swing, before the call): 1m 59,990.5 → none; 5m 59,990.5 → none; 15m None → none

Deltas before the call (base asset; minutes present):

| venue | 15m | 30m | 60m |
|---|---|---|---|
| binance_perp | +88.0 (15) | +2.4 (30) | +728.9 (60) |
| bybit_perp | +23.1 (15) | -55.7 (30) | +44.0 (60) |
| okx_perp | -196.8 (15) | -289.5 (30) | -148.8 (60) |
| perp_sum | -85.8 (15) | -342.8 (30) | +624.1 (60) |
| coinbase_spot | +43.2 (15) | +52.5 (30) | +116.3 (60) |
| bitfinex_spot | +0.1 (15) | +0.3 (30) | +2.4 (60) |

Risk: stop 12.5 bps = 0.17 × ATR(1h); target 6.67 R; round-trip cost taker/taker 1.068 R, maker/taker 0.694 R, maker/maker 0.320 R.

## Variant rules around the call (diagnostics, later candles)

- **e** (15m bars): 11:30 blocked by sfp; 11:45 blocked by premium; 12:00 blocked by premium; 12:15 blocked by sfp; 12:30 blocked by poi
- **f** (15m bars): 11:30 blocked by sfp; 11:45 blocked by premium; 12:00 blocked by premium; 12:15 no confirmation; 12:30 filter_range_edge
- **g** (1m sweeps): 11:23 swing 59,823.8 → blocked by inside_poi; 11:29 swing 59,843.5 → blocked by inside_poi; 11:41 swing 59,844.6 → blocked by inside_poi; 11:57 swing 60,062.6 → taken; 12:12 swing 60,046.2 → blocked by shift; 12:17 swing 60,083.2 → blocked by divergence

## Outcome replay (after the call; not a feature)

status target, fill 2026-12-02 12:23, mae_r 0.559, tp_r 6.667, tp_hit True, be_touch_after_1r True, minutes_to_tp 104

