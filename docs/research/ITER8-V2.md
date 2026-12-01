# P8|v2 — paper variant f "Profesor v2" — informational backtest — run `20261201T154259Z-iter8v2-afcdda21`

Commit `79c3b9569d07-dirty`, config `afcdda219b94ae21`. Pre-registration: DECISIONS D-062, committed before any f code ran (rules = D-055 with changes a–e: daily-only bias, liquidity levels as POIs / SFP references, perp-delta orderflow alternative, 15m MSS within 90 min, liquidity levels and HTF zones among the targets). Windows A 2024-12-28 … 2025-12-27, B 2026-09-28 … 2026-11-26; the hold-out 2025-12-28 … 2026-09-27 is not run (0 runs). Six symbols. Costs `okx_eu_inverse` + `bucket1` slippage per side; taker entry. Run time 179 s, peak RSS 0.55 GB (`nice -n 10`). **Informational only: no tuning, no verdict that changes anything; variant f runs in paper regardless (owner decision); variants a–e unchanged.** Orderflow = 1m delta from the Binance kline taker-buy volume (D-054).

## Funnel — candidates surviving each rule (pooled over the six symbols)

A candidate is a closed 15m candle × direction; rules in the pre-registered order (bias = daily only; POI and SFP include the liquidity levels; orderflow = perp delta or D-055 divergence / absorption; mss = 15m MSS within 90 min).

| window | candidates | bias | premium | poi | sfp | orderflow | mss | filters | target | daily_limit |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 420,480 | 198,624 | 110,355 | 37,826 | 15,706 | 8,641 | 3,036 | 759 | 744 | 496 |
| B | 69,120 | 32,928 | 18,383 | 6,424 | 2,611 | 1,466 | 482 | 110 | 104 | 76 |

Per symbol (A + B):

| symbol | candidates | bias | premium | poi | sfp | orderflow | mss | filters | target | daily_limit |
|---|---|---|---|---|---|---|---|---|---|---|
| BTCUSDT | 81,600 | 38,688 | 21,560 | 7,684 | 3,164 | 1,825 | 666 | 166 | 165 | 110 |
| ETHUSDT | 81,600 | 38,976 | 21,536 | 7,073 | 2,958 | 1,661 | 592 | 151 | 146 | 95 |
| SOLUSDT | 81,600 | 38,784 | 21,347 | 7,564 | 3,144 | 1,720 | 596 | 150 | 143 | 96 |
| BNBUSDT | 81,600 | 38,400 | 20,651 | 7,129 | 2,889 | 1,629 | 555 | 134 | 134 | 88 |
| XRPUSDT | 81,600 | 38,016 | 21,439 | 7,310 | 3,022 | 1,591 | 529 | 130 | 124 | 90 |
| DOGEUSDT | 81,600 | 38,688 | 22,205 | 7,490 | 3,140 | 1,681 | 580 | 138 | 136 | 93 |

## Reference only — D-055 verdict thresholds applied to `P8|v2`, window A pooled: **KILL** — mean net R in A -0.183 ≤ 0.

Informational (D-062): f runs in paper regardless; nothing is tuned or promoted from this table.

| group | N | win | BE exits | mean R | median R | mean bps | 90 % CI mean R | max DD R | trades / month | stop / RT cost bps | MDE R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| pooled A | 496 | 41.1% | 13.3% | -0.183 | -1.068 | -20.0 | [-0.278, -0.085] | 106.2 | 41.4 | 113 / 13.1 | 0.146 |
| pooled B | 76 | 43.4% | 14.5% | -0.192 | -1.129 | -3.4 | [-0.432, +0.058] | 25.4 | 38.6 | 89 / 15.5 | 0.375 |
| pooled A+B | 572 | 41.4% | 13.5% | -0.184 | -1.071 | -17.8 | [-0.272, -0.095] | 112.3 | 41.0 | 110 / 13.4 | 0.133 |
| BTCUSDT A | 98 | 43.9% | 12.2% | -0.164 | -1.075 | -10.7 | [-0.372, +0.056] | 27.3 | 8.2 | 80 / 12.0 | 0.317 |
| BTCUSDT B | 12 | 41.7% | 16.7% | -0.115 | -1.180 | +0.2 | [-0.835, +0.755] | 5.7 | 6.1 | 58 / 12.7 | 1.206 |
| ETHUSDT A | 82 | 47.6% | 14.6% | -0.061 | -1.047 | -13.8 | [-0.283, +0.164] | 15.1 | 6.8 | 121 / 13.5 | 0.338 |
| ETHUSDT B | 13 | 38.5% | 7.7% | -0.331 | -1.147 | +0.2 | [-0.854, +0.218] | 8.3 | 6.6 | 86 / 14.4 | 0.806 |
| SOLUSDT A | 83 | 37.3% | 8.4% | -0.132 | -1.070 | -15.8 | [-0.392, +0.143] | 21.2 | 6.9 | 137 / 13.6 | 0.403 |
| SOLUSDT B | 13 | 23.1% | 0.0% | -0.586 | -1.160 | -58.3 | [-0.999, -0.012] | 9.2 | 6.6 | 111 / 16.2 | 0.749 |
| BNBUSDT A | 79 | 36.7% | 19.0% | -0.462 | -1.103 | -35.9 | [-0.644, -0.271] | 36.9 | 6.6 | 83 / 13.1 | 0.282 |
| BNBUSDT B | 9 | 55.6% | 33.3% | +0.005 | +0.417 | +9.3 | [-0.661, +0.675] | 2.5 | 4.6 | 64 / 13.3 | 1.006 |
| XRPUSDT A | 78 | 32.1% | 9.0% | -0.374 | -1.074 | -66.2 | [-0.595, -0.149] | 34.2 | 6.5 | 128 / 13.4 | 0.337 |
| XRPUSDT B | 12 | 50.0% | 25.0% | -0.322 | -0.534 | +2.4 | [-0.788, +0.155] | 6.1 | 6.1 | 104 / 16.4 | 0.703 |
| DOGEUSDT A | 76 | 48.7% | 17.1% | +0.092 | -1.038 | +20.8 | [-0.178, +0.379] | 14.8 | 6.3 | 138 / 13.1 | 0.419 |
| DOGEUSDT B | 17 | 52.9% | 11.8% | +0.148 | +0.359 | +22.6 | [-0.401, +0.706] | 2.9 | 8.6 | 101 / 18.3 | 0.839 |

### Top-3 dependence (net R, default costs)

| group | N | mean R | mean R without the 3 best | 3 best: sum R | all trades: sum R |
|---|---|---|---|---|---|
| pooled A | 496 | -0.183 | -0.216 | +15.80 | -90.58 |
| pooled B | 76 | -0.192 | -0.329 | +9.42 | -14.59 |
| pooled A+B | 572 | -0.184 | -0.213 | +16.22 | -105.16 |

Cost sensitivity (mean net R; identical trades):

| scenario | A | B | A+B | A+B bps |
|---|---|---|---|---|
| default | -0.183 | -0.192 | -0.184 | -17.8 |
| maker_entry | -0.126 | -0.116 | -0.124 | -13.1 |
| slip_okx_2tick | -0.157 | -0.152 | -0.156 | -15.7 |
| slip_okx_4tick | -0.169 | -0.181 | -0.170 | -17.0 |

Exits {'stop': 329, 'time': 16, 'tp1+be': 77, 'tp1+time': 7, 'tp1+tp2': 143}; TP1 kinds {'asia_hi': 41, 'asia_lo': 63, 'dev_vah': 17, 'dev_val': 33, 'htf_1d': 24, 'htf_4h': 69, 'london_hi': 13, 'london_lo': 28, 'npoc': 8, 'ny_hi': 7, 'ny_lo': 4, 'pd_asia_hi': 21, 'pd_asia_lo': 23, 'pd_london_hi': 23, 'pd_london_lo': 31, 'pd_ny_hi': 40, 'pd_ny_lo': 50, 'pd_vah': 21, 'pd_val': 27, 'today_poc': 29}; orderflow confirmation {'abs': 10, 'abs+delta': 42, 'delta': 340, 'div': 7, 'div+abs': 2, 'div+abs+delta': 25, 'div+delta': 146} (div = CVD divergence, abs = absorption, delta = perp delta since the sweep); direction {-1: short, 1: long} {-1: 355, 1: 217}; SFP references swept: dev_vah 206, dev_val 163, swing_15m 139, london_hi 102, london_lo 59, ny_hi 58, ny_lo 28, asia_hi 24, asia_lo 7, pd_vah 6, pd_ny_hi 3, pd_london_hi 2, pd_val 1, pd_ny_lo 1, pd_asia_lo 1; POI kinds: liq_dev_vah 137, liq_dev_val 113, liq_london_hi 107, zone_30m 80, liq_london_lo 65, week_vwap 53, liq_ny_hi 50, zone_1h 44, liq_asia_hi 28, liq_ny_lo 20, liq_asia_lo 9, liq_pd_vah 6, day_vah 6, liq_pd_ny_hi 4, npoc 3, liq_pd_london_hi 2, day_val 2, liq_pd_val 2, liq_pd_london_lo 1, liq_pd_asia_hi 1, day_poc 1, week_vah 1, liq_pd_asia_lo 1, liq_pd_ny_lo 1; median TP1 1.30 R; closed at a window end: 0.

**Cumulative configurations tried in the in-sample windows: 89 + 1 = 90.** Hold-out runs: 0.


## Example trades (`P8|v2`, 5 best and 5 worst by net R)

### 1. best — SOLUSDT SHORT, entry 2025-06-17 10:30 UTC (window A)

![trade 1](../screens/iter8v2/trade-01-best.png)

- POI(s): `liq_dev_val:151.17/151.17`; 1H dealing range 147.41 – 154.29
- SFP 15m candle 06-17 10:15: extreme 151.26 beyond the 15m swing 151.17 (06-17 10:15); orderflow `delta`; 15m MSS close 06-17 10:30 beyond 152.31; swept `dev_val:151.17`, delta since the sweep -50.49
- entry 151.15; stop 151.783 (42 bps, round trip 14.0 bps); TP1 147.41 (asia_lo, 5.90 R), runner target 146.26
- exit 1 147.41 at 06-17 15:23, exit 2 146.26 at 06-17 16:50 (tp1+tp2); gross +6.81 R, net +6.48 R (+271.7 bps)

### 2. best — DOGEUSDT SHORT, entry 2025-02-24 14:30 UTC (window A)

![trade 2](../screens/iter8v2/trade-02-best.png)

- POI(s): `zone_1h:0.23268/0.23377`; 1H dealing range 0.2263 – 0.23377
- SFP 15m candle 02-24 13:30: extreme 0.23241 beyond the 15m swing 0.23208 (02-24 09:30); orderflow `delta`; 15m MSS close 02-24 14:30 beyond 0.22919; swept `swing_15m:0.23208`, delta since the sweep -7.537e+06
- entry 0.22853; stop 0.232764 (185 bps, round trip 12.6 bps); TP1 0.16991 (htf_1d, 13.85 R), runner target 0.15924
- exit 1 0.20567 at 02-25 14:29, exit 2 0.20567 at 02-25 14:29 (time); gross +5.40 R, net +5.33 R (+988.2 bps)

### 3. best — BTCUSDT LONG, entry 2026-10-01 14:30 UTC (window B)

![trade 3](../screens/iter8v2/trade-03-best.png)

- POI(s): `week_vwap:83722.1/83722.1`; 1H dealing range 83,136.6 – 84,379.8
- SFP 15m candle 10-01 14:15: extreme 83,754.2 beyond the 15m swing 83,940 (10-01 14:15); orderflow `delta`; 15m MSS close 10-01 14:30 beyond 84,029.6; swept `dev_vah:83940`, delta since the sweep +162.6
- entry 84,082.1; stop 83,712.3 (44 bps, round trip 12.4 bps); TP1 85,529.9 (pd_ny_hi, 3.91 R), runner target 86,100
- exit 1 85,529.9 at 10-02 03:55, exit 2 86,100 at 10-02 04:20 (tp1+tp2); gross +4.69 R, net +4.40 R (+193.6 bps)

### 4. best — DOGEUSDT SHORT, entry 2025-06-17 08:45 UTC (window A)

![trade 4](../screens/iter8v2/trade-04-best.png)

- POI(s): `liq_london_hi:0.17396/0.17396`; 1H dealing range 0.16847 – 0.17602
- SFP 15m candle 06-17 07:45: extreme 0.17404 beyond the 15m swing 0.17396 (06-17 07:00); orderflow `div+delta`; 15m MSS close 06-17 08:45 beyond 0.173; swept `london_hi:0.17396`, delta since the sweep -2.186e+07
- entry 0.17272; stop 0.174286 (91 bps, round trip 13.5 bps); TP1 0.16847 (asia_lo, 2.71 R), runner target 0.16404
- exit 1 0.16847 at 06-17 15:22, exit 2 0.16404 at 06-17 16:59 (tp1+tp2); gross +4.13 R, net +3.98 R (+361.0 bps)

### 5. best — XRPUSDT SHORT, entry 2025-12-15 11:45 UTC (window A)

![trade 5](../screens/iter8v2/trade-05-best.png)

- POI(s): `liq_dev_val:1.9912/1.9912`; 1H dealing range 1.946 – 2.0045
- SFP 15m candle 12-15 11:15: extreme 1.9925 beyond the 15m swing 1.9912 (12-15 11:15); orderflow `delta`; 15m MSS close 12-15 11:45 beyond 1.9904; swept `dev_val:1.9912`, delta since the sweep -9.577e+05
- entry 1.9844; stop 1.99401 (48 bps, round trip 14.0 bps); TP1 1.9732 (asia_lo, 1.17 R), runner target 1.1725
- exit 1 1.9732 at 12-15 13:04, exit 2 1.9191 at 12-16 11:44 (tp1+time); gross +3.98 R, net +3.69 R (+178.8 bps)

### 6. worst — BNBUSDT SHORT, entry 2025-05-06 08:15 UTC (window A)

![trade 6](../screens/iter8v2/trade-06-worst.png)

- POI(s): `liq_dev_vah:599.06/599.06`; 1H dealing range 595.75 – 599.88
- SFP 15m candle 05-06 07:00: extreme 599.2 beyond the 15m swing 599.17 (05-06 05:00); orderflow `div+delta`; 15m MSS close 05-06 08:15 beyond 597.6; swept `dev_vah:599.06;swing_15m:599.17`, delta since the sweep -450.7
- entry 597.42; stop 599.872 (41 bps, round trip 13.7 bps); TP1 592.68 (pd_ny_lo, 1.93 R), runner target 592.16
- exit 1 599.872 at 05-06 18:55, exit 2 599.872 at 05-06 18:55 (stop); gross -1.00 R, net -1.33 R (-54.8 bps)

### 7. worst — ETHUSDT SHORT, entry 2026-10-20 19:15 UTC (window B)

![trade 7](../screens/iter8v2/trade-07-worst.png)

- POI(s): `liq_dev_vah:2437/2437`; 1H dealing range 2,376.18 – 2,477.7
- SFP 15m candle 10-20 19:00: extreme 2,438.22 beyond the 15m swing 2,437 (10-20 19:00); orderflow `delta`; 15m MSS close 10-20 19:15 beyond 2,443.36; swept `dev_vah:2437`, delta since the sweep -75.28
- entry 2,434.51; stop 2,444.81 (42 bps, round trip 14.1 bps); TP1 2,423.45 (pd_ny_hi, 1.07 R), runner target 2,416.82
- exit 1 2,444.81 at 10-20 20:47, exit 2 2,444.81 at 10-20 20:47 (stop); gross -1.00 R, net -1.33 R (-56.5 bps)

### 8. worst — BNBUSDT SHORT, entry 2025-12-16 09:00 UTC (window A)

![trade 8](../screens/iter8v2/trade-08-worst.png)

- POI(s): `liq_dev_vah:860.53/860.53`; 1H dealing range 846.54 – 859.26
- SFP 15m candle 12-16 08:45: extreme 860.94 beyond the 15m swing 860.53 (12-16 08:45); orderflow `delta`; 15m MSS close 12-16 09:00 beyond 859.21; swept `dev_vah:860.53`, delta since the sweep -335
- entry 858.65; stop 861.886 (38 bps, round trip 12.6 bps); TP1 853.71 (pd_val, 1.53 R), runner target 851.62
- exit 1 861.886 at 12-16 09:47, exit 2 861.886 at 12-16 09:47 (stop); gross -1.00 R, net -1.33 R (-50.3 bps)

### 9. worst — SOLUSDT SHORT, entry 2025-03-27 09:45 UTC (window A)

![trade 9](../screens/iter8v2/trade-09-worst.png)

- POI(s): `liq_dev_val:138.03/138.03`; 1H dealing range 135.78 – 140.14
- SFP 15m candle 03-27 09:30: extreme 138.05 beyond the 15m swing 138.03 (03-27 09:30); orderflow `delta`; 15m MSS close 03-27 09:45 beyond 137.93; swept `dev_val:138.03`, delta since the sweep -3,783
- entry 137.86; stop 138.454 (43 bps, round trip 14.4 bps); TP1 136.71 (asia_lo, 1.94 R), runner target 136.13
- exit 1 138.454 at 03-27 10:03, exit 2 138.454 at 03-27 10:03 (stop); gross -1.00 R, net -1.33 R (-57.4 bps)

### 10. worst — BNBUSDT SHORT, entry 2026-10-16 10:15 UTC (window B)

![trade 10](../screens/iter8v2/trade-10-worst.png)

- POI(s): `liq_london_hi:732.78/732.78`; 1H dealing range 725.7 – 735.52
- SFP 15m candle 10-16 08:45: extreme 732.8 beyond the 15m swing 732.78 (10-16 07:15); orderflow `div+delta`; 15m MSS close 10-16 10:15 beyond 730.86; swept `london_hi:732.78;dev_vah:731.72;swing_15m:732.78`, delta since the sweep -1,296
- entry 730.47; stop 733.321 (39 bps, round trip 13.0 bps); TP1 725.7 (asia_lo, 1.67 R), runner target 723.85
- exit 1 733.321 at 10-16 11:11, exit 2 733.321 at 10-16 11:11 (stop); gross -1.00 R, net -1.33 R (-52.1 bps)

