# Profesor calls — annotator summary

One row per logged call; features at the call time from earlier candles only. Cards: `call-N.md` / `call-N.json`. Research tooling, not a rule set (D-068 was pre-registered before the annotator existed).

| # | time UTC | side | session | daily / 4H b1 | P/D | profile shape, price vs POC | POIs near (fresh) | sweep (tf, bps) | CVD div 1m / 5m | stop bps / ATR | target R | cost R t/t | e | f | g | outcome |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-01 11:10 | short | london | -1 / +0 | premium | b, above | 4 (1) | 1m 42.3 | False / False | 24 / 0.30 | 6.40 | 0.542 | blocked | blocked | blocked | target |
| 2 | 2026-12-02 12:22 | short | off | -1 / -1 | discount | b, above | 9 (1) | 1m 15.3 | False / False | 12 / 0.17 | 6.67 | 1.068 | blocked | filter_range_edge | taken | target |

## His zones vs ours

Per type of ours: share of his zones (calls and plans) with a zone of that type overlapping ≥ 30 % of his zone, or a level of that type inside it (at his time, candles before it).

| type | covered | share |
|---|---|---|
| H1/M30 | 2 / 2 | 100% |
| HTF 4H/D | 0 / 2 | 0% |
| sesja VAH/POC/VAL | 0 / 2 | 0% |
| pd/pw VAH/VAL/POC | 0 / 2 | 0% |
| nPOC | 0 / 2 | 0% |
| sesje high/low | 1 / 2 | 50% |

| # | kind | time UTC | his zone | badge |
|---|---|---|---|---|
| 1 | entry | 2026-12-01 11:10 | 61,300.0 – 61,480.0 | pokrycie 48% · strefa 30m |
| 2 | entry | 2026-12-02 12:22 | 60,075.0 – 60,160.0 | pokrycie 100% · strefa 30m + strefa 1H + low NY (wczoraj) |

### Brak odpowiednika

- none: every zone of his has a counterpart of ours.

## CVD: which source × method agrees with his reading

✓ = every CVD condition he wrote in the note (divergence at the sweep; "czerwone" = CVD falling in the 5 min after it) holds at that source in that method; ✗ = not; – = he wrote none, or data missing at that source. Methods: agg = true aggressor delta, tv = TradingView-style candle approximation.

| # | his reading | sweep | Binance spot agg | Binance spot tv | Binance perp agg | Binance perp tv | Bybit perp agg | Bybit perp tv | OKX perp agg | OKX perp tv | Coinbase spot agg | Coinbase spot tv | perp suma agg | perp suma tv |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | cvd czerwone | 1st | ✗ | ✓ | ✓ | ✗ | ✓ | ✗ | – | – | – | – | – | – |
| 2 | cvd bearish div 1m | 3rd (+19 min) | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ | ✗ | ✗ | ✗ | ✓ | ✗ |
| **matches** | | | 0/2 | **1/2** | **1/2** | 0/2 | **1/2** | 0/2 | **1/1** | 0/1 | 0/1 | 0/1 | **1/1** | 0/1 |

Most often in agreement: Binance spot TV-style, Binance perp aggressor, Bybit perp aggressor, OKX perp aggressor, perp suma aggressor (1 of the calls with a stated reading). With a handful of calls this is a description, not evidence.
