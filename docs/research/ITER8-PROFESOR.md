# ITERATION-8 — "El Profesor replica" — run `20261130T140052Z-iter8-90863d24`

Commit `35d605d76501`, config `90863d249d0e0073`. Pre-registration: DECISIONS D-054 (orderflow data) and D-055 (rules, statistics, verdict), committed before any ITERATION-8 strategy code ran. Windows A 2024-12-28 … 2025-12-27, B 2026-09-28 … 2026-11-26; the hold-out 2025-12-28 … 2026-09-27 is not run (0 runs). Six symbols. Costs `okx_eu_inverse` (maker 0.02 %, taker 0.05 %, UNCONFIRMED) + `bucket1` slippage per side; taker entry. Run time 66 s, peak RSS 0.54 GB (`nice -n 10`). Research only: paper variants a–d, their rules, ledgers and rule versions are unchanged.

## Data (D-054)

Orderflow = 1m delta from the Binance kline taker-buy volume (delta = 2 × taker_buy − volume) for all six symbols; aggTrade footprint exists only for BTC / ETH and serves as the fidelity reference. No offline high-impact news calendar exists, so the news filter is skipped (limitation).

| window symbol | minutes in window | klines missing | taker missing | footprint days |
|---|---|---|---|---|
| A BTCUSDT | 525600 | 0 | 0 | 365 / 365 |
| A ETHUSDT | 525600 | 0 | 0 | 365 / 365 |
| A SOLUSDT | 525600 | 0 | 0 | 0 / 365 |
| A BNBUSDT | 525600 | 0 | 0 | 0 / 365 |
| A XRPUSDT | 525600 | 0 | 0 | 0 / 365 |
| A DOGEUSDT | 525600 | 0 | 0 | 0 / 365 |
| B BTCUSDT | 86400 | 0 | 0 | 60 / 60 |
| B ETHUSDT | 86400 | 0 | 0 | 60 / 60 |
| B SOLUSDT | 86400 | 0 | 0 | 0 / 60 |
| B BNBUSDT | 86400 | 0 | 0 | 0 / 60 |
| B XRPUSDT | 86400 | 0 | 0 | 0 / 60 |
| B DOGEUSDT | 86400 | 0 | 0 | 0 / 60 |

Kline taker-buy delta vs aggTrade footprint delta (delta = buy - sell aggressor volume):

| window symbol | minutes | exact 1m (abs diff ≤ 1e-6 × vol) | corr 1m | corr 5m | 5m sign agree | days with equal buy volume (rel 1e-9) |
|---|---|---|---|---|---|---|
| A BTCUSDT | 525581 | 85.99% | 0.99995 | 0.99999 | 99.98% | 181 / 364 |
| A ETHUSDT | 525581 | 81.75% | 0.99998 | 0.99999 | 99.98% | 157 / 364 |
| B BTCUSDT | 86400 | 88.32% | 0.99999 | 1.00000 | 99.99% | 50 / 60 |
| B ETHUSDT | 86400 | 87.64% | 0.99999 | 1.00000 | 99.99% | 54 / 60 |

## Funnel — candidates surviving each rule (pooled over the six symbols)

A candidate is a closed 15m candle × direction. Rules in the pre-registered order; a rule a diagnostic does not use passes everything through (shown in italics).

| config | window | candidates | bias | premium | poi | sfp | orderflow | mss | filters | target | daily_limit |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `P8|primary` | A | 420,480 | 138,984 | 68,733 | 9,189 | 1,099 | 739 | 161 | 52 | 29 | 29 |
| `P8|primary` | B | 69,120 | 25,775 | 13,385 | 1,843 | 265 | 201 | 37 | 13 | 4 | 4 |
| `P8|diag1` | A | 420,480 | 138,984 | 68,733 | 9,189 | 1,099 | *1,099* | 238 | 83 | 47 | 47 |
| `P8|diag1` | B | 69,120 | 25,775 | 13,385 | 1,843 | 265 | *265* | 48 | 16 | 5 | 5 |
| `P8|diag2` | A | 420,480 | 138,984 | *138,984* | 15,289 | 1,611 | 1,039 | 209 | 62 | 33 | 33 |
| `P8|diag2` | B | 69,120 | 25,775 | *25,775* | 3,018 | 359 | 266 | 52 | 15 | 4 | 4 |

Primary funnel per symbol (A + B):

| symbol | candidates | bias | premium | poi | sfp | orderflow | mss | filters | target | daily_limit |
|---|---|---|---|---|---|---|---|---|---|---|
| BTCUSDT | 81,600 | 26,350 | 12,758 | 1,807 | 229 | 154 | 34 | 12 | 4 | 4 |
| ETHUSDT | 81,600 | 27,008 | 13,576 | 1,742 | 250 | 176 | 44 | 18 | 10 | 10 |
| SOLUSDT | 81,600 | 29,152 | 14,390 | 2,102 | 236 | 168 | 39 | 7 | 5 | 5 |
| BNBUSDT | 81,600 | 26,766 | 12,874 | 1,761 | 214 | 152 | 28 | 11 | 4 | 4 |
| XRPUSDT | 81,600 | 26,794 | 13,625 | 1,797 | 227 | 149 | 22 | 6 | 3 | 3 |
| DOGEUSDT | 81,600 | 28,689 | 14,895 | 1,823 | 208 | 141 | 31 | 11 | 7 | 7 |

## Verdict (pre-registered, `P8|primary`, window A pooled): **INCONCLUSIVE** — 29 pooled trades in A < 30 (no tuning allowed).

## `P8|primary`

| group | N | win | BE exits | mean R | median R | mean bps | 90 % CI mean R | max DD R | trades / month | stop / RT cost bps | MDE R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| pooled A | 29 | 48.3% | 24.1% | +0.395 | -1.040 | +28.9 | [-0.184, +1.019] | 10.3 | 2.4 | 115 / 13.2 | 0.913 |
| pooled B | 4 | 50.0% | 0.0% | +0.199 | +0.104 | +37.6 | [-1.278, +1.582] | 1.3 | 2.0 | 74 / 17.2 | 1.852 |
| pooled A+B | 33 | 48.5% | 21.2% | +0.371 | -1.040 | +30.0 | [-0.155, +0.942] | 10.3 | 2.4 | 110 / 13.7 | 0.829 |
| BTCUSDT A | 4 | 50.0% | 0.0% | +1.727 | +0.811 | +59.8 | [-1.225, +4.667] | 2.5 | 0.3 | 45 / 12.1 | 4.085 |
| BTCUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| ETHUSDT A | 9 | 55.6% | 33.3% | +0.268 | +0.552 | -2.6 | [-0.471, +1.025] | 2.8 | 0.8 | 139 / 13.4 | 1.132 |
| ETHUSDT B | 1 | 0.0% | 0.0% | -1.267 | -1.267 | -73.9 | – (n < 2) | 1.3 | 0.5 | 58 / 15.5 | – |
| SOLUSDT A | 5 | 40.0% | 0.0% | +0.651 | -1.061 | +178.9 | [-1.109, +2.422] | 3.4 | 0.4 | 172 / 13.9 | 2.446 |
| SOLUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| BNBUSDT A | 4 | 50.0% | 50.0% | -0.272 | -0.259 | -21.8 | [-1.177, +0.646] | 2.5 | 0.3 | 72 / 13.0 | 1.200 |
| BNBUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| XRPUSDT A | 2 | 50.0% | 0.0% | +0.936 | +0.936 | +65.7 | [-1.132, +3.005] | 1.1 | 0.2 | 91 / 13.5 | 3.665 |
| XRPUSDT B | 1 | 100.0% | 0.0% | +1.475 | +1.475 | +152.5 | – (n < 2) | 0.0 | 0.5 | 103 / 18.1 | – |
| DOGEUSDT A | 5 | 40.0% | 40.0% | -0.381 | -1.083 | -63.0 | [-1.096, +0.343] | 2.2 | 0.4 | 113 / 12.9 | 0.992 |
| DOGEUSDT B | 2 | 50.0% | 0.0% | +0.295 | +0.295 | +35.9 | [-1.311, +1.901] | 1.3 | 1.0 | 67 / 17.6 | 2.845 |

Cost sensitivity (mean net R; identical trades):

| scenario | A | B | A+B | A+B bps |
|---|---|---|---|---|
| default | +0.395 | +0.199 | +0.371 | +30.0 |
| maker_entry | +0.449 | +0.293 | +0.430 | +34.8 |
| slip_okx_2tick | +0.421 | +0.251 | +0.400 | +32.3 |
| slip_okx_4tick | +0.411 | +0.202 | +0.386 | +31.0 |

Exits {'stop': 17, 'tp1+be': 7, 'tp1+time': 4, 'tp1+tp2': 5}; TP1 kinds {'npoc': 4, 'pd_vah': 3, 'pd_val': 16, 'swing_15m': 6, 'today_poc': 4}; orderflow confirmation {'abs': 7, 'div': 19, 'div+abs': 7} (div = CVD divergence, abs = absorption); direction {-1: short, 1: long} {-1: 29, 1: 4}; POI kinds zone_30m 20, zone_1h 13, week_vwap 9, day_val 1; median TP1 2.03 R; closed at a window end: 0.

## `P8|diag1` (diagnostic, cannot be promoted)

| group | N | win | BE exits | mean R | median R | mean bps | 90 % CI mean R | max DD R | trades / month | stop / RT cost bps | MDE R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| pooled A | 47 | 36.2% | 19.1% | -0.056 | -1.084 | -16.4 | [-0.435, +0.378] | 19.1 | 3.9 | 115 / 13.1 | 0.625 |
| pooled B | 5 | 40.0% | 0.0% | -0.107 | -1.267 | +18.1 | [-1.302, +1.088] | 2.6 | 2.5 | 68 / 16.7 | 1.644 |
| pooled A+B | 52 | 36.5% | 17.3% | -0.061 | -1.084 | -13.0 | [-0.433, +0.344] | 19.1 | 3.7 | 111 / 13.4 | 0.589 |
| BTCUSDT A | 7 | 28.6% | 0.0% | +0.453 | -1.192 | +8.1 | [-1.252, +2.184] | 6.3 | 0.6 | 47 / 12.0 | 2.720 |
| BTCUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| ETHUSDT A | 12 | 41.7% | 25.0% | -0.070 | -1.057 | -45.7 | [-0.668, +0.594] | 4.9 | 1.0 | 145 / 13.4 | 0.953 |
| ETHUSDT B | 1 | 0.0% | 0.0% | -1.267 | -1.267 | -73.9 | – (n < 2) | 1.3 | 0.5 | 58 / 15.5 | – |
| SOLUSDT A | 8 | 37.5% | 12.5% | +0.310 | -1.082 | +100.6 | [-0.787, +1.552] | 3.4 | 0.7 | 157 / 14.0 | 1.708 |
| SOLUSDT B | 1 | 0.0% | 0.0% | -1.333 | -1.333 | -59.9 | – (n < 2) | 1.3 | 0.5 | 45 / 15.0 | – |
| BNBUSDT A | 5 | 40.0% | 40.0% | -0.469 | -1.125 | -29.7 | [-1.219, +0.297] | 3.7 | 0.4 | 67 / 12.9 | 1.058 |
| BNBUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| XRPUSDT A | 6 | 33.3% | 16.7% | -0.163 | -1.083 | -41.0 | [-1.117, +0.946] | 4.0 | 0.5 | 111 / 13.3 | 1.558 |
| XRPUSDT B | 1 | 100.0% | 0.0% | +1.475 | +1.475 | +152.5 | – (n < 2) | 0.0 | 0.5 | 103 / 18.1 | – |
| DOGEUSDT A | 9 | 33.3% | 22.2% | -0.460 | -1.083 | -76.3 | [-0.913, +0.044] | 5.2 | 0.8 | 122 / 12.6 | 0.754 |
| DOGEUSDT B | 2 | 50.0% | 0.0% | +0.295 | +0.295 | +35.9 | [-1.311, +1.901] | 1.3 | 1.0 | 67 / 17.6 | 2.845 |

## `P8|diag2` (diagnostic, cannot be promoted)

| group | N | win | BE exits | mean R | median R | mean bps | 90 % CI mean R | max DD R | trades / month | stop / RT cost bps | MDE R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| pooled A | 33 | 48.5% | 21.2% | +0.491 | -1.040 | +37.6 | [-0.074, +1.116] | 11.5 | 2.8 | 110 / 13.1 | 0.900 |
| pooled B | 4 | 50.0% | 0.0% | +0.199 | +0.104 | +37.6 | [-1.278, +1.582] | 1.3 | 2.0 | 74 / 17.2 | 1.866 |
| pooled A+B | 37 | 48.6% | 18.9% | +0.459 | -1.040 | +37.6 | [-0.078, +1.024] | 11.5 | 2.6 | 106 / 13.6 | 0.831 |
| BTCUSDT A | 4 | 50.0% | 0.0% | +1.727 | +0.811 | +59.8 | [-1.225, +4.667] | 2.5 | 0.3 | 45 / 12.1 | 4.049 |
| BTCUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| ETHUSDT A | 10 | 60.0% | 30.0% | +0.440 | +0.680 | +16.9 | [-0.279, +1.166] | 2.8 | 0.8 | 135 / 13.4 | 1.094 |
| ETHUSDT B | 1 | 0.0% | 0.0% | -1.267 | -1.267 | -73.9 | – (n < 2) | 1.3 | 0.5 | 58 / 15.5 | – |
| SOLUSDT A | 5 | 40.0% | 0.0% | +0.651 | -1.061 | +178.9 | [-1.106, +2.422] | 3.4 | 0.4 | 172 / 13.9 | 2.441 |
| SOLUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| BNBUSDT A | 7 | 42.9% | 28.6% | +0.236 | -1.125 | +17.2 | [-0.948, +1.756] | 3.7 | 0.6 | 71 / 12.9 | 2.033 |
| BNBUSDT B | 0 | – | – | – | – | – | – | – | 0.0 | – | – |
| XRPUSDT A | 2 | 50.0% | 0.0% | +0.936 | +0.936 | +65.7 | [-1.132, +3.005] | 1.1 | 0.2 | 91 / 13.5 | 3.665 |
| XRPUSDT B | 1 | 100.0% | 0.0% | +1.475 | +1.475 | +152.5 | – (n < 2) | 0.0 | 0.5 | 103 / 18.1 | – |
| DOGEUSDT A | 5 | 40.0% | 40.0% | -0.381 | -1.083 | -63.0 | [-1.096, +0.343] | 2.2 | 0.4 | 113 / 12.9 | 0.988 |
| DOGEUSDT B | 2 | 50.0% | 0.0% | +0.295 | +0.295 | +35.9 | [-1.311, +1.901] | 1.3 | 1.0 | 67 / 17.6 | 2.845 |

**Cumulative configurations tried in the in-sample windows: 86 + 3 = 89.** Hold-out runs: 0.


## Example trades (`P8|primary`, 5 best and 5 worst by net R)

### 1. best — BTCUSDT SHORT, entry 2025-12-15 10:10 UTC (window A)

![trade 1](../screens/iter8/trade-01-best.png)

- POI(s): `zone_1h:89991.4/90112.3`; 1H dealing range 87,504.3 – 89,972.4
- SFP 15m candle 12-15 09:45: extreme 89,940 beyond the 15m swing 89,888 (12-15 09:00); orderflow `div+abs`; 5m MSS close 12-15 10:10 beyond 89,781.6
- entry 89,777; stop 90,106.3 (37 bps, round trip 12.2 bps); TP1 88,640 (pd_val, 3.45 R), runner: 24 h time stop
- exit 1 88,640 at 12-15 14:49, exit 2 86,336.9 at 12-16 10:09 (tp1+time); gross +6.95 R, net +6.62 R (+242.8 bps)

### 2. best — SOLUSDT SHORT, entry 2025-11-20 13:45 UTC (window A)

![trade 2](../screens/iter8/trade-02-best.png)

- POI(s): `zone_1h:143.36/143.91;zone_30m:143.36/143.7`; 1H dealing range 130.44 – 144.78
- SFP 15m candle 11-20 13:30: extreme 143.44 beyond the 15m swing 142.47 (11-20 11:00); orderflow `abs`; 5m MSS close 11-20 13:45 beyond 141.33
- entry 141.15; stop 143.624 (175 bps, round trip 14.3 bps); TP1 134.85 (pd_val, 2.55 R), runner: 24 h time stop
- exit 1 134.85 at 11-20 16:14, exit 2 127.7 at 11-21 13:44 (tp1+time); gross +3.99 R, net +3.91 R (+685.7 bps)

### 3. best — XRPUSDT SHORT, entry 2025-11-18 19:50 UTC (window A)

![trade 3](../screens/iter8/trade-03-best.png)

- POI(s): `zone_30m:2.2411/2.2679`; 1H dealing range 2.149 – 2.2014
- SFP 15m candle 11-18 19:15: extreme 2.2393 beyond the 15m swing 2.2379 (11-18 16:30); orderflow `abs`; 5m MSS close 11-18 19:50 beyond 2.2276
- entry 2.2244; stop 2.24261 (82 bps, round trip 13.6 bps); TP1 2.1712 (pd_val, 2.92 R), runner target 2.1622
- exit 1 2.1712 at 11-19 04:33, exit 2 2.1622 at 11-19 05:07 (tp1+tp2); gross +3.17 R, net +3.00 R (+245.9 bps)

### 4. best — BTCUSDT SHORT, entry 2025-08-28 13:30 UTC (window A)

![trade 4](../screens/iter8/trade-04-best.png)

- POI(s): `zone_30m:113329/113621`; 1H dealing range 110,811 – 113,318
- SFP 15m candle 08-28 13:15: extreme 113,429 beyond the 15m swing 113,318 (08-28 07:15); orderflow `div+abs`; 5m MSS close 08-28 13:30 beyond 113,030
- entry 112,987; stop 113,478 (43 bps, round trip 11.8 bps); TP1 111,990 (pd_vah, 2.03 R), runner target 110,960
- exit 1 111,990 at 08-28 19:43, exit 2 110,960 at 08-29 06:17 (tp1+tp2); gross +3.08 R, net +2.81 R (+122.1 bps)

### 5. best — ETHUSDT LONG, entry 2025-05-28 10:30 UTC (window A)

![trade 5](../screens/iter8/trade-05-best.png)

- POI(s): `zone_1h:2606.95/2568.53;zone_30m:2606.95/2589.22`; 1H dealing range 2,617 – 2,711.8
- SFP 15m candle 05-28 10:00: extreme 2,606 beyond the 15m swing 2,617 (05-28 02:15); orderflow `div+abs`; 5m MSS close 05-28 10:30 beyond 2,629.64
- entry 2,633.32; stop 2,604 (111 bps, round trip 13.8 bps); TP1 2,708.5 (pd_vah, 2.56 R), runner: 24 h time stop
- exit 1 2,708.5 at 05-29 00:41, exit 2 2,723.92 at 05-29 10:29 (tp1+time); gross +2.83 R, net +2.70 R (+300.8 bps)

### 6. worst — BNBUSDT SHORT, entry 2025-06-23 19:45 UTC (window A)

![trade 6](../screens/iter8/trade-06-worst.png)

- POI(s): `zone_30m:630.42/630.93`; 1H dealing range 615.6 – 624.89
- SFP 15m candle 06-23 19:30: extreme 630.86 beyond the 15m swing 629.92 (06-23 18:30); orderflow `abs`; 5m MSS close 06-23 19:45 beyond 629.07
- entry 628.77; stop 631.321 (41 bps, round trip 13.5 bps); TP1 620.895 (today_poc, 3.09 R), runner target 616.54
- exit 1 631.321 at 06-23 20:12, exit 2 631.321 at 06-23 20:12 (stop); gross -1.00 R, net -1.33 R (-54.1 bps)

### 7. worst — BTCUSDT LONG, entry 2025-06-30 09:10 UTC (window A)

![trade 7](../screens/iter8/trade-07-worst.png)

- POI(s): `zone_30m:107420/107300`; 1H dealing range 107,204 – 108,784
- SFP 15m candle 06-30 08:45: extreme 107,401 beyond the 15m swing 107,428 (06-30 07:00); orderflow `div+abs`; 5m MSS close 06-30 09:10 beyond 107,590
- entry 107,603; stop 107,221 (36 bps, round trip 11.9 bps); TP1 108,000 (pd_vah, 1.04 R), runner target 108,435
- exit 1 107,221 at 06-30 14:08, exit 2 107,221 at 06-30 14:08 (stop); gross -1.00 R, net -1.33 R (-47.4 bps)

### 8. worst — DOGEUSDT SHORT, entry 2026-10-19 19:55 UTC (window B)

![trade 8](../screens/iter8/trade-08-worst.png)

- POI(s): `week_vwap:0.0794527/0.0794527`; 1H dealing range 0.07855 – 0.08
- SFP 15m candle 10-19 19:15: extreme 0.07942 beyond the 15m swing 0.07934 (10-19 18:00); orderflow `div`; 5m MSS close 10-19 19:55 beyond 0.07914
- entry 0.07904; stop 0.0794879 (57 bps, round trip 17.6 bps); TP1 0.07767 (pd_val, 3.06 R), runner: 24 h time stop
- exit 1 0.0794879 at 10-19 20:17, exit 2 0.0794879 at 10-19 20:17 (stop); gross -1.00 R, net -1.31 R (-74.3 bps)

### 9. worst — ETHUSDT SHORT, entry 2026-11-19 10:30 UTC (window B)

![trade 9](../screens/iter8/trade-09-worst.png)

- POI(s): `zone_1h:1811.07/1815.38;zone_30m:1812.84/1814`; 1H dealing range 1,763.05 – 1,818.92
- SFP 15m candle 11-19 10:00: extreme 1,813.13 beyond the 15m swing 1,810.63 (11-19 07:00); orderflow `div`; 5m MSS close 11-19 10:30 beyond 1,804.16
- entry 1,804.14; stop 1,814.66 (58 bps, round trip 15.5 bps); TP1 1,766 (pd_val, 3.63 R), runner: 24 h time stop
- exit 1 1,814.66 at 11-19 13:56, exit 2 1,814.66 at 11-19 13:56 (stop); gross -1.00 R, net -1.27 R (-73.9 bps)

### 10. worst — BTCUSDT SHORT, entry 2025-03-13 08:15 UTC (window A)

![trade 10](../screens/iter8/trade-10-worst.png)

- POI(s): `zone_30m:83537.1/83864`; 1H dealing range 80,578.5 – 84,307.1
- SFP 15m candle 03-13 07:15: extreme 83,545.9 beyond the 15m swing 83,505.8 (03-13 05:15); orderflow `div`; 5m MSS close 03-13 08:15 beyond 83,104.6
- entry 83,060; stop 83,606.5 (66 bps, round trip 12.4 bps); TP1 81,650 (pd_val, 2.58 R), runner: 24 h time stop
- exit 1 83,606.5 at 03-13 12:30, exit 2 83,606.5 at 03-13 12:30 (stop); gross -1.00 R, net -1.19 R (-78.2 bps)


## Notes added after the run (descriptive, not part of the verdict) — DECISIONS D-056

- The verdict is INCONCLUSIVE by one trade (29 < 30). Had the trade count reached 30, the
  pre-registered CI rule would have applied: the lower bound −0.184 R is below −0.1 R, i.e. KILL.
- The positive mean is concentrated: window A mean +0.395 R with all 29 trades, +0.173 R without
  the best trade, −0.080 R without the best three. The median trade is a full stop (−1.04 R).
- 29 of 33 trades (A+B) are shorts: the bias filter and the premium side select the falling
  market of window A.
- An identical earlier run (`20261130T135304Z-iter8-90863d24`) on commit 90a8ee7 with uncommitted
  dashboard edits gave the same trades and funnel; this report is the clean-commit run of record.
- Paper variant e trades exactly `P8|primary` (D-057) for fidelity against the trader's calls,
  not because of this result.
