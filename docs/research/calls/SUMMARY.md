# Profesor calls — annotator summary

One row per logged call; features at the call time from earlier candles only. Cards: `call-N.md` / `call-N.json`. Research tooling, not a rule set (D-068 was pre-registered before the annotator existed).

| # | time UTC | side | session | daily / 4H b1 | P/D | profile shape, price vs POC | POIs near (fresh) | sweep (tf, bps) | CVD div 1m / 5m | stop bps / ATR | target R | cost R t/t | e | f | g | outcome |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-01 11:10 | short | london | -1 / +0 | premium | b, above | 4 (1) | 1m 42.3 | False / False | 24 / 0.30 | 6.40 | 0.542 | blocked | blocked | blocked | target |
| 2 | 2026-12-02 12:22 | short | off | -1 / -1 | discount | b, above | 9 (1) | 1m 15.3 | False / False | 12 / 0.17 | 6.67 | 1.068 | blocked | filter_range_edge | taken | target |
| 3 | 2026-12-02 11:40 | short | london | -1 / -1 | premium | b, above | 9 (3) | 1m 9.6 | False / False | – | – | – | blocked | blocked | blocked | – |
| 4 | 2026-12-03 16:13 | short | ny | -1 / -1 | discount | b, above | 2 (2) | 1m 113.1 | False / True | 36 / 0.14 | 29.50 | 0.374 | blocked | blocked | blocked | not filled |
| 5 | 2026-12-04 11:30 | long | london | -1 / -1 | discount | b, below | 4 (1) | 1m 46.5 | False / False | 33 / 0.14 | 13.12 | 0.418 | blocked | blocked | blocked | open |

## His zones vs ours

Per type of ours: share of his zones (calls and plans) with a zone of that type overlapping ≥ 30 % of his zone, or a level of that type inside it (at his time, candles before it).

| type | covered | share |
|---|---|---|
| H1/M30 | 3 / 5 | 60% |
| HTF 4H/D | 0 / 5 | 0% |
| sesja VAH/POC/VAL | 1 / 5 | 20% |
| pd/pw VAH/VAL/POC | 0 / 5 | 0% |
| nPOC | 0 / 5 | 0% |
| sesje high/low | 2 / 5 | 40% |

| # | kind | time UTC | his zone | badge |
|---|---|---|---|---|
| 1 | entry | 2026-12-01 11:10 | 61,300.0 – 61,480.0 | pokrycie 48% · strefa 30m |
| 2 | entry | 2026-12-02 12:22 | 60,075.0 – 60,160.0 | pokrycie 100% · strefa 30m + strefa 1H + low NY (wczoraj) |
| 3 | plan | 2026-12-02 11:40 | 60,100.0 – 60,160.0 | pokrycie 100% · strefa 30m + strefa 1H + low NY (wczoraj) |
| 4 | entry | 2026-12-03 16:13 | 54,750.0 – 55,050.0 | brak odpowiednika |
| 5 | entry | 2026-12-04 11:30 | 50,950.0 – 51,100.0 | poziom w strefie · VAL sesji |

### Brak odpowiednika

- #4 2026-12-03 16:13 short 54,750.0 – 55,050.0: ![5m](charts/call-4-5m.png)

### Plans: did price come to his zone (48 h, outcome)

| # | time UTC | reached | after h | MFE ATR | MAE ATR | far edge broken | variants there |
|---|---|---|---|---|---|---|---|
| 3 | 2026-12-02 11:40 | True | 0.63 | 20.96 | 0.18 | 2026-12-02 16:50 | c, d |

## Zone reuse: prior touches of his zones

Our H1 / M30 and HTF zones overlapping his zone at his time, with every 1m visit since they formed (gaps under 15 min = one visit), and his zone's own visits in the 7 days before.

| # | kind | his zone | his zone's visits (7 d, before the call) | our overlapping zone | formed | touches before | visits (depth, closes beyond far edge) |
|---|---|---|---|---|---|---|---|
| 1 | entry | 61,300 – 61,480 | 7 | strefa 30m 61,394 – 61,495 (48%) | 2026-11-27 15:30 | 0 | 12-01 11:05–11:09 (5 min, depth 84%, at the call) |
| 1 | entry | 61,300 – 61,480 | 7 | strefa 1H 61,434 – 61,608 (25%) | 2026-11-27 16:00 | 0 | 12-01 11:05–11:09 (3 min, depth 26%, at the call) |
| 2 | entry | 60,075 – 60,160 | 31 | strefa 30m 60,065 – 60,359 (100%) | 2026-12-02 10:00 | 0 | 12-02 11:57–12:21 (7 min, depth 25%, at the call) |
| 2 | entry | 60,075 – 60,160 | 31 | strefa 1H 60,065 – 60,733 (100%) | 2026-12-02 11:00 | 0 | 12-02 11:57–12:21 (7 min, depth 11%, at the call) |
| 2 | entry | 60,075 – 60,160 | 31 | strefa 30m 60,157 – 60,733 (4%) | 2026-12-02 09:30 | 0 | none |
| 3 | plan | 60,100 – 60,160 | 25 | strefa 30m 60,065 – 60,359 (100%) | 2026-12-02 10:00 | 0 | none |
| 3 | plan | 60,100 – 60,160 | 25 | strefa 1H 60,065 – 60,733 (100%) | 2026-12-02 11:00 | 0 | none |
| 3 | plan | 60,100 – 60,160 | 25 | strefa 30m 60,157 – 60,733 (5%) | 2026-12-02 09:30 | 0 | none |
| 4 | entry | 54,750 – 55,050 | 1 | none | – | – | – |
| 5 | entry | 50,950 – 51,100 | 8 | none | – | – | – |

## Binance perp CVD: which method × unit × anchor agrees with his reading

His source is Binance perps. ✓ = every CVD condition he wrote holds in that combination (divergence at the sweep; "czerwone" = CVD lower 5 min after the sweep); ✗ = not; – = unknown (data, or no minute between the sweep and the call). Plans carry no reading.

| method | unit | anchor | #1 cvd czerwone | #2 cvd bearish div 1m | #4  | #5  | agrees |
|---|---|---|---|---|---|---|---|
| agresor | BTC | 00:00 UTC | ✓ | ✗ | – | – | **1/2** |
| agresor | BTC | 20:00 UTC | ✓ | ✗ | – | – | **1/2** |
| agresor | BTC | 13:30 UTC | ✓ | ✗ | – | – | **1/2** |
| agresor | BTC | okno 6h | ✓ | ✗ | – | – | **1/2** |
| agresor | USDT | 00:00 UTC | ✓ | ✗ | – | – | **1/2** |
| agresor | USDT | 20:00 UTC | ✓ | ✗ | – | – | **1/2** |
| agresor | USDT | 13:30 UTC | ✓ | ✗ | – | – | **1/2** |
| agresor | USDT | okno 6h | ✓ | ✗ | – | – | **1/2** |
| TV 1s | BTC | 00:00 UTC | ✓ | ✗ | – | – | **1/2** |
| TV 1s | BTC | 20:00 UTC | ✓ | ✗ | – | – | **1/2** |
| TV 1s | BTC | 13:30 UTC | ✓ | ✗ | – | – | **1/2** |
| TV 1s | BTC | okno 6h | ✓ | ✗ | – | – | **1/2** |
| TV 1s | USDT | 00:00 UTC | ✓ | ✗ | – | – | **1/2** |
| TV 1s | USDT | 20:00 UTC | ✓ | ✗ | – | – | **1/2** |
| TV 1s | USDT | 13:30 UTC | ✓ | ✗ | – | – | **1/2** |
| TV 1s | USDT | okno 6h | ✓ | ✗ | – | – | **1/2** |
| TV 1m | BTC | 00:00 UTC | ✗ | ✗ | – | – | 0/2 |
| TV 1m | BTC | 20:00 UTC | ✗ | ✗ | – | – | 0/2 |
| TV 1m | BTC | 13:30 UTC | ✗ | ✗ | – | – | 0/2 |
| TV 1m | BTC | okno 6h | ✗ | ✗ | – | – | 0/2 |
| TV 1m | USDT | 00:00 UTC | ✗ | ✗ | – | – | 0/2 |
| TV 1m | USDT | 20:00 UTC | ✗ | ✗ | – | – | 0/2 |
| TV 1m | USDT | 13:30 UTC | ✗ | ✗ | – | – | 0/2 |
| TV 1m | USDT | okno 6h | ✗ | ✗ | – | – | 0/2 |

Best: 16 combination(s) agree on 1 of 4 call(s); none on every call. Divergence and "czerwone" depend on the anchor only when a reset falls between the swing and the sweep (or in the 5 min after), so most rows of one method × unit agree. A handful of calls describes, it does not decide.

## His session-profile anchor: which one reproduces the VAH he drew

VAH per anchor (Binance perp 1m volume, `method9.profile_of`) minus the VAH he drew; report only, variant g and the dashboard profile are unchanged.

| anchor | #1 (his 61160) | #2 (his 60110) | #3 (his 60110) | #4 (his –) | #5 (his –) | mean abs diff | within ± tol |
|---|---|---|---|---|---|---|---|
| 20:00 UTC | 61,440 (+280) | 60,120 (+10) | 60,140 (+30) | 56,130 | 53,180 | 107 | 1/3 |
| 00:00 UTC | 61,080 (-80) | 60,060 (-50) | 60,040 (-70) | 55,910 | 52,630 | **67** | 0/3 |
| 13:30 UTC | 60,320 (-840) | 60,640 (+530) | 60,640 (+530) | 56,450 | 53,560 | 633 | 0/3 |
| 22:00 UTC | 61,440 (+280) | 60,040 (-70) | 60,040 (-70) | 56,050 | 52,630 | 140 | 0/3 |
| 24h kroczące | 60,240 (-920) | 60,680 (+570) | 60,700 (+590) | 56,250 | 53,270 | 693 | 0/3 |

## Volume bubbles before each call (60 min, Binance + Bybit perp, 1m)

| # | bubbles before | of them sell-dominated | at the 1m sweep (±5 min) | largest before: size, buy %, price | notes |
|---|---|---|---|---|---|
| 1 | 0 | 0 | none | – |  |
| 2 | 0 | 0 | none | – |  |
| 3 | 0 | 0 | none | – |  |
| 4 | 6 | 1 | 497 (52 % buy) @ 54,988 | 697, 73 %, 54,212 | Binance z barów 1s (VWAP sekundy; archiwum dnia jeszcze niedostępne); bybit: brak danych w oknie (archiwum dnia publikowane T+1) |
| 5 | 0 | 0 | none | – |  |

## Other venues: which source × method agrees with his reading (secondary reference)

✓ = every CVD condition he wrote in the note (divergence at the sweep; "czerwone" = CVD falling in the 5 min after it) holds at that source in that method; ✗ = not; – = he wrote none, or data missing at that source. Methods: agg = true aggressor delta, tv = TradingView-style candle approximation.

| # | his reading | sweep | Binance spot agg | Binance spot tv | Binance perp agg | Binance perp tv | Bybit perp agg | Bybit perp tv | OKX perp agg | OKX perp tv | Coinbase spot agg | Coinbase spot tv | perp suma agg | perp suma tv |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | cvd czerwone | 1st | ✗ | ✓ | ✓ | ✗ | ✓ | ✗ | ✓ | ✗ | – | – | ✓ | ✗ |
| 2 | cvd bearish div 1m | 3rd (+19 min) | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ | ✗ | ✗ | ✗ | ✓ | ✗ |
| 3 | – | 2nd (+19 min) | – | – | – | – | – | – | – | – | – | – | – | – |
| 4 | – | 2nd (+14 min) | – | – | – | – | – | – | – | – | – | – | – | – |
| 5 | – | 3rd (+24 min) | – | – | – | – | – | – | – | – | – | – | – | – |
| **matches** | | | 0/2 | 1/2 | 1/2 | 0/2 | 1/2 | 0/2 | **2/2** | 0/2 | 0/1 | 0/1 | **2/2** | 0/2 |

Most often in agreement (count, then share of the calls rated there): OKX perp aggressor (2/2), perp suma aggressor (2/2). Agreeing on every call with a stated reading (2): okx_perp|aggressor, perp_sum|aggressor. With a handful of calls this is a description, not evidence.
