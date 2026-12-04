# Paper forward test — ITERATION-5 method (fixed 2026-11-27)

The research verdict is **FINAL-KILL** (`docs/research/FINAL-KILL.md`): no ITERATION-5
configuration was positive in sample. The paper test observes the method forward in time with
**no real orders and no exchange keys**. It cannot overturn the research verdict by itself; it can
only produce evidence for the owner's decision under the rules below. Plan and design choices:
`docs/DECISIONS.md` row `PAPER-PLAN`.

## Variants (each with its own ledger)

| id | key | trigger | stop | second half |
|---|---|---|---|---|
| a | `T2\|k0.5\|trail` | 30m zone touch + engulfing / pin | POI far edge − 0.5 × ATR(1h) | 1.5 × ATR(1h) trail after TP1 |
| b | `T2\|k0.5\|lvl` | 30m zone touch + engulfing / pin | POI far edge − 0.5 × ATR(1h) | next structural level ("next") |
| c | `T2\|wick\|trail` | 30m zone touch + engulfing / pin | confirmation-candle wick − 0.1 × ATR(1h) | 1.5 × ATR(1h) trail after TP1 |
| d | `T1\|k0.5\|lvl` | 15m sweep + close-back + candle | POI far edge − 0.5 × ATR(1h) | next structural level ("next") |
| e | `P8\|primary` | "e — Profesor (replika)": ITERATION-8 primary rules (D-055) — premium / discount of the 1H dealing range, POI incl. naked POCs and weekly VWAP, 15m SFP, orderflow (CVD divergence or absorption) + 5m structure shift, market entry at the MSS close, 07:00–20:00 UTC, no weekend | sweep extreme + 0.1 × ATR(1h), floor 3 × round-trip cost | 50 % at TP1 (first target ≥ 1 R), stop to break-even + costs, runner to the next target or the 24 h time stop |
| f | `P8\|v2` | "f — Profesor v2" (D-062): e's rules with a daily-only bias (daily close vs EMA50 + slope; 4H not used), liquidity levels (prior / current-day Asia 00–07, London 07–12, NY 13:30–20:00 UTC session highs / lows, prior-day and developing VAH / VAL) as POIs and SFP references, orderflow = perp delta from the sweep extreme to the entry (or e's divergence / absorption), 15m structure shift within 90 min, entry at that 15m close | as e | as e; targets also include the liquidity levels and fresh 4H / 1D HTF zone edges |
| g | `P9\|g` | "g — Profesor 1m" (D-068 / D-069), **BTC only**, in this order: daily bias; session volume profile from 13:30 UTC of the previous day (shorts above the POC of a b-shape, longs below the POC of a P-shape); a 1h / 30m / 4H / D zone overlapping the session VAH (VAL) ± 0.25 × ATR(1h), with price inside; a 1m sweep of a 1m fractal swing (≤ 60 min old), 1m CVD divergence and a 1m structure shift within 15 min; then a **limit** order at the broken level for 15 min, filled only when traded through by 1 tick (maker). 07:00–20:00 UTC, no weekend, max 1 trade per UTC day | sweep extreme + max(2 ticks, 0.05 × ATR(1h)), floor 2 × (maker + taker cost) | 50 % at TP1 (first 1m / 5m liquidity or session POC / VAL ≥ 3 R), stop to break-even + fees, runner to the next level or HTF zone edge; time stop 20:00 UTC or 8 h |

Variant e is a **fidelity check** against the replicated trader's calls (D-057), not a profit
candidate: its in-sample backtest was INCONCLUSIVE (29 trades in A, D-056). Its orderflow needs
the 1m taker-buy volume, kept by the feed since 2026-11-30 (REST kline field 9); for minutes stored
before that it is unknown, so in its first ~13 h e cannot confirm a setup whose sweep leg started
before the restart (no trade, never a guessed delta). The "Common" paragraph below is for a–d.

Variant g's in-sample backtest is negative (A+B N 78, −0.467 R; fill rate 82–87 %, D-069) and informational only: g runs as an observation of the replicated 1m method. Its fill rate (filled / placed limit orders) is shown on Porównanie and in the weekly report.

Common (a–d): 4H + daily EMA50 bias at entry, POIs = prior-day/week TPO levels + fresh H1/M30 zones
(first test), stop never closer than max(0.5 × ATR(1h), 3 × round-trip cost), 50 % at TP1
(nearest structural level, must be ≥ 1 R or the trade is skipped), 48 h time stop, max 1 trade
per symbol per UTC day per variant. Fills at the next-bar open; OKX default costs (taker
0.05 %, placeholder) + 1 bucket slippage per fill, as in research.

**Versions.** Rules are frozen per version (a hash of every rule-relevant input). Any rule
change creates a new version with its own ledger and its own trade counter starting at 0.

## Decision rules (fixed now, before any paper trade)

1. **No rule changes before a variant has ≥ 30 closed trades** in its current version. Weekly
   reviews are for bugs and visual checks only. A bug fix that changes trade logic is a rule
   change (new version, counter reset) and is logged in `docs/DECISIONS.md`.
2. **Real-money trading is only considered** for a variant (version) with **≥ 50 closed trades**,
   **positive net expectancy** at default costs **and** a **90 % confidence-interval lower bound
   above −0.1 R**, and **only by the owner's explicit decision**. Nothing is ever traded
   automatically.
3. The CI is computed as in research: mean net R per trade with a session-clustered bootstrap
   (sessions = symbol × UTC entry day; 10,000 resamples, seed 42), 90 % two-sided interval
   `mean ± 1.645 × SE`. The dashboard shows it from 10 closed trades on; it is only binding at
   ≥ 50.
4. Trades detected late (after engine downtime, from backfilled data) count, and their number is
   reported. Trades are never removed from a ledger.
5. Comparing variants is descriptive. With four variants, the best one is expected to look
   better than it is (selection); the owner decides with that in mind.

## How to read the dashboard

The dashboard is read-only: it shows the engine's SQLite ledger and never changes it. All
times are UTC. All R and bps values are **net of costs** (OKX default fees + 1-bucket slippage
per fill). A yellow **DEMO DATA** banner means the page shows the demo database (window B
replayed through the engine for screenshots), not the live ledger.

**Status bar (top, every page).** Engine dot: green = running, amber = demo, red = stalled or
stopped (no heartbeat for 3 min; Telegram alerts at the same time). *Data lag* = age of the
newest closed 1m candle (normal: 4–70 s; alert after 5 min). *Updated Xs ago* = last engine
write. *Open* = open paper positions over all variants. A "Reconnecting…" chip means the
browser lost the live connection; the page falls back to polling every 30 s.

**Chart.** Symbol chips and 15m / 30m / 1h / 4h. Candles are closed bars plus the forming
bar.
- **EMAs.** Solid white step line = 4H EMA50; dashed = daily EMA50. Each line holds the value
  known at the last close until the next close, so it runs through the newest candle.
- **Bias.** The badge (LONG / SHORT / NO BIAS) and the "Bias at the last close" card show the
  three bias conditions. Trades only go with the bias.
- **POI zones.** Green / red translucent bands = fresh demand / supply zones (H1, M30) before
  their first test. Amber = being tested now.
- **TPO levels.** Dashed grey lines = prior-day / prior-week TPO levels (pdVAH, pdPOC, pdVAL,
  pwVAH, pwPOC, pwVAL).
- **Markers.** An arrow with a letter = an entry of that variant. A dot = an exit (green win,
  red loss). A small grey dot = a setup that was seen but skipped (bias, day limit,
  TP1 < 1 R, …).
- **Open positions** are drawn as lines: white entry, red stop, green TP1 (and TP2 for b / d).

*Labels.* The price axis carries only its tick prices. Every other label is a pill at the right
edge of the chart, inside the plot, with free room kept to the right of the newest candle:
- the last price (green / red);
- the TPO levels and the two EMAs;
- the position entry / stop / targets.

Pills that would overlap are moved apart with a thin leader to their real price. Labels at the
same price are merged into one pill, e.g. "pdVAL · pwVAL" or "a·b entry". On a phone the pills
show names only; the exact values are in the readout. An EMA outside the visible price range
is pinned to the top or bottom edge with ↑ / ↓ and its value. The readout then says "above
chart" or "below chart".

*Readout (above the chart).* For the bar under the crosshair (the newest bar when you are not
hovering), it shows:
- OHLC;
- the exact 4H and daily EMA50 the rules saw at that bar's close;
- the session VWAP (UTC day, typical price weighted by 1m volume; display only, not a rule
  input);
- the prior-day and prior-week TPO VAH / POC / VAL in force on that bar's UTC day.

The TPO values come from the rule code itself on the same candles. Use the readout to check
any value against another charting tool.

**Positions.** One column per variant. The big number is the R **if the position were closed
now** (net of costs, including the half already closed at TP1). The rail shows stop (−1 R),
entry (0) and targets, and a dot at the current price.

**Trades.** All trades, newest first; filter by variant, symbol and result. *Exit* tells how
the trade ended (stop, TP1 + trail, TP1 + TP2, time stop, …). LATE = detected after engine
downtime from backfilled data (counts like any other trade). Tap a trade for its chart with
every rule element (POI band, amber squares = touch and confirmation candle, entry arrow,
exits x1 / x2, stop and targets) and the **"Why it was taken"** list: each rule with the
values it saw at the decision time. The PNG link is the detailed research chart of that one
trade (Telegram gets a phone-sized chart per setup, see below).

**Performance.** One tile per variant: cumulative net R, closed trades (+ open), win rate,
expectancy per trade, max drawdown, 90 % CI (from 10 closed trades on), and the progress bar
toward 30 (no rule changes before it: FROZEN) and 50 closed trades (decision rule). The status
badge reads FROZEN n/30, REVIEW OK (30–49), RULE MET or RULE NOT MET (≥ 50). The CI only
turns green / red once it is binding (≥ 50). *Paper vs backtest* compares each variant with its
A+B in-sample backtest (`configs/default.yaml` `paper.backtest`); remember all four were
negative in the backtest. The weekly table groups closed trades by ISO entry week.

**Porównanie.** The Profesor call journal (calls typed in with `flowlevels calls add` or
`flowlevels calls import FILE.csv`; nothing is scraped) against every variant: match rate per
variant, the calls with matched / unmatched per variant, the matched pairs with both outcomes
(his: replayed on 1m candles, gross; ours: net R) and our signals without a call. A call matches
a signal if symbol and side agree, our entry is within ±6 h of the call, and our entry or sweep
extreme lies in his zone ± 0.25 × ATR(1h) (`iteration8.match_*`).

**Telegram.** The texts are in Polish and contain no internal codes.
- **Entry: one message per setup.** All variants that enter on the same symbol, bar and side
  are in one message, with:
  - the side and pair;
  - the setup (zone or level + trigger);
  - the trend (4H and D1 EMA50 with arrows);
  - the entry price;
  - the TP1 price, once ("TP1: 69.96 (wszystkie)") or per variant if they differ;
  - a `<pre>` table with a header row (`SL  ryz.  TP1  reszta`) and one row per variant of
    about 28 characters: stop price, risk in % of the entry, TP1 in R, and the TP2 price or
    "trail".
- **Exits: one message per symbol and 30m bar,** one line per event:
  - ✅ TP1, 🎯 TP2, 🔁 trailing, ❌ SL, ⏱ czas (time stop);
  - the header holds the pair and side; each line has the variant and the R of that leg
    (gross);
  - "½ poz." marks a half-position leg;
  - when the event closes the trade, an extra line gives "wynik transakcji" = the trade's net R
    after costs.
- **Chart:** both kinds come with a 1080 × 1080 chart:
  - the last ~48 h of 30m candles, ending at the message's bar;
  - zoomed to the candles, POI zone, entry, stops and targets;
  - an EMA outside that range is an edge label with ↑ / ↓ and its value;
  - labels on the right (the "cena" pill = last price).
- **Times** in messages and charts are Europe/Warsaw (`paper.display_timezone`); the database,
  logs and the dashboard stay UTC.
- **Weekly summary (Sunday 20:00):** a table per variant: N closed, trafność (win rate), wynik
  (mean R per trade), suma R, max DD. Also this week's R per variant, plus an equity chart of
  all variants, and one line each with the match rate of variants e and f against the logged
  Profesor calls.
- **Preview:** `flowlevels telegram-preview` sends a sample of each, marked 🧪 PODGLĄD. While
  the position is still open, its exit is hypothetical.

**Health.** Engine heartbeat, uptime, commit and config hash, Telegram on / off; disk use
(alert at 70 %); notification queue (sent / pending / failed); per-symbol feed lag and the time
one full recomputation took; the rule version of every ledger; recent events (warnings,
divergence alerts, restarts).

**Health → Independent cross-check.** A second implementation, separate from the strategy
code, recomputes these from the stored 1m candles:
- the OHLC bars of every timeframe;
- every 4H / daily EMA50 point;
- the current prior-day / week TPO levels;
- the last 14 days of TPO levels the readout shows;
- the H1/M30 demand/supply zones (D-051): **Zones now** compares the zones the engine marks as
  active POIs (fresh or testing) with the reference; **Zone history** compares, zone by zone,
  the life cycle of every zone created in the last `paper.zone_history_days` (7) days:
  creation, bounds, first test, break, expiry and state;
- the bias.

It compares them with what the engine computed and the dashboard draws. It also compares the
newest 60 stored candles per symbol with Binance REST.

- Green check = identical within a relative tolerance of 1e-9. In practice the differences
  are about 1e-15, float rounding only.
- Red cross = a mismatch. Hover the cell for details, or read the FAIL lines.
- "–" = nothing to compare yet.

It runs every 15 minutes and on "Run now". A pass → fail change sends a Telegram alert, and a
"passes again" message follows when it recovers. The same check runs from the shell:
`.venv/bin/flowlevels verify` (exit code 0 = pass, 1 = mismatch; `--json` prints every number).
Neither of them writes the ledger.

**Zones (Chart page and `flowlevels zones`).** A zone is an active POI from its creation until
its first test (the first 15m bar that reaches its near edge) or the end of its 168 h life:
the rules use the first test only. The toggle **"pokaż zużyte strefy"** on the Chart page
draws the zones of the last 7 days that are no longer active, faded with a dashed near edge,
from creation to their last status change, and lists them in a side card. Hover or tap a zone
for its state and the reason:
- **przetestowana** (tested): the first test, with its time;
- **unieważniona (przebita)** (invalidated, broken): a closed 30m bar closed beyond the far
  edge. This is information only; no rule uses it;
- **unieważniona (wygasła)** (invalidated, expired): the 168 h life is over.
Shell: `.venv/bin/flowlevels zones [--symbols BTCUSDT BNBUSDT] [--days 7]` prints the same
list (UTC) and checks it against the independent reference (exit 1 on a mismatch).
