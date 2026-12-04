# Call #5 — BTCUSDT long 2026-12-04 11:30 UTC

Zone 50,950.0 – 51,100.0; entry 51020.0, SL 50850.0, TP 53250.0. Note: jego slowa: reclaim VAL; 80% na VAH; z lewej liq nr 2 (~52630 rowne szczyty); liq nr 3 jako magnes (~53500). Sweep pod VAL do ~50100, TP1 ~51950. Profil: VAH~53250 POC~53000 VAL~51000. Wykres w czasie PL (?)

All features are computed from 1m candles **before** the call time (no lookahead); the variant diagnostics and the outcome replay use later candles and are labelled.

## Context at the call

- Session `london`; 90 min after the London-open end (10:00 UTC), -120 min after the NY open (13:30 UTC); ATR(1h) 1,174.5.
- Bias: daily b1 -1 (close 52,825.0 vs EMA50 68,335.3), 4H b1 -1 (close 50,589.7 vs EMA50 58,384.7); daily with the call: False, 4H counter-move: True.
- 1H dealing range 51,134.4 – 52,662.8; entry at -8% → discount.
- Session profile from 2026-12-03 13:30: VAH 53,560.0, POC 51,715.0, VAL 50,950.0; range 50,078.3 – 55,029.4; POC at 33% of the range → shape b (g's halves rule: b); last close below POC.

## POIs within ± 0.5 × ATR(1h) of the entry

Zones invalidated (close beyond the far edge) before the call and left out: 1.

| kind | side | level / zone | known from | fresh | first touch |
|---|---|---|---|---|---|
| zone_30m | demand | 50,381.3 – 50,855.5 | 2026-12-04 11:00 | True | – |
| pd_val |  | 51,260.0 | 2026-12-04 00:00 | False | 2026-12-04 06:56 |
| pd_ny_lo |  | 51,184.6 | 2026-12-03 20:00 | False | 2026-12-03 20:06 |
| asia_lo |  | 51,240.6 | 2026-12-04 07:00 | False | 2026-12-04 07:00 |

## Sweep, orderflow, structure (30 min before the call)

| tf | swing | swing time | sweep | extreme | size bps |
|---|---|---|---|---|---|
| 1m | 51,175.0 | 2026-12-04 11:20 | 2026-12-04 11:26 | 50,937.2 | 46.5 |
| 5m | 51,108.5 | 2026-12-04 10:50 | 2026-12-04 11:05 | 50,937.2 | 33.5 |
| 15m | – | – | none | – | – |

CVD at the sweep vs the swing (Binance perp): 1m Δ -453.9 → divergence False; 5m Δ -474.5 → divergence False. Absorption bar: 2026-12-04 11:30.

Structure shift after the sweep (first close beyond the leg's swing, before the call): 1m 51,419.1 → none; 5m None → none; 15m None → none

Deltas before the call (base asset; minutes present):

| venue | 15m | 30m | 60m |
|---|---|---|---|
| binance_perp | -466.7 (15) | -508.0 (30) | -1,178.6 (60) |
| bybit_perp | -86.1 (15) | -201.7 (30) | -361.9 (60) |
| okx_perp | -396.6 (15) | -274.8 (30) | -578.2 (60) |
| perp_sum | -949.4 (15) | -984.5 (30) | -2,118.6 (60) |
| coinbase_spot | +8.1 (15) | +19.7 (30) | +59.4 (60) |
| bitfinex_spot | +68.6 (15) | +78.6 (30) | +72.2 (60) |

Risk: stop 33.3 bps = 0.14 × ATR(1h); target 13.12 R; round-trip cost taker/taker 0.418 R, maker/taker 0.269 R, maker/maker 0.120 R.

## His zone vs ours (at the call, candles before it)

**poziom w strefie · VAL sesji** — our same-side zones cover 0% of his zone; counterpart (zone ≥ 30 % or level inside): True.

| type | covered | best of ours | overlap | distance ATR | fresh |
|---|---|---|---|---|---|
| H1/M30 | False | strefa 30m | 0% | 0.08 | True |
| HTF 4H/D | – | none within 3 ATR | – | – | – |
| sesja VAH/POC/VAL | True | VAL sesji | 100% | – | None |
| pd/pw VAH/VAL/POC | False | pdVAL | 0% | 0.14 | False |
| nPOC | – | none within 3 ATR | – | – | – |
| sesje high/low | False | low NY (wczoraj) | 0% | 0.07 | False |

| ours | type | level / zone | known from | overlap | distance ATR | fresh | first touch |
|---|---|---|---|---|---|---|---|
| VAL sesji | sesja VAH/POC/VAL | 50,950.0 | przy callu | 100% | – | None | – |
| low NY (wczoraj) | sesje high/low | 51,184.6 | 2026-12-03 20:00 | 0% | 0.07 | False | 2026-12-03 20:06 |
| strefa 30m | H1/M30 | 50,381.3 – 50,855.5 | 2026-12-04 11:00 | 0% | 0.08 | True | – |
| low Azji | sesje high/low | 51,240.6 | 2026-12-04 07:00 | 0% | 0.12 | False | 2026-12-04 07:01 |
| pdVAL | pd/pw VAH/VAL/POC | 51,260.0 | 2026-12-04 00:00 | 0% | 0.14 | False | 2026-12-04 06:56 |
| POC sesji | sesja VAH/POC/VAL | 51,715.0 | przy callu | 0% | 0.52 | None | – |
| high Londynu | sesje high/low | 51,881.6 | rozwijający się | 0% | 0.67 | None | – |
| low Londynu | sesje high/low | 50,078.3 | rozwijający się | 0% | 0.74 | None | – |
| low Londynu (wczoraj) | sesje high/low | 52,058.1 | 2026-12-03 12:00 | 0% | 0.82 | False | 2026-12-03 12:08 |
| pdPOC | pd/pw VAH/VAL/POC | 52,845.0 | 2026-12-04 00:00 | 0% | 1.49 | False | 2026-12-04 00:02 |
| VAH sesji | sesja VAH/POC/VAL | 53,560.0 | przy callu | 0% | 2.09 | None | – |
| high Azji | sesje high/low | 53,615.3 | 2026-12-04 07:00 | 0% | 2.14 | True | – |
| pdVAH | pd/pw VAH/VAL/POC | 54,570.0 | 2026-12-04 00:00 | 0% | 2.95 | True | – |

## Zone reuse: touch history (1m candles before the call)

A touch = 1m candles meeting the zone with gaps under 15 min; depth from the near edge as a share of the zone's width (> 100 % = a wick beyond the far edge); closes beyond = 1m closes beyond the far edge (the zone's own-timeframe close beyond it would have invalidated it).

- His zone, last 7 days: 12-03 12:14–12:16 (3 min, depth 100%); 12-03 12:49–12:56 (6 min, depth 187%); 12-04 07:03–07:23 (12 min, depth 94%); 12-04 07:43–07:49 (7 min, depth 179%, 1 closes beyond); 12-04 08:33–08:39 (5 min, depth 307%, 2 closes beyond); 12-04 08:55–09:41 (40 min, depth 254%, 16 closes beyond); 12-04 10:20–10:21 (2 min, depth 323%); 12-04 11:05–11:05 (1 min, depth 19%); 12-04 11:26–11:29 (4 min, depth 109%, at the call).
- No zone of ours overlaps his zone.

## Binance perp CVD as he sees it (method × unit × anchor)

His reading: none written. Aggressor and TV 1m: Binance perp 1m klines with taker-buy volume from 2026-12-03 13:30; TV 1s: 1s bars from aggTrades 2026-12-04 10:44 → 2026-12-04 12:14 (0 s), TV 1m outside that window; USDT on 1m klines = base × typical price; 1s fetch over 10 min: TV 1s skipped. Swing minute 2026-12-04 11:20, sweep minute 2026-12-04 11:29. Chart: [charts/call-5-cvd.png](charts/call-5-cvd.png).

| method | unit | anchor | CVD swing → sweep | divergence | move after (min) | czerwone / zielone | agrees |
|---|---|---|---|---|---|---|---|
| agresor | BTC | 00:00 UTC | -5,887.1 → -6,341.0 | ✗ | – (0) | – | – |
| agresor | BTC | 20:00 UTC | -7,806.5 → -8,260.3 | ✗ | – (0) | – | – |
| agresor | BTC | 13:30 UTC | -16,344.0 → -16,797.9 | ✗ | – (0) | – | – |
| agresor | BTC | okno 6h | -1,433.9 → -1,887.8 | ✗ | – (0) | – | – |
| TV 1m | BTC | 00:00 UTC | -22,316.1 → -22,533.9 | ✗ | – (0) | – | – |
| TV 1m | BTC | 20:00 UTC | -17,596.0 → -17,813.9 | ✗ | – (0) | – | – |
| TV 1m | BTC | 13:30 UTC | -29,002.0 → -29,219.8 | ✗ | – (0) | – | – |
| TV 1m | BTC | okno 6h | -11,607.7 → -11,825.6 | ✗ | – (0) | – | – |
| agresor | USDT | 00:00 UTC | -305,439,445.6 → -328,601,132.8 | ✗ | – (0) | – | – |
| agresor | USDT | 20:00 UTC | -407,342,681.7 → -430,504,368.9 | ✗ | – (0) | – | – |
| agresor | USDT | 13:30 UTC | -855,715,126.5 → -878,876,813.7 | ✗ | – (0) | – | – |
| agresor | USDT | okno 6h | -74,053,044.4 → -97,214,731.6 | ✗ | – (0) | – | – |
| TV 1m | USDT | 00:00 UTC | -1,144,792,722.5 → -1,155,746,025.1 | ✗ | – (0) | – | – |
| TV 1m | USDT | 20:00 UTC | -895,783,245.2 → -906,736,547.8 | ✗ | – (0) | – | – |
| TV 1m | USDT | 13:30 UTC | -1,497,382,067.8 → -1,508,335,370.4 | ✗ | – (0) | – | – |
| TV 1m | USDT | okno 6h | -585,467,406.6 → -596,420,709.2 | ✗ | – (0) | – | – |

## Session profile under different anchors (Binance perp 1m, to the call)

His drawn VAH: not recorded. Distances to his zone in ATR(1h), 0 = inside.

| anchor | from | VAH | POC | VAL | VAH − his VAH | in ATR | within ± | VAH / POC / VAL to his zone ATR |
|---|---|---|---|---|---|---|---|---|
| 20:00 UTC | 2026-12-03 20:00 | 53,180.0 | 51,455.0 | 50,670.0 | – | – | – | 1.77 / 0.3 / 0.24 |
| 00:00 UTC | 2026-12-04 00:00 | 52,630.0 | 51,445.0 | 50,700.0 | – | – | – | 1.3 / 0.29 / 0.21 |
| 13:30 UTC | 2026-12-03 13:30 | 53,560.0 | 51,715.0 | 50,950.0 | – | – | – | 2.09 / 0.52 / 0.0 |
| 22:00 UTC | 2026-12-03 22:00 | 52,630.0 | 51,445.0 | 50,500.0 | – | – | – | 1.3 / 0.29 / 0.38 |
| 24h kroczące | 2026-12-03 11:30 | 53,270.0 | 51,965.0 | 50,980.0 | – | – | – | 1.85 / 0.74 / 0.0 |

## Volume bubbles around the call (Binance + Bybit perp, 1m, 2026-12-04 10:30 – 2026-12-04 12:00 UTC)

Bubble = 1m bar x 25.0 price bucket with taker volume ≥ the day's threshold (top 0.5 % of the previous 7 days; 2026-12-04: 425.0). Rows at or after the call time are outcome (later candles).


No bubble in the window.

## CVD at the sweep by source and method (secondary reference)

His reading (note): none written → divergence None, red / green after the sweep None.
Entry sweep: **third** within 60 min, 24 min after the previous (pushes beyond the swept level in 60 min: 3, starting 10:54, 11:02, 11:26; the swept swing was made by a sweep of 51,331.2 at 2026-12-04 10:51).

Swing minute 2026-12-04 11:20, sweep minute 2026-12-04 11:29; CVD from the session anchor 2026-12-03 13:30. TV method sub-bars: Binance spot 1s, others 1m (Bybit / OKX: the Binance perp candle's direction; Coinbase: the Binance spot candle's).

| source | method | CVD swing → sweep | leg Δ | divergence | Δ 5 min after (min) | red / green | agrees |
|---|---|---|---|---|---|---|---|
| Binance spot | aggressor | +5,544.7 → +5,498.3 | -46.4 | False | – (0) | None | None |
| Binance perp | aggressor | -16,344.0 → -16,797.9 | -453.9 | False | – (0) | None | None |
| Bybit perp | aggressor | – → – | -62.8 | False | – (0) | None | None |
| OKX perp | aggressor | – → – | -326.2 | False | – (0) | None | None |
| Coinbase spot | aggressor | – → – | -10.0 | False | – (0) | None | None |
| Binance spot | tv | +150.0 → +127.6 | -22.4 | False | – (0) | None | None |
| Binance perp | tv | -29,002.0 → -29,219.8 | -217.9 | False | – (0) | None | None |
| Bybit perp | tv | – → – | -294.4 | False | – (0) | None | None |
| OKX perp | tv | – → – | -380.6 | False | – (0) | None | None |
| Coinbase spot | tv | – → – | -31.1 | False | – (0) | None | None |
| perp suma | aggressor | – → – | -842.9 | False | – (0) | None | None |
| perp suma | tv | – → – | -892.9 | False | – (0) | None | None |

## Variant rules around the call (diagnostics, later candles)

- **e** (15m bars): 10:30 blocked by bias; 10:45 blocked by bias; 11:00 blocked by bias; 11:15 blocked by bias; 11:30 blocked by bias
- **f** (15m bars): 10:30 blocked by bias; 10:45 blocked by bias; 11:00 blocked by bias; 11:15 blocked by bias; 11:30 blocked by bias
- **g** (1m sweeps): 10:35 swing 51,438.3 → blocked by bias; 10:51 swing 51,331.2 → blocked by bias; 11:05 swing 51,108.5 → blocked by bias; 11:26 swing 51,071.8 → blocked by bias

## Outcome replay (after the call; not a feature)

status open, fill 2026-12-04 11:31, mae_r 0.335, mfe_r 10.324, tp_hit False, be_touch_after_1r True

