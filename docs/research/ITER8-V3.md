# P8|v3 — "Profesor v3" (research, D-064) — run `20261201T163442Z-iter8v3-62ef5c75`

Commit `f6199411013e-dirty`, config `62ef5c75ebd93722`. Pre-registration: DECISIONS D-064, committed before any v3 code ran (rules = P8|v2 / D-062 with two changes: the setup is the second sweep of a London high / low or VAH / VAL swept before — second sweep from 10:00 UTC, at least 2 × 15m bars after the first, no close beyond in between — and the TS level is the nearest internal 15m swing between the two sweeps). Windows A 2024-12-28 … 2025-12-27, B 2026-09-28 … 2026-11-26; the hold-out 2025-12-28 … 2026-09-27 is not run (0 runs). Six symbols. Costs `okx_eu_inverse` + `bucket1` slippage per side; taker entry. Run time 305 s, peak RSS 0.56 GB (`nice -n 10`). Research only; variants a–f unchanged. The decision below is the pre-registered one.

## Funnel — candidates surviving each rule (pooled over the six symbols)

A candidate is a closed 15m candle × direction; rules in the pre-registered order (bias = daily only; POI and SFP include the liquidity levels; orderflow = perp delta or D-055 divergence / absorption; mss = 15m MSS within 90 min; v3: sfp = second sweep of a London high / low or VAH / VAL swept before, mss = close beyond the internal 15m swing between the two sweeps).

| window | candidates | bias | premium | poi | sfp | orderflow | mss | filters | target | daily_limit |
|---|---|---|---|---|---|---|---|---|---|---|
| A | 420,480 | 198,624 | 110,355 | 37,826 | 3,081 | 1,064 | 352 | 152 | 149 | 123 |
| B | 69,120 | 32,928 | 18,383 | 6,424 | 569 | 219 | 63 | 19 | 19 | 16 |

Per symbol (A + B):

| symbol | candidates | bias | premium | poi | sfp | orderflow | mss | filters | target | daily_limit |
|---|---|---|---|---|---|---|---|---|---|---|
| BTCUSDT | 81,600 | 38,688 | 21,560 | 7,684 | 555 | 223 | 79 | 34 | 34 | 27 |
| ETHUSDT | 81,600 | 38,976 | 21,536 | 7,073 | 652 | 249 | 80 | 30 | 30 | 24 |
| SOLUSDT | 81,600 | 38,784 | 21,347 | 7,564 | 623 | 219 | 59 | 24 | 24 | 22 |
| BNBUSDT | 81,600 | 38,400 | 20,651 | 7,129 | 537 | 196 | 59 | 25 | 23 | 21 |
| XRPUSDT | 81,600 | 38,016 | 21,439 | 7,310 | 639 | 181 | 63 | 24 | 24 | 20 |
| DOGEUSDT | 81,600 | 38,688 | 22,205 | 7,490 | 644 | 215 | 75 | 34 | 33 | 25 |

## Decision (pre-registered, D-064, `P8|v3`, window A pooled): **KILL** — 90 % CI lower bound in A -0.200 R ≤ -0.1 R.

| group | N | win | BE exits | mean R | median R | mean bps | 90 % CI mean R | max DD R | trades / month | stop / RT cost bps | MDE R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| pooled A | 123 | 44.7% | 9.8% | +0.000 | -1.048 | -15.9 | [-0.200, +0.203] | 18.6 | 10.3 | 147 / 13.2 | 0.305 |
| pooled B | 16 | 50.0% | 18.8% | -0.010 | -0.304 | +3.1 | [-0.521, +0.518] | 5.1 | 8.1 | 93 / 14.4 | 0.789 |
| pooled A+B | 139 | 45.3% | 10.8% | -0.001 | -1.048 | -13.7 | [-0.186, +0.186] | 18.6 | 10.0 | 141 / 13.3 | 0.281 |
| BTCUSDT A | 21 | 61.9% | 19.0% | +0.347 | +0.561 | +18.4 | [-0.102, +0.784] | 2.4 | 1.8 | 97 / 12.1 | 0.666 |
| BTCUSDT B | 6 | 50.0% | 16.7% | -0.108 | -0.335 | +3.6 | [-0.912, +0.729] | 2.2 | 3.0 | 70 / 12.7 | 1.208 |
| ETHUSDT A | 21 | 38.1% | 14.3% | -0.276 | -1.068 | -45.6 | [-0.661, +0.138] | 10.4 | 1.8 | 141 / 13.9 | 0.603 |
| ETHUSDT B | 3 | 66.7% | 33.3% | +0.177 | +0.516 | +21.8 | [-0.608, +0.961] | 1.2 | 1.5 | 95 / 15.6 | 1.422 |
| SOLUSDT A | 21 | 47.6% | 9.5% | +0.051 | -1.024 | -11.6 | [-0.392, +0.500] | 2.8 | 1.8 | 194 / 13.7 | 0.673 |
| SOLUSDT B | 1 | 0.0% | 0.0% | -1.065 | -1.065 | -245.3 | – (n < 2) | 1.1 | 0.5 | 230 / 15.0 | – |
| BNBUSDT A | 18 | 50.0% | 5.6% | +0.179 | -0.373 | +21.6 | [-0.411, +0.825] | 4.6 | 1.5 | 116 / 13.0 | 0.928 |
| BNBUSDT B | 3 | 66.7% | 33.3% | +0.386 | +0.617 | +33.5 | [-0.664, +1.437] | 1.3 | 1.5 | 60 / 13.4 | 1.850 |
| XRPUSDT A | 19 | 36.8% | 10.5% | -0.143 | -1.047 | -47.4 | [-0.656, +0.447] | 5.7 | 1.6 | 173 / 13.4 | 0.835 |
| XRPUSDT B | 1 | 100.0% | 0.0% | +2.201 | +2.201 | +357.4 | – (n < 2) | 0.0 | 0.5 | 162 / 17.8 | – |
| DOGEUSDT A | 23 | 34.8% | 0.0% | -0.133 | -1.080 | -27.2 | [-0.598, +0.352] | 7.1 | 1.9 | 158 / 13.0 | 0.710 |
| DOGEUSDT B | 2 | 0.0% | 0.0% | -1.165 | -1.165 | -125.2 | [-1.198, -1.132] | 2.3 | 1.0 | 108 / 17.2 | 0.058 |

### Top-3 dependence (net R, default costs)

| group | N | mean R | mean R without the 3 best | 3 best: sum R | all trades: sum R |
|---|---|---|---|---|---|
| pooled A | 123 | +0.000 | -0.095 | +11.48 | +0.02 |
| pooled B | 16 | -0.010 | -0.444 | +5.62 | -0.15 |
| pooled A+B | 139 | -0.001 | -0.085 | +11.48 | -0.13 |

Cost sensitivity (mean net R; identical trades):

| scenario | A | B | A+B | A+B bps |
|---|---|---|---|---|
| default | +0.000 | -0.010 | -0.001 | -13.7 |
| maker_entry | +0.042 | +0.058 | +0.044 | -9.0 |
| slip_okx_2tick | +0.019 | +0.032 | +0.020 | -11.6 |
| slip_okx_4tick | +0.010 | +0.021 | +0.011 | -12.7 |

Exits {'stop': 75, 'time': 4, 'tp1+be': 15, 'tp1+time': 4, 'tp1+tp2': 41}; TP1 kinds {'asia_hi': 10, 'asia_lo': 14, 'dev_vah': 3, 'dev_val': 10, 'htf_1d': 1, 'htf_4h': 22, 'london_hi': 5, 'london_lo': 10, 'ny_hi': 4, 'ny_lo': 2, 'pd_asia_hi': 2, 'pd_asia_lo': 8, 'pd_london_hi': 7, 'pd_london_lo': 6, 'pd_ny_hi': 7, 'pd_ny_lo': 9, 'pd_vah': 10, 'pd_val': 4, 'today_poc': 5}; orderflow confirmation {'abs': 2, 'abs+delta': 19, 'delta': 78, 'div': 2, 'div+abs': 2, 'div+abs+delta': 5, 'div+delta': 31} (div = CVD divergence, abs = absorption, delta = perp delta since the sweep); direction {-1: short, 1: long} {-1: 96, 1: 43}; SFP references swept: dev_vah 48, london_hi 45, dev_val 40, london_lo 10, pd_vah 2, pd_val 1; POI kinds: liq_london_hi 40, liq_dev_vah 39, zone_30m 34, zone_1h 22, liq_dev_val 16, liq_london_lo 13, liq_ny_hi 11, liq_asia_hi 7, week_vwap 6, day_poc 2, liq_pd_vah 2, day_vah 2, liq_pd_ny_lo 1, liq_ny_lo 1, liq_asia_lo 1; median TP1 1.26 R; closed at a window end: 0.

**Cumulative configurations tried in the in-sample windows: 90 + 1 = 91.** Hold-out runs: 0.


## Example trades (`P8|v3`, 5 best and 5 worst by net R)

### 1. best — BNBUSDT SHORT, entry 2025-11-20 13:45 UTC (window A)

![trade 1](../screens/iter8v3/trade-01-best.png)

- POI(s): `liq_dev_vah:909.81/909.81`; 1H dealing range 872.03 – 916
- SFP 15m candle 11-20 13:30: extreme 910.38 beyond the 15m swing 909.5 (11-20 07:45); orderflow `div+delta`; 15m MSS close 11-20 13:45 beyond 905.2; swept `london_hi:909.5`, delta since the sweep -699.4
- entry 898.95; stop 911.132 (136 bps, round trip 12.4 bps); TP1 872.03 (pd_ny_lo, 2.21 R), runner target 808.21
- exit 1 872.03 at 11-20 17:11, exit 2 808.21 at 11-21 07:34 (tp1+tp2); gross +4.83 R, net +4.74 R (+642.3 bps)

### 2. best — XRPUSDT SHORT, entry 2025-03-27 10:45 UTC (window A)

![trade 2](../screens/iter8v3/trade-02-best.png)

- POI(s): `liq_dev_vah:2.3776/2.3776`; 1H dealing range 2.3254 – 2.3883
- SFP 15m candle 03-27 10:00: extreme 2.376 beyond the 15m swing 2.3752 (03-27 10:00); orderflow `delta`; 15m MSS close 03-27 10:45 beyond 2.3628; swept `dev_vah:2.3752`, delta since the sweep -9.476e+05
- entry 2.3587; stop 2.37809 (82 bps, round trip 13.4 bps); TP1 2.2937 (htf_4h, 3.35 R), runner target 2.2558
- exit 1 2.2937 at 03-28 04:32, exit 2 2.2558 at 03-28 04:41 (tp1+tp2); gross +4.33 R, net +4.17 R (+342.7 bps)

### 3. best — DOGEUSDT SHORT, entry 2025-01-28 15:00 UTC (window A)

![trade 3](../screens/iter8v3/trade-03-best.png)

- POI(s): `zone_1h:0.33655/0.33858;zone_30m:0.33668/0.33858`; 1H dealing range 0.31701 – 0.33889
- SFP 15m candle 01-28 14:45: extreme 0.3375 beyond the 15m swing 0.33681 (01-28 14:45); orderflow `delta`; 15m MSS close 01-28 15:00 beyond 0.333; swept `dev_vah:0.33681`, delta since the sweep -2.892e+07
- entry 0.33213; stop 0.337882 (173 bps, round trip 11.8 bps); TP1 0.31701 (pd_ny_lo, 2.63 R), runner target 0.31696
- exit 1 0.31701 at 01-28 21:53, exit 2 0.31696 at 01-28 21:56 (tp1+tp2); gross +2.63 R, net +2.57 R (+444.4 bps)

### 4. best — DOGEUSDT SHORT, entry 2025-12-15 14:30 UTC (window A)

![trade 4](../screens/iter8v3/trade-04-best.png)

- POI(s): `liq_dev_vah:0.13734/0.13734`; 1H dealing range 0.13591 – 0.13769
- SFP 15m candle 12-15 14:15: extreme 0.13743 beyond the 15m swing 0.13731 (12-15 09:45); orderflow `div+delta`; 15m MSS close 12-15 14:30 beyond 0.13683; swept `london_hi:0.13731`, delta since the sweep -8.362e+06
- entry 0.13655; stop 0.137537 (72 bps, round trip 14.4 bps); TP1 0.13424 (htf_4h, 2.34 R), runner target 0.13397
- exit 1 0.13424 at 12-15 14:55, exit 2 0.13397 at 12-15 14:56 (tp1+tp2); gross +2.48 R, net +2.28 R (+164.8 bps)

### 5. best — SOLUSDT LONG, entry 2025-10-02 15:15 UTC (window A)

![trade 5](../screens/iter8v3/trade-05-best.png)

- POI(s): `liq_london_lo:222.3/222.3`; 1H dealing range 222.3 – 226.89
- SFP 15m candle 10-02 15:00: extreme 222.53 beyond the 15m swing 222.75 (10-02 15:00); orderflow `delta`; 15m MSS close 10-02 15:15 beyond 224; swept `dev_vah:222.75`, delta since the sweep +6.801e+04
- entry 224.95; stop 222.281 (119 bps, round trip 12.7 bps); TP1 232.72 (htf_4h, 2.91 R), runner target 236.05
- exit 1 232.72 at 10-02 18:50, exit 2 229.75 at 10-03 15:14 (tp1+time); gross +2.36 R, net +2.25 R (+266.6 bps)

### 6. worst — BNBUSDT SHORT, entry 2025-01-30 12:15 UTC (window A)

![trade 6](../screens/iter8v3/trade-06-worst.png)

- POI(s): `liq_london_hi:679.31/679.31;liq_dev_vah:679.69/679.69`; 1H dealing range 674.29 – 679.93
- SFP 15m candle 01-30 11:45: extreme 679.45 beyond the 15m swing 679.16 (01-30 09:30); orderflow `div+delta`; 15m MSS close 01-30 12:15 beyond 678.03; swept `london_hi:679.16`, delta since the sweep -441.5
- entry 677.85; stop 680.544 (40 bps, round trip 13.2 bps); TP1 674.29 (london_lo, 1.32 R), runner target 673.42
- exit 1 680.544 at 01-30 13:30, exit 2 680.544 at 01-30 13:30 (stop); gross -1.00 R, net -1.33 R (-53.0 bps)

### 7. worst — BTCUSDT SHORT, entry 2025-02-10 12:15 UTC (window A)

![trade 7](../screens/iter8v3/trade-07-worst.png)

- POI(s): `liq_dev_vah:97820/97820`; 1H dealing range 94,650.1 – 97,091.8
- SFP 15m candle 02-10 11:45: extreme 97,835 beyond the 15m swing 97,820 (02-10 11:45); orderflow `delta`; 15m MSS close 02-10 12:15 beyond 97,575.1; swept `dev_vah:97820`, delta since the sweep -104.5
- entry 97,559.1; stop 97,911.8 (36 bps, round trip 12.1 bps); TP1 97,047.5 (london_lo, 1.45 R), runner target 97,000
- exit 1 97,911.8 at 02-10 13:47, exit 2 97,911.8 at 02-10 13:47 (stop); gross -1.00 R, net -1.33 R (-48.2 bps)

### 8. worst — BTCUSDT SHORT, entry 2026-11-19 11:15 UTC (window B)

![trade 8](../screens/iter8v3/trade-08-worst.png)

- POI(s): `liq_london_hi:63915.4/63915.4;liq_dev_vah:63910/63910`; 1H dealing range 62,360 – 63,274.2
- SFP 15m candle 11-19 10:45: extreme 63,949.9 beyond the 15m swing 63,911.4 (11-19 09:00); orderflow `div+delta`; 15m MSS close 11-19 11:15 beyond 63,759.2; swept `london_hi:63911.4;dev_vah:63890`, delta since the sweep -400.1
- entry 63,745.6; stop 64,001 (40 bps, round trip 13.1 bps); TP1 62,990 (pd_val, 2.96 R), runner target 62,880
- exit 1 64,001 at 11-19 11:33, exit 2 64,001 at 11-19 11:33 (stop); gross -1.00 R, net -1.33 R (-53.2 bps)

### 9. worst — BNBUSDT LONG, entry 2026-10-07 12:15 UTC (window B)

![trade 9](../screens/iter8v3/trade-09-worst.png)

- POI(s): `liq_london_lo:766.01/766.01`; 1H dealing range 758.18 – 775.76
- SFP 15m candle 10-07 11:45: extreme 765.7 beyond the 15m swing 765.82 (10-07 11:45); orderflow `abs+delta`; 15m MSS close 10-07 12:15 beyond 768.22; swept `dev_val:765.82`, delta since the sweep +830.2
- entry 768.5; stop 765.264 (42 bps, round trip 12.9 bps); TP1 774.07 (dev_vah, 1.72 R), runner target 775.76
- exit 1 765.264 at 10-07 12:27, exit 2 765.264 at 10-07 12:27 (stop); gross -1.00 R, net -1.30 R (-55.0 bps)

### 10. worst — BTCUSDT SHORT, entry 2026-11-06 11:15 UTC (window B)

![trade 10](../screens/iter8v3/trade-10-worst.png)

- POI(s): `liq_london_hi:76253.6/76253.6`; 1H dealing range 75,158 – 76,381.4
- SFP 15m candle 11-06 10:30: extreme 76,272.5 beyond the 15m swing 76,260 (11-06 10:30); orderflow `delta`; 15m MSS close 11-06 11:15 beyond 76,020; swept `dev_vah:76260`, delta since the sweep -465.7
- entry 75,966.1; stop 76,318.7 (46 bps, round trip 12.6 bps); TP1 75,525 (pd_ny_lo, 1.25 R), runner target 75,380
- exit 1 76,318.7 at 11-06 12:25, exit 2 76,318.7 at 11-06 12:25 (stop); gross -1.00 R, net -1.27 R (-59.1 bps)

## Replay of the 2026-12-01 call (BTC short, ~11:10 UTC) — no rule changed

`flowlevels p8-explain --variant v3 --symbol BTCUSDT --side short --from 2026-12-01T10:00 --to 2026-12-01T15:00` (candles the engine would have seen, to 16:53 UTC):

| bar (UTC) | high | close | v3 stage | why |
|---|---|---|---|---|
| 10:30 | 61284.8 | 61264.0 | first sweep of the London high 61270 | — |
| 10:45 | 61340.7 | 61272.1 | close above 61270; first sweep of the London high 61284.8 | 61270 no longer qualifies (a close beyond in between) |
| **11:00 (the call)** | 61479.0 | 61273.7 | **not a second sweep** | 61270: close above; 61284.8: first sweep only 1 bar earlier (< 2) → **blocked by change 1** |
| 12:15 | 61312.7 | 61188.9 | second sweep of the developing VAH 61300 (first 11:45), POI ok | no confirmed internal 15m low between 11:45 and 12:15 → no TS → no trade (change 2) |
| 12:45 | 61389.9 | 61192.8 | second sweep of 61300 (first 12:15) | no POI within 0.1 × ATR |

No v3 trade on BTC that day. Decision unaffected (it is taken on window A only, D-064).

