# ITERATION-7 — Initial Balance (IB) as a direction filter

**Verdict: both filters are REJECTED (0 of 4 filtered configurations meet the pre-registered
criterion). FINAL-KILL stands. Nothing changes in the live paper test.** Research only: the
paper engine, its rules, ledgers and rule versions are untouched (rule hashes a 5f187deaebad,
b 4212db816bd3, c 8d6c2744357c, d b4d08eeff602 unchanged). The hold-out was not run.
**Cumulative in-sample configurations: 82 + 4 = 86. Hold-out runs: 0.**

Pre-registration: `docs/DECISIONS.md` row `ITERATION-7` (commit 49e96ac), written and pushed
before any ITERATION-7 code or run. Result: row `D-053`. Run
`20261129T150012Z-iter7-d25ebdde` (commit f41fac0, config `d25ebdde7aafb4be`, 20 s, peak RSS
0.38 GB, `nice -n 10`). The run was executed once; the self-check (IB state of 2,381 trades ×
3 sessions recomputed on candles cut at the decision time) found 0 differences.

## Summary (UTC session, A+B, default costs)

| config | filter | N A+B | net exp A+B R | A / B R | uplift R | 90 % CI | fails |
|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` | unfiltered | 218 | −0.079 | −0.116 / +0.127 | | | |
| `T2\|k0.5\|trail` | G1 IB direction | 64 | −0.212 | −0.208 / −0.225 | −0.133 | [−0.380, +0.115] | exp ≤ 0, N < 100, uplift ≤ 0, CI ≤ 0 |
| `T2\|k0.5\|trail` | G2 narrow IB break | 37 | −0.183 | −0.285 / +0.094 | −0.104 | [−0.435, +0.228] | exp ≤ 0, signs differ, N < 100, uplift ≤ 0, CI ≤ 0 |
| `T2\|wick\|trail` | unfiltered | 631 | −0.221 | −0.268 / +0.079 | | | |
| `T2\|wick\|trail` | G1 IB direction | 177 | −0.188 | −0.291 / +0.276 | +0.032 | [−0.134, +0.198] | exp ≤ 0, signs differ, CI ≤ 0 |
| `T2\|wick\|trail` | G2 narrow IB break | 89 | −0.160 | −0.304 / +0.307 | +0.061 | [−0.205, +0.328] | exp ≤ 0, signs differ, N < 100, CI ≤ 0 |

What the numbers say:

1. **No filter makes a configuration profitable**, and window A (12 months) is negative in all
   four filtered rows. G1 keeps only about 29 % of the trades (64 of 218, 177 of 631); G2
   keeps 37 and 89, below the 100-trade minimum.
2. **On `T2|k0.5|trail` the filter removes the better trades**: the 154 trades G1 drops
   average −0.024 R, the 64 it keeps −0.212 R (uplift −0.133 R). On `T2|wick|trail` the uplift
   is small and positive (+0.032 / +0.061 R), but the CIs span roughly ±0.17 / ±0.27 R.
3. **The premise is not visible in step 1 (descriptive).** Pooled over the 8 ITERATION-5
   configurations (UTC session): *with* the IB break −0.241 R (N 436), *against* −0.136 R
   (N 488), *no break yet* −0.237 R (N 158), *rotation* −0.338 R (N 572). Narrow IB −0.258 R
   (N 902) vs normal −0.225 R (N 752). Trading only after a break in the trade's direction did
   not do better than trading against it, and a narrow IB did not help.
4. **The secondary sessions do not agree with each other** (descriptive, pooled 8 configs):
   London *with* −0.109 R vs *against* −0.272 R; New York *with* −0.191 R vs *against*
   −0.041 R. The sign of the with − against difference flips between sessions, so there is no
   stable IB-direction effect to build on.
5. **Small positive cells are small samples.** The only pooled UTC group above 0 is *forming*
   (decision in the first hour: +0.201 R, N 96), driven by window B (+1.893 R on 20 trades)
   while A is −0.244 R. Rotation days were the weakest group in A and A+B. None of this is a
   pre-registered rule and none may be used for selection.

## Method (as pre-registered)

- **Inputs, no re-simulation** (the same as ITERATION-6): the stored ITERATION-5 trades (run
  `20261127T194620Z-iter5-da431f34`, 8 configurations) and the stored `T2|wick|trail` trades
  (run `20261127T211931Z-paperref-a086f3e1`); windows A (2024-12-28 … 2025-12-27) and B
  (2026-09-28 … 2026-11-26); 6 symbols; valid trades; default costs. The unfiltered rows
  reproduce the stored results exactly.
- **Sessions:** every calendar day; open 00:00 UTC (primary), 08:00 UTC (London), 13:30 UTC
  (New York); a trade belongs to the most recent open ≤ its decision time t.
- **IB** = high / low of the 1m candles of the first 60 minutes (undefined if a minute is
  missing; none was).
- **Breaks (no lookahead):** closes of 30m bars that open after the IB and close ≤ t. Up = close
  above the IB high, down = close below the IB low; both = rotation; neither = no break yet;
  t inside the first hour = forming.
- **Narrow IB:** IB range < median of the previous 20 sessions of the same type.
- **G1** keeps a trade only when the IB has broken on its side and not the other (relation
  *with*); **G2** = G1 and narrow. UTC session only. Subsets of the same trades.
- **Statistics and kill criterion as in ITERATION-6:** uplift vs unfiltered (A+B), paired
  session-clustered bootstrap (symbol × UTC entry day, 10,000 resamples, seed 42),
  90 % CI = uplift ± 1.645 × SE; candidate only if net exp > 0 R on A+B, the same sign in A
  and B, N ≥ 100 and uplift > 0 with the CI lower bound > 0.

## Limitations

- **Not blind:** chosen after the ITERATION-5 / ITERATION-6 results were known; the test can
  only falsify.
- **Subset, not re-simulation:** a dropped trade does not free its symbol-day slot for a later
  setup that a live filter could have taken. G1 drops about 70 % of trades, so this effect is
  larger here than in ITERATION-6; but it could only add trades taken after a confirmed IB
  break, and the trades with that state are themselves negative in step 1 (−0.241 R pooled).
- **Window B is small** (33 and 86 unfiltered trades; 15 and 32 after G1).

## Example charts

Six trades (both configurations pooled, one per symbol and decision time). **G1:** the best,
the worst and the median trade of those G1 drops. **G2:** the same for the trades G2 drops *in
addition* to G1 (IB broken in the trade direction but not narrow), so the narrow condition is
shown on its own. Legend as in `TRADES-ITER5.md`; the purple dash-dot lines are the **UTC-session
IB high / low** of the decision's session (drawn over the whole chart as a reference only).

### 1. G1 (IB direction) drops — best: SOLUSDT SHORT, 2025-03-09 08:30 UTC (window A, `T2|wick|trail`)

![trade 1](iter7/trade-01-G1-best.png)

- UTC session 2025-03-09: IB 00:00–01:00 high 138.16 / low 136.44 (range 1.72 vs 20-session median 2.605 → narrow); at the decision (03-09 08:30) state **up**, trade is **against**. London forming, New York rotation.
- POI(s) `zone_30m:138.72/139.46`; entry 139.33, stop 139.997, TP1 138.46 (1.30 R); exit tp1+trail; net +9.07 R (+434.1 bps).

### 2. G1 (IB direction) drops — worst: DOGEUSDT SHORT, 2026-11-11 17:00 UTC (window B, `T2|wick|trail`)

![trade 2](iter7/trade-02-G1-worst.png)

- UTC session 2026-11-11: IB 00:00–01:00 high 0.06847 / low 0.06797 (range 0.0005 vs 20-session median 0.000455 → normal); at the decision (11-11 17:00) state **rotation**, trade is **rotation**. London against, New York against.
- POI(s) `zone_1h:0.0689/0.06944`; entry 0.06896, stop 0.0693469, TP1 0.06832 (1.65 R); exit stop; net -1.33 R (-74.8 bps).

### 3. G1 (IB direction) drops — median: DOGEUSDT SHORT, 2025-11-21 14:30 UTC (window A, `T2|wick|trail`)

![trade 3](iter7/trade-03-G1-median.png)

- UTC session 2025-11-21: IB 00:00–01:00 high 0.15055 / low 0.14867 (range 0.00188 vs 20-session median 0.002265 → narrow); at the decision (11-21 14:30) state **rotation**, trade is **rotation**. London with, New York no break.
- POI(s) `zone_1h:0.14024/0.14226;zone_30m:0.13995/0.14185`; entry 0.13889, stop 0.140744, TP1 0.13673 (1.16 R); exit stop; net -1.11 R (-147.9 bps).

### 4. G2 (narrow IB break) drops beyond G1 (IB not narrow) — best: XRPUSDT SHORT, 2025-03-08 08:00 UTC (window A, `T2|wick|trail`)

![trade 4](iter7/trade-04-G2-best.png)

- UTC session 2025-03-08: IB 00:00–01:00 high 2.4096 / low 2.3666 (range 0.043 vs 20-session median 0.0407 → normal); at the decision (03-08 08:00) state **down**, trade is **with**. London forming, New York with.
- POI(s) `zone_30m:2.3625/2.3745`; entry 2.3606, stop 2.38601, TP1 2.2008 (6.29 R); exit tp1+trail; net +7.02 R (+755.4 bps).

### 5. G2 (narrow IB break) drops beyond G1 (IB not narrow) — worst: DOGEUSDT SHORT, 2026-10-31 13:00 UTC (window B, `T2|wick|trail`)

![trade 5](iter7/trade-05-G2-worst.png)

- UTC session 2026-10-31: IB 00:00–01:00 high 0.07639 / low 0.07586 (range 0.00053 vs 20-session median 0.00051 → normal); at the decision (10-31 13:00) state **down**, trade is **with**. London against, New York against.
- POI(s) `zone_1h:0.07536/0.07557;zone_30m:0.0754/0.07556;zone_30m:0.07533/0.07543`; entry 0.07532, stop 0.075726, TP1 0.07473 (1.45 R); exit stop; net -1.33 R (-71.9 bps).

### 6. G2 (narrow IB break) drops beyond G1 (IB not narrow) — median: BTCUSDT SHORT, 2025-11-21 13:30 UTC (window A, `T2|wick|trail`)

![trade 6](iter7/trade-06-G2-median.png)

- UTC session 2025-11-21: IB 00:00–01:00 high 87,465.4 / low 86,552 (range 913.4 vs 20-session median 891 → normal); at the decision (11-21 13:30) state **down**, trade is **with**. London with, New York forming.
- POI(s) `zone_1h:83609.6/84667.1;zone_30m:83609.6/84400`; entry 83,384.6, stop 84,462.8, TP1 82,279.2 (1.03 R); exit stop; net -1.10 R (-141.8 bps).


---

# Full run report

Commit `f41fac084393`, config `d25ebdde7aafb4be`. Pre-registration: DECISIONS `ITERATION-7` (49e96ac), committed before any ITERATION-7 code or run. Inputs: stored trades of runs `20261127T194620Z-iter5-da431f34` (8 ITERATION-5 configurations) and `20261127T211931Z-paperref-a086f3e1` (`T2|wick|trail`); windows A 2024-12-28 … 2025-12-27, B 2026-09-28 … 2026-11-26; the hold-out 2025-12-28 … 2026-09-27 is not run (0 runs). Costs `okx_eu_inverse` + `bucket1` (default). Run time 20 s, peak RSS 0.38 GB. Research only: the paper engine, its rules, ledgers and rule versions are unchanged.

Self-check: the IB state of all 2381 trades × 3 sessions was recomputed on candles cut at the decision time: 0 differences.

## Step 1 — descriptive: ITERATION-5 trades by UTC-session IB state (not used for selection)

All 8 ITERATION-5 configurations, windows A and B, 6 symbols, default costs; 1750 trades. Pooled rows count a shared setup once per configuration, so they are not independent samples. Relation: *with* = only the IB side in the trade direction has broken by the decision; *against* = only the other side; *rotation* = both; *no break* = IB complete, no 30m close outside it yet; *forming* = the decision falls in the first 60 minutes of the session.

Relation over all 8 configurations: against 488, forming 96, no break 158, rotation 572, with 436; narrow IB: narrow 902, normal 752, unknown 96.

### 1a. IB relation to the trade direction (UTC session)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T1\|k0.25\|lvl` · forming | 5 | +0.173 | 1 | -1.324 | 6 | 50.0% | -0.076 | -11.9 |
| `T1\|k0.25\|lvl` · no break | 11 | -0.224 | 2 | -1.263 | 13 | 23.1% | -0.384 | -15.3 |
| `T1\|k0.25\|lvl` · with | 27 | -0.706 | 8 | +0.299 | 35 | 25.7% | -0.476 | -42.7 |
| `T1\|k0.25\|lvl` · against | 61 | -0.191 | 4 | -0.443 | 65 | 38.5% | -0.207 | -7.1 |
| `T1\|k0.25\|lvl` · rotation | 59 | -0.526 | 7 | -0.611 | 66 | 21.2% | -0.535 | -39.6 |
| `T1\|k0.25\|trail` · forming | 5 | +0.059 | 1 | -1.324 | 6 | 50.0% | -0.172 | -21.3 |
| `T1\|k0.25\|trail` · no break | 11 | -0.449 | 2 | -1.263 | 13 | 23.1% | -0.574 | -39.8 |
| `T1\|k0.25\|trail` · with | 27 | -0.692 | 8 | -0.117 | 35 | 25.7% | -0.561 | -52.5 |
| `T1\|k0.25\|trail` · against | 61 | -0.183 | 4 | -0.460 | 65 | 41.5% | -0.200 | -6.6 |
| `T1\|k0.25\|trail` · rotation | 59 | -0.573 | 7 | -0.270 | 66 | 22.7% | -0.541 | -38.3 |
| `T1\|k0.5\|lvl` · forming | 4 | +0.293 | 1 | -1.234 | 5 | 40.0% | -0.012 | +3.2 |
| `T1\|k0.5\|lvl` · no break | 9 | -0.190 | 0 |  | 9 | 33.3% | -0.190 | -12.3 |
| `T1\|k0.5\|lvl` · with | 20 | -0.491 | 7 | +0.366 | 27 | 33.3% | -0.269 | -6.5 |
| `T1\|k0.5\|lvl` · against | 48 | +0.097 | 4 | -0.440 | 52 | 48.1% | +0.056 | +16.1 |
| `T1\|k0.5\|lvl` · rotation | 46 | -0.533 | 5 | -0.494 | 51 | 23.5% | -0.529 | -46.7 |
| `T1\|k0.5\|trail` · forming | 4 | +0.220 | 1 | -1.234 | 5 | 60.0% | -0.071 | -6.3 |
| `T1\|k0.5\|trail` · no break | 9 | -0.472 | 0 |  | 9 | 22.2% | -0.472 | -50.0 |
| `T1\|k0.5\|trail` · with | 20 | -0.575 | 7 | -0.052 | 27 | 33.3% | -0.439 | -32.9 |
| `T1\|k0.5\|trail` · against | 48 | +0.019 | 4 | -0.455 | 52 | 51.9% | -0.017 | +8.9 |
| `T1\|k0.5\|trail` · rotation | 46 | -0.585 | 5 | -0.199 | 51 | 23.5% | -0.547 | -46.4 |
| `T2\|k0.25\|lvl` · forming | 19 | -0.471 | 5 | +4.053 | 24 | 41.7% | +0.471 | +24.6 |
| `T2\|k0.25\|lvl` · no break | 33 | -0.249 | 4 | +1.026 | 37 | 35.1% | -0.111 | -7.1 |
| `T2\|k0.25\|lvl` · with | 70 | -0.231 | 23 | +0.083 | 93 | 32.3% | -0.153 | -14.6 |
| `T2\|k0.25\|lvl` · against | 67 | -0.388 | 7 | -0.075 | 74 | 31.1% | -0.358 | -23.4 |
| `T2\|k0.25\|lvl` · rotation | 90 | -0.342 | 10 | +0.164 | 100 | 34.0% | -0.291 | -25.8 |
| `T2\|k0.25\|trail` · forming | 19 | -0.209 | 5 | +1.295 | 24 | 41.7% | +0.104 | -8.7 |
| `T2\|k0.25\|trail` · no break | 33 | -0.186 | 4 | +0.715 | 37 | 43.2% | -0.089 | -17.7 |
| `T2\|k0.25\|trail` · with | 70 | -0.248 | 23 | +0.016 | 93 | 36.6% | -0.183 | -13.8 |
| `T2\|k0.25\|trail` · against | 67 | -0.241 | 9 | -0.143 | 76 | 34.2% | -0.229 | -20.3 |
| `T2\|k0.25\|trail` · rotation | 90 | -0.246 | 10 | +0.424 | 100 | 35.0% | -0.179 | -16.0 |
| `T2\|k0.5\|lvl` · forming | 10 | -0.686 | 3 | +4.224 | 13 | 30.8% | +0.447 | +20.7 |
| `T2\|k0.5\|lvl` · no break | 18 | -0.364 | 2 | +0.492 | 20 | 30.0% | -0.278 | -23.9 |
| `T2\|k0.5\|lvl` · with | 47 | -0.064 | 15 | -0.116 | 62 | 37.1% | -0.077 | -9.9 |
| `T2\|k0.5\|lvl` · against | 48 | -0.106 | 4 | +0.154 | 52 | 44.2% | -0.086 | +5.9 |
| `T2\|k0.5\|lvl` · rotation | 61 | -0.265 | 8 | +0.180 | 69 | 39.1% | -0.213 | -15.3 |
| `T2\|k0.5\|trail` · forming | 10 | -0.196 | 3 | +1.185 | 13 | 38.5% | +0.123 | -24.1 |
| `T2\|k0.5\|trail` · no break | 18 | -0.376 | 2 | +0.358 | 20 | 40.0% | -0.303 | -33.9 |
| `T2\|k0.5\|trail` · with | 49 | -0.208 | 15 | -0.225 | 64 | 35.9% | -0.212 | -22.8 |
| `T2\|k0.5\|trail` · against | 47 | +0.135 | 5 | +0.015 | 52 | 46.2% | +0.123 | +16.6 |
| `T2\|k0.5\|trail` · rotation | 61 | -0.145 | 8 | +0.404 | 69 | 39.1% | -0.081 | -1.5 |
| **all 8 pooled** · forming | 76 | -0.244 | 20 | +1.893 | 96 | 41.7% | +0.201 | +1.3 |
| **all 8 pooled** · no break | 142 | -0.289 | 16 | +0.226 | 158 | 34.2% | -0.237 | -21.2 |
| **all 8 pooled** · with | 330 | -0.321 | 106 | +0.008 | 436 | 33.5% | -0.241 | -20.9 |
| **all 8 pooled** · against | 447 | -0.130 | 41 | -0.203 | 488 | 41.0% | -0.136 | -3.5 |
| **all 8 pooled** · rotation | 512 | -0.379 | 60 | +0.015 | 572 | 30.8% | -0.338 | -26.6 |

### 1b. Narrow vs normal IB (UTC session)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T1\|k0.25\|lvl` · narrow | 83 | -0.315 | 12 | -0.882 | 95 | 30.5% | -0.387 | -21.2 |
| `T1\|k0.25\|lvl` · normal | 75 | -0.507 | 9 | +0.489 | 84 | 26.2% | -0.400 | -32.9 |
| `T1\|k0.25\|lvl` · unknown | 5 | +0.173 | 1 | -1.324 | 6 | 50.0% | -0.076 | -11.9 |
| `T1\|k0.25\|trail` · narrow | 83 | -0.342 | 12 | -0.802 | 95 | 31.6% | -0.400 | -21.3 |
| `T1\|k0.25\|trail` · normal | 75 | -0.537 | 9 | +0.271 | 84 | 28.6% | -0.450 | -39.1 |
| `T1\|k0.25\|trail` · unknown | 5 | +0.059 | 1 | -1.324 | 6 | 50.0% | -0.172 | -21.3 |
| `T1\|k0.5\|lvl` · narrow | 65 | -0.207 | 9 | -0.715 | 74 | 35.1% | -0.269 | -16.1 |
| `T1\|k0.5\|lvl` · normal | 58 | -0.309 | 7 | +0.681 | 65 | 35.4% | -0.202 | -9.8 |
| `T1\|k0.5\|lvl` · unknown | 4 | +0.293 | 1 | -1.234 | 5 | 40.0% | -0.012 | +3.2 |
| `T1\|k0.5\|trail` · narrow | 65 | -0.269 | 9 | -0.686 | 74 | 35.1% | -0.320 | -19.4 |
| `T1\|k0.5\|trail` · normal | 58 | -0.417 | 7 | +0.427 | 65 | 36.9% | -0.326 | -27.7 |
| `T1\|k0.5\|trail` · unknown | 4 | +0.220 | 1 | -1.234 | 5 | 60.0% | -0.071 | -6.3 |
| `T2\|k0.25\|lvl` · narrow | 143 | -0.346 | 26 | +0.204 | 169 | 32.5% | -0.261 | -17.1 |
| `T2\|k0.25\|lvl` · normal | 117 | -0.271 | 18 | +0.101 | 135 | 33.3% | -0.221 | -22.6 |
| `T2\|k0.25\|lvl` · unknown | 19 | -0.471 | 5 | +4.053 | 24 | 41.7% | +0.471 | +24.6 |
| `T2\|k0.25\|trail` · narrow | 143 | -0.251 | 27 | +0.234 | 170 | 37.6% | -0.174 | -13.0 |
| `T2\|k0.25\|trail` · normal | 117 | -0.222 | 19 | -0.007 | 136 | 34.6% | -0.192 | -21.1 |
| `T2\|k0.25\|trail` · unknown | 19 | -0.209 | 5 | +1.295 | 24 | 41.7% | +0.104 | -8.7 |
| `T2\|k0.5\|lvl` · narrow | 96 | -0.262 | 16 | +0.118 | 112 | 35.7% | -0.208 | -15.4 |
| `T2\|k0.5\|lvl` · normal | 78 | -0.072 | 13 | -0.046 | 91 | 42.9% | -0.068 | -1.2 |
| `T2\|k0.5\|lvl` · unknown | 10 | -0.686 | 3 | +4.224 | 13 | 30.8% | +0.447 | +20.7 |
| `T2\|k0.5\|trail` · narrow | 96 | -0.204 | 17 | +0.121 | 113 | 38.1% | -0.155 | -17.0 |
| `T2\|k0.5\|trail` · normal | 79 | +0.001 | 13 | -0.109 | 92 | 42.4% | -0.014 | +6.0 |
| `T2\|k0.5\|trail` · unknown | 10 | -0.196 | 3 | +1.185 | 13 | 38.5% | +0.123 | -24.1 |
| **all 8 pooled** · narrow | 774 | -0.278 | 128 | -0.135 | 902 | 34.7% | -0.258 | -17.1 |
| **all 8 pooled** · normal | 657 | -0.279 | 95 | +0.150 | 752 | 35.0% | -0.225 | -18.6 |
| **all 8 pooled** · unknown | 76 | -0.244 | 20 | +1.893 | 96 | 41.7% | +0.201 | +1.3 |

### 1c. Relation × narrow (UTC session, all 8 pooled)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| forming · unknown | 76 | -0.244 | 20 | +1.893 | 96 | 41.7% | +0.201 | +1.3 |
| no break · narrow | 78 | -0.396 | 6 | +0.292 | 84 | 31.0% | -0.347 | -21.9 |
| no break · normal | 64 | -0.159 | 10 | +0.186 | 74 | 37.8% | -0.112 | -20.4 |
| with · narrow | 169 | -0.460 | 62 | -0.033 | 231 | 30.7% | -0.346 | -35.3 |
| with · normal | 161 | -0.174 | 44 | +0.065 | 205 | 36.6% | -0.123 | -4.7 |
| against · narrow | 233 | -0.042 | 20 | -0.517 | 253 | 43.1% | -0.079 | +2.9 |
| against · normal | 214 | -0.226 | 21 | +0.097 | 235 | 38.7% | -0.197 | -10.3 |
| rotation · narrow | 294 | -0.330 | 40 | -0.165 | 334 | 32.0% | -0.310 | -18.4 |
| rotation · normal | 218 | -0.446 | 20 | +0.377 | 238 | 29.0% | -0.376 | -38.2 |

### 1d. Relation × direction (UTC session, all 8 pooled)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| long · forming | 38 | -0.461 | 0 |  | 38 | 34.2% | -0.461 | -30.4 |
| long · no break | 64 | -0.035 | 0 |  | 64 | 40.6% | -0.035 | +5.8 |
| long · with | 117 | -0.776 | 12 | +1.236 | 129 | 20.9% | -0.589 | -53.5 |
| long · against | 191 | -0.175 | 0 |  | 191 | 37.7% | -0.175 | -12.7 |
| long · rotation | 200 | -0.353 | 12 | -0.800 | 212 | 27.8% | -0.378 | -23.5 |
| short · forming | 38 | -0.027 | 20 | +1.893 | 58 | 46.6% | +0.635 | +22.0 |
| short · no break | 78 | -0.498 | 16 | +0.226 | 94 | 29.8% | -0.375 | -39.6 |
| short · with | 213 | -0.071 | 94 | -0.149 | 307 | 38.8% | -0.095 | -7.2 |
| short · against | 256 | -0.096 | 41 | -0.203 | 297 | 43.1% | -0.111 | +2.5 |
| short · rotation | 312 | -0.396 | 48 | +0.219 | 360 | 32.5% | -0.314 | -28.5 |

## Step 1 (secondary) — London and New York sessions, reported separately

Same definitions with the session opening at 08:00 UTC (London) or 13:30 UTC (New York) and running 24 h. Descriptive only; the step-2 filters use the UTC session.

### London (08:00 UTC)

Relation (8 configurations pooled, then the two step-2 configurations):

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| **all 8 pooled** · forming | 66 | +0.137 | 18 | +0.048 | 84 | 35.7% | +0.118 | -4.4 |
| **all 8 pooled** · no break | 132 | -0.258 | 17 | -0.429 | 149 | 34.9% | -0.277 | -8.7 |
| **all 8 pooled** · with | 386 | -0.191 | 81 | +0.281 | 467 | 39.0% | -0.109 | -14.2 |
| **all 8 pooled** · against | 372 | -0.300 | 66 | -0.109 | 438 | 34.7% | -0.272 | -27.3 |
| **all 8 pooled** · rotation | 551 | -0.376 | 61 | +0.423 | 612 | 32.7% | -0.296 | -14.7 |
| `T2\|k0.5\|trail` · forming | 9 | +1.099 | 1 | -1.049 | 10 | 40.0% | +0.884 | +39.5 |
| `T2\|k0.5\|trail` · no break | 22 | -0.352 | 3 | -0.104 | 25 | 32.0% | -0.322 | -9.4 |
| `T2\|k0.5\|trail` · with | 51 | -0.042 | 11 | +0.246 | 62 | 43.5% | +0.009 | -12.8 |
| `T2\|k0.5\|trail` · against | 34 | -0.179 | 9 | -0.090 | 43 | 37.2% | -0.160 | -34.1 |
| `T2\|k0.5\|trail` · rotation | 69 | -0.222 | 9 | +0.408 | 78 | 41.0% | -0.150 | +5.3 |
| `T2\|wick\|trail` · forming | 25 | +0.832 | 3 | +0.242 | 28 | 53.6% | +0.769 | +48.9 |
| `T2\|wick\|trail` · no break | 54 | -0.428 | 9 | -0.336 | 63 | 28.6% | -0.415 | -28.9 |
| `T2\|wick\|trail` · with | 150 | -0.357 | 27 | +0.061 | 177 | 34.5% | -0.293 | -21.4 |
| `T2\|wick\|trail` · against | 107 | -0.316 | 23 | -0.209 | 130 | 34.6% | -0.297 | -21.5 |
| `T2\|wick\|trail` · rotation | 209 | -0.269 | 24 | +0.509 | 233 | 34.3% | -0.189 | -7.9 |
| **both step-2 configs pooled** · forming | 34 | +0.903 | 4 | -0.080 | 38 | 50.0% | +0.799 | +46.5 |
| **both step-2 configs pooled** · no break | 76 | -0.406 | 12 | -0.278 | 88 | 29.5% | -0.389 | -23.4 |
| **both step-2 configs pooled** · with | 201 | -0.277 | 38 | +0.115 | 239 | 36.8% | -0.215 | -19.1 |
| **both step-2 configs pooled** · against | 141 | -0.283 | 32 | -0.175 | 173 | 35.3% | -0.263 | -24.7 |
| **both step-2 configs pooled** · rotation | 278 | -0.258 | 33 | +0.482 | 311 | 36.0% | -0.179 | -4.6 |

Narrow vs normal IB:

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| **all 8 pooled** · narrow | 721 | -0.310 | 88 | +0.368 | 809 | 33.0% | -0.237 | -12.7 |
| **all 8 pooled** · normal | 720 | -0.282 | 137 | +0.012 | 857 | 37.2% | -0.235 | -21.7 |
| **all 8 pooled** · unknown | 66 | +0.137 | 18 | +0.048 | 84 | 35.7% | +0.118 | -4.4 |
| `T2\|k0.5\|trail` · narrow | 88 | -0.277 | 14 | +0.539 | 102 | 37.3% | -0.165 | -11.3 |
| `T2\|k0.5\|trail` · normal | 88 | -0.079 | 18 | -0.127 | 106 | 42.5% | -0.087 | -8.7 |
| `T2\|k0.5\|trail` · unknown | 9 | +1.099 | 1 | -1.049 | 10 | 40.0% | +0.884 | +39.5 |
| `T2\|wick\|trail` · narrow | 249 | -0.352 | 33 | +0.329 | 282 | 33.7% | -0.273 | -13.6 |
| `T2\|wick\|trail` · normal | 271 | -0.292 | 50 | -0.096 | 321 | 34.0% | -0.261 | -20.0 |
| `T2\|wick\|trail` · unknown | 25 | +0.832 | 3 | +0.242 | 28 | 53.6% | +0.769 | +48.9 |
| **both step-2 configs pooled** · narrow | 337 | -0.333 | 47 | +0.391 | 384 | 34.6% | -0.244 | -13.0 |
| **both step-2 configs pooled** · normal | 359 | -0.240 | 68 | -0.104 | 427 | 36.1% | -0.218 | -17.2 |
| **both step-2 configs pooled** · unknown | 34 | +0.903 | 4 | -0.080 | 38 | 50.0% | +0.799 | +46.5 |

Relation × narrow (8 configurations pooled):

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| forming · unknown | 66 | +0.137 | 18 | +0.048 | 84 | 35.7% | +0.118 | -4.4 |
| no break · narrow | 50 | -0.536 | 2 | -1.322 | 52 | 26.9% | -0.566 | -27.7 |
| no break · normal | 82 | -0.088 | 15 | -0.310 | 97 | 39.2% | -0.122 | +1.5 |
| with · narrow | 195 | -0.120 | 36 | +0.565 | 231 | 39.0% | -0.013 | -11.7 |
| with · normal | 191 | -0.263 | 45 | +0.053 | 236 | 39.0% | -0.203 | -16.7 |
| against · narrow | 178 | -0.181 | 12 | -0.296 | 190 | 34.7% | -0.188 | -5.7 |
| against · normal | 194 | -0.410 | 54 | -0.068 | 248 | 34.7% | -0.335 | -43.8 |
| rotation · narrow | 298 | -0.474 | 38 | +0.479 | 336 | 28.9% | -0.366 | -15.1 |
| rotation · normal | 253 | -0.261 | 23 | +0.331 | 276 | 37.3% | -0.211 | -14.2 |

### New York (13:30 UTC)

Relation (8 configurations pooled, then the two step-2 configurations):

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| **all 8 pooled** · forming | 88 | -0.623 | 12 | +1.309 | 100 | 30.0% | -0.391 | -19.8 |
| **all 8 pooled** · no break | 142 | -0.695 | 36 | -0.320 | 178 | 23.6% | -0.619 | -64.7 |
| **all 8 pooled** · with | 461 | -0.263 | 119 | +0.091 | 580 | 36.4% | -0.191 | -16.9 |
| **all 8 pooled** · against | 437 | -0.106 | 48 | +0.552 | 485 | 42.3% | -0.041 | -0.1 |
| **all 8 pooled** · rotation | 379 | -0.254 | 28 | -0.235 | 407 | 31.4% | -0.253 | -14.5 |
| `T2\|k0.5\|trail` · forming | 4 | -0.718 | 1 | +0.508 | 5 | 40.0% | -0.473 | -26.3 |
| `T2\|k0.5\|trail` · no break | 19 | -0.529 | 4 | -1.131 | 23 | 21.7% | -0.634 | -76.4 |
| `T2\|k0.5\|trail` · with | 67 | -0.026 | 18 | +0.346 | 85 | 44.7% | +0.053 | +3.6 |
| `T2\|k0.5\|trail` · against | 51 | -0.113 | 8 | -0.109 | 59 | 42.4% | -0.112 | -9.0 |
| `T2\|k0.5\|trail` · rotation | 44 | -0.023 | 2 | +1.429 | 46 | 37.0% | +0.040 | +9.2 |
| `T2\|wick\|trail` · forming | 25 | -0.306 | 3 | +0.121 | 28 | 42.9% | -0.260 | -31.7 |
| `T2\|wick\|trail` · no break | 41 | -0.404 | 7 | -1.032 | 48 | 29.2% | -0.496 | -32.8 |
| `T2\|wick\|trail` · with | 190 | -0.340 | 41 | +0.159 | 231 | 30.3% | -0.251 | -13.7 |
| `T2\|wick\|trail` · against | 155 | -0.116 | 21 | +0.038 | 176 | 41.5% | -0.097 | -1.9 |
| `T2\|wick\|trail` · rotation | 134 | -0.293 | 14 | +0.452 | 148 | 33.8% | -0.223 | -19.6 |
| **both step-2 configs pooled** · forming | 29 | -0.363 | 4 | +0.218 | 33 | 42.4% | -0.292 | -30.8 |
| **both step-2 configs pooled** · no break | 60 | -0.444 | 11 | -1.068 | 71 | 26.8% | -0.540 | -46.9 |
| **both step-2 configs pooled** · with | 257 | -0.258 | 59 | +0.216 | 316 | 34.2% | -0.170 | -9.0 |
| **both step-2 configs pooled** · against | 206 | -0.115 | 29 | -0.003 | 235 | 41.7% | -0.101 | -3.7 |
| **both step-2 configs pooled** · rotation | 178 | -0.226 | 16 | +0.574 | 194 | 34.5% | -0.160 | -12.8 |

Narrow vs normal IB:

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| **all 8 pooled** · narrow | 661 | -0.292 | 125 | -0.168 | 786 | 33.8% | -0.273 | -17.2 |
| **all 8 pooled** · normal | 758 | -0.224 | 106 | +0.379 | 864 | 37.0% | -0.150 | -15.9 |
| **all 8 pooled** · unknown | 88 | -0.623 | 12 | +1.309 | 100 | 30.0% | -0.391 | -19.8 |
| `T2\|k0.5\|trail` · narrow | 92 | -0.209 | 16 | +0.005 | 108 | 37.0% | -0.177 | -14.7 |
| `T2\|k0.5\|trail` · normal | 89 | +0.007 | 16 | +0.226 | 105 | 42.9% | +0.041 | +0.3 |
| `T2\|k0.5\|trail` · unknown | 4 | -0.718 | 1 | +0.508 | 5 | 40.0% | -0.473 | -26.3 |
| `T2\|wick\|trail` · narrow | 254 | -0.303 | 45 | -0.036 | 299 | 33.1% | -0.263 | -18.6 |
| `T2\|wick\|trail` · normal | 266 | -0.231 | 38 | +0.212 | 304 | 35.5% | -0.176 | -8.0 |
| `T2\|wick\|trail` · unknown | 25 | -0.306 | 3 | +0.121 | 28 | 42.9% | -0.260 | -31.7 |
| **both step-2 configs pooled** · narrow | 346 | -0.278 | 61 | -0.025 | 407 | 34.2% | -0.240 | -17.5 |
| **both step-2 configs pooled** · normal | 355 | -0.171 | 54 | +0.216 | 409 | 37.4% | -0.120 | -5.9 |
| **both step-2 configs pooled** · unknown | 29 | -0.363 | 4 | +0.218 | 33 | 42.4% | -0.292 | -30.8 |

Relation × narrow (8 configurations pooled):

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| forming · unknown | 88 | -0.623 | 12 | +1.309 | 100 | 30.0% | -0.391 | -19.8 |
| no break · narrow | 26 | -1.090 | 14 | +0.035 | 40 | 25.0% | -0.697 | -46.4 |
| no break · normal | 116 | -0.607 | 22 | -0.545 | 138 | 23.2% | -0.597 | -70.0 |
| with · narrow | 247 | -0.404 | 69 | -0.100 | 316 | 32.6% | -0.338 | -24.2 |
| with · normal | 214 | -0.101 | 50 | +0.354 | 264 | 40.9% | -0.015 | -8.2 |
| against · narrow | 170 | -0.075 | 18 | -0.315 | 188 | 42.0% | -0.098 | -3.4 |
| against · normal | 267 | -0.126 | 30 | +1.071 | 297 | 42.4% | -0.005 | +1.9 |
| rotation · narrow | 218 | -0.240 | 24 | -0.373 | 242 | 30.6% | -0.253 | -14.0 |
| rotation · normal | 161 | -0.272 | 4 | +0.589 | 165 | 32.7% | -0.251 | -15.3 |

## Step 2 — pre-registered filter test (4 configurations, UTC session)

G1 *IB direction* keeps a trade only if, by the decision, the IB has broken (30m close outside) on the trade's side and not on the other side. G2 *narrow IB break* is G1 plus an IB range below the median of the previous 20 sessions. Each filter is a subset of the unfiltered trades. Uplift = filtered − unfiltered net exp R (A+B); 90 % CI = uplift ± 1.645 × SE of a paired session-clustered bootstrap (10,000 resamples, seed 42).

Candidate only if: (1) net exp > 0 R on A+B, (2) the same sign in A and B, (3) N ≥ 100, (4) uplift > 0 with the CI lower bound > 0.

| config | filter | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps | PF | max DD R | uplift R | 90 % CI | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` | unfiltered | 185 | -0.116 | 33 | +0.127 | 218 | 39.9% | -0.079 | -7.7 | 0.88 | 23.8 | | | |
| `T2\|k0.5\|trail` | G1 IB direction | 49 | -0.208 | 15 | -0.225 | 64 | 35.9% | -0.212 | -22.8 | 0.70 | 16.8 | -0.133 | [-0.380, +0.115] | **rejected** |
| `T2\|k0.5\|trail` | G2 narrow IB break | 27 | -0.285 | 10 | +0.094 | 37 | 37.8% | -0.183 | -29.2 | 0.73 | 11.0 | -0.104 | [-0.435, +0.228] | **rejected** |
| `T2\|wick\|trail` | unfiltered | 545 | -0.268 | 86 | +0.079 | 631 | 34.7% | -0.221 | -14.0 | 0.70 | 157.3 | | | |
| `T2\|wick\|trail` | G1 IB direction | 145 | -0.291 | 32 | +0.276 | 177 | 34.5% | -0.188 | -11.3 | 0.75 | 47.4 | +0.032 | [-0.134, +0.198] | **rejected** |
| `T2\|wick\|trail` | G2 narrow IB break | 68 | -0.304 | 21 | +0.307 | 89 | 33.7% | -0.160 | -7.9 | 0.79 | 23.9 | +0.061 | [-0.205, +0.328] | **rejected** |

- `T2|k0.5|trail` G1: rejected — A+B net expectancy -0.212 R <= 0; N 64 < 100; uplift -0.133 R ≤ 0; uplift CI lower bound -0.380 R ≤ 0.
- `T2|k0.5|trail` G2: rejected — A+B net expectancy -0.183 R <= 0; N 37 < 100; uplift -0.104 R ≤ 0; uplift CI lower bound -0.435 R ≤ 0. A and B also differ in sign.
- `T2|wick|trail` G1: rejected — A+B net expectancy -0.188 R <= 0; uplift CI lower bound -0.134 R ≤ 0. A and B also differ in sign.
- `T2|wick|trail` G2: rejected — A+B net expectancy -0.160 R <= 0; N 89 < 100; uplift CI lower bound -0.205 R ≤ 0. A and B also differ in sign.

**Result: 0 of 4 filtered configurations meet the pre-registered criterion.**

### Kept vs dropped trades (A+B)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` G1 kept | 49 | -0.208 | 15 | -0.225 | 64 | 35.9% | -0.212 | -22.8 |
| `T2\|k0.5\|trail` G1 dropped | 136 | -0.083 | 18 | +0.421 | 154 | 41.6% | -0.024 | -1.5 |
| `T2\|k0.5\|trail` G2 kept | 27 | -0.285 | 10 | +0.094 | 37 | 37.8% | -0.183 | -29.2 |
| `T2\|k0.5\|trail` G2 dropped | 158 | -0.087 | 23 | +0.142 | 181 | 40.3% | -0.058 | -3.3 |
| `T2\|wick\|trail` G1 kept | 145 | -0.291 | 32 | +0.276 | 177 | 34.5% | -0.188 | -11.3 |
| `T2\|wick\|trail` G1 dropped | 400 | -0.260 | 54 | -0.038 | 454 | 34.8% | -0.233 | -15.1 |
| `T2\|wick\|trail` G2 kept | 68 | -0.304 | 21 | +0.307 | 89 | 33.7% | -0.160 | -7.9 |
| `T2\|wick\|trail` G2 dropped | 477 | -0.263 | 65 | +0.005 | 542 | 34.9% | -0.231 | -15.1 |

### The two configurations by UTC-session relation and IB width (descriptive)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` · forming | 10 | -0.196 | 3 | +1.185 | 13 | 38.5% | +0.123 | -24.1 |
| `T2\|k0.5\|trail` · no break | 18 | -0.376 | 2 | +0.358 | 20 | 40.0% | -0.303 | -33.9 |
| `T2\|k0.5\|trail` · with | 49 | -0.208 | 15 | -0.225 | 64 | 35.9% | -0.212 | -22.8 |
| `T2\|k0.5\|trail` · against | 47 | +0.135 | 5 | +0.015 | 52 | 46.2% | +0.123 | +16.6 |
| `T2\|k0.5\|trail` · rotation | 61 | -0.145 | 8 | +0.404 | 69 | 39.1% | -0.081 | -1.5 |
| `T2\|wick\|trail` · forming | 28 | -0.365 | 8 | +0.655 | 36 | 38.9% | -0.138 | -13.4 |
| `T2\|wick\|trail` · no break | 55 | -0.257 | 5 | +0.594 | 60 | 40.0% | -0.186 | -11.8 |
| `T2\|wick\|trail` · with | 145 | -0.291 | 32 | +0.276 | 177 | 34.5% | -0.188 | -11.3 |
| `T2\|wick\|trail` · against | 154 | -0.233 | 14 | +0.118 | 168 | 34.5% | -0.203 | -5.8 |
| `T2\|wick\|trail` · rotation | 163 | -0.268 | 27 | -0.440 | 190 | 32.6% | -0.292 | -24.8 |
| **both pooled** · forming | 38 | -0.321 | 11 | +0.799 | 49 | 38.8% | -0.069 | -16.2 |
| **both pooled** · no break | 73 | -0.287 | 7 | +0.526 | 80 | 40.0% | -0.215 | -17.3 |
| **both pooled** · with | 194 | -0.270 | 47 | +0.116 | 241 | 34.9% | -0.194 | -14.3 |
| **both pooled** · against | 201 | -0.147 | 19 | +0.091 | 220 | 37.3% | -0.126 | -0.5 |
| **both pooled** · rotation | 224 | -0.234 | 35 | -0.247 | 259 | 34.4% | -0.236 | -18.6 |

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` · narrow | 96 | -0.204 | 17 | +0.121 | 113 | 38.1% | -0.155 | -17.0 |
| `T2\|k0.5\|trail` · normal | 79 | +0.001 | 13 | -0.109 | 92 | 42.4% | -0.014 | +6.0 |
| `T2\|k0.5\|trail` · unknown | 10 | -0.196 | 3 | +1.185 | 13 | 38.5% | +0.123 | -24.1 |
| `T2\|wick\|trail` · narrow | 256 | -0.327 | 44 | +0.191 | 300 | 34.3% | -0.251 | -15.5 |
| `T2\|wick\|trail` · normal | 261 | -0.200 | 34 | -0.201 | 295 | 34.6% | -0.200 | -12.6 |
| `T2\|wick\|trail` · unknown | 28 | -0.365 | 8 | +0.655 | 36 | 38.9% | -0.138 | -13.4 |
| **both pooled** · narrow | 352 | -0.293 | 61 | +0.171 | 413 | 35.4% | -0.225 | -15.9 |
| **both pooled** · normal | 340 | -0.153 | 47 | -0.176 | 387 | 36.4% | -0.156 | -8.2 |
| **both pooled** · unknown | 38 | -0.321 | 11 | +0.799 | 49 | 38.8% | -0.069 | -16.2 |

### Per symbol, A+B (N / net exp R)

| config filter | BTCUSDT | ETHUSDT | SOLUSDT | BNBUSDT | XRPUSDT | DOGEUSDT |
|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` unfiltered | 25 / -0.355 | 31 / -0.105 | 40 / +0.072 | 29 / -0.138 | 44 / +0.064 | 49 / -0.139 |
| `T2\|k0.5\|trail` G1 | 9 / -0.490 | 13 / +0.076 | 10 / -0.604 | 8 / -0.363 | 10 / +0.187 | 14 / -0.218 |
| `T2\|k0.5\|trail` G2 | 5 / -0.237 | 7 / +0.029 | 7 / -0.363 | 5 / -0.507 | 5 / -0.009 | 8 / -0.082 |
| `T2\|wick\|trail` unfiltered | 70 / -0.642 | 110 / +0.008 | 116 / -0.165 | 92 / -0.334 | 115 / -0.126 | 128 / -0.242 |
| `T2\|wick\|trail` G1 | 19 / -0.627 | 35 / +0.143 | 33 / -0.433 | 29 / -0.345 | 28 / +0.035 | 33 / -0.093 |
| `T2\|wick\|trail` G2 | 10 / -0.659 | 16 / +0.138 | 19 / -0.361 | 14 / +0.221 | 13 / -0.354 | 17 / -0.085 |


**Cumulative configurations tried in the in-sample windows: 82 + 4 = 86.** Hold-out runs: 0.
