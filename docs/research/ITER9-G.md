# P9|g — paper variant g "Profesor 1m" — informational backtest — run `20261202T151256Z-iter9-a352082c`

Commit `3cab031bdb62-dirty`, config `a352082c6f6fa86a`. Pre-registration: DECISIONS D-068, committed before any g code (rules R1–R11: daily bias → 1h / 30m / 4H / D zone at the session volume-profile VAH / VAL (profile from 13:30 UTC of the previous day, b / P shape) → price inside the zone → 1m sweep of a 1m swing, 1m CVD divergence, 1m structure shift → limit retest entry, stop beyond the sweep, TP1 ≥ 3 R then BE). Windows A 2024-12-28 … 2025-12-27, B 2026-09-28 … 2026-11-26; the hold-out 2025-12-28 … 2026-09-27 is not run (0 runs). BTCUSDT only. Costs `okx_eu_inverse` + `bucket1` slippage: maker limit entry (no slippage), maker TP legs, taker + slippage on stop / BE / time exits. Cumulative in-sample configurations 91 → 92. Run time 39 s, peak RSS 0.36 GB (`nice -n 10`). **Informational only: it does not gate paper (g runs regardless, owner decision); no tuning; variants a–f unchanged.** Orderflow = 1m delta from the Binance kline taker-buy volume (D-054).

## Funnel — 1m sweeps surviving each rule (BTCUSDT)

A sweep = the first 1m minute trading beyond an intact 1m fractal 3/3 swing (≤ 60 min old); rules in the pre-registered top-down order (R3 daily bias → R4 session profile → R5 zone at VAH / VAL → R6 inside → R7 shift and CVD divergence → R10 target ≥ 3 R → R8 order (not while another order is live) → R8 limit fill → R1 filters → daily limit). Every sweep is evaluated on its own; the resulting orders are taken in placement order and one placed while another order is live is skipped (`order_live`).

| window | sweeps | bias | profile | poi_vah | inside_poi | shift | divergence | target | order | filled | filters | daily_limit |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BTCUSDT A | 22,490 | 10,651 | 3,684 | 2,876 | 1,442 | 425 | 158 | 148 | 142 | 116 | 114 | 63 |
| BTCUSDT B | 3,898 | 1,794 | 635 | 501 | 314 | 94 | 39 | 35 | 31 | 27 | 27 | 15 |

Order outcomes (one row per placed order or setup without a target):

| window | daily_limit | filter_session | no_target | not_filled | order_live | taken | placed | filled | fill rate |
|---|---|---|---|---|---|---|---|---|---|
| BTCUSDT A | 51 | 2 | 10 | 26 | 6 | 63 | 142 | 116 | 81.7% |
| BTCUSDT B | 12 | 0 | 4 | 4 | 4 | 15 | 31 | 27 | 87.1% |

Taker-buy (delta) coverage inside the windows: BTCUSDT A 100.0 %, BTCUSDT B 100.0 % (unknown delta never confirms the divergence).

## Results (default costs: maker limit entry, maker TP legs, taker + 1 bucket on stop / BE / time exits) — informational only, no verdict, g runs in paper regardless

| group | N | win | BE exits | mean R | median R | mean bps | 90 % CI mean R | max DD R | trades / month | stop / RT cost bps | MDE R |
|---|---|---|---|---|---|---|---|---|---|---|---|
| BTCUSDT A | 63 | 15.9% | 0.0% | -0.529 | -1.328 | -11.0 | [-0.905, -0.127] | 37.6 | 5.3 | 25 / 8.0 | 0.585 |
| BTCUSDT B | 15 | 26.7% | 0.0% | -0.209 | -1.258 | -7.0 | [-0.985, +0.637] | 7.5 | 7.6 | 23 / 8.3 | 1.202 |
| BTCUSDT A+B | 78 | 17.9% | 0.0% | -0.467 | -1.321 | -10.3 | [-0.806, -0.101] | 44.1 | 5.6 | 25 / 8.1 | 0.534 |

Cost in R per trade (gross R − net R, default costs) and exits:

| window | N | mean cost R | median cost R | mean gross R | mean net R | TP1 hit | exit kinds |
|---|---|---|---|---|---|---|---|
| A | 63 | 0.342 | 0.328 | -0.187 | -0.529 | 15.9% | stop 51, time 2, tp1+time 1, tp1+tp2 9 |
| B | 15 | 0.359 | 0.339 | +0.150 | -0.209 | 13.3% | stop 10, time 3, tp1+tp2 2 |
| A+B | 78 | 0.345 | 0.330 | -0.122 | -0.467 | 15.4% | stop 61, time 5, tp1+time 1, tp1+tp2 11 |

### Top-3 dependence (net R, default costs)

| group | N | mean R | mean R without the 3 best | 3 best: sum R | all trades: sum R |
|---|---|---|---|---|---|
| A | 63 | -0.529 | -0.777 | +13.29 | -33.30 |
| B | 15 | -0.209 | -1.071 | +9.72 | -3.13 |
| A+B | 78 | -0.467 | -0.663 | +13.29 | -36.44 |

Cost sensitivity (mean net R; identical trades; g's entry is always a maker limit, so `maker_entry` equals `default`):

| scenario | A | B | A+B | A+B bps |
|---|---|---|---|---|
| default | -0.529 | -0.209 | -0.467 | -10.3 |
| maker_entry | -0.529 | -0.209 | -0.467 | -10.3 |
| slip_okx_2tick | -0.490 | -0.159 | -0.427 | -9.4 |
| slip_okx_4tick | -0.491 | -0.160 | -0.427 | -9.4 |
| fees_okx_regular | -0.529 | -0.209 | -0.467 | -10.3 |
| fees_binance_regular | -0.529 | -0.209 | -0.467 | -10.3 |

## Example trades (5 best and 5 worst by net R)

### 1. best — SHORT, fill 2025-09-09 07:35 UTC (window A)

![trade 1](../screens/iter9/trade-01-best.png)

- session profile (from 09-08 13:30): VAH 112,860, POC 111,975, VAL 111,790, b-shape; POI(s) `zone_30m:112900/113272;zone_4h:112300/112948`
- sweep 09-09 07:30 of the 1m swing 113,210 (09-09 07:26), extreme 113,213, Δ -12; shift close 09-09 07:32 beyond 113,150
- limit 113,150 placed 09-09 07:33, filled 09-09 07:35; stop 113,328 (16 bps); TP1 112,485 (ssl_1m, 3.73 R); TP2 111,975 (session_poc)
- exit 1 112,485 at 09-09 11:58, exit 2 111,975 at 09-09 14:07 (tp1+tp2); gross +5.16 R, net +4.90 R (cost 0.25 R)

### 2. best — SHORT, fill 2025-11-17 15:11 UTC (window A)

![trade 2](../screens/iter9/trade-02-best.png)

- session profile (from 11-16 13:30): VAH 95,350, POC 94,245, VAL 93,740, b-shape; POI(s) `zone_1h:95371.9/95636;zone_1h:95530.1/95909.1;zone_30m:95283.4/95533.9;zone_30m:94538.1/95340`
- sweep 11-17 15:06 of the 1m swing 94,975.9 (11-17 15:02), extreme 94,977.2, Δ -59; shift close 11-17 15:08 beyond 94,540.5
- limit 94,540.5 placed 11-17 15:09, filled 11-17 15:11; stop 95,015.5 (50 bps); TP1 92,922.8 (ssl_1m, 3.41 R)
- exit 1 92,922.8 at 11-17 17:44, exit 2 91,656.2 at 11-17 19:59 (tp1+time); gross +4.74 R, net +4.62 R (cost 0.12 R)

### 3. best — SHORT, fill 2025-02-11 07:52 UTC (window A)

![trade 3](../screens/iter9/trade-03-best.png)

- session profile (from 02-10 13:30): VAH 98,070, POC 97,265, VAL 97,140, b-shape; POI(s) `zone_4h:98063.3/99124.2;zone_4h:98164.9/99093;zone_4h:97703.8/100112`
- sweep 02-11 07:41 of the 1m swing 98,418.6 (02-11 06:58), extreme 98,432.4, Δ -427; shift close 02-11 07:51 beyond 98,265.2
- limit 98,265.2 placed 02-11 07:52, filled 02-11 07:52; stop 98,453.9 (19 bps); TP1 97,515.3 (ssl_1m, 3.97 R); TP2 97,514.6 (ssl_1m)
- exit 1 97,515.3 at 02-11 13:27, exit 2 97,514.6 at 02-11 13:28 (tp1+tp2); gross +3.98 R, net +3.77 R (cost 0.21 R)

### 4. best — LONG, fill 2025-02-04 10:46 UTC (window A)

![trade 4](../screens/iter9/trade-04-best.png)

- session profile (from 02-03 13:30): VAH 101,420, POC 98,615, VAL 97,830, P-shape; POI(s) `zone_1h:99150.1/97993.3;zone_4h:98802.7/94111`
- sweep 02-04 10:33 of the 1m swing 98,603.5 (02-04 10:26), extreme 98,476.4, Δ +40; shift close 02-04 10:43 beyond 98,767.2
- limit 98,767.2 placed 02-04 10:44, filled 02-04 10:46; stop 98,431.8 (34 bps); TP1 100,055 (bsl_1m, 3.84 R); TP2 100,085 (bsl_1m)
- exit 1 100,055 at 02-04 14:33, exit 2 100,085 at 02-04 14:34 (tp1+tp2); gross +3.88 R, net +3.77 R (cost 0.12 R)

### 5. best — LONG, fill 2026-10-05 09:40 UTC (window B)

![trade 5](../screens/iter9/trade-05-best.png)

- session profile (from 10-04 13:30): VAH 86,670, POC 86,225, VAL 85,720, P-shape; POI(s) `zone_30m:85734.1/85409.2;zone_30m:85832.6/85728.6;zone_1h:85734.1/85369`
- sweep 10-05 09:33 of the 1m swing 85,830 (10-05 09:26), extreme 85,815.9, Δ +48; shift close 10-05 09:38 beyond 85,893.6
- limit 85,893.6 placed 10-05 09:39, filled 10-05 09:40; stop 85,753.3 (16 bps); TP1 86,442.9 (bsl_1m, 3.92 R); TP2 86,454.2 (htf_4h)
- exit 1 86,442.9 at 10-05 13:58, exit 2 86,454.2 at 10-05 14:07 (tp1+tp2); gross +3.96 R, net +3.71 R (cost 0.25 R)

### 6. worst — SHORT, fill 2025-03-24 09:00 UTC (window A)

![trade 6](../screens/iter9/trade-06-worst.png)

- session profile (from 03-23 13:30): VAH 86,640, POC 84,975, VAL 84,810, b-shape; POI(s) `zone_30m:86747.8/87500`
- sweep 03-24 08:56 of the 1m swing 87,464.7 (03-24 08:49), extreme 87,475.5, Δ -81; shift close 03-24 08:57 beyond 87,388.7
- limit 87,388.7 placed 03-24 08:58, filled 03-24 09:00; stop 87,531 (16 bps); TP1 86,808 (ssl_1m, 4.08 R); TP2 86,750 (ssl_1m)
- exit 1 87,531 at 03-24 10:35, exit 2 87,531 at 03-24 10:35 (stop); gross -1.00 R, net -1.50 R (cost 0.50 R)

### 7. worst — SHORT, fill 2025-03-27 10:00 UTC (window A)

![trade 7](../screens/iter9/trade-07-worst.png)

- session profile (from 03-26 13:30): VAH 87,350, POC 86,585, VAL 86,460, b-shape; POI(s) `zone_30m:87440.1/87767.5`
- sweep 03-27 09:52 of the 1m swing 87,440 (03-27 09:46), extreme 87,470, Δ -3; shift close 03-27 09:58 beyond 87,390
- limit 87,390 placed 03-27 09:59, filled 03-27 10:00; stop 87,532.3 (16 bps); TP1 86,752.3 (ssl_1m, 4.48 R); TP2 86,739.2 (ssl_1m)
- exit 1 87,532.3 at 03-27 10:06, exit 2 87,532.3 at 03-27 10:06 (stop); gross -1.00 R, net -1.50 R (cost 0.50 R)

### 8. worst — SHORT, fill 2025-12-23 13:24 UTC (window A)

![trade 8](../screens/iter9/trade-08-worst.png)

- session profile (from 12-22 13:30): VAH 89,310, POC 87,565, VAL 86,980, b-shape; POI(s) `zone_1h:87191.4/90363.2;zone_4h:86939.2/90363.2;zone_30m:89271/89488.8;zone_30m:89104.8/89477.5;zone_1h:89104.8/89488.8`
- sweep 12-23 13:19 of the 1m swing 87,753.7 (12-23 13:15), extreme 87,776.1, Δ -24; shift close 12-23 13:23 beyond 87,666.1
- limit 87,666.1 placed 12-23 13:24, filled 12-23 13:24; stop 87,808.8 (16 bps); TP1 87,202.1 (ssl_1m, 3.25 R); TP2 87,117.4 (ssl_1m)
- exit 1 87,808.8 at 12-23 13:28, exit 2 87,808.8 at 12-23 13:28 (stop); gross -1.00 R, net -1.50 R (cost 0.50 R)

### 9. worst — SHORT, fill 2025-12-22 11:02 UTC (window A)

![trade 9](../screens/iter9/trade-09-worst.png)

- session profile (from 12-21 13:30): VAH 89,140, POC 88,255, VAL 87,770, b-shape; POI(s) `zone_1h:88004.3/89845;zone_4h:86996.6/89845;zone_30m:87191.4/90050;zone_1h:87191.4/90363.2;zone_4h:86939.2/90363.2;zone_4h:87257/89447.9`
- sweep 12-22 10:52 of the 1m swing 89,800 (12-22 10:47), extreme 89,818.2, Δ -2; shift close 12-22 11:00 beyond 89,739
- limit 89,739 placed 12-22 11:01, filled 12-22 11:02; stop 89,884.6 (16 bps); TP1 89,258.1 (ssl_1m, 3.30 R); TP2 89,253.1 (ssl_1m)
- exit 1 89,884.6 at 12-22 11:31, exit 2 89,884.6 at 12-22 11:31 (stop); gross -1.00 R, net -1.50 R (cost 0.50 R)

### 10. worst — SHORT, fill 2025-02-12 08:42 UTC (window A)

![trade 10](../screens/iter9/trade-10-worst.png)

- session profile (from 02-11 13:30): VAH 96,400, POC 95,855, VAL 94,930, b-shape; POI(s) `zone_1h:96328/97002;zone_1h:96120/96346.1;zone_30m:96188.4/96468.5`
- sweep 02-12 08:37 of the 1m swing 96,299.8 (02-12 08:32), extreme 96,337, Δ -12; shift close 02-12 08:40 beyond 96,250
- limit 96,250 placed 02-12 08:41, filled 02-12 08:42; stop 96,404.8 (16 bps); TP1 95,704.9 (ssl_1m, 3.52 R); TP2 95,635.2 (ssl_1m)
- exit 1 96,404.8 at 02-12 08:50, exit 2 96,404.8 at 02-12 08:50 (stop); gross -1.00 R, net -1.50 R (cost 0.50 R)

