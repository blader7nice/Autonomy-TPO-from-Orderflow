# Backlog (out of scope for the MVP)

- Other venues and multi-exchange aggregation (Bybit, OKX, Coinbase). The VenueAdapter
  interface is ready for them.
- Paid data vendors (Tardis.dev), including full liquidation history and L2 history.
- Options-market levels (Deribit: max pain, gamma levels).
- L2 orderbook features (spoofing, pulling, icebergs).
- Price-action pattern recognition.
- ML over detector features (only after the rule-based score shows an edge).
- More symbols.
- Automatic trade execution.
- Microsecond-resolution sub-minute footprint (the sequence of trades inside a minute).
- Single-print (TPO) detection and flagging.
- ~~Repair aggTrade archive holes from the raw `trades` archive~~ — **done 2026-11-27 (D-032)**,
  option (a) below. Still open: before the hold-out, bootstrap the 9 months and check the
  report for unrepaired holes. Original note (D-026): The raw archive is
  complete and its fills map exactly into aggTrade `[f, l]` ranges. Options: (a) synthesize
  aggTrade-like events for the hole only (new id namespace, flagged), or (b) build all history
  from raw trades (exact per-fill timestamps, removes the minute-boundary residual; ~1.7× the
  download size; live would still be aggTrade, so live/hist parity has to be re-argued).
  **Owner decision 2026-11-26: not now; do it before the 9-month hold-out run.** Until then,
  affected bars/sessions are excluded (D-031). Before the hold-out, also scan the 9 months
  for further holes (`make bootstrap` records them).
- Finer hole exclusion: exclude only the levels whose inputs overlap a hole (for example
  only the prior-week profile and the monthly VWAP) instead of the whole session (D-031
  costs 41% of sessions in the 30-day window). Only worth it if the hole is not repaired.
- **OKX as a second flow source, A/B test against Binance-only** (owner, 2026-11-26; after
  Phase 3). Trades are executed on OKX (D-030). Test whether OKX aggTrades/footprint, alone
  or merged with Binance, improve confirmation, using the same paired design. This needs an
  OKX VenueAdapter, a verify-api for OKX, history from OKX's archive (check availability and
  depth), and a decision on how to merge two venues' aggressor flow.
- Funding cost in the trade model (OKX funding for holds across a funding timestamp).
- **Calibrate slippage on OKX EEA before going live** (owner, 2026-11-27): measure the real
  spread and top-of-book depth of `BTC-USD-SWAP` / `ETH-USD-SWAP` from OKX public market data
  (`/api/v5/market/books`, `/market/ticker`) over a few days at the times signals fire, and
  compare with the 1-bucket default (10 USD BTC, 0.5 USD ETH per side) and the 2/4-tick
  sensitivities (D-033).
- Inverse-contract side effects not in the trade model (D-033): PnL and fees booked in BTC/ETH
  (coin exposure until converted) and interest when a loss is borrowed against USDC collateral.
- Confirm the owner's actual OKX EEA maker/taker rates for these swaps and replace the
  UNCONFIRMED `okx_eu_inverse` placeholder before the hold-out.
- **Required before the hold-out run:** stream the research run (write trades per symbol and
  resolution to parquet and aggregate lazily). The 60-day run peaks at 2.1 GB RSS; the 9-month
  hold-out would not fit in the VPS's 3.8 GB next to the trading bots.
- **30-trade review — HTF (4H/D) unmitigated zones without expiry as POI** (owner, 2026-12-01,
  D-058). Decide from the shadow log (`htf_zone_touches`: reaction in ATR(1h) after 4 / 12 / 24 h)
  whether to test it; only as a pre-registered iteration (fixed rules written before any run,
  hold-out untouched), never as a change to the running variants.
- **30-trade review — Spot-vs-perp delta divergence as confirmation filter** (owner, 2026-12-01,
  D-058). Decide from the shadow log (spot / perp delta in the 60 min before / after each HTF
  zone touch and 4H swing SFP / breakout, with the reaction) whether to test it; only as a
  pre-registered iteration.
- **30-trade review — Coinbase vs perp divergence and Bitfinex margin changes at HTF zones**
  (owner, 2026-12-01, D-061). Evaluate at the 30-trade review from the shadow data
  (`cb_delta_*`, `perpx_delta_*`, `bfx_long_chg_*`, `bfx_short_chg_*` in `htf_zone_touches` /
  `htf_swing_events`; Coinbase / Bitfinex spot from 2026-12-01 only); only as a pre-registered
  iteration.
- **Variant f / ITERATION-8 MSS level already beyond the sweep extreme** (observed 2026-12-01,
  D-063, not acted on): the "last confirmed fractal low" can lie above a short's sweep extreme
  (the swing was broken earlier), so the SFP candle trivially counts as the structure shift.
  51 of 572 `P8|v2` in-sample trades (8.9 %, mean −0.396 R). A rule "the MSS swing must lie
  inside the sweep leg (below the extreme)" would be a new pre-registered configuration (+1),
  only at a paper review, never as a tweak of f.
- (2026-12-01, D-065) Data gaps seen in the new CVD gap bands, not investigated (display only): Binance perp minutes missing 11-30 00:00–14:45 UTC in the CVD perp source; OKX perp 11-29 16:00 → 12-01 13:52 and Bybit perp 12-01 00:00–13:52 in the xflow store (feed restart?). Check `make`-level coverage and whether the xflow backfill should close them.
- (2026-12-02, D-072) Divergence types as confirmation filter — evaluate at the 30-trade review (`docs/research/DIVERGENCES.md`, shadow table `divergence_events`; a filter would be a new pre-registered configuration).
- (2026-12-03, D-075) Large sell bubbles at a bounce high (smart money shorting) as confirmation — evaluate at the 30-trade review (shadow table `big_bubbles`: `at_bar_high`, `at_session_hl`, `in_zone`, `buy_share`, `ret_1h` / `ret_4h`; a filter would be a new pre-registered configuration).
- (2026-12-03, D-075) HTF strip: FVG / volume imbalance on the HTF candles and a custom daily open (NY midnight / 08:30) as in "ICT HTF Candles" (fadi) — not replicated, display only if wanted.
- (2026-12-03, D-075) Big-trades files have no 2026-12-02 for any symbol (not investigated). Binance live bubble cells were 0.3–2.4 % short of the 1m kline volume in the first two minutes after the collector connected (ETH, SOL), exact afterwards; check whether the first two minutes after a connect should be dropped, or whether those minutes held insurance-fund / ADL trades (not in aggTrades).
- (2026-12-03, D-075) A torn parquet read ("page header reported the wrong page size") in `xflow.store.first_minute` while xflow replaced a file gave one HTTP 500 on `/api/cvd`; `first_minute` now treats it like the vanished-file case. Other readers of live-replaced parquet files (`_load`) may need the same retry.
- (2026-12-04, D-076) Choose the exit method per variant from `exit_shadow` at the 30-trade review (`docs/research/EXIT-SHADOW.md`); any change = a new pre-registered variant, never an edit of a running one.
