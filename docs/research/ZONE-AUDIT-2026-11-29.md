# Zone audit, 2026-11-29 (BTCUSDT, BNBUSDT)

Owner question: the dashboard showed no demand zone for BTC while BNB had some. Is that
correct? (DECISIONS D-051.)

**Answer: yes, it follows the rules.** A zone is an active POI from its creation until its
first test (the first 15m bar that reaches its near edge) or the end of its 168 h life. The
rules use the first test only (ITERATION-4/5 pre-registration, step 2).

- **BTC:** 30 demand zones were created between 11-22 12:31 and 11-29 11:59 UTC, and every
  one of them had had its first test by then.
  - 28 were also broken: a 30m close below the far edge.
  - The two deepest came from the 11-25 low: 30m 58,664.2 – 58,066.2 and 1h 58,582.9 –
    58,066.2. Their first test was on 11-29 08:15 UTC; the low since then is 58,200.1
    (10:19). They are tested, not broken.
  - A new 30m demand zone (58,485.1 – 58,309.2) appeared at 12:00 UTC, so BTC has one fresh
    demand zone again.
- **BNB:** its matching zones from the 11-25 low (30m and 1h, 539.78 – 534.84) are still
  fresh. BNB's low since then is 540.61 (11-29 10:19), 0.83 above the near edge, so they were
  never tested. A new 30m demand zone 542.85 – 541.05 appeared at 12:00.

The lists below come from `flowlevels zones --symbols BTCUSDT BNBUSDT`, as of the engine's
computation at 11-29 12:31 UTC. They are computed with the rule code (`method4.zones`,
`method5.first_touch`, the functions the engine runs). The independent reference
(`verify.ref_zones`, no strategy imports) agrees on every zone: 77 BTC and 100 BNB.

**States:**
- **fresh**: not tested, within its 168 h life. An active POI.
- **tested**: "changed" is the open of the first 15m bar that reached the near edge.
- **invalidated**: "changed" is either:
  - the close of the first closed 30m bar, from the test bar on, that closed beyond the far
    edge (broken; information only, no rule uses it); or
  - the end of the 168 h life (expired).

Demand: near = top of the base candle's body, far = its low. Supply: near = bottom of the
body, far = its high. Times are UTC (MM-DD HH:MM). Re-run at any time with
`.venv/bin/flowlevels zones`; the Health page runs the same comparison every 15 minutes
(`zones_now`, `zones_history`).

## BTCUSDT

```
BTCUSDT: zones created 11-22 12:31 .. 11-29 12:31 UTC, last close 58771.4: 77 zones (13 fresh, 4 tested, 60 invalidated)
tf  side        created        near         far  status           changed  reason (first test / break)
30m demand  11-22 17:00     60904.1       60730  invalidated  11-22 18:30  30m close beyond the far edge; touch 11-22 17:00
30m supply  11-22 18:00     61196.5       61413  invalidated  11-23 03:30  30m close beyond the far edge; touch 11-22 23:00
1h  supply  11-22 19:00     60863.4       61413  invalidated  11-23 03:30  30m close beyond the far edge; touch 11-22 20:45
30m demand  11-22 21:30     60709.1     60541.6  invalidated  11-24 03:00  30m close beyond the far edge; touch 11-23 02:00
1h  demand  11-22 22:00     60736.3     60603.8  invalidated  11-23 03:00  30m close beyond the far edge; touch 11-23 02:00
30m supply  11-23 02:30     61057.7     61327.8  invalidated  11-23 03:30  30m close beyond the far edge; touch 11-23 03:00
1h  supply  11-23 03:00     61236.9     61448.8  invalidated  11-23 05:30  30m close beyond the far edge; touch 11-23 03:15
30m demand  11-23 04:00     60719.1     60351.2  invalidated  11-24 03:00  30m close beyond the far edge; touch 11-24 02:00
1h  demand  11-23 05:00     60844.1     60351.2  invalidated  11-24 03:00  30m close beyond the far edge; touch 11-23 19:30
30m demand  11-23 06:00       61276     61033.7  invalidated  11-24 02:30  30m close beyond the far edge; touch 11-23 08:00
30m demand  11-23 14:30     61317.3       61176  invalidated  11-24 02:00  30m close beyond the far edge; touch 11-23 17:30
1h  demand  11-23 15:00     61398.2     61038.1  invalidated  11-24 02:30  30m close beyond the far edge; touch 11-23 17:30
30m supply  11-23 17:30     62695.1     62912.1  fresh                  -  
1h  supply  11-23 18:00     62863.5     63637.7  fresh                  -  
30m supply  11-24 02:30     61303.9     61663.1  invalidated  11-27 05:30  30m close beyond the far edge; touch 11-26 00:15
30m supply  11-24 03:00     61066.8     61578.4  invalidated  11-27 03:30  30m close beyond the far edge; touch 11-26 00:15
30m supply  11-24 03:30     60633.6     61092.2  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-24 04:30
1h  supply  11-24 04:00     61066.8     61663.1  invalidated  11-27 05:30  30m close beyond the far edge; touch 11-26 00:15
30m demand  11-24 04:30     60185.3     59427.9  invalidated  11-24 17:00  30m close beyond the far edge; touch 11-24 08:00
1h  supply  11-24 10:00     60399.3     60544.8  invalidated  11-26 00:30  30m close beyond the far edge; touch 11-24 11:45
30m supply  11-24 11:00     59942.9       60219  invalidated  11-24 12:00  30m close beyond the far edge; touch 11-24 11:30
30m demand  11-24 12:30     59816.2     59495.6  invalidated  11-24 17:00  30m close beyond the far edge; touch 11-24 13:00
1h  demand  11-24 13:00     59963.8       59366  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-24 13:00
1h  supply  11-24 17:00     59986.9     60675.7  invalidated  11-26 00:30  30m close beyond the far edge; touch 11-24 17:00
30m demand  11-24 18:00       59600       59309  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-24 20:00
1h  demand  11-24 19:00     59694.1       59309  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-24 19:30
30m demand  11-24 23:00       59904       59800  invalidated  11-25 00:30  30m close beyond the far edge; touch 11-24 23:30
30m supply  11-25 00:30     59965.7     60040.1  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 18:15
1h  supply  11-25 01:00     59865.2     60085.1  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
30m supply  11-25 01:00     59801.3     60010.7  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
1h  supply  11-25 02:00     59801.3     60040.1  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
30m supply  11-25 02:30       59427     59728.1  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 03:00
1h  supply  11-25 03:00     59632.3     59808.4  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 03:15
30m supply  11-25 05:00     59393.5     59557.2  invalidated  11-25 18:00  30m close beyond the far edge; touch 11-25 07:00
1h  supply  11-25 13:00     58878.4     59179.5  invalidated  11-25 18:00  30m close beyond the far edge; touch 11-25 13:15
30m supply  11-25 14:30     58725.9       58899  invalidated  11-25 17:30  30m close beyond the far edge; touch 11-25 16:15
1h  supply  11-25 15:00     58613.1     58758.6  invalidated  11-25 17:30  30m close beyond the far edge; touch 11-25 15:00
30m demand  11-25 18:00     58664.2     58066.2  tested       11-29 08:15  first touch of the near edge
1h  demand  11-25 19:00     58582.9     58066.2  tested       11-29 08:15  first touch of the near edge
30m demand  11-25 21:30     59919.5       59856  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-25 23:00
30m demand  11-26 00:30     60159.5     59916.6  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-26 15:00
1h  demand  11-26 01:00     60213.6     60014.8  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-26 15:00
30m supply  11-26 06:30     60950.8       61038  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-26 08:45
30m supply  11-26 07:00     60792.5     61045.9  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-26 08:45
1h  supply  11-26 08:00     60792.5     61045.9  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-26 08:45
1h  demand  11-26 10:00     60529.9       60388  invalidated  11-26 15:30  30m close beyond the far edge; touch 11-26 10:30
30m supply  11-26 11:30     60804.4       60980  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-26 12:00
1h  supply  11-26 16:00       60801     60928.4  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-26 16:00
30m supply  11-26 23:00     60791.9       60979  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 01:00
1h  supply  11-27 00:00       60739       60979  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 01:00
1h  demand  11-27 02:00     60544.2     60357.8  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
30m demand  11-27 03:00     60772.7       60583  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
1h  demand  11-27 04:00       60710       60583  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
30m demand  11-27 06:00     61449.8     61372.6  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 11:45
30m supply  11-27 15:30     61394.4     61494.9  fresh                  -  
1h  supply  11-27 16:00     61434.2     61607.6  fresh                  -  
30m supply  11-27 21:00       59886     60038.3  invalidated  11-28 01:30  30m close beyond the far edge; touch 11-27 23:45
30m demand  11-28 00:30     59816.7     59712.1  invalidated  11-28 07:30  30m close beyond the far edge; touch 11-28 01:00
1h  demand  11-28 01:00     59769.3     59553.3  invalidated  11-28 09:00  30m close beyond the far edge; touch 11-28 05:00
30m demand  11-28 02:00       59958       59870  invalidated  11-28 05:30  30m close beyond the far edge; touch 11-28 02:45
30m supply  11-28 03:30     60118.3     60243.1  fresh                  -  
30m supply  11-28 05:30     60000.1     60059.6  fresh                  -  
30m supply  11-28 06:00     59969.5     60028.5  fresh                  -  
1h  supply  11-28 07:00     59969.5     60059.6  fresh                  -  
30m supply  11-28 11:00     59562.8     59642.8  tested       11-28 16:45  first touch of the near edge
1h  supply  11-28 12:00       59543     59642.8  tested       11-28 15:45  first touch of the near edge
30m supply  11-28 20:00     59373.9       59486  invalidated  11-29 06:00  30m close beyond the far edge; touch 11-28 22:30
30m demand  11-28 23:00     59280.6       59121  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 00:00
30m supply  11-29 01:00     59340.8     59425.9  invalidated  11-29 06:00  30m close beyond the far edge; touch 11-29 02:00
1h  supply  11-29 02:00     59340.8     59434.5  invalidated  11-29 06:00  30m close beyond the far edge; touch 11-29 02:00
30m demand  11-29 06:00       59300       59246  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 08:00
1h  demand  11-29 07:00       59300       59236  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 08:00
30m supply  11-29 08:30     59440.5     59559.7  fresh                  -  
1h  supply  11-29 09:00     59440.5     59596.4  fresh                  -  
30m supply  11-29 09:00     59348.1       59623  fresh                  -  
1h  supply  11-29 10:00     59348.1       59623  fresh                  -  
30m demand  11-29 12:00     58485.1     58309.2  fresh                  -  
independent reference: PASS (77 zones)
```

## BNBUSDT

```
BNBUSDT: zones created 11-22 12:31 .. 11-29 12:31 UTC, last close 545.54: 100 zones (15 fresh, 5 tested, 80 invalidated)
tf  side        created        near         far  status           changed  reason (first test / break)
1h  demand  11-22 16:00      555.09       552.8  invalidated  11-24 03:00  30m close beyond the far edge; touch 11-22 20:15
30m demand  11-22 17:00      558.25      556.56  invalidated  11-22 20:00  30m close beyond the far edge; touch 11-22 17:00
30m supply  11-22 18:00      558.83      560.52  invalidated  11-23 01:00  30m close beyond the far edge; touch 11-22 18:30
30m supply  11-22 20:00      557.79      559.52  invalidated  11-23 00:00  30m close beyond the far edge; touch 11-22 20:45
30m demand  11-23 00:00      557.27       555.1  invalidated  11-23 02:30  30m close beyond the far edge; touch 11-23 01:45
1h  demand  11-23 01:00      557.86       555.1  invalidated  11-23 02:30  30m close beyond the far edge; touch 11-23 01:00
30m supply  11-23 02:30      558.43      560.78  invalidated  11-23 06:00  30m close beyond the far edge; touch 11-23 03:00
1h  supply  11-23 03:00      559.54      561.42  invalidated  11-23 14:00  30m close beyond the far edge; touch 11-23 03:15
30m supply  11-23 03:00      555.86      559.99  invalidated  11-23 05:30  30m close beyond the far edge; touch 11-23 03:00
30m demand  11-23 04:00      554.02      550.86  invalidated  11-24 03:00  30m close beyond the far edge; touch 11-23 12:45
1h  demand  11-23 05:00      555.86      550.86  invalidated  11-24 03:00  30m close beyond the far edge; touch 11-23 08:15
30m demand  11-23 06:00      558.41      556.47  invalidated  11-23 08:30  30m close beyond the far edge; touch 11-23 06:15
30m supply  11-23 07:00      560.48      562.69  invalidated  11-23 14:00  30m close beyond the far edge; touch 11-23 09:00
30m demand  11-23 09:30      557.19      555.35  invalidated  11-24 02:30  30m close beyond the far edge; touch 11-23 09:45
30m supply  11-23 10:30      559.57      562.22  invalidated  11-23 14:00  30m close beyond the far edge; touch 11-23 13:45
30m demand  11-23 14:30      556.48      555.79  invalidated  11-24 02:30  30m close beyond the far edge; touch 11-23 19:30
1h  demand  11-23 15:00      556.65       553.7  invalidated  11-24 03:00  30m close beyond the far edge; touch 11-23 19:30
30m supply  11-23 16:30      572.11      576.51  fresh                  -  
1h  supply  11-23 17:00      572.12      587.49  fresh                  -  
1h  supply  11-23 18:00      569.53      576.51  fresh                  -  
30m supply  11-24 03:00      557.94      561.99  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-26 00:00
30m supply  11-24 03:30      554.41      558.56  invalidated  11-26 02:30  30m close beyond the far edge; touch 11-24 04:00
1h  supply  11-24 04:00      557.94      562.18  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-26 00:00
30m demand  11-24 04:30      551.25      544.64  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-24 08:00
30m supply  11-24 07:00      555.11      556.18  invalidated  11-26 00:30  30m close beyond the far edge; touch 11-25 19:15
1h  supply  11-24 10:00      552.22      553.86  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-24 12:30
1h  supply  11-24 11:00      550.44      553.28  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-24 11:45
30m supply  11-24 11:00      547.99      550.36  invalidated  11-24 12:00  30m close beyond the far edge; touch 11-24 11:30
30m demand  11-24 12:30      547.16      544.86  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-24 13:00
1h  demand  11-24 13:00      547.99      543.43  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-24 13:00
1h  supply  11-24 17:00      548.56      554.77  invalidated  11-25 21:30  30m close beyond the far edge; touch 11-24 17:00
30m demand  11-24 18:00      546.16      543.77  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-25 00:15
1h  demand  11-24 19:00      546.12      543.77  invalidated  11-25 02:00  30m close beyond the far edge; touch 11-25 00:15
30m supply  11-25 00:00      550.12      551.01  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
30m supply  11-25 00:30         550      550.89  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
1h  supply  11-25 01:00      549.72      551.26  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
30m supply  11-25 01:00      548.94      550.01  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
1h  supply  11-25 02:00      548.94      550.89  invalidated  11-25 19:30  30m close beyond the far edge; touch 11-25 17:30
30m supply  11-25 02:00       546.2      547.89  invalidated  11-25 18:00  30m close beyond the far edge; touch 11-25 17:15
30m supply  11-25 02:30      545.21      547.36  invalidated  11-25 18:00  30m close beyond the far edge; touch 11-25 03:15
1h  supply  11-25 03:00      546.79      549.13  invalidated  11-25 19:00  30m close beyond the far edge; touch 11-25 17:15
30m supply  11-25 08:30      542.35      545.17  invalidated  11-25 18:00  30m close beyond the far edge; touch 11-25 08:30
30m supply  11-25 14:30      540.61      541.79  invalidated  11-25 17:30  30m close beyond the far edge; touch 11-25 15:00
1h  supply  11-25 15:00      539.15      540.76  invalidated  11-25 17:30  30m close beyond the far edge; touch 11-25 15:00
30m demand  11-25 18:00      539.78      534.84  fresh                  -  
1h  demand  11-25 19:00      539.78      534.84  fresh                  -  
30m demand  11-25 20:00      549.56      547.26  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-26 15:00
30m supply  11-25 22:30      554.63      556.12  invalidated  11-26 00:30  30m close beyond the far edge; touch 11-25 23:45
30m demand  11-26 00:30      551.92      550.09  invalidated  11-26 15:30  30m close beyond the far edge; touch 11-26 10:30
1h  demand  11-26 01:00      553.15      551.51  invalidated  11-26 11:00  30m close beyond the far edge; touch 11-26 10:15
30m supply  11-26 06:30      560.37      561.57  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 02:00
1h  supply  11-26 07:00       559.1      561.24  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 02:00
30m supply  11-26 07:00       558.7      561.15  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 02:00
1h  supply  11-26 08:00       558.7      561.57  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 02:00
30m supply  11-26 11:30      553.12      554.74  invalidated  11-26 20:00  30m close beyond the far edge; touch 11-26 12:00
1h  supply  11-26 12:00      554.75      556.14  invalidated  11-26 21:30  30m close beyond the far edge; touch 11-26 12:00
30m supply  11-26 15:30      552.34       554.5  invalidated  11-26 19:30  30m close beyond the far edge; touch 11-26 16:00
30m supply  11-26 16:00      552.22      554.15  invalidated  11-26 18:30  30m close beyond the far edge; touch 11-26 16:00
30m demand  11-26 19:00      552.56       551.3  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
1h  demand  11-26 20:00      552.56       551.3  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
1h  demand  11-26 22:00      555.22      553.45  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-26 22:00
30m supply  11-26 23:00      556.79      557.88  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 01:00
1h  supply  11-27 00:00      555.98      557.88  invalidated  11-27 02:30  30m close beyond the far edge; touch 11-27 00:30
30m demand  11-27 01:00      554.49      553.17  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
30m demand  11-27 01:30      554.79      554.21  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
1h  demand  11-27 02:00      554.49      553.02  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
1h  demand  11-27 03:00      555.98      554.21  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
30m demand  11-27 03:00      557.75      555.95  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
1h  demand  11-27 04:00      556.72      555.93  invalidated  11-27 15:00  30m close beyond the far edge; touch 11-27 14:30
30m demand  11-27 06:00      563.92      563.55  invalidated  11-27 10:00  30m close beyond the far edge; touch 11-27 07:30
30m supply  11-27 15:30      562.92      563.62  fresh                  -  
1h  supply  11-27 16:00      563.03      564.78  fresh                  -  
30m demand  11-27 20:00      553.26      552.12  invalidated  11-28 06:00  30m close beyond the far edge; touch 11-27 20:00
30m supply  11-27 22:30      553.79      554.61  invalidated  11-28 00:00  30m close beyond the far edge; touch 11-27 23:00
30m demand  11-28 00:00      553.08      552.65  invalidated  11-28 06:00  30m close beyond the far edge; touch 11-28 05:00
30m demand  11-28 00:30      554.16      552.79  invalidated  11-28 06:00  30m close beyond the far edge; touch 11-28 03:15
1h  demand  11-28 01:00      553.42      551.18  invalidated  11-28 09:00  30m close beyond the far edge; touch 11-28 05:00
30m demand  11-28 02:00      555.94      555.03  invalidated  11-28 03:30  30m close beyond the far edge; touch 11-28 02:30
30m supply  11-28 03:30      556.47      557.36  fresh                  -  
30m demand  11-28 04:30      555.35         554  invalidated  11-28 05:30  30m close beyond the far edge; touch 11-28 04:30
30m supply  11-28 05:30      555.73      556.41  fresh                  -  
30m supply  11-28 06:00      555.11      555.99  fresh                  -  
1h  supply  11-28 07:00      555.11      556.41  fresh                  -  
30m supply  11-28 11:30       551.5      552.15  invalidated  11-28 15:00  30m close beyond the far edge; touch 11-28 12:45
30m supply  11-28 20:00      552.22      553.27  tested       11-28 22:30  first touch of the near edge
1h  supply  11-28 21:00      552.02      553.27  tested       11-28 22:15  first touch of the near edge
30m demand  11-28 23:00      550.96      549.66  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 00:15
30m demand  11-28 23:30      552.02      550.39  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 00:00
1h  demand  11-29 00:00      550.94      549.66  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 00:15
30m supply  11-29 01:00      552.47      553.13  tested       11-29 02:00  first touch of the near edge
30m demand  11-29 05:30      551.14      550.52  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 08:00
1h  demand  11-29 07:00      551.54      550.52  invalidated  11-29 08:30  30m close beyond the far edge; touch 11-29 07:00
1h  supply  11-29 09:00      552.11       553.3  fresh                  -  
30m supply  11-29 09:00      551.45      553.82  fresh                  -  
1h  supply  11-29 10:00      551.45      553.82  fresh                  -  
30m supply  11-29 10:00      546.51      548.76  tested       11-29 11:30  first touch of the near edge
30m supply  11-29 10:30      545.65      547.39  invalidated  11-29 12:00  30m close beyond the far edge; touch 11-29 11:30
1h  supply  11-29 11:00      546.51      551.58  tested       11-29 11:30  first touch of the near edge
30m supply  11-29 11:00      543.95      546.11  invalidated  11-29 12:00  30m close beyond the far edge; touch 11-29 11:00
30m demand  11-29 12:00      542.85      541.05  fresh                  -  
independent reference: PASS (100 zones)
```
