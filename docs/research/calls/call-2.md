# Call #2 — BTCUSDT short 2026-12-02 12:22 UTC

Zone 60,075.0 – 60,160.0; entry 60075.0, SL 60150.0, TP 59575.0. Note: POI w VAH sesji (b-profil), sweep lokalnego high, CVD bearish div 1m, TS 1m, TP1 SSL, potem BE

All features are computed from 1m candles **before** the call time (no lookahead); the variant diagnostics and the outcome replay use later candles and are labelled.

## Context at the call

- Session `off`; 142 min after the London-open end (10:00 UTC), -68 min after the NY open (13:30 UTC); ATR(1h) 453.3.
- Bias: daily b1 -1 (close 59,668.0 vs EMA50 69,376.8), 4H b1 -1 (close 60,008.0 vs EMA50 60,340.7); daily with the call: True, 4H counter-move: False.
- 1H dealing range 59,475.1 – 60,732.7; entry at 48% → discount.
- Session profile from 2026-12-01 13:30: VAH 60,640.0, POC 59,735.0, VAL 59,570.0; range 59,475.1 – 61,294.5; POC at 14% of the range → shape b (g's halves rule: b); last close above POC.

## POIs within ± 0.5 × ATR(1h) of the entry

Zones invalidated (close beyond the far edge) before the call and left out: 22.

| kind | side | level / zone | known from | fresh | first touch |
|---|---|---|---|---|---|
| zone_30m | supply | 60,264.0 – 60,373.0 | 2026-12-01 23:30 | False | 2026-12-02 04:35 |
| zone_30m | supply | 60,156.8 – 60,732.7 | 2026-12-02 09:30 | True | – |
| zone_30m | supply | 60,064.6 – 60,359.2 | 2026-12-02 10:00 | False | 2026-12-02 11:57 |
| zone_30m | supply | 59,816.2 – 60,064.7 | 2026-12-02 10:30 | False | 2026-12-02 11:04 |
| zone_1h | supply | 60,064.6 – 60,732.7 | 2026-12-02 11:00 | False | 2026-12-02 11:57 |
| pd_val |  | 60,190.0 | 2026-12-02 00:00 | False | 2026-12-02 04:23 |
| pw_poc |  | 59,935.0 | 2026-11-30 00:00 | False | 2026-11-30 00:01 |
| pd_ny_lo |  | 60,111.8 | 2026-12-01 20:00 | False | 2026-12-01 22:37 |
| asia_hi |  | 60,264.8 | 2026-12-02 07:00 | False | 2026-12-02 08:00 |

## Sweep, orderflow, structure (30 min before the call)

| tf | swing | swing time | sweep | extreme | size bps |
|---|---|---|---|---|---|
| 1m | 60,046.2 | 2026-12-02 12:07 | 2026-12-02 12:12 | 60,138.2 | 15.3 |
| 5m | 60,083.2 | 2026-12-02 11:55 | 2026-12-02 12:17 | 60,138.2 | 9.2 |
| 15m | – | – | none | – | – |

CVD at the sweep vs the swing (Binance perp): 1m Δ +101.9 → divergence False; 5m Δ +128.0 → divergence False. Absorption bar: 2026-12-02 12:19.

Structure shift after the sweep (first close beyond the leg's swing, before the call): 1m 59,990.5 → none; 5m 59,990.5 → none; 15m None → none

Deltas before the call (base asset; minutes present):

| venue | 15m | 30m | 60m |
|---|---|---|---|
| binance_perp | +88.0 (15) | +2.4 (30) | +728.9 (60) |
| bybit_perp | +23.1 (15) | -55.7 (30) | +44.0 (60) |
| okx_perp | -196.8 (15) | -289.5 (30) | -148.8 (60) |
| perp_sum | -85.8 (15) | -342.8 (30) | +624.1 (60) |
| coinbase_spot | +43.2 (15) | +52.5 (30) | +116.3 (60) |
| bitfinex_spot | +0.1 (15) | +0.3 (30) | +2.4 (60) |

Risk: stop 12.5 bps = 0.17 × ATR(1h); target 6.67 R; round-trip cost taker/taker 1.068 R, maker/taker 0.694 R, maker/maker 0.320 R.

## His zone vs ours (at the call, candles before it)

**pokrycie 100% · strefa 30m + strefa 1H + low NY (wczoraj)** — our same-side zones cover 100% of his zone; counterpart (zone ≥ 30 % or level inside): True.

| type | covered | best of ours | overlap | distance ATR | fresh |
|---|---|---|---|---|---|
| H1/M30 | True | strefa 30m | 100% | – | False |
| HTF 4H/D | False | strefa 4H | 0% | 1.04 | False |
| sesja VAH/POC/VAL | False | POC sesji | 0% | 0.75 | None |
| pd/pw VAH/VAL/POC | False | pdVAL | 0% | 0.07 | False |
| nPOC | – | none within 3 ATR | – | – | – |
| sesje high/low | True | low NY (wczoraj) | 100% | – | False |

| ours | type | level / zone | known from | overlap | distance ATR | fresh | first touch |
|---|---|---|---|---|---|---|---|
| strefa 30m | H1/M30 | 60,064.6 – 60,359.2 | 2026-12-02 10:00 | 100% | – | False | 2026-12-02 11:57 |
| strefa 1H | H1/M30 | 60,064.6 – 60,732.7 | 2026-12-02 11:00 | 100% | – | False | 2026-12-02 11:57 |
| low NY (wczoraj) | sesje high/low | 60,111.8 | 2026-12-01 20:00 | 100% | – | False | 2026-12-01 22:37 |
| strefa 30m | H1/M30 | 60,156.8 – 60,732.7 | 2026-12-02 09:30 | 4% | – | True | – |
| strefa 30m | H1/M30 | 59,816.2 – 60,064.7 | 2026-12-02 10:30 | 0% | 0.02 | False | 2026-12-02 11:04 |
| pdVAL | pd/pw VAH/VAL/POC | 60,190.0 | 2026-12-02 00:00 | 0% | 0.07 | False | 2026-12-02 04:23 |
| strefa 30m | H1/M30 | 60,264.0 – 60,373.0 | 2026-12-01 23:30 | 0% | 0.23 | False | 2026-12-02 04:35 |
| high Azji | sesje high/low | 60,264.8 | 2026-12-02 07:00 | 0% | 0.23 | False | 2026-12-02 08:00 |
| pwPOC | pd/pw VAH/VAL/POC | 59,935.0 | 2026-11-30 00:00 | 0% | 0.31 | False | 2026-11-30 00:01 |
| strefa 1H | H1/M30 | 60,372.9 – 60,497.1 | 2026-12-02 00:00 | 0% | 0.47 | False | 2026-12-02 08:00 |
| low Londynu (wczoraj) | sesje high/low | 60,434.4 | 2026-12-01 12:00 | 0% | 0.61 | False | 2026-12-01 14:01 |
| pdPOC | pd/pw VAH/VAL/POC | 60,455.0 | 2026-12-02 00:00 | 0% | 0.65 | False | 2026-12-02 08:00 |
| strefa 30m | H1/M30 | 60,458.8 – 60,615.8 | 2026-12-01 22:00 | 0% | 0.66 | False | 2026-12-02 08:00 |
| strefa 1H | H1/M30 | 60,458.8 – 60,657.8 | 2026-12-01 23:00 | 0% | 0.66 | False | 2026-12-02 08:00 |
| POC sesji | sesja VAH/POC/VAL | 59,735.0 | przy callu | 0% | 0.75 | None | – |
| strefa 30m | H1/M30 | 60,630.6 – 60,854.4 | 2026-12-01 18:30 | 0% | 1.04 | False | 2026-12-01 18:36 |
| strefa 1H | H1/M30 | 60,630.1 – 60,861.1 | 2026-12-01 22:00 | 0% | 1.04 | False | 2026-12-02 08:01 |
| strefa 4H | HTF 4H/D | 60,630.1 – 61,108.7 | 2026-12-02 04:00 | 0% | 1.04 | False | 2026-12-02 08:01 |
| VAH sesji | sesja VAH/POC/VAL | 60,640.0 | przy callu | 0% | 1.06 | None | – |
| VAL sesji | sesja VAH/POC/VAL | 59,570.0 | przy callu | 0% | 1.11 | None | – |
| low Londynu | sesje high/low | 59,561.7 | 2026-12-02 12:00 | 0% | 1.13 | True | – |
| high Londynu | sesje high/low | 60,732.7 | 2026-12-02 12:00 | 0% | 1.26 | True | – |
| strefa 30m | H1/M30 | 60,736.7 – 60,861.1 | 2026-12-01 20:30 | 0% | 1.27 | True | – |
| high Azji (wczoraj) | sesje high/low | 60,742.4 | 2026-12-01 07:00 | 0% | 1.28 | False | 2026-12-01 08:02 |
| low Azji | sesje high/low | 59,475.1 | 2026-12-02 07:00 | 0% | 1.32 | True | – |
| strefa 30m | H1/M30 | 60,886.6 – 61,196.5 | 2026-12-01 14:30 | 0% | 1.6 | False | 2026-12-01 14:47 |
| low Azji (wczoraj) | sesje high/low | 59,233.6 | 2026-12-01 07:00 | 0% | 1.86 | True | – |
| pdVAH | pd/pw VAH/VAL/POC | 61,140.0 | 2026-12-02 00:00 | 0% | 2.16 | True | – |
| strefa 30m | H1/M30 | 61,188.9 – 61,389.9 | 2026-12-01 14:00 | 0% | 2.27 | False | 2026-12-01 14:48 |
| pwVAH | pd/pw VAH/VAL/POC | 61,240.0 | 2026-11-30 00:00 | 0% | 2.38 | False | 2026-12-01 09:33 |
| high NY (wczoraj) | sesje high/low | 61,294.5 | 2026-12-01 20:00 | 0% | 2.5 | True | – |
| strefa 30m | H1/M30 | 61,394.4 – 61,494.9 | 2026-11-27 15:30 | 0% | 2.72 | False | 2026-12-01 11:05 |
| strefa 1H | H1/M30 | 61,434.2 – 61,607.6 | 2026-11-27 16:00 | 0% | 2.81 | False | 2026-12-01 11:05 |
| high Londynu (wczoraj) | sesje high/low | 61,479.0 | 2026-12-01 12:00 | 0% | 2.91 | True | – |
| pwVAL | pd/pw VAH/VAL/POC | 58,730.0 | 2026-11-30 00:00 | 0% | 2.97 | False | 2026-11-30 14:53 |

## Zone reuse: touch history (1m candles before the call)

A touch = 1m candles meeting the zone with gaps under 15 min; depth from the near edge as a share of the zone's width (> 100 % = a wick beyond the far edge); closes beyond = 1m closes beyond the far edge (the zone's own-timeframe close beyond it would have invalidated it).

- His zone, last 7 days: 11-25 18:17–18:17 (1 min, depth 16%); 11-25 19:16–19:55 (23 min, depth 366%, 10 closes beyond); 11-25 20:17–20:17 (1 min, depth 29%); 11-25 20:48–21:00 (8 min, depth 363%, 10 closes beyond); 11-25 22:00–23:31 (54 min, depth 276%, 40 closes beyond); 11-26 15:04–15:17 (8 min, depth 370%, 10 closes beyond); 11-27 14:39–14:46 (6 min, depth 380%, 2 closes beyond); 11-27 15:36–16:09 (17 min, depth 176%); 11-27 16:25–16:55 (12 min, depth 544%, 18 closes beyond); 11-28 01:10–02:33 (56 min, depth 198%, 37 closes beyond); 11-29 13:30–13:30 (1 min, depth 16%); 11-29 14:41–14:43 (3 min, depth 108%); 11-29 16:37–16:37 (1 min, depth 14%); 11-29 16:53–17:15 (16 min, depth 148%, 1 closes beyond); 11-29 18:11–18:14 (4 min, depth 131%, 1 closes beyond); 11-29 20:20–20:20 (1 min, depth 236%, 1 closes beyond); 11-29 21:00–21:00 (1 min, depth 163%); 11-30 00:08–01:27 (38 min, depth 428%, 15 closes beyond); 11-30 01:49–01:51 (3 min, depth 78%); 11-30 02:29–02:31 (3 min, depth 175%, 1 closes beyond); 11-30 05:30–06:00 (31 min, depth 196%); 11-30 06:22–07:00 (19 min, depth 121%); 12-01 02:19–02:25 (6 min, depth 447%, 5 closes beyond); 12-01 02:55–02:59 (5 min, depth 154%, 1 closes beyond); 12-01 14:37–14:38 (2 min, depth 326%, 2 closes beyond); 12-01 22:36–22:37 (2 min, depth 168%); 12-02 02:43–02:43 (1 min, depth 19%); 12-02 04:20–05:33 (62 min, depth 223%, 10 closes beyond); 12-02 07:53–08:00 (8 min, depth 486%, 1 closes beyond); 12-02 08:51–08:58 (5 min, depth 106%); 12-02 11:57–11:57 (1 min, depth 10%); 12-02 12:17–12:21 (5 min, depth 74%, at the call).
- strefa 30m 60,064.6 – 60,359.2 (known from 2026-12-02 10:00, overlap 100%): 0 touch(es) before the call — 12-02 11:57–12:21 (7 min, depth 25%, at the call).
- strefa 1H 60,064.6 – 60,732.7 (known from 2026-12-02 11:00, overlap 100%): 0 touch(es) before the call — 12-02 11:57–12:21 (7 min, depth 11%, at the call).
- strefa 30m 60,156.8 – 60,732.7 (known from 2026-12-02 09:30, overlap 4%): 0 touch(es) before the call — none.

## Binance perp CVD as he sees it (method × unit × anchor)

His reading: cvd bearish div 1m. Aggressor and TV 1m: Binance perp 1m klines with taker-buy volume from 2026-12-01 13:30; TV 1s: 1s bars from aggTrades 2026-12-02 11:36 → 2026-12-02 13:06 (5,299 s), TV 1m outside that window; USDT on 1m klines = base × typical price. Swing minute 2026-12-02 12:07, sweep minute 2026-12-02 12:21. Chart: [charts/call-2-cvd.png](charts/call-2-cvd.png).

| method | unit | anchor | CVD swing → sweep | divergence | move after (min) | czerwone / zielone | agrees |
|---|---|---|---|---|---|---|---|
| agresor | BTC | 00:00 UTC | -331.1 → -229.2 | ✗ | – (0) | – | ✗ |
| agresor | BTC | 20:00 UTC | -1,221.4 → -1,119.5 | ✗ | – (0) | – | ✗ |
| agresor | BTC | 13:30 UTC | -3,212.7 → -3,110.9 | ✗ | – (0) | – | ✗ |
| agresor | BTC | okno 6h | -811.7 → -709.8 | ✗ | – (0) | – | ✗ |
| TV 1m | BTC | 00:00 UTC | +5,366.3 → +5,448.8 | ✗ | – (0) | – | ✗ |
| TV 1m | BTC | 20:00 UTC | -2,297.0 → -2,214.5 | ✗ | – (0) | – | ✗ |
| TV 1m | BTC | 13:30 UTC | -2,157.0 → -2,074.5 | ✗ | – (0) | – | ✗ |
| TV 1m | BTC | okno 6h | +4,518.4 → +4,600.9 | ✗ | – (0) | – | ✗ |
| agresor | USDT | 00:00 UTC | -18,869,405.1 → -12,743,326.9 | ✗ | – (0) | – | ✗ |
| agresor | USDT | 20:00 UTC | -71,674,838.6 → -65,548,760.4 | ✗ | – (0) | – | ✗ |
| agresor | USDT | 13:30 UTC | -192,044,173.8 → -185,918,095.6 | ✗ | – (0) | – | ✗ |
| agresor | USDT | okno 6h | -48,147,021.9 → -42,020,943.7 | ✗ | – (0) | – | ✗ |
| TV 1m | USDT | 00:00 UTC | +323,736,112.9 → +328,692,287.0 | ✗ | – (0) | – | ✗ |
| TV 1m | USDT | 20:00 UTC | -136,536,304.5 → -131,580,130.5 | ✗ | – (0) | – | ✗ |
| TV 1m | USDT | 13:30 UTC | -125,501,615.9 → -120,545,441.8 | ✗ | – (0) | – | ✗ |
| TV 1m | USDT | okno 6h | +272,622,482.6 → +277,578,656.7 | ✗ | – (0) | – | ✗ |
| TV 1s | BTC | 00:00 UTC | +4,555.1 → +4,705.6 | ✗ | – (0) | – | ✗ |
| TV 1s | BTC | 20:00 UTC | -3,108.2 → -2,957.7 | ✗ | – (0) | – | ✗ |
| TV 1s | BTC | 13:30 UTC | -2,968.2 → -2,817.7 | ✗ | – (0) | – | ✗ |
| TV 1s | BTC | okno 6h | +3,707.2 → +3,857.7 | ✗ | – (0) | – | ✗ |
| TV 1s | USDT | 00:00 UTC | +275,108,876.0 → +284,156,462.5 | ✗ | – (0) | – | ✗ |
| TV 1s | USDT | 20:00 UTC | -185,163,541.5 → -176,115,955.0 | ✗ | – (0) | – | ✗ |
| TV 1s | USDT | 13:30 UTC | -174,128,852.8 → -165,081,266.3 | ✗ | – (0) | – | ✗ |
| TV 1s | USDT | okno 6h | +223,995,245.7 → +233,042,832.2 | ✗ | – (0) | – | ✗ |

## Session profile under different anchors (Binance perp 1m, to the call)

His drawn VAH: 60110 (± 20). Distances to his zone in ATR(1h), 0 = inside.

| anchor | from | VAH | POC | VAL | VAH − his VAH | in ATR | within ± | VAH / POC / VAL to his zone ATR |
|---|---|---|---|---|---|---|---|---|
| 20:00 UTC | 2026-12-01 20:00 | 60,120.0 | 59,735.0 | 59,570.0 | +10.0 | 0.02 | ✓ | 0.0 / 0.75 / 1.11 |
| 00:00 UTC | 2026-12-02 00:00 | 60,060.0 | 59,735.0 | 59,590.0 | -50.0 | -0.11 | ✗ | 0.03 / 0.75 / 1.07 |
| 13:30 UTC | 2026-12-01 13:30 | 60,640.0 | 59,735.0 | 59,570.0 | +530.0 | 1.17 | ✗ | 1.06 / 0.75 / 1.11 |
| 22:00 UTC | 2026-12-01 22:00 | 60,040.0 | 59,735.0 | 59,570.0 | -70.0 | -0.15 | ✗ | 0.08 / 0.75 / 1.11 |
| 24h kroczące | 2026-12-01 12:22 | 60,680.0 | 59,735.0 | 59,570.0 | +570.0 | 1.26 | ✗ | 1.15 / 0.75 / 1.11 |

## Volume bubbles around the call (Binance + Bybit perp, 1m, 2026-12-02 11:22 – 2026-12-02 12:52 UTC)

Bubble = 1m bar x 25.0 price bucket with taker volume ≥ the day's threshold (top 0.5 % of the previous 7 days; 2026-12-02: 460.9). Rows at or after the call time are outcome (later candles).


No bubble in the window.

## CVD at the sweep by source and method (secondary reference)

His reading (note): cvd bearish div 1m → divergence True, red / green after the sweep None.
Entry sweep: **third** within 60 min, 19 min after the previous (pushes beyond the swept level in 60 min: 3, starting 11:50, 11:53, 12:12; the swept swing was made by a sweep of 60,006.2 at 2026-12-02 11:49).

Swing minute 2026-12-02 12:07, sweep minute 2026-12-02 12:21; CVD from the session anchor 2026-12-01 13:30. TV method sub-bars: Binance spot 1s, others 1m (Bybit / OKX: the Binance perp candle's direction; Coinbase: the Binance spot candle's).

| source | method | CVD swing → sweep | leg Δ | divergence | Δ 5 min after (min) | red / green | agrees |
|---|---|---|---|---|---|---|---|
| Binance spot | aggressor | +1,485.1 → +1,539.1 | +53.9 | False | – (0) | None | False |
| Binance perp | aggressor | -3,212.7 → -3,110.9 | +101.9 | False | – (0) | None | False |
| Bybit perp | aggressor | -23.0 → -6.2 | +16.8 | False | – (0) | None | False |
| OKX perp | aggressor | – → – | -201.3 | True | – (0) | None | True |
| Coinbase spot | aggressor | – → – | +42.7 | False | – (0) | None | False |
| Binance spot | tv | +770.2 → +815.4 | +45.3 | False | – (0) | None | False |
| Binance perp | tv | -2,157.0 → -2,074.5 | +82.5 | False | – (0) | None | False |
| Bybit perp | tv | -1,399.0 → -1,319.5 | +79.6 | False | – (0) | None | False |
| OKX perp | tv | – → – | +7.2 | False | – (0) | None | False |
| Coinbase spot | tv | – → – | +25.2 | False | – (0) | None | False |
| perp suma | aggressor | – → – | -82.6 | True | – (0) | None | True |
| perp suma | tv | – → – | +169.2 | False | – (0) | None | False |

## Variant rules around the call (diagnostics, later candles)

- **e** (15m bars): 11:30 blocked by sfp; 11:45 blocked by premium; 12:00 blocked by premium; 12:15 blocked by sfp; 12:30 blocked by poi
- **f** (15m bars): 11:30 blocked by sfp; 11:45 blocked by premium; 12:00 blocked by premium; 12:15 no confirmation; 12:30 filter_range_edge
- **g** (1m sweeps): 11:23 swing 59,823.8 → blocked by inside_poi; 11:29 swing 59,843.5 → blocked by inside_poi; 11:41 swing 59,844.6 → blocked by inside_poi; 11:57 swing 60,062.6 → taken; 12:12 swing 60,046.2 → blocked by shift; 12:17 swing 60,083.2 → blocked by divergence

## Outcome replay (after the call; not a feature)

status target, fill 2026-12-02 12:23, mae_r 0.559, tp_r 6.667, tp_hit True, be_touch_after_1r True, minutes_to_tp 104

