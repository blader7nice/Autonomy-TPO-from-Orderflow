# HTF candles on the chart — "ICT HTF Candles" (fadi) and what we replicate (D-075)

Display only. Nothing here feeds a rule, a variant or a hash.

## Sources (read 2026-12-03)

- TradingView, "ICT HTF Candles (fadi)", protected source:
  <https://www.tradingview.com/script/CfqnRBHd-ICT-HTF-Candles-fadi/>
- TradingView, "ICT HTF Candles [Source Code] (fadi)", open source:
  <https://www.tradingview.com/script/0KTDWTdN-ICT-HTF-Candles-Source-Code-fadi/>
- TradingView, "ICT HTF Candles [Pro] (fadi)", invite-only (description only):
  <https://www.tradingview.com/script/CFob1nQO-ICT-HTF-Candles-Pro-fadi/>

These are the script pages' descriptions and release notes. The Pine source was not ported,
and nothing below is copied from it.

## Feature list of the indicator (from the descriptions and release notes)

| # | Feature | Notes on the page |
|---|---|---|
| 1 | Plot a chosen higher timeframe's candles to the **right of current price**, on the chart's own price scale | core |
| 2 | **Up to 6 HTF sets** side by side, spacing between sets, a **label above each set** (its timeframe) | update 2023-04-11 |
| 3 | **Number of candles** per set | core |
| 4 | **Padding** from the current candles, **space between candles**, **candle width** | core; offset fix 2024-11-05 |
| 5 | **Body / border / wick colours** (bull / bear) | wick colour fix 2023-12-18 |
| 6 | **Remaining time** label (countdown to the HTF close) | 2024-02-13; timer fixes 2024-10 / 11, 2025-02 |
| 7 | **Interval value** label per candle (open time; day of week for daily) | 2024-11-26, renamed 2025-02-18 |
| 8 | Label position above / below / both; aligned level or following each candle | 2024-11-26 |
| 9 | **Trace lines**: the HTF candles' OHLC lines extended back to their source bars on the chart, with optional price labels; anchored to the first or last set | core; anchor option 2024-02-13 |
| 10 | **Fair value gaps** and **volume imbalances** on the HTF candles (also on the developing candle) | core; developing 2024-02-13 |
| 11 | "Limit to next HTFs only" (show only the next few timeframes above the chart's) | 2024-02-13 |
| 12 | Custom **daily open**: midnight, 08:30 or 09:30 New York instead of the exchange day | 2024-11-26 |
| 13 | Timeframes that cannot be built from the chart timeframe are hidden | 2023-07-19 |
| 14 | (Pro, invite-only) not documented in detail; an ATR "possible range" was tried in the free version and rolled back for performance (2023-04) | — |

The pages do not mention **CRT marks** (candle range theory: sweep of the previous HTF
candle's high / low and a close back inside). We add them because the owner asked for them in
D-075. They are a common ICT companion to this indicator, not one of its features.

## What the dashboard does (D-075)

| Indicator feature | Ours | How |
|---|---|---|
| 1 HTF candles right of price on the same scale | **yes** | strip right of the newest bar; the view reserves its room (D-074 rule: drawn only if the chart candles keep ≥ 40 % of the pane and ≥ 160 px) |
| 2 several sets with a TF label | **yes, 2 sets** | fixed per chart TF: 1m → 15m + 4H, 5m → 1H + 4H, 15m / 30m / 1h → 4H + D, 4h → D + W; the TF label sits *under* each set with the countdown below it, and a thin divider separates the sets |
| 3 number of candles | **yes, fixed** | 4 per set (forming one included) on panes ≥ 1100 px, else 3 |
| 4 padding / spacing / width | **fixed** | ≥ 12 px bodies (14 px wide panes), pitch 22–30 px by pane width |
| 5 colours | **ours** | existing D-072 candle colours and the light candle border; the forming candle has a dashed accent outline |
| 6 remaining time | **yes** | "zamknięcie za 1h 23m" (short "za 1h 23m" when narrow), redrawn every 30 s against the server clock (browser clock corrected by the server skew the app already tracks; display only) |
| 7 open time per candle | **tooltip** | hover / tap a strip candle: TF, open time UTC, OHLC, "formująca" + countdown |
| 8 label placement options | no | one layout |
| 9 trace lines | **partly, as projection lines** | sub-toggle *linie HTF* (on by default when the strip is on): forming HTF open (dotted), previous HTF high / low (thin dashed) across the chart, small pills "4H open", "4H poprz. H", "4H poprz. L" (coinciding pills merge, D-072 pill rules) |
| 10 FVG / volume imbalance on the HTF | no | → BACKLOG (our zones already carry 4H / D imbalances) |
| 11 limit to next HTFs | implicit | the pairs above are the next two useful TFs |
| 12 custom daily open | no | UTC midnight days (the dashboard's day everywhere); weeks open Monday 00:00 UTC |
| 13 hide impossible TFs | yes | only TFs above the chart TF are paired |
| — CRT marks (not in the indicator) | **yes** | "CRT ▼ 4H" above the first closed chart bar that swept the previous HTF candle's high and closed back below it (inside the range), "CRT ▲" below for the low; once per HTF candle and side; against the **larger** TF of the pair only (on 1m the 15m range is swept every few candles); closed bars only, the forming bar never marks |

Shown only in *pełny* when the strip fits: the projection lines and CRT marks belong to the strip.
On a phone in portrait the strip does not fit (D-074 rule), so the lines and CRT marks are
hidden as well.

## No-lookahead notes

- A strip candle is built from the 1m candles in its period up to the chart's newest bar, so
  the forming candle is the same partial candle a trader saw at that moment.
- The previous-candle high / low that a CRT mark uses come from a closed HTF candle, and the
  mark sits on a closed chart bar.
- The countdown is display only: the HTF candle's close time (UTC-aligned) minus the server
  clock. No logic reads it.

Code: `web/overlays.py` (`htf_sets`, `htf_bars`, `htf_open`, `crt_marks`), `static/charts.js`
(`HtfInset`, `TextMarks`), `static/app.js` (`htfLines`). Tests: `tests/test_bubbles.py`
(`test_htf_sets_and_week_open`, `test_crt_mark_on_sweep_and_close_back_inside`) and
`tests/test_web_smoke.py` (`test_htf_strip_session_highs_lows_and_default_range`).
