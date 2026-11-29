# ITERATION-6 — Market Profile imbalance as a context filter

**Verdict: both filters are REJECTED (0 of 4 filtered configurations meet the pre-registered
criterion). FINAL-KILL stands. Nothing changes in the live paper test.** Research only: the
paper engine, its rules, ledgers and rule versions are untouched (rule hashes a 5f187deaebad,
b 4212db816bd3, c 8d6c2744357c, d b4d08eeff602 unchanged). The hold-out was not run.
**Cumulative in-sample configurations: 78 + 4 = 82. Hold-out runs: 0.**

Pre-registration: `docs/DECISIONS.md` row `ITERATION-6` (commit 563757c), written and pushed
before any ITERATION-6 code or run. Result: row `D-052`. Run
`20261129T143054Z-iter6-9fb050fa` (commit 1730f43, config `9fb050fadec4e0b1`, 23 s,
peak RSS 0.37 GB, `nice -n 10`).

## Summary

| config | filter | N A+B | net exp A+B R | A / B R | uplift R | 90 % CI | fails |
|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` | unfiltered | 218 | −0.079 | −0.116 / +0.127 | | | |
| `T2\|k0.5\|trail` | F1 no counter-imbalance | 184 | −0.065 | −0.115 / +0.169 | +0.014 | [−0.054, +0.081] | exp ≤ 0, signs differ, CI ≤ 0 |
| `T2\|k0.5\|trail` | F2 with imbalance only | 103 | −0.079 | −0.135 / +0.168 | +0.000 | [−0.176, +0.176] | exp ≤ 0, signs differ, CI ≤ 0 |
| `T2\|wick\|trail` | unfiltered | 631 | −0.221 | −0.268 / +0.079 | | | |
| `T2\|wick\|trail` | F1 no counter-imbalance | 533 | −0.221 | −0.282 / +0.125 | −0.000 | [−0.044, +0.043] | exp ≤ 0, signs differ, uplift ≤ 0, CI ≤ 0 |
| `T2\|wick\|trail` | F2 with imbalance only | 270 | −0.174 | −0.234 / +0.132 | +0.047 | [−0.073, +0.166] | exp ≤ 0, signs differ, CI ≤ 0 |

(The generated reason lines below list only the first failing gate condition reported by the
shared `survives` helper — A+B ≤ 0 — plus the uplift conditions; A and B also have opposite
signs in all four rows.)

What the numbers say:

1. **No filter makes a configuration profitable.** All four stay negative on A+B, and window A
   (the long window, 12 months) stays negative in every case; only the short window B (2
   months, 19–80 trades) is positive, as it already was unfiltered.
2. **The uplift is not distinguishable from zero.** F1 drops few trades (34 of 218, 98 of 631)
   and moves the expectancy by +0.014 R and −0.000 R. F2 drops about half of the trades; its
   uplift is 0.000 R and +0.047 R with CIs about ±0.12–0.18 R wide.
3. **The premise of F1 is not visible in the data (descriptive, step 1).** Trades *against*
   the daily imbalance were not worse than trades *with* it: pooled over the 8 ITERATION-5
   configurations, against −0.176 R (N 324), with −0.242 R (N 659), balance −0.217 R (N 767).
   Shorts in a daily up-imbalance were the least bad group (−0.075 R, +4.4 bps). This is a
   description of the in-sample windows, **not** a reason to try the opposite filter; doing so
   would be choosing a rule from these tables, which the pre-registration forbids.
4. **R and bps disagree in places** (e.g. F1 on `T2|k0.5|trail`: −0.065 R but −8.6 bps vs
   −7.7 bps unfiltered), because the dropped trades had different stop widths. Neither measure
   is positive.

Structural observations (they explain the tables; they are not new rules):

- **Level POIs sit almost always in balance.** A trade at the prior-day VAL / VAH / POC has its
  decision-bar close next to that level, i.e. at the value-area edge or inside. Of the level
  POI entries behind the trades, 368 were in balance and 24 in an imbalance (table 1f). F2 therefore
  removes practically every level-POI trade and becomes "H1/M30 zones in an imbalance only".
- **The weekly state almost never disagrees with the trade direction.** Only 4 of 1,750 trades
  were *against* the weekly imbalance: the 4H + daily EMA50 bias already keeps trades on the
  side of the prior-week value area. The weekly state adds little beyond the bias.

## Method (as pre-registered)

- **Inputs, no re-simulation:** the stored ITERATION-5 trades (run
  `20261127T194620Z-iter5-da431f34`, 8 configurations) and the stored `T2|wick|trail` trades
  of the paper reference run (`20261127T211931Z-paperref-a086f3e1`); windows A (2024-12-28 …
  2025-12-27) and B (2026-09-28 … 2026-11-26); 6 symbols; valid trades; default costs (OKX
  default fees + 1 bucket slippage per fill). The unfiltered rows reproduce the stored results
  exactly (N 218 / −0.079 R and N 631 / −0.221 R).
- **State at the decision time t (no lookahead):** price = close of the 1m candle ending at t
  (the decision bar's close). Prior-day value area of t's UTC day and prior-ISO-week value area,
  both from the rule code (`method4.static_levels`). down: price < VAL; up: price > VAH;
  balance: VAL ≤ price ≤ VAH. *with* = long in up / short in down, *against* = long in down /
  short in up. A test checks that cutting the candles at t changes no tag.
- **Filters (daily state only):** F1 drops shorts in up and longs in down; F2 keeps only shorts
  in down and longs in up. Each is a subset of the same unfiltered trades.
- **Uplift CI:** paired session-clustered bootstrap (symbol × UTC entry day, 10,000 resamples,
  seed 42; both means on the same resampled clusters), 90 % CI = uplift ± 1.645 × SE.
- **Kill criterion:** candidate only if net exp > 0 R on A+B, the same sign in A and B,
  N ≥ 100 and uplift > 0 with the CI lower bound > 0.
- **Self-checks:** 470 prior-day / prior-week level POIs behind the trades equal the tagged
  value-area levels (0 mismatches); every decision price is the close of the minute just
  before t.

## Limitations

- **Not blind.** The owner chose the hypothesis after the ITERATION-5 results were known; the
  test can only falsify.
- **Subset, not re-simulation.** A dropped trade does not free its symbol-day slot, so a live
  filter could take a later setup the same day; that effect is not modelled. With every
  filtered configuration negative and no significant uplift, it would have to be large to
  change the verdict.
- **Window B is small** (33 and 86 unfiltered trades); the A/B sign test is dominated by A.
- **First run attempt stopped at the self-check** before any statistic was computed: one merged
  T2 setup (BTC, touch bar 2025-06-16 23:30 UTC, decision 06-17 00:30) held decision-day
  levels, while the check looked only at the touch bar's day. The check was widened to the
  touch-to-decision days (commit 1730f43); the state tags were not affected. Logged in D-052.

## Example charts

Six trades the filters drop (both configurations pooled, one per symbol and decision time):
per filter the best, the worst and the one nearest the median net R of the dropped set. Legend
as in `TRADES-ITER5.md`; in addition, the purple dash-dot lines are the **prior-day VAH / VAL**
and the grey one the prior-day POC **in force on the decision day** (drawn over the whole chart
as a reference only; earlier days on the chart had their own value areas).

### 1. F1 (no counter-imbalance) drops — best: ETHUSDT LONG, 2025-05-13 06:00 UTC (window A, `T2|wick|trail`)

![trade 1](iter6/trade-01-F1-best.png)

- Decision-bar close 2,449.03 vs prior-day VA 2,478.5 – 2,563 (POC 2,511.75) → daily **down**, trade is **against** the imbalance; prior-week VA 1,750.5 – 2,421 → weekly up (with).
- POI(s) `zone_30m:2438.25/2418.84`; entry 2,449.02, stop 2,430.38, TP1 2,478.5 (1.58 R); exit tp1+trail; net +6.87 R (+522.9 bps).

### 2. F1 (no counter-imbalance) drops — worst: DOGEUSDT SHORT, 2025-04-19 22:30 UTC (window A, `T2|wick|trail`)

![trade 2](iter6/trade-02-F1-worst.png)

- Decision-bar close 0.15766 vs prior-day VA 0.15384 – 0.15675 (POC 0.154875) → daily **up**, trade is **against** the imbalance; prior-week VA 0.13806 – 0.15993 → weekly balance (balance).
- POI(s) `zone_30m:0.15785/0.1584`; entry 0.15765, stop 0.158303, TP1 0.15675 (1.38 R); exit stop; net -1.33 R (-55.2 bps).

### 3. F1 (no counter-imbalance) drops — median: SOLUSDT SHORT, 2025-03-19 12:00 UTC (window A, `T2|k0.5|trail`)

![trade 3](iter6/trade-03-F1-median.png)

- Decision-bar close 128.61 vs prior-day VA 122.91 – 125.34 (POC 124.365) → daily **up**, trade is **against** the imbalance; prior-week VA 119.73 – 130.32 → weekly balance (balance).
- POI(s) `zone_1h:128.85/129.24;zone_1h:127.93/128.89;zone_30m:129.42/129.84;zone_30m:128.66/129.24`; entry 128.61, stop 130.45, TP1 126.75 (1.01 R); exit stop; net -1.10 R (-157.8 bps).

### 4. F2 (with imbalance only) drops — best: SOLUSDT SHORT, 2025-03-09 08:30 UTC (window A, `T2|wick|trail`)

![trade 4](iter6/trade-04-F2-best.png)

- Decision-bar close 139.33 vs prior-day VA 136.71 – 139.38 (POC 137.865) → daily **balance**, trade is **balance** the imbalance; prior-week VA 130.8 – 147.93 → weekly balance (balance).
- POI(s) `zone_30m:138.72/139.46`; entry 139.33, stop 139.997, TP1 138.46 (1.30 R); exit tp1+trail; net +9.07 R (+434.1 bps).

### 5. F2 (with imbalance only) drops — worst: DOGEUSDT SHORT, 2026-11-11 17:00 UTC (window B, `T2|wick|trail`)

![trade 5](iter6/trade-05-F2-worst.png)

- Decision-bar close 0.06897 vs prior-day VA 0.06774 – 0.07029 (POC 0.069795) → daily **balance**, trade is **balance** the imbalance; prior-week VA 0.07131 – 0.0762 → weekly down (with).
- POI(s) `zone_1h:0.0689/0.06944`; entry 0.06896, stop 0.0693469, TP1 0.06832 (1.65 R); exit stop; net -1.33 R (-74.8 bps).

### 6. F2 (with imbalance only) drops — median: DOGEUSDT SHORT, 2025-04-05 22:00 UTC (window A, `T2|k0.5|trail`)

![trade 6](iter6/trade-06-F2-median.png)

- Decision-bar close 0.16746 vs prior-day VA 0.16107 – 0.1692 (POC 0.162225) → daily **balance**, trade is **balance** the imbalance; prior-week VA 0.17571 – 0.19836 → weekly down (with).
- POI(s) `zone_30m:0.16803/0.16865`; entry 0.16746, stop 0.169393, TP1 0.16273 (2.45 R); exit stop; net -1.12 R (-129.1 bps).


---

# Full run report

Commit `1730f436f667`, config `9fb050fadec4e0b1`. Pre-registration: DECISIONS `ITERATION-6` (563757c), committed before any ITERATION-6 code or run. Inputs: stored trades of runs `20261127T194620Z-iter5-da431f34` (8 ITERATION-5 configurations) and `20261127T211931Z-paperref-a086f3e1` (`T2|wick|trail`); windows A 2024-12-28 … 2025-12-27, B 2026-09-28 … 2026-11-26; the hold-out 2025-12-28 … 2026-09-27 is not run (0 runs). Costs `okx_eu_inverse` + `bucket1` (default). Run time 23 s, peak RSS 0.37 GB. Research only: the paper engine, its rules, ledgers and rule versions are unchanged.

Checks: 470 prior-day / prior-week level POIs compared with the tagged value area, 0 mismatches; decision prices not taken from the minute just before the decision: 0.

## Step 1 — descriptive: ITERATION-5 trades by imbalance state (no parameter is chosen here)

All 8 ITERATION-5 configurations, windows A and B, 6 symbols, default costs; 1750 trades. The pooled rows count the same setup once per configuration (the 8 configurations share most setups), so they are not independent samples.

Daily state over all 8 configurations: balance 767, down 499, up 484.

### 1a. Daily state (prior-day value area)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T1\|k0.25\|lvl` · down | 40 | -0.553 | 2 | -1.119 | 42 | 19.0% | -0.580 | -48.1 |
| `T1\|k0.25\|lvl` · balance | 81 | -0.337 | 15 | -0.145 | 96 | 34.4% | -0.307 | -20.3 |
| `T1\|k0.25\|lvl` · up | 42 | -0.332 | 5 | -0.619 | 47 | 27.7% | -0.362 | -18.7 |
| `T1\|k0.25\|trail` · down | 40 | -0.552 | 2 | -1.119 | 42 | 23.8% | -0.579 | -47.9 |
| `T1\|k0.25\|trail` · balance | 81 | -0.406 | 15 | -0.207 | 96 | 33.3% | -0.375 | -26.6 |
| `T1\|k0.25\|trail` · up | 42 | -0.319 | 5 | -0.633 | 47 | 31.9% | -0.352 | -18.5 |
| `T1\|k0.5\|lvl` · down | 30 | -0.198 | 1 | -1.099 | 31 | 32.3% | -0.227 | -4.7 |
| `T1\|k0.5\|lvl` · balance | 63 | -0.215 | 11 | -0.124 | 74 | 37.8% | -0.202 | -12.2 |
| `T1\|k0.5\|lvl` · up | 34 | -0.315 | 5 | -0.087 | 39 | 33.3% | -0.286 | -19.7 |
| `T1\|k0.5\|trail` · down | 30 | -0.244 | 1 | -1.099 | 31 | 32.3% | -0.271 | -21.0 |
| `T1\|k0.5\|trail` · balance | 63 | -0.362 | 11 | -0.327 | 74 | 39.2% | -0.357 | -25.3 |
| `T1\|k0.5\|trail` · up | 34 | -0.314 | 5 | +0.056 | 39 | 35.9% | -0.267 | -19.1 |
| `T2\|k0.25\|lvl` · down | 81 | -0.356 | 23 | +0.179 | 104 | 32.7% | -0.238 | -24.7 |
| `T2\|k0.25\|lvl` · balance | 113 | -0.381 | 19 | +1.152 | 132 | 34.1% | -0.160 | -13.3 |
| `T2\|k0.25\|lvl` · up | 85 | -0.214 | 7 | +0.199 | 92 | 33.7% | -0.183 | -11.1 |
| `T2\|k0.25\|trail` · down | 81 | -0.287 | 23 | +0.185 | 104 | 36.5% | -0.182 | -18.4 |
| `T2\|k0.25\|trail` · balance | 113 | -0.314 | 21 | +0.376 | 134 | 37.3% | -0.206 | -20.7 |
| `T2\|k0.25\|trail` · up | 85 | -0.083 | 7 | +0.074 | 92 | 35.9% | -0.071 | -6.5 |
| `T2\|k0.5\|lvl` · down | 57 | -0.309 | 15 | +0.119 | 72 | 37.5% | -0.220 | -17.1 |
| `T2\|k0.5\|lvl` · balance | 68 | -0.256 | 12 | +0.871 | 80 | 36.2% | -0.087 | -12.9 |
| `T2\|k0.5\|lvl` · up | 59 | -0.045 | 5 | +0.347 | 64 | 42.2% | -0.014 | +10.8 |
| `T2\|k0.5\|trail` · down | 58 | -0.197 | 15 | +0.085 | 73 | 38.4% | -0.139 | -7.3 |
| `T2\|k0.5\|trail` · balance | 68 | -0.090 | 13 | +0.170 | 81 | 40.7% | -0.048 | -14.9 |
| `T2\|k0.5\|trail` · up | 59 | -0.065 | 5 | +0.143 | 64 | 40.6% | -0.049 | +0.9 |
| **pooled** · down | 417 | -0.332 | 82 | +0.058 | 499 | 33.1% | -0.268 | -22.2 |
| **pooled** · balance | 650 | -0.306 | 117 | +0.275 | 767 | 36.4% | -0.217 | -18.3 |
| **pooled** · up | 440 | -0.183 | 44 | -0.047 | 484 | 35.5% | -0.170 | -8.5 |

### 1b. Direction relative to the daily imbalance

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T1\|k0.25\|lvl` · with | 42 | -0.566 | 3 | -1.190 | 45 | 17.8% | -0.607 | -47.8 |
| `T1\|k0.25\|lvl` · against | 40 | -0.307 | 4 | -0.441 | 44 | 29.5% | -0.319 | -17.0 |
| `T1\|k0.25\|lvl` · balance | 81 | -0.337 | 15 | -0.145 | 96 | 34.4% | -0.307 | -20.3 |
| `T1\|k0.25\|trail` · with | 42 | -0.540 | 3 | -1.190 | 45 | 22.2% | -0.584 | -49.0 |
| `T1\|k0.25\|trail` · against | 40 | -0.319 | 4 | -0.458 | 44 | 34.1% | -0.332 | -15.3 |
| `T1\|k0.25\|trail` · balance | 81 | -0.406 | 15 | -0.207 | 96 | 33.3% | -0.375 | -26.6 |
| `T1\|k0.5\|lvl` · with | 34 | -0.406 | 2 | +0.091 | 36 | 27.8% | -0.378 | -29.5 |
| `T1\|k0.5\|lvl` · against | 30 | -0.095 | 4 | -0.429 | 34 | 38.2% | -0.134 | +4.3 |
| `T1\|k0.5\|lvl` · balance | 63 | -0.215 | 11 | -0.124 | 74 | 37.8% | -0.202 | -12.2 |
| `T1\|k0.5\|trail` · with | 34 | -0.476 | 2 | +0.480 | 36 | 27.8% | -0.423 | -43.0 |
| `T1\|k0.5\|trail` · against | 30 | -0.060 | 4 | -0.445 | 34 | 41.2% | -0.106 | +4.4 |
| `T1\|k0.5\|trail` · balance | 63 | -0.362 | 11 | -0.327 | 74 | 39.2% | -0.357 | -25.3 |
| `T2\|k0.25\|lvl` · with | 119 | -0.341 | 27 | +0.265 | 146 | 30.8% | -0.229 | -22.0 |
| `T2\|k0.25\|lvl` · against | 47 | -0.138 | 3 | -0.546 | 50 | 40.0% | -0.162 | -7.4 |
| `T2\|k0.25\|lvl` · balance | 113 | -0.381 | 19 | +1.152 | 132 | 34.1% | -0.160 | -13.3 |
| `T2\|k0.25\|trail` · with | 119 | -0.248 | 27 | +0.230 | 146 | 34.2% | -0.159 | -14.0 |
| `T2\|k0.25\|trail` · against | 47 | -0.016 | 3 | -0.482 | 50 | 42.0% | -0.044 | -9.3 |
| `T2\|k0.25\|trail` · balance | 113 | -0.314 | 21 | +0.376 | 134 | 37.3% | -0.206 | -20.7 |
| `T2\|k0.5\|lvl` · with | 83 | -0.202 | 19 | +0.248 | 102 | 38.2% | -0.118 | -8.1 |
| `T2\|k0.5\|lvl` · against | 33 | -0.104 | 1 | -1.202 | 34 | 44.1% | -0.136 | +8.3 |
| `T2\|k0.5\|lvl` · balance | 68 | -0.256 | 12 | +0.871 | 80 | 36.2% | -0.087 | -12.9 |
| `T2\|k0.5\|trail` · with | 84 | -0.135 | 19 | +0.168 | 103 | 37.9% | -0.079 | -3.7 |
| `T2\|k0.5\|trail` · against | 33 | -0.121 | 1 | -1.202 | 34 | 44.1% | -0.152 | -3.0 |
| `T2\|k0.5\|trail` · balance | 68 | -0.090 | 13 | +0.170 | 81 | 40.7% | -0.048 | -14.9 |
| **pooled** · with | 557 | -0.313 | 102 | +0.150 | 659 | 32.0% | -0.242 | -20.4 |
| **pooled** · against | 300 | -0.148 | 24 | -0.524 | 324 | 38.9% | -0.176 | -5.5 |
| **pooled** · balance | 650 | -0.306 | 117 | +0.275 | 767 | 36.4% | -0.217 | -18.3 |

### 1c. Weekly state (prior-week value area)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T1\|k0.25\|lvl` · down | 49 | -0.400 | 14 | -0.042 | 63 | 31.7% | -0.321 | -27.8 |
| `T1\|k0.25\|lvl` · balance | 75 | -0.483 | 7 | -0.797 | 82 | 25.6% | -0.509 | -38.9 |
| `T1\|k0.25\|lvl` · up | 39 | -0.193 | 1 | -1.333 | 40 | 32.5% | -0.222 | +2.6 |
| `T1\|k0.25\|trail` · down | 49 | -0.418 | 14 | -0.116 | 63 | 30.2% | -0.351 | -30.5 |
| `T1\|k0.25\|trail` · balance | 75 | -0.500 | 7 | -0.794 | 82 | 28.0% | -0.525 | -40.8 |
| `T1\|k0.25\|trail` · up | 39 | -0.265 | 1 | -1.333 | 40 | 37.5% | -0.292 | -4.2 |
| `T1\|k0.5\|lvl` · down | 38 | -0.152 | 11 | -0.111 | 49 | 40.8% | -0.142 | -8.5 |
| `T1\|k0.5\|lvl` · balance | 60 | -0.422 | 5 | -0.073 | 65 | 29.2% | -0.395 | -33.8 |
| `T1\|k0.5\|lvl` · up | 29 | +0.030 | 1 | -1.314 | 30 | 40.0% | -0.015 | +26.7 |
| `T1\|k0.5\|trail` · down | 38 | -0.209 | 11 | -0.322 | 49 | 40.8% | -0.234 | -18.5 |
| `T1\|k0.5\|trail` · balance | 60 | -0.489 | 5 | +0.088 | 65 | 32.3% | -0.444 | -41.5 |
| `T1\|k0.5\|trail` · up | 29 | -0.123 | 1 | -1.314 | 30 | 40.0% | -0.162 | +10.9 |
| `T2\|k0.25\|lvl` · down | 92 | -0.405 | 35 | +0.741 | 127 | 36.2% | -0.089 | -9.7 |
| `T2\|k0.25\|lvl` · balance | 127 | -0.207 | 13 | +0.201 | 140 | 33.6% | -0.169 | -11.5 |
| `T2\|k0.25\|lvl` · up | 60 | -0.441 | 1 | -1.169 | 61 | 27.9% | -0.453 | -40.8 |
| `T2\|k0.25\|trail` · down | 92 | -0.417 | 36 | +0.358 | 128 | 38.3% | -0.199 | -17.9 |
| `T2\|k0.25\|trail` · balance | 127 | -0.071 | 14 | +0.067 | 141 | 37.6% | -0.058 | -8.0 |
| `T2\|k0.25\|trail` · up | 60 | -0.306 | 1 | -1.169 | 61 | 31.1% | -0.320 | -30.5 |
| `T2\|k0.5\|lvl` · down | 63 | -0.120 | 23 | +0.481 | 86 | 41.9% | +0.041 | +7.0 |
| `T2\|k0.5\|lvl` · balance | 84 | -0.181 | 8 | +0.503 | 92 | 38.0% | -0.122 | -10.1 |
| `T2\|k0.5\|lvl` · up | 37 | -0.400 | 1 | -1.134 | 38 | 31.6% | -0.419 | -32.7 |
| `T2\|k0.5\|trail` · down | 63 | -0.159 | 24 | +0.143 | 87 | 43.7% | -0.075 | -8.4 |
| `T2\|k0.5\|trail` · balance | 85 | -0.049 | 8 | +0.237 | 93 | 39.8% | -0.024 | -5.4 |
| `T2\|k0.5\|trail` · up | 37 | -0.197 | 1 | -1.134 | 38 | 31.6% | -0.222 | -11.9 |
| **pooled** · down | 484 | -0.304 | 168 | +0.276 | 652 | 38.0% | -0.154 | -13.3 |
| **pooled** · balance | 693 | -0.264 | 67 | -0.024 | 760 | 33.7% | -0.243 | -20.5 |
| **pooled** · up | 330 | -0.265 | 8 | -1.238 | 338 | 33.1% | -0.288 | -14.7 |

### 1d. Direction relative to the weekly imbalance

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T1\|k0.25\|lvl` · with | 87 | -0.312 | 15 | -0.128 | 102 | 31.4% | -0.285 | -16.2 |
| `T1\|k0.25\|lvl` · against | 1 | +0.003 | 0 |  | 1 | 100.0% | +0.003 | +0.1 |
| `T1\|k0.25\|lvl` · balance | 75 | -0.483 | 7 | -0.797 | 82 | 25.6% | -0.509 | -38.9 |
| `T1\|k0.25\|trail` · with | 87 | -0.355 | 15 | -0.197 | 102 | 32.4% | -0.331 | -20.5 |
| `T1\|k0.25\|trail` · against | 1 | +0.011 | 0 |  | 1 | 100.0% | +0.011 | +0.6 |
| `T1\|k0.25\|trail` · balance | 75 | -0.500 | 7 | -0.794 | 82 | 28.0% | -0.525 | -40.8 |
| `T1\|k0.5\|lvl` · with | 66 | -0.072 | 12 | -0.211 | 78 | 41.0% | -0.094 | +5.1 |
| `T1\|k0.5\|lvl` · against | 1 | -0.144 | 0 |  | 1 | 0.0% | -0.144 | -10.5 |
| `T1\|k0.5\|lvl` · balance | 60 | -0.422 | 5 | -0.073 | 65 | 29.2% | -0.395 | -33.8 |
| `T1\|k0.5\|trail` · with | 66 | -0.174 | 12 | -0.405 | 78 | 39.7% | -0.210 | -7.4 |
| `T1\|k0.5\|trail` · against | 1 | +0.008 | 0 |  | 1 | 100.0% | +0.008 | +0.6 |
| `T1\|k0.5\|trail` · balance | 60 | -0.489 | 5 | +0.088 | 65 | 32.3% | -0.444 | -41.5 |
| `T2\|k0.25\|lvl` · with | 152 | -0.419 | 36 | +0.688 | 188 | 33.5% | -0.207 | -19.8 |
| `T2\|k0.25\|lvl` · against | 0 | | 0 | | 0 | | | |
| `T2\|k0.25\|lvl` · balance | 127 | -0.207 | 13 | +0.201 | 140 | 33.6% | -0.169 | -11.5 |
| `T2\|k0.25\|trail` · with | 152 | -0.373 | 37 | +0.317 | 189 | 36.0% | -0.238 | -22.0 |
| `T2\|k0.25\|trail` · against | 0 | | 0 | | 0 | | | |
| `T2\|k0.25\|trail` · balance | 127 | -0.071 | 14 | +0.067 | 141 | 37.6% | -0.058 | -8.0 |
| `T2\|k0.5\|lvl` · with | 100 | -0.224 | 24 | +0.414 | 124 | 38.7% | -0.100 | -5.2 |
| `T2\|k0.5\|lvl` · against | 0 | | 0 | | 0 | | | |
| `T2\|k0.5\|lvl` · balance | 84 | -0.181 | 8 | +0.503 | 92 | 38.0% | -0.122 | -10.1 |
| `T2\|k0.5\|trail` · with | 100 | -0.173 | 25 | +0.092 | 125 | 40.0% | -0.120 | -9.4 |
| `T2\|k0.5\|trail` · against | 0 | | 0 | | 0 | | | |
| `T2\|k0.5\|trail` · balance | 85 | -0.049 | 8 | +0.237 | 93 | 39.8% | -0.024 | -5.4 |
| **pooled** · with | 810 | -0.289 | 176 | +0.207 | 986 | 36.2% | -0.201 | -13.8 |
| **pooled** · against | 4 | -0.031 | 0 |  | 4 | 75.0% | -0.031 | -2.3 |
| **pooled** · balance | 693 | -0.264 | 67 | -0.024 | 760 | 33.7% | -0.243 | -20.5 |

### 1e. Daily relation × direction (all 8 pooled)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| long · with | 254 | -0.304 | 20 | +0.526 | 274 | 30.3% | -0.243 | -18.4 |
| long · against | 114 | -0.361 | 0 |  | 114 | 32.5% | -0.361 | -23.6 |
| long · balance | 242 | -0.397 | 4 | -1.324 | 246 | 31.3% | -0.413 | -29.9 |
| short · with | 303 | -0.322 | 82 | +0.058 | 385 | 33.2% | -0.241 | -21.8 |
| short · against | 186 | -0.018 | 24 | -0.524 | 210 | 42.4% | -0.075 | +4.4 |
| short · balance | 408 | -0.251 | 113 | +0.332 | 521 | 38.8% | -0.125 | -12.8 |

### 1f. POI kinds behind the trades by daily state (all 8 pooled, trade counts)

| POI kind | down | balance | up |
|---|---|---|---|
| day_poc | 14 | 168 | 8 |
| day_vah | 2 | 126 | 0 |
| day_val | 0 | 72 | 0 |
| week_vah | 0 | 2 | 0 |
| zone_1h | 178 | 146 | 161 |
| zone_30m | 492 | 489 | 464 |

## Step 2 — pre-registered filter test (4 configurations)

F1 *no counter-imbalance* drops shorts in a daily up-imbalance and longs in a daily down-imbalance (balance kept). F2 *with imbalance only* keeps shorts in a daily down-imbalance and longs in a daily up-imbalance (balance dropped). Each filter is a subset of the unfiltered trades. Uplift = filtered − unfiltered net exp R (A+B); 90 % CI = uplift ± 1.645 × SE of a paired session-clustered bootstrap (10,000 resamples, seed 42).

Candidate only if: (1) net exp > 0 R on A+B, (2) the same sign in A and B, (3) N ≥ 100, (4) uplift > 0 with the CI lower bound > 0.

| config | filter | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps | PF | max DD R | uplift R | 90 % CI | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` | unfiltered | 185 | -0.116 | 33 | +0.127 | 218 | 39.9% | -0.079 | -7.7 | 0.88 | 23.8 | | | |
| `T2\|k0.5\|trail` | F1 no counter-imbalance | 152 | -0.115 | 32 | +0.169 | 184 | 39.1% | -0.065 | -8.6 | 0.91 | 20.7 | +0.014 | [-0.054, +0.081] | **rejected** |
| `T2\|k0.5\|trail` | F2 with imbalance only | 84 | -0.135 | 19 | +0.168 | 103 | 37.9% | -0.079 | -3.7 | 0.89 | 16.7 | +0.000 | [-0.176, +0.176] | **rejected** |
| `T2\|wick\|trail` | unfiltered | 545 | -0.268 | 86 | +0.079 | 631 | 34.7% | -0.221 | -14.0 | 0.70 | 157.3 | | | |
| `T2\|wick\|trail` | F1 no counter-imbalance | 453 | -0.282 | 80 | +0.125 | 533 | 34.7% | -0.221 | -14.6 | 0.70 | 142.7 | -0.000 | [-0.044, +0.043] | **rejected** |
| `T2\|wick\|trail` | F2 with imbalance only | 226 | -0.234 | 44 | +0.132 | 270 | 33.7% | -0.174 | -12.9 | 0.77 | 61.3 | +0.047 | [-0.073, +0.166] | **rejected** |

- `T2|k0.5|trail` F1: rejected — A+B net expectancy -0.065 R <= 0; uplift CI lower bound -0.054 R ≤ 0.
- `T2|k0.5|trail` F2: rejected — A+B net expectancy -0.079 R <= 0; uplift CI lower bound -0.176 R ≤ 0.
- `T2|wick|trail` F1: rejected — A+B net expectancy -0.221 R <= 0; uplift -0.000 R ≤ 0; uplift CI lower bound -0.044 R ≤ 0.
- `T2|wick|trail` F2: rejected — A+B net expectancy -0.174 R <= 0; uplift CI lower bound -0.073 R ≤ 0.

**Result: 0 of 4 filtered configurations meet the pre-registered criterion.**

### Dropped vs kept trades (A+B)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` F1 kept | 152 | -0.115 | 32 | +0.169 | 184 | 39.1% | -0.065 | -8.6 |
| `T2\|k0.5\|trail` F1 dropped | 33 | -0.121 | 1 | -1.202 | 34 | 44.1% | -0.152 | -3.0 |
| `T2\|k0.5\|trail` F2 kept | 84 | -0.135 | 19 | +0.168 | 103 | 37.9% | -0.079 | -3.7 |
| `T2\|k0.5\|trail` F2 dropped | 101 | -0.100 | 14 | +0.072 | 115 | 41.7% | -0.079 | -11.4 |
| `T2\|wick\|trail` F1 kept | 453 | -0.282 | 80 | +0.125 | 533 | 34.7% | -0.221 | -14.6 |
| `T2\|wick\|trail` F1 dropped | 92 | -0.198 | 6 | -0.543 | 98 | 34.7% | -0.219 | -10.8 |
| `T2\|wick\|trail` F2 kept | 226 | -0.234 | 44 | +0.132 | 270 | 33.7% | -0.174 | -12.9 |
| `T2\|wick\|trail` F2 dropped | 319 | -0.292 | 42 | +0.023 | 361 | 35.5% | -0.255 | -14.9 |

### The two configurations by daily state (descriptive)

| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |
|---|---|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` long · down (against) | 10 | -0.564 | 0 |  | 10 | 30.0% | -0.564 | -47.9 |
| `T2\|k0.5\|trail` long · balance (balance) | 22 | -0.239 | 0 |  | 22 | 31.8% | -0.239 | -13.2 |
| `T2\|k0.5\|trail` long · up (with) | 36 | -0.153 | 4 | +0.479 | 40 | 35.0% | -0.090 | -8.0 |
| `T2\|k0.5\|trail` short · down (with) | 48 | -0.121 | 15 | +0.085 | 63 | 39.7% | -0.072 | -0.9 |
| `T2\|k0.5\|trail` short · balance (balance) | 46 | -0.019 | 13 | +0.170 | 59 | 44.1% | +0.023 | -15.5 |
| `T2\|k0.5\|trail` short · up (against) | 23 | +0.072 | 1 | -1.202 | 24 | 50.0% | +0.019 | +15.7 |
| `T2\|wick\|trail` long · down (against) | 38 | -0.243 | 0 |  | 38 | 26.3% | -0.243 | -6.1 |
| `T2\|wick\|trail` long · balance (balance) | 82 | -0.360 | 3 | -0.327 | 85 | 34.1% | -0.359 | -10.5 |
| `T2\|wick\|trail` long · up (with) | 106 | -0.156 | 7 | -0.026 | 113 | 35.4% | -0.148 | -5.0 |
| `T2\|wick\|trail` short · down (with) | 120 | -0.302 | 37 | +0.162 | 157 | 32.5% | -0.193 | -18.5 |
| `T2\|wick\|trail` short · balance (balance) | 145 | -0.313 | 33 | +0.157 | 178 | 36.5% | -0.226 | -19.4 |
| `T2\|wick\|trail` short · up (against) | 54 | -0.166 | 6 | -0.543 | 60 | 40.0% | -0.204 | -13.7 |

### Per symbol, A+B (N / net exp R)

| config filter | BTCUSDT | ETHUSDT | SOLUSDT | BNBUSDT | XRPUSDT | DOGEUSDT |
|---|---|---|---|---|---|---|
| `T2\|k0.5\|trail` unfiltered | 25 / -0.355 | 31 / -0.105 | 40 / +0.072 | 29 / -0.138 | 44 / +0.064 | 49 / -0.139 |
| `T2\|k0.5\|trail` F1 | 22 / -0.318 | 24 / -0.040 | 31 / +0.138 | 27 / -0.056 | 41 / +0.009 | 39 / -0.185 |
| `T2\|k0.5\|trail` F2 | 13 / -0.247 | 16 / -0.278 | 17 / -0.153 | 17 / -0.023 | 21 / -0.170 | 19 / +0.322 |
| `T2\|wick\|trail` unfiltered | 70 / -0.642 | 110 / +0.008 | 116 / -0.165 | 92 / -0.334 | 115 / -0.126 | 128 / -0.242 |
| `T2\|wick\|trail` F1 | 62 / -0.632 | 92 / +0.075 | 94 / -0.151 | 83 / -0.263 | 94 / -0.195 | 108 / -0.288 |
| `T2\|wick\|trail` F2 | 32 / -0.791 | 50 / -0.013 | 45 / -0.285 | 48 / -0.363 | 42 / +0.045 | 53 / +0.138 |


**Cumulative configurations tried in the in-sample windows: 78 + 4 = 82.** Hold-out runs: 0.
