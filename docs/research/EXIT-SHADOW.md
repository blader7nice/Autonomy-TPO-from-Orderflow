# Shadow exit comparison and effective stops (D-076)

Research and display only. Nothing here changes a rule, a ledger or a live decision; the a–g
rule hashes are unchanged. Exit-method choice is for the 30-trade review, and any change is a
new pre-registered variant (BACKLOG).

## How each variant manages the position after TP1

| variant | after TP1 (50 %) | stop of the second half | final exit |
|---|---|---|---|
| a, c (`…|trail`) | trail | max(initial stop, best − 1.5 × ATR(1h)) long / min(initial stop, best + 1.5 × ATR(1h)) short | trail or 48 h time stop |
| b, d (`…|lvl`) | fixed target | the initial stop, unchanged | TP2, initial stop or 48 h |
| e, f (`P8|…`) | break-even | entry ± taker round trip (fees + slippage) | TP2, BE or 24 h |
| g (`P9|g`) | break-even | entry ± (maker + taker fee + 1 bucket) | TP2, BE or min(20:00 UTC, fill + 8 h) |

**Variant c's trail, exactly** (`method5.simulate_split`, `iteration5.trail_k_atr = 1.5`):

- **Anchor:** "best" is the most favourable price since TP1, the high for a long and the low
  for a short. It is the running extreme over completed 1m candles, from the candle in which
  TP1 filled up to the previous candle.
- **ATR:** ATR(1h), the value known at the entry. The distance is fixed for the whole trade.
- **Updates:** once per 1m candle. The trail for candle k uses candles from the TP1 candle up
  to k − 1, so there is no look-ahead.
- **Fills:** a fill is at the trail price, or at the candle's open if the candle opened beyond
  the trail.
- **Break-even:** never on its own. The stop stays at the initial stop until best − 1.5 ATR
  passes it, and it reaches the entry only when the trail passes the entry.

**XRP short (c), entry 2026-12-04 01:30 UTC** (data up to 14:52 UTC):

- **Prices:** entry 0.8634, initial stop 0.87461, R = 0.011209, TP1 0.8518 (1.03 R, hit).
- **Trail:** ATR(1h) at the entry is 0.019093, so the trail distance is 0.028639. The lowest
  low since TP1 is 0.8082, so the trail is 0.8082 + 0.028639 = **0.83684**, which is 2.37 R
  from the entry.
- **Locked in:** if the trail is hit now, the trade nets **+1.55 R** after costs (TP1 half at
  0.8518 plus the rest at 0.83684).
- **Telegram:** the trail first passed the entry long before this change. The engine sends
  "XRP short (c): trail zabezpiecza już zysk +x.xxR" once, at its first minute after the
  restart.

The dashboard recomputes this stop from the same 1m candles (`paper/position.py`). It shows
it in the position card ("Stop (teraz)" next to "Stop (początkowy)", "zabezpiecza / ryzyko",
a "trail" / "BE" marker on the progress rail) and as an amber dashed line on the chart.

## Exit methods (`shadow/exits.py`, table `exit_shadow` in `data/shadow/shadow.sqlite`)

Every method uses the same entry, stop and TP1 and the ledger's cost model (default
scenario; variant g priced per leg). Within a 1m candle the stop comes first. Each variant
keeps its own time stop.

| method | exit |
|---|---|
| E0 | the variant's actual exit (copied from the ledger) |
| E1 | TP1 50 % + runner stop to break-even (entry + round-trip cost) + the variant's own TP2 (none → time stop) |
| E2 / E3 / E4 | TP1 50 % + trail 1.0 / 1.5 / 2.0 × ATR(1h) |
| E5 / E6 | the whole position at a fixed 2 R / 3 R |
| E7 | TP1 50 % + runner at the next liquidity pool beyond TP1, else the time stop. The pool is the nearest untaken 15m 2/2 fractal swing known at the entry (equal highs / lows flagged "pula ="). The runner keeps the initial stop. |

**Validation:** for every closed paper trade, E3 reproduces a / c and E1 reproduces e / f
exactly, with a difference of 0.0000 R. Unit tests check the simulator against
`method5.simulate_split`, `method8.simulate_be` and `method9.simulate` on 24 random paths.

**Updates:** the table is refreshed every flowlevels-shadow cycle, or by `flowlevels exits`.
The Performance page shows one table per variant; the weekly Telegram adds one line per
variant with the best method and the actual one.

Snapshot 2026-12-04 14:52 UTC (N = closed simulated exits, "open" = not exited yet; R net of costs):

```
variant a
     N open   win   mean median  total  maxDD
E0   2    0  100%  +1.49  +1.49  +2.99  +0.00
E1   2    0  100%  +0.85  +0.85  +1.70  +0.00
E2   2    0  100%  +1.70  +1.70  +3.41  +0.00
E3   2    0  100%  +1.49  +1.49  +2.99  +0.00
E4   2    0  100%  +1.38  +1.38  +2.75  +0.00
E5   2    0  100%  +1.79  +1.79  +3.58  +0.00
E6   2    0  100%  +2.79  +2.79  +5.58  +0.00
E7   2    0  100%  +1.38  +1.38  +2.77  +0.00
variant b
     N open   win   mean median  total  maxDD
E0   2    0  100%  +0.54  +0.54  +1.08  +0.00
E1   2    0  100%  +0.85  +0.85  +1.70  +0.00
E2   2    0  100%  +1.70  +1.70  +3.41  +0.00
E3   2    0  100%  +1.49  +1.49  +2.99  +0.00
E4   2    0  100%  +1.38  +1.38  +2.75  +0.00
E5   2    0  100%  +1.79  +1.79  +3.58  +0.00
E6   2    0  100%  +2.79  +2.79  +5.58  +0.00
E7   2    0  100%  +1.38  +1.38  +2.77  +0.00
variant c
     N open   win   mean median  total  maxDD
E0   7    1   57%  +0.65  +0.87  +4.57  -2.81
E1   8    0   75%  +0.58  +1.03  +4.66  -2.54
E2   8    0   75%  +0.76  +0.95  +6.08  -2.54
E3   7    1   57%  +0.65  +0.87  +4.57  -2.81
E4   6    2   50%  +0.84  +0.77  +5.07  -2.81
E5   8    0   62%  +0.63  +1.67  +5.03  -3.87
E6   8    0   62%  +1.25  +2.67 +10.03  -3.87
E7   8    0   62%  +0.87  +1.59  +6.94  -2.81
variant d
     N open   win   mean median  total  maxDD
E0   2    0   50%  -0.05  -0.05  -0.10  -1.33
E1   2    0   50%  -0.05  -0.05  -0.10  -1.33
E2   2    0   50%  -0.31  -0.31  -0.62  -1.33
E3   2    0   50%  -0.33  -0.33  -0.66  -1.33
E4   2    0   50%  +0.64  +0.64  +1.28  -1.33
E5   2    0   50%  +0.27  +0.27  +0.54  -1.33
E6   2    0   50%  +0.77  +0.77  +1.54  -1.33
E7   2    0   50%  -0.06  -0.06  -0.13  -1.33
variant f
     N open   win   mean median  total  maxDD
E0   4    0   25%  -0.47  -1.12  -1.88  -2.25
E1   4    0   25%  -0.47  -1.12  -1.88  -2.25
E2   4    0   25%  -0.54  -1.12  -2.16  -2.25
E3   4    0   25%  -0.58  -1.12  -2.32  -2.32
E4   4    0   25%  -0.31  -1.12  -1.24  -2.25
E5   4    0   25%  -0.41  -1.12  -1.65  -2.25
E6   4    0   25%  -0.16  -1.12  -0.64  -2.25
E7   4    0   25%  -0.45  -1.12  -1.80  -2.25
```

Variants e and g have no trades yet. With N ≤ 8 per variant these numbers are noise; nothing
is decided before the 30-trade review.
