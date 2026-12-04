# PROGRESS

Current phase: **LIVE PAPER FORWARD TEST running** (installed by the owner on 2026-11-28; ledgers start at the first systemd start). Dashboard fixes + verification layer (D-048) and Telegram redesign (D-049) done 2026-11-28; deploy = restart `flowlevels-paper` and `flowlevels-web`. FINAL-KILL stands; ITERATION-6 (imbalance filter) and ITERATION-7 (Initial Balance filter), research only, both rejected 2026-11-29. ITERATION-8 "El Profesor replica" INCONCLUSIVE (29 trades in A < 30) 2026-11-30; paper variant e (fidelity check) live with the Profesor call journal; paper variant f "Profesor v2" (D-062/D-063, backtest negative, informational) added 2026-12-01; research configuration `P8|v3` "Profesor v3" (D-064/D-065) KILLED by its pre-registered rule 2026-12-01 (no variant g). HTF bands and per-venue CVD pane redesigned (D-065, display only); monochrome candles on every chart (D-066) and a violet 4H EMA50 (D-067), display only. Paper variant g "Profesor 1m" (`P9|g`, D-068 / D-069, BTC only, limit entries; backtest negative, informational) added 2026-12-02 with the call annotator and 1m / 5m BTC charts. Call journal plans, zone-overlap and CVD-by-source analysis (D-070, research tooling) 2026-12-02. Cumulative in-sample configurations 92. Hold-out runs: 0.

## Phase 0 — Repo skeleton ✅ (2026-11-25)
- Done: uv project (Python 3.12, `uv.lock`), package layout `src/flowlevels/*`, typed settings
  (`flowlevels.settings`, fail-fast), versioned YAML config with a hash
  (`flowlevels.config`), CLI, Makefile, CI (ruff, mypy, pytest), AGENTS.md, docs/SPEC.md
  (amended spec), DECISIONS, BACKLOG, DATA_SOURCES.
- Open: the Binance WS/REST docs could not be reached from the dev container, so every
  such fact is UNVERIFIED (D-009).

## Phase 1 — Venue adapter + bootstrap + live collector ✅ code / ⏳ VPS acceptance (2026-11-25)
- Done:
  - `VenueAdapter` protocol and `BinanceUSDM`: data.binance.vision download with sha256
    CHECKSUM verification, HTTP Range resume and retry/backoff; aggTrades and klines CSV
    parsers (header detected automatically, ms timestamps asserted); REST `aggTrades`
    fromId; WS combined-stream parser (aggTrade, forceOrder).
  - `TradeSource` with `ReplaySource` and `LiveSource`. LiveSource handles reconnects
    (exponential backoff with jitter), proactive reconnect at the lifetime limit (23 h),
    the BTC 60 s watchdog, duplicate dropping, and id-gap REST backfill with resolved and
    unresolved gap logging.
  - `MinuteBuilder` (1m footprint and OHLCV, batch-invariant, exact Σpv/Σp²v),
    `Ingestor` (the shared history/live code path), `MemorySink`, and
    `HourlyParquetSink` for live.
  - Streaming day pipeline (download → verify → build → write → `_SUCCESS` marker →
    delete raw). It is idempotent and rebuilds on a config fingerprint change. It
    reports in-day and cross-day id gaps.
  - CLI and make targets: `verify-api`, `bootstrap`, `validate-klines`, `live`
    (`live-smoke`).
- Verified (on synthetic fixtures only, 41 tests): aggressor mapping in CSV, REST and WS;
  hand-computed footprint and OHLCV; batch-size invariance (hypothesis); replay vs live
  give identical minutes; checksum mismatch is rejected; download resume; skip on re-run;
  gap detection in-day and cross-day; live gap backfill after a reconnect; backfill
  failure logged as unresolved; resume from a stored id; watchdog; lifetime reconnect;
  collector restart safety; kline comparison.
- Numbers: synthetic 3M-trade day takes 0.46 s to parse and 0.29 s to aggregate (dev
  container); footprint is about 15k rows and 0.2 MB zstd per day (synthetic, sparser
  than real data).
- **VPS acceptance, step 1: `make verify-api` ✅ (2026-11-26).** 11/11 checks PASS. Every
  item in DATA_SOURCES.md is now VERIFIED, with sources and live evidence. Reality differed
  in 5 places, all fixed with regression tests (`tests/test_binance_verified.py`, 15 tests):
  1. WS: the unrouted `wss://fstream.binance.com/stream` is **silent** for aggTrade and
     forceOrder since 2026-04-23. Default is now `.../market`, and settings reject unrouted
     URLs (D-021). This was the cause of the first verify-api FAIL.
  2. aggTrade has new fields `nq` (excludes RPI) and `st`. We keep `q`, which is RPI-inclusive
     and equals the archive id by id (D-020).
  3. forceOrder sends the *largest* liquidation per symbol per 1 s, not the latest (SPEC §4.4).
  4. REST aggTrades serves only the last 48 h (HTTP 400 −4166). The backfill now logs
     `beyond_rest_lookback` (D-022).
  5. REST weight is 20 per request against an IP limit of 2400/min. The old 0.05 s pacing
     would have used ~24k/min on the IP shared with the trading bots. Now 1 req/s, plus a
     used-weight budget guard (1200/min by default) (D-022).
  - `m` semantics confirmed in the docs and empirically: buyer-aggressor volume equals the
    kline taker-buy volume exactly over a full day (117946.8 BTC). The flipped mapping matches
    0% of minutes. Per-minute residual: aggTrades that straddle a minute boundary (D-023).
- **Step 2: `make bootstrap` ✅ (2026-11-26).** 30 days (2026-10-27 … 2026-11-25), BTCUSDT and
  ETHUSDT: 60/60 days done, **0 in-day gaps, 0 cross-day gaps**, all checksums OK.
  99.9M aggTrades (BTC 54.2M, max 3.74M per day; ETH 45.7M). Wall time 5 min 08 s:
  download+verify 198 s, processing 109 s (max 4.2 s per day), at `nice 10` on 2 vCPU.
  1.27 GB raw downloaded and streamed (deleted per day). Disk: peak data dir 51 MB (one raw
  zip in flight), final **14 MB** (footprint_1m 9.4 MB, ohlcv_1m 4.6 MB). Root fs stayed at 41%.
  Peak RSS 1.07 GB. Report: `docs/acceptance/bootstrap-2026-11-26.md`. The run was on
  133acd2 plus the uncommitted timing-split change of this commit (hence `-dirty` in the report).
  - Also: `LiveSource` now drains the socket in a reader task during long backfills (D-025),
    and kline validation classifies boundary-straddle residuals (D-023).
- **Step 3: `make validate-klines` ✅ (2026-11-26).** 86,346 minutes compared (2 symbols × 30
  days). The 1e-6 mismatch rate is **14.28%** of minutes (BTC 13.6%, ETH 15.0%), and **all of it is
  explained**:
  - 12,247 minutes: aggTrades that straddle a minute boundary. `T` is the first fill's time and
    the other fills come 0–100 ms later; klines bucket each fill. The mismatches net to zero
    across adjacent minutes, chains included (D-023).
  - 43 minutes: the same at a UTC day edge (00:00/23:59). Daily volumes pair up exactly with
    the neighbouring day.
  - 5 minutes: the partial edges of the data hole below.
  - 33 ETH minutes in two dense chains, which the classifier cannot net automatically. They
    were verified fill by fill against the raw `trades` archive: bucketing the fills by their own
    time reproduces the klines exactly.
  - 30-day volume and taker-buy volume equal the klines **exactly** except on 2026-10-27.
    Fill count (Σ l−f+1) is not comparable to kline `count` (ranges include non-market ids).
  - **Surprise, a data hole:** the aggTrades archive (daily *and* monthly) has **no trades on
    2026-10-27 00:02:46–00:30:05 UTC** for BTC and ETH (54 kline-only minutes; −17.3 BTC,
    −1014 ETH). The aggTrade ids are contiguous across it, so id-gap detection was blind. It is
    now detected as a time hole (`data_quality.max_trade_silence_s`, D-026) and listed in the
    bootstrap report. It is not repaired; the raw `trades` archive is complete there (BACKLOG,
    owner decision).
  - The bootstrap was re-run to record holes (footprint format v2): 5 min 05 s, same results.
  - Reports: `docs/acceptance/klines-2026-11-26.md`, `docs/acceptance/bootstrap-2026-11-26.md`.
- **Step 4: `make live-smoke` ✅ (2026-11-26), 2 runs of 1 h.**
  - **Run 1 (13:48–14:48 UTC, cold start, code at step 3).** The resume from bootstrap
    (2026-11-25 23:59:59) backfilled today via REST: BTC 817,011 ids in 17.5 min and ETH
    563,332 in 12.2 min. All resolved, with no 429s and no disconnect during backfill (reader
    task, D-025). **Two watchdog reconnects:**
    (a) 14:18:40, a bug: draining the ~30 min backlog after the backfills starved the reader
    task (`await queue.get()` does not yield when items are waiting). The benchmark also showed
    the consumer at **~10 ms per single-frame batch (~100 frames/s)**, below burst rates.
    Fixed by micro-batching plus a yield per step: 3,400 frames/s (D-027), with regression tests.
    (b) 14:38:07: BTC and ETH both silent for 70 s in a quiet market with no backlog. This was
    a server-side stall; the watchdog worked as designed. Both reconnect gaps were backfilled
    (14,410/11,241 and 1,296/1,367 ids). 1.46M trades, 0 exceptions, peak RSS 381 MB, 36% CPU
    (backfill-heavy).
  - **Run 2 (14:52–15:52 UTC, final code).** Restart resume gap 5,680 BTC / 4,835 ETH
    backfilled in 13 s. Then **0 reconnects, 0 watchdog, 0 gaps, 0 exceptions or warnings**.
    269k trades, 22% of one CPU, peak RSS 516 MB, data dir +2 MB.
  - **End to end:** today's stored raw ticks from 00:00:00 to 15:52:42 are id-contiguous (0
    holes), starting at bootstrap last id + 1, through the cold start, reconnects and the restart.
    Max silence 5.3 s (BTC) / 4.7 s (ETH). Liquidations captured: 169 BTC, 141 ETH.
  - No ping-related disconnects in 2 h (server pings every 3 min are answered by `websockets`).
  - Reports: `docs/acceptance/live-smoke-run{1,2}-*.md`.
- **Pending on the VPS (acceptance):**
  `make verify-api` → `make bootstrap` → `make validate-klines` → `make live-smoke`.
  Record the results here: per-day timing, disk use, gap report, kline residuals, the
  1h live gap/reconnect log. Then update DATA_SOURCES.md from UNVERIFIED to VERIFIED.
- Open issues / risks:
  - Every WS/REST payload assumption is UNVERIFIED (D-009).
  - Possible kline residuals to investigate on real data: trades in klines that are not
    in aggTrades (for example RPI or special matches), if any. Not verified.

## Phase 2 — Footprint + levels ✅ code / ⏳ real-data sanity plots (2026-11-25)
- Done:
  - `footprint.bars`: exact 1m → 3m/5m/15m/1h aggregation of footprint and OHLCV;
    delta, CVD (continuous and session-reset); contiguous ladders; diagonal and stacked
    imbalances; bar POC.
  - `levels.profile`: TPO and volume profiles, POC and value area (dual-row rule, ties),
    HVN/LVN.
  - `levels.vwap`: anchored daily, weekly and monthly VWAP with ±1σ and ±2σ bands from
    exact running sums.
  - `levels.engine`: prior-day TPO and VP, prior-week VP, PDH/PDL, PWH/PWL, dPOC, naked
    POCs, VWAPs, ATR(1h), confluence zones (label, score, tolerance).
  - CLI and make targets: `levels --ts`, `footprint --ts --res`, `sanity-plots`.
- Verified (66 tests): hand-computed fixtures for aggregation, delta/CVD with session
  reset, imbalances and stacks, POC tie-breaks, value-area expansion and ties, TPO counts,
  HVN/LVN, VWAP σ, confluence clustering. Aggregation 1m → res equals direct computation.
  **No-lookahead property test**: levels at a random t from the full data equal levels
  from trades truncated at t, which include a partial open minute. This test found the
  non-deterministic float summation fixed in D-017.
- **`make sanity-plots` ✅ (2026-11-26):** 3 random real days (2026-10-28, 10-31, 11-17; seed
  42) × BTC/ETH in `docs/sanity/`, with review notes in `docs/sanity/README.md`. Only complete
  archive days are eligible, and data holes are shaded grey. Candles, daily VWAP and the ±1σ/±2σ
  bands, PDH/PDL and value area look right.
  **Problem found, to fix before Phase 3:** HVN/LVN are far too dense (BTC 2026-11-17: 28 HVN +
  27 LVN from one day) because of a height test (≥10% of max) on a profile smoothed over only
  50 USD. Single-linkage confluence then chains everything into one zone covering most of the
  prior-day range (score 71, 1,750 USD ≈ 3.9 ATR). The proposed fix is in the README. It is not
  applied: it is the owner's review item.
- Still open: `make levels TS=...` spot checks against TradingView (manual, owner).
- Open issues: `compute_levels` recomputes everything from frames on every call. Prior-
  session levels are constant within a session and should be cached per (symbol, day)
  before the Phase 3 bar-by-bar backtest; profile this first.

## Pre-Phase-3 fixes (owner decisions A/B/C of 2026-11-26) ✅ (2026-11-26)
- **A. Data hole kept, excluded (D-031).** The 2026-10-27 00:02:46–00:30:05 hole is not
  filled. New `flowlevels.data.quality` holds the single exclusion rule: bars that overlap a
  hole, and sessions whose level inputs ([history_start_ms(open), close)) overlap one. The
  sanity-plot picker and the new level statistics exclude them and print how much was
  excluded. In the 30-day window that is **24 of 58 sessions (41.4%)**, 10-28 … 11-08 for both
  symbols (prior-week profile and October monthly VWAP). Baselines and research do not exist
  yet; Phase 3 must use this module (SPEC §6 [A2]). Repair stays in BACKLOG, required before
  the hold-out.
- **B. HVN/LVN and confluence (config v2).**
  - HVN/LVN by topographic prominence (≥ 5% of max), ≥ 0.5 × ATR(1h at session open) apart,
    top 3 + 3 per profile (D-028).
  - Anchored confluence: each cluster is anchored on its strongest member, members lie
    within 0.25 ATR of the anchor, and zones have a hard cap of 0.5 ATR width, tolerance
    included. The tolerance goes from 0.15 to 0.10 ATR so that two levels can still form a
    zone (D-029).
  - Regression test on **real** BTC 2026-11-17 data (`tests/test_levels_real.py`, 0.9 MB
    fixture, `tests/fixtures/README.md`). At 24 hourly snapshots: no zone wider than the cap,
    ≤ 3 + 3 nodes, nodes constant within the session, 15–45 levels, 3–15 confluence zones per
    snapshot (measured: 33 and 7.7).
  - Before/after over the 17 clean sessions per symbol (`docs/sanity/README.md`):

    | | BTC v1 → v2 | ETH v1 → v2 |
    |---|---|---|
    | levels/day | 107.8 → 31.2 | 87.4 → 30.4 |
    | HVN+LVN/day | 82.7 → 6.0 | 62.9 → 5.9 |
    | confluence zones/snapshot | 4.5 → 8.3 | 5.4 → 7.7 |
    | … overlapping the day's range | 2.2 → 5.0 | 2.6 → 4.7 |
    | zone width mean USD / ATR | 860 / 1.41 → 210 / 0.34 | 24.5 / 1.18 → 7.3 / 0.34 |
    | zone width max USD / ATR | 5,911 / 8.69 → 531 / 0.50 | 197 / 7.24 → 19.7 / 0.50 |
  - Sanity plots regenerated (2026-11-09, 11-12, 11-17, 11-20). The v1 plots are kept in
    `docs/sanity/v1/`. New `make levels-stats`.
- **C. Execution on OKX (D-030).** `costs` now holds named fee profiles. The default is
  `okx_regular`: maker 0.02%, taker 0.05%, VERIFIED from OKX's official notices (published
  2026-03-24, effective 2026-04-08; regular tier unchanged by the 2026-09-09 change). The
  alternative is `binance_regular` (same rates, UNVERIFIED). The live `okx.com/fees` table
  is JavaScript-only and was not read directly. **From the German VPS, OKX serves the EEA
  site, which has no futures tab**: check perpetual access and fees for the owner's actual
  account (DATA_SOURCES "OKX fees"). OKX as a second flow source (A/B test) and funding
  costs were added to BACKLOG.
- Tests: 105 passed (was 97), `make check` green.
- Open for the owner (docs/sanity/README.md "Open observations"):
  1. Neighbouring zones can touch or overlap. Phase 3 needs a rule that assigns each touch to
     exactly one zone (proposal: nearest anchor).
  2. Zone ids change when a developing member (VWAP d, dPOC) moves. Touch counting needs a
     stable zone identity.
  3. The strict hole rule excludes 41% of the current 30-day window.

## Pre-Phase-3 decisions 1–4 (owner, 2026-11-27) ✅
- **1. Hole repaired (D-032).** The 2026-10-27 00:02:46–00:30:05 hole was filled from the raw
  `trades` archive using aggTrade fill-id ranges. It is verified against the klines: the 27
  interior minutes match exactly (volume, taker-buy, count), the flipped aggressor matches 0
  minutes, and day totals equal the klines (BTC 102,554.645 / taker-buy 50,355.434). BTC got
  38,304 fills and ETH 48,287. The source file and sha256 are in the completion marker
  (`repairs`). The exclusion logic stays as the fallback for unrepairable holes. **Usable
  sessions after the fill: 120/120 in the tuning window** (BTC 60, ETH 60), and 58/58 in the
  old 30-day window (was 34/58).
- Bootstrap extended to **88 days** (2026-08-31 … 11-26) = 60-day tuning window + warm-up:
  176/176 days, 0 id gaps, 0 unrepaired holes, 13.5 min at nice 10, 2.92 GB streamed,
  footprint 24.7 MB + OHLCV 13.6 MB. `validate-klines` over 88 days: 253,440 minutes;
  mismatches are boundary straddles (D-023) and day edges, plus 46 unexplained ETH minutes
  (0.018%): the two dense chains of 11-16/17 already verified fill by fill, and 13 new
  minutes on 09-11 of the same kind (not individually verified). Reports:
  `docs/acceptance/bootstrap-2026-11-27-88d-repair.md`, `docs/acceptance/klines-2026-11-27-88d.md`.
- **2./3. Zones (D-034, D-035).** Static zones are fixed at the session open (ids
  `symbol:session:anchor@price`). Dynamic levels are standalone dynamic zones, reported
  separately, and a confluence attribute at static touches. Each bar is assigned to one zone
  by nearest anchor.
- **4. Execution (D-033).** OKX EEA `BTC-USD-SWAP`/`ETH-USD-SWAP` (inverse, USDC collateral;
  the `-USDC-SWAP` names do not exist). Specs are in DATA_SOURCES. Fees 0.02%/0.05%
  **UNCONFIRMED**; slippage 1 bucket (owner choice after the 2-tick issue), with 2/4-tick
  sensitivities. R/bps are unaffected by the inverse contract.

## Phase 3 — detectors + 60-day tuning run ✅ in-sample (2026-11-27)
- Code: `signals.features`, `signals.detectors` (5 detectors, liquidations informational),
  `research.{dynamic,touches,trades,stats,report,backtest}`, `make backtest`. 135 tests.
  The selection rule was pre-registered (D-036) and committed before the first run.
- **Run `20261127T115035Z-078b4af7`** (commit 5c3fb39, config 078b4af79f96ba73), window
  2026-09-28 … 11-26. Report: `docs/research/REPORT-20261127T115035Z-078b4af7.md` (full run
  dir incl. trades.parquet on the VPS under `data/research/runs/`). 3 min 44 s, **peak RSS
  2.1 GB** (bots use ~50 MB; 2.9 GB available). One earlier dry run from the uncommitted tree
  (`20261127T113337Z`, same config) gave identical numbers. Its peak RSS was 3.4 GB, which led
  to slice-wise costing and categorical columns.
- **Configurations tried: 36** (4 res × W {2,4,6} × thr {1,2,3}). Selected by the rule:
  **5m, W = 2, threshold = 3**, i.e. all 3 of 5 detectors within 2 bars. It has **N = 41
  treatment trades** vs 3,960 unconfirmed (pooled).
- Static zones, exit 2R, default costs, pooled: treatment **−0.40 R** (−11.7 bps),
  unconfirmed −0.75 R, baseline −0.97 R, random −1.29 R. **Uplift +0.35 R, 90% CI
  [−0.007, +0.711]**, positive in 56% of 9 weeks. In-sample gate preview: 1 of 4 criteria
  (uplift ≥ 0.15). Treatment expectancy is negative in every configuration.
- **Cost geometry dominates**: median stop 15 bps vs ~13 bps round-trip costs, so the
  cost is 0.57 R (treatment) to 1.3 R (random) per trade. Random gross expectancy ≈ 0, which
  is a sound sanity result. Maker entry or OKX tick slippage improve treatment to −0.20 /
  −0.26 R, still negative.
- **MDE for the hold-out: 0.253 R** (SE 0.217 R over 120 sessions, scaled to 548 hold-out
  sessions, one-sided α 0.05, power 80%). **Not adequately powered for the +0.15 R gate**,
  because the selected config fires only ~0.34 times per session.
- Open before Phase 3b (owner):
  1. Review the frozen config / selection. The rule picked the smallest-N config (winner's
     curse). Alternatives with a priori justification must be decided **before** the hold-out.
  2. Power: MDE 0.25 R > 0.15 R gate.
  3. Real fees for the owner's account (placeholder now).
  4. Memory: the run holds all trades in RAM. The 9-month hold-out (~4.5× sessions) needs
     streaming per symbol/resolution before it can run on this VPS.
  5. Bootstrap the 9 months, check for unrepaired holes.

## ITERATION-1 (owner decision 2026-11-27) — KILLED ❌
- Owner review of the Phase 3 run: do not run the hold-out; one pre-registered iteration
  (DECISIONS `ITERATION-1`, commit 4e1f1f0, logged before any code or run). The iteration
  uses confirmation as entry timing for level-to-level trades: first touches, minimum stop
  max(k·ATR, 3 × round-trip cost), target = next static zone ≥ 1.5 R, 48-bar time stop,
  12-config grid, selection = max net R with N ≥ 100, kill if ≤ 0 R.
- Zone-score median frozen from zones only = 1 → the score filter admits all zones (D-037).
- Run `20261127T123132Z-it1-17320d07` (commit fda6ff5): **no configuration reaches 100
  treatment trades (max 10); treatment net expectancy negative in all 12** → **KILL**.
  Cause: the cost-based minimum stop (~40 bps) plus the ≥ 1.5 R target to the next zone
  rejects ~85% of setups in every group. Random control net negative, gross ≈ 0, so there
  is no bug signal. Configurations tried in the tuning window: 48 in total.
- Summary: `docs/research/KILL-ITERATION-1.md`; report `docs/research/REPORT-20261127T123132Z-it1-17320d07.md`.
- Not done, by design: chunked processing, the 9-month download, the hold-out.

## MASTER-PLAN (owner, 2026-11-27) — phases A → D, hold-out untouched
- Plan logged in DECISIONS `MASTER-PLAN` (commit 7fab03b) before any run. It supersedes the
  unrun ITERATION-2 entry (4aa0ecb, 6 configs not counted). Windows A = 2024-12-28 …
  2025-12-27, B = 2026-09-28 … 11-26, hold-out 2025-12-28 … 2026-09-27 never loaded (guard
  in `research.plan`). Candles = Binance USD-M 1m klines (`data/klines`, `flowlevels klines-fill`).
- Code commit 29878f1: kline store, Supply Zone port (`strategies.supply_zone`, D-038:
  TP1 → break-even at the next hourly tick, settled by the bot's code), fidelity tools,
  Dalton H1/H2 (`strategies.dalton`), runners (`flowlevels plan-run`). 153 tests.

### Phase B — ITERATION-3 Dalton ❌ both KILLED
- Run `20261127T140221Z-planb-52a9cce4` (11 s, 0.36 GB). 12 configs (H1 4, H2 8); all
  negative on A+B (−0.085 … −0.333 R). A is near zero, B clearly negative.
- H1 selected `k0.5|none`: N 246, A −0.033, B −0.506, A+B **−0.085 R** → KILLED.
- H2 selected `k0.5|none|r1.5`: N 300, A −0.045, B −0.368, A+B **−0.098 R** → KILLED.
  POC as secondary exit is worse (−0.189 R). Maker entry brings A slightly positive (+0.03 / +0.05)
  but A+B stays ≤ 0.
- Report: `docs/research/PLAN-B-20261127T140221Z-planb-52a9cce4.md`.

### Phase A — ITERATION-2 Supply Zone ❌ KILLED (strategy test; fidelity passed)
- Fidelity (`docs/research/SZ-FIDELITY-2026-11-27.md`): all 34 log assets on Binance klines,
  candles only. Regime agreement 97.4 %, core-signal agreement 98.96 %, logged positives
  reproduced 131/199 (65.8 %), so the pre-registered thresholds pass. Port vs the owner's original pandas
  code on identical frames: 100 % regime, 100 % reasons, 0 level mismatches. The gaps vs the
  log are venue (Hyperliquid / Binance testnet vs Binance mainnet: median 5.5 bps price difference, plus volume).
- Strategy test, run `20261127T140449Z-plana-52a9cce4` (53 s, 0.30 GB): **2 trades in 425
  days** on BTC+ETH (A 1, B 1), both longs stopped out: A −1.097, B −1.217, A+B −1.157 R →
  KILLED by rule. The filters (volume spike, extremes, EMA distance) and the final RR ≥ 3 gate
  remove almost every core signal. This matches the live log (0 BTC/ETH entries).
- Report: `docs/research/PLAN-A-20261127T140449Z-plana-52a9cce4.md`. D-038, D-039, D-040.

### Phases C / C2 — not applicable; Phase D — no candidate ❌ FINAL-KILL
- No rule survived A or B, so the overlay (C) and combinations (C2) had no inputs. The chunked aggTrade
  processing for window A (only needed for C) was not built. D-041.
- `docs/research/FINAL-KILL.md`: all iterations, **61 in-sample configurations**, lessons.
- STOP. The hold-out was never run.

## ITERATION-4 (FINAL, owner 2026-11-27) — "TrejdingHub method replica" ❌ KILLED → FINAL-KILL stands
- Pre-registration `docs/research/ITERATION-4-PREREG.md` (dfe4b4d), committed before any code or run.
- Chunked aggTrade processing (7b5ed67): streamed zip line batches into the same Ingestor,
  month order, disk guard, hold-out refusal. Window-A footprint built: 770 symbol-days, 0 missing
  (D-042; one inconsistent raw-trades repair archive on the 2025-08-29 outage → hole kept
  unrepaired; peak RSS 2.0 GB in the repair step only, over the 1.5 GB budget, logged).
- Method code `strategies.method4`, runner `flowlevels iter4-run` (38526a7). 167 tests.
- Run `20261127T182244Z-iter4-0610dfbc`, once: no configuration ≥ 60 trades (max 40, `b1|c1|rr2`: A+B −0.232 R,
  A −0.265, B +0.173). 7 of 8 configs negative. D-043.
- Reports: `docs/research/ITER4-20261127T182244Z-iter4-0610dfbc.md`, `docs/research/TRADES-ITER4.md` (10 charts).
- Cumulative in-sample configurations: **69**. STOP. The hold-out was never run.

## ITERATION-5 (FINAL, binding hold-out, owner 2026-11-27) — revised method ❌ KILLED at the in-sample gate
- Pre-registration `docs/research/ITERATION-5-PREREG.md` (671e0f7), before any code, download or run.
  Rule changes chosen after seeing the ITERATION-4 charts → the hold-out was to be the binding verdict.
  Owner decision: B's 150-day warm-up uses hold-out-span candles as indicator input only.
- Code `strategies.method5` (T1/T2 triggers, far-edge stop, 50/50 split exit with level/trail),
  `research.iter5`, `flowlevels iter5-run` (c18f07d). 178 tests.
- Data/config (55923c8, D-044): klines for 6 symbols, 0 missing minutes; buckets SOL 0.03, BNB 0.11,
  XRP 0.0004, DOGE 0.00003; OKX EEA instruments (BNB only linear); config v4.
- Run `20261127T194620Z-iter5-da431f34`, once: all 8 configs ≥ 100 trades and negative on A+B. Selected `T2|k0.5|trail`:
  N 218, A −0.116, B +0.127, A+B −0.079 R, 2/6 symbols positive → KILLED (D-045).
- Reports: `docs/research/ITER5-20261127T194620Z-iter5-da431f34.md`, `docs/research/TRADES-ITER5.md` (10 charts).
- Cumulative in-sample configurations: **77**. STOP. The hold-out was never run.

## LIVE PAPER FORWARD TEST (owner, 2026-11-27) — ✅ built + smoke-tested, ⏳ owner install
No real orders and no exchange keys. The plan was logged before any code
(DECISIONS `PAPER-PLAN`, 404a019). The decision rules are fixed in `docs/PAPER_TEST.md`.

Variants, rules frozen per version (rules hash):
- a `T2|k0.5|trail` `5f187deaebad`
- b `T2|k0.5|lvl` `4212db816bd3`
- c `T2|wick|trail` `8d6c2744357c`
- d `T1|k0.5|lvl` `b4d08eeff602`

Each variant trades BTC, ETH, SOL, BNB, XRP and DOGE and has its own ledger.

Steps:
1. **Strategy split** into `prepare` + `trades` (ITERATION-5 output identical), wick stop for
   variant c, signal rows, config v5 (2bf76dc).
2. **Variant c reference backtest**, run once on A+B: N 631, **−0.221 R** (−14.0 bps).
   Variants a, b and d are identical to ITERATION-5. **Cumulative configurations: 78** (D-046,
   d9c63fa).
3. **Paper engine** (5b670b4):
   - REST 1m kline feed + live store; the research code path recomputes every minute.
   - SQLite ledger: signals, trades, chart payloads and PNGs.
   - Divergence guard; Telegram outbox; stall, disk and weekly-summary checks.
   - Restart-safe with REST backfill (trades found that way are marked LATE).
4. **Dashboard** (1ecb318):
   - FastAPI read-only API + WebSocket, bound to 127.0.0.1.
   - Lightweight-charts terminal UI: one `theme.css`, dark, tabular numerals.
   - Pages: Chart, Positions, Trades plus a trade sheet, Performance, Health.
   - DEMO database = window B replayed through the engine (153/153 trades equal).
   - Playwright design QA at 1440 / 390 px over several fix rounds; final screenshots in
     `docs/screens/`.
5. **Deploy** (76d7ccb, 346bcbd):
   - systemd units `deploy/systemd/flowlevels-{paper,web}.service`: user flow, caps, sandboxed.
   - `docs/DEPLOY.md`: .env, units, Tailscale serve, phone.
   - `flowlevels telegram-test`.
   - "How to read the dashboard" in `docs/PAPER_TEST.md`.
   - Stale-snapshot re-poll (D-047).
6. **1-hour live smoke run** (`docs/paper/SMOKE-20261127.md`):
   - Status `running` in 242 of 242 samples.
   - Lag median 39 s, p95 66 s, max 71 s (up to ~120 s before the D-047 fix).
   - Engine RSS ~190 MB (peak 233 MB with a large backfill); web ~95 MB; disk 45 %.
   - No errors. 0 signals in the hour (expected).
   - Restarts resumed cleanly with the same versions.
   - Telegram not tested live: the token is not set yet.

193 tests. Cumulative in-sample configurations: **78**. Hold-out runs: **0**.
STOP for the owner's install.

### Dashboard fixes + verification layer (owner, 2026-11-28) — ✅ (D-048)
Web only: no strategy, engine or ledger change, rule versions unchanged.
- Price axis: no more overlap. The axis shows only tick prices. TPO levels, EMAs, positions
  and the last price are right-edge pills inside the plot (merged or offset with leaders).
- The OHLC readout moved above the chart, so POI labels are no longer covered.
- EMA lines run to the newest candle (the value in force since the last close). An off-scale
  daily EMA50 is pinned to the chart edge with ↑/↓, and the readout says "above/below chart".
- Verification layer:
  - Crosshair readout with the exact 4H/D EMA50, session VWAP and prior-day/week TPO levels
    per bar.
  - `flowlevels.paper.verify`: an independent re-implementation, compared with the engine and
    with Binance REST.
  - Health "Independent cross-check" card (every 15 min, Telegram on fail) and the
    `flowlevels verify` CLI.
  - First live run: PASS on all 6 symbols, max relative difference 1.8e-15.
- 205 tests (12 new). The `docs/screens/` screenshots were refreshed.

### Telegram redesign for the phone (owner, 2026-11-28) — ✅ (D-049)
Presentation only: no rule, ledger or rule-version change (rule hashes checked against the live
`versions` table).
- Polish user-facing text, with no internal codes.
- One message per setup: the variants that enter on the same bar are in one message, with a
  `<pre>` table of SL / TP1 / TP2 or trailing.
- One message per 30m bar of exits: icon lines with the R of each leg, "połowa pozycji" for
  half legs, and the trade's net R when it closes.
- 1080 × 1080 dark chart per message: 48 h of 30m candles, zoomed to the setup, off-range EMAs
  as edge labels, labels on the right.
- Weekly `<pre>` table plus an equity chart.
- Long captions fall back to text followed by the chart.
- `flowlevels telegram-preview` added.
- Tests: 8 new; the engine test now checks that every trade is in exactly one entry message and
  every close in exactly one exit message.
- Polish pass (D-050):
  - one-line variant rows, with the TP1 price once above the table;
  - "cena" on the last-price pill;
  - exit lines without the repeated symbol and side;
  - Europe/Warsaw times in Telegram (`paper.display_timezone`);
  - preview sent to Telegram.

### Zone audit + used zones + zone cross-check (owner, 2026-11-29) — ✅ (D-051)
Presentation and verification only; rule hashes unchanged (a 5f187deaebad, b 4212db816bd3,
c 8d6c2744357c, d b4d08eeff602).
- Audit: `docs/research/ZONE-AUDIT-2026-11-29.md`. The missing BTC demand zones follow the
  rules: every BTC demand zone of the last 7 days had had its first test.
- `flowlevels zones`: per-zone list with creation, bounds, state, and the time and reason of
  the last change.
- Chart toggle "pokaż zużyte strefy": faded tested / invalidated zones, tooltips with the
  reason, side card.
- Health: independent zone checks `zones_now` (engine overlay) and `zones_history` (rule code).
  Live run: PASS for all six symbols.
- Tests: 2 new, 2 new tampering cases (217 total). Deploy: restart `flowlevels-web` only.

## ITERATION-6 (owner, 2026-11-29) — Market Profile imbalance as a context filter ❌ REJECTED
Research only: no change to the paper engine, rules, ledgers or rule versions (hashes checked).
- Pre-registration: DECISIONS `ITERATION-6` (563757c), pushed before any code or run.
- Code `research.iter6`, `flowlevels iter6-run`, config `iteration6`, `tests/test_iter6.py`
  (8b7f5e3; self-check fix 1730f43). Inputs = stored ITERATION-5 + paper-reference trades (no
  re-simulation); state = decision-bar close vs the rule code's prior-day / prior-week VA.
- Run `20261129T143054Z-iter6-9fb050fa` (23 s, 0.37 GB):
  - Step 1 (descriptive): trades against the daily imbalance were not worse than trades with it.
    Level POIs are almost always in balance at the decision.
  - Step 2: F1 / F2 on `T2|k0.5|trail` and `T2|wick|trail`. All 4 negative on A+B, A and B
    with opposite signs, no uplift CI above 0 (best: F2 on wick +0.047 R [−0.073, +0.166]) →
    both filters rejected (D-052).
- Report `docs/research/ITER6-IMBALANCE.md` with 6 charts (`docs/research/iter6/`).
- 226 tests. Cumulative in-sample configurations: **82**. Hold-out runs: **0**. STOP.

## ITERATION-7 (owner, 2026-11-29) — Initial Balance as a direction filter ❌ REJECTED
Research only: no change to the paper engine, rules, ledgers or rule versions (hashes checked).
- Pre-registration: DECISIONS `ITERATION-7` (49e96ac), pushed before any code or run.
- Code `research.iter7`, `flowlevels iter7-run`, config `iteration7`, `tests/test_iter7.py`
  (f41fac0). Same stored inputs and statistics as ITERATION-6. IB = first 60 min of the UTC day
  (primary), London 08:00 and New York 13:30 (secondary); breaks = 30m closes beyond the IB by
  the decision; narrow = range < median of the previous 20 sessions.
- Run `20261129T150012Z-iter7-d25ebdde` (20 s, 0.38 GB), cut-at-t self-check 0 differences:
  - Step 1 (descriptive): trades after a break in their direction were not better than trades
    against it (−0.241 vs −0.136 R pooled); narrow IB did not help; London and New York
    disagree with each other.
  - Step 2: G1 / G2 on `T2|k0.5|trail` and `T2|wick|trail` all negative on A+B, no uplift CI
    above 0, G2 below 100 trades → both filters rejected (D-053).
- Report `docs/research/ITER7-IB.md` with the London / New York breakdown and 6 charts
  (`docs/research/iter7/`).
- 234 tests. Cumulative in-sample configurations: **86**. Hold-out runs: **0**. STOP.

## ITERATION-8 (owner, 2026-11-30) — "El Profesor replica" ⚪ INCONCLUSIVE + paper variant e
- Step 0 data (D-054): footprint exists only for BTC / ETH, so orderflow = 1m delta from the
  Binance kline taker-buy volume (`klines-fill --taker`, `data/klines_taker/`) for all six symbols;
  0 missing minutes in A and B; vs footprint delta: corr 1m ≥ 0.99995, 5m sign agreement ≥ 99.98 %.
  No offline news calendar → news filter skipped.
- Pre-registration D-055 (5479490) before any ITERATION-8 strategy code ran; code `strategies.method8`,
  `research.iter8`, `flowlevels iter8-run` (90a8ee7, report fix 35d605d).
- Run `20261130T140052Z-iter8-90863d24` (68 s, 0.54 GB): primary A N 29, +0.395 R (+28.9 bps),
  median −1.04 R, 90 % CI [−0.184, +1.019], MDE 0.91 R; B N 4, +0.199 R. **Verdict INCONCLUSIVE**
  (N < 30; with N ≥ 30 the CI rule would have killed it). Without the best three trades A is −0.08 R.
  Funnel A: 420,480 → bias 138,984 → premium 68,733 → POI 9,189 → SFP 1,099 → orderflow 739 →
  MSS 161 → filters 52 → TP1 ≥ 1 R 29 → daily 29. Diagnostics: no orderflow −0.056 R (N 47),
  no premium +0.491 R (N 33), not promotable. Report `docs/research/ITER8-PROFESOR.md`, 10 charts
  `docs/screens/iter8/` (D-056).
- Paper variant e "e — Profesor (replika)" = `P8|primary`, version `ed15b337d52e`, a–d unchanged;
  feed keeps the REST taker-buy volume; Telegram + dashboard labels; call journal
  `profesor_calls` + `flowlevels calls add / list / import`; dashboard tab "Porównanie"; weekly
  Telegram line with e's match rate (D-057).
- Cumulative in-sample configurations: **89**. Hold-out runs: **0**.

## HTF zones + spot vs perp CVD (owner, 2026-12-01): display overlays + research shadow log
No rule change: rule-version hashes a–e unchanged (5f187deaebad, 4212db816bd3, 8d6c2744357c,
b4d08eeff602, ed15b337d52e; test `test_rule_hashes_unchanged_by_shadow_section`), no ledger reset,
no new Telegram alert, paper engine untouched (D-058).
- Config section `shadow` (outside every rule hash); package `flowlevels.shadow` (`htf`, `cvd`,
  `spot`, `log`, `service`, `validate`, `view`).
- HTF zones (4H / 1D, `method4.zones` pattern, no 168 h expiry, fresh until the first 1m touch,
  150-day lookback). Dashboard: fresh zones on every timeframe with a 2px border and labels
  "strefa 4H" / "strefa D", nearest above / below as edge labels, mitigated ones with "pokaż
  zużyte strefy", side card "Strefy HTF". BTC has no unmitigated zone near 64k (those there
  were touched 2026-11-14 / 11-23).
- Spot store `data/spot_klines/` (11 MB): history 2026-09-28 … 2026-11-30 from data.binance.vision
  (92,160 minutes per symbol, archive times in microseconds), live REST feed in the new service.
  Validation BTC / ETH vs spot aggTrades: correlation 1.000000 (`data/reports/spot-validate-20261201.json`).
- Dashboard CVD pane under the price chart: "CVD spot" / "CVD perp" (UTC day reset or rolling 24 h),
  badge for the last 60 min ("spot prowadzi" / "perp prowadzi" / "zgodne" / "rozbieżne").
- Shadow log `data/shadow/shadow.sqlite`: `htf_zone_touches` (488 rows at first fill) and
  `htf_swing_events` (657), from 2026-09-28 (= B start; hold-out never logged), recomputed every
  5 min by `flowlevels shadow` (new unit `deploy/systemd/flowlevels-shadow.service`; 2.3 s per
  cycle, peak 0.26 GB). Perp taker gap 2026-11-27 00:00 – 11-30 14:46 UTC (null perp delta).
- BACKLOG: two 30-trade-review entries (HTF zones as POI; spot-vs-perp divergence filter),
  pre-registered iterations only. 18 new tests.
- Deploy: restart `flowlevels-web`; install and start `flowlevels-shadow` (as root).

## Dashboard black page + perp gap finalize (owner, 2026-12-01) — D-059
No rule change: hashes a–e unchanged, no ledger reset.
- Root cause of the black page (iPhone Safari): no Cache-Control / no asset version, so Safari
  could combine the new `app.js` with a cached pre-D-058 `charts.js`; the missing named export
  stops the ES module from linking and the app never starts. Fixed with versioned URLs + import
  map, `no-cache` revalidation, a non-blocking boot, page/panel error cards and a boot guard that
  shows and reports (`/api/client-error`) any start-up failure.
- `flowlevels.web.smoke` (+ `tests/test_web_smoke.py`): every tab on iPhone and desktop viewports.
  Live service before the fix: PASS in Chromium (the failure needs a stale cache); with the old
  `charts.js` injected: blank page reproduced; after the fix the same case shows an error card.
- `klines.fill_month` atomic (temp + fsync + os.replace, old partials removed after) — 3 tests.
- `flowlevels klines-finalize` + user cron `17 6 * * * …/deploy/cron/klines-finalize.sh`:
  2026-11 monthly archive still 404 on 2026-12-01 11:38 UTC (all 6 symbols pending). When it is
  published the job verifies Nov 1–29 against `2026-11.partial-29.parquet`, stores the month,
  removes the partial, and is a no-op afterwards. `flowlevels-shadow` then repairs the one row
  whose window overlaps the Nov 30 gap (ETHUSDT swing 11-30 15:31) on its next cycle; the BNBUSDT
  swing 2026-09-28 00:19 stays null by design (pre-window before `log_start`).
- Deploy: restart `flowlevels-web` (new app code, `/api/client-error`). No other service.

## CVD day reset + price-chart autoscale (owner, 2026-12-01) — D-060
No rule change: hashes a–e unchanged, no ledger reset.
- CVD points are now the value at each bar's open time: 00:00 UTC is exactly 0 for spot and
  perp, and each day is its own line ending with the day total at the next 00:00. No missing or
  duplicated minutes around 2026-12-01 00:00 (BTC / ETH, both sources). The perp drop after
  00:00 and the jump about 01:45–02:00 are real flow (aggTrades agree).
- `flowlevels cvd-check`: plotted CVD vs aggTrades, BTC / ETH 2026-11-30 23:00 – 12-01 01:00 UTC,
  max deviation 7.3e-12 (ETH perp), 0.0 at 00:00 (`data/reports/cvd-check-20261201.json`).
- Price chart: autoscale = candles + indicators near them only; the price axis cannot be
  dragged (a drag had switched autoscale off: candles squeezed to 26 % of the height).
- Tests: CVD value / day-total / payload tests, aggTrades cross-check test, browser test (scale
  share, axis drag, `nearRange`, CVD lines start at 0 at each 00:00); smoke test PASS.
- Navigation race (a stale refresh writing into the next page) fixed with a fresh host per
  navigation; the smoke test gained a rapid tab-switching pass. Real-data smoke: 3/3 PASS.
- Deploy: restart `flowlevels-web`.

## Price-scale control, CVD gaps, multi-exchange BTC flow, full-width desktop (owner, 2026-12-01) — D-061
No rule change: hashes a–e unchanged, no ledger reset.
- Chart: AUTO button (drag on the price axis switches autoscale off visibly; click / double-click
  restores), "zakres 4H" on 15m / 30m / 1h, lazy older bars on scroll-left back to the 4H chart's
  start (CVD follows).
- CVD: partial windows drawn dimmed / dashed with "niepełne dane (X%)" instead of hidden.
- New service `flowlevels-xflow` (BTC): Coinbase / Bybit / OKX / Bitfinex taker flow per minute,
  Bitfinex margin L/S; Bybit / OKX backfilled from 2026-09-28; Coinbase / Bitfinex from
  2026-12-01 13:52 UTC. Validation vs exchange candles: volume exact (rel. diff <= 1.9e-14);
  reports `data/reports/xflow-validate-*.json`. Dashboard: four toggled CVD lines, margin pane,
  extended badge; shadow log gains the new delta / margin columns.
- Desktop full width (side panel 380 px); mobile layout unchanged (geometry test + baseline diff 0).
- Smoke: 390×844, 1440×900, 2560×1440 on real data PASS (no horizontal scroll, no overlapping
  labels in the bars).
- Deploy: install and start `flowlevels-xflow` (new unit), restart `flowlevels-web` and
  `flowlevels-shadow`.

## Paper variant f "f — Profesor v2" (owner, 2026-12-01) — D-062 (pre-registration), D-063
- Pre-registered D-062 and committed it before any code. f = `P8|v2` = D-055 with: daily-only
  bias, liquidity levels (prior / current-day Asia, London, NY highs / lows, prior-day and
  developing VAH / VAL) as POIs and SFP references, perp-delta orderflow alternative, 15m MSS
  within 90 min, liquidity levels + HTF zones among the targets. Config `iteration8v2`.
- Rule versions a–e unchanged; f `bf7291f9c639` (new ledger from the next `flowlevels-paper`
  start). D-055 output identical before / after the refactor; engine = research parity test.
- Dashboard (label, colour `#bef264`, rule list), Porównanie tab, call matching and a weekly
  Telegram line for f. New CLI: `p8-explain` (per-bar rule results), `iter8v2-run`.
- Replay of the 2026-12-01 11:10 UTC BTC short call: **not taken**; every rule up to the
  orderflow passes on the 11:00 bar; blocked by (d) — the 15m close below the sweep-leg swing
  (60888.3) came at 13:30 UTC, 135 min after the SFP (> 90 min). No rule change.
- Informational backtest (`docs/research/ITER8-V2.md`): A N 496, −0.183 R, CI [−0.278, −0.085];
  B N 76, −0.192 R; top-3 dependence: A −0.216 R without the 3 best. Reference verdict (D-055
  thresholds): KILL. f runs in paper anyway (owner). Cumulative configurations 90; hold-out 0.
- Deploy: restart `flowlevels-paper` and `flowlevels-web`.

## `P8|v3` "Profesor v3" + chart / CVD redesign (owner, 2026-12-01) — D-064 (pre-registration), D-065
- Research: `P8|v3` = f with (1) the setup = second sweep of a London high / low or VAH / VAL
  (from 10:00 UTC, ≥ 2 × 15m after the first, no close beyond in between) and (2) the TS = the
  nearest internal 15m swing between the two sweeps. `flowlevels iter8v2-run --v3`,
  `flowlevels p8-explain --variant v3`. Replay of the 2026-12-01 call: not taken (change 1:
  the 11:00 bar is not a second sweep). Backtest (`docs/research/ITER8-V3.md`): A N 123,
  +0.000 R, 90 % CI [−0.200, +0.203]; B N 16, −0.010 R. **KILL** by the D-064 rule (mean ≤ 0
  and CI lower bound ≤ −0.1 R): no paper variant g. Bootstrap cluster order made deterministic
  (re-run, same decision); cumulative configurations 91; hold-out runs 0.
- Chart: HTF 4H / D zones merged per side (gap < 0.25 × ATR(4h)), nearest 3 above / 3 below
  by default (toggle „wszystkie strefy HTF”), D vs 4H styling, right-edge labels only (merged
  under 14 px), edge pills for the nearest off-screen band, tooltip lists the zones.
- CVD (BTC): Binance / Bybit / OKX perp lines, optional „Perp suma” (n/3 giełd), validated
  palette (spot cool, perp warm), partial = dimmed solid, gaps ≥ 5 min shaded with a tooltip
  and never bridged, „zbieranie danych od HH:MM”, optional „słupki delta”; Bitfinex margin
  pane as mirrored bars with a fixed height.
- Tests: `tests/test_iter8_v3.py` (rules, no lookahead, a–f unchanged), browser tests for
  ≤ 6 HTF bands / no overlapping labels and the new CVD styling; QA on real data at 390 /
  1440 / 2560 px (6 symbols × 4 timeframes). Deploy: restart `flowlevels-web` only.

## Monochrome candles (owner, 2026-12-02) — D-066, display only
- Candle colours defined once (`--candle-*` in `theme.css`, read by `flowlevels.chartstyle`):
  up #f2f2f2, down black with a 1px #d0d0d0 border, wicks #bdbdbd; green / red only for
  meaning. Dashboard chart page + trade detail, Telegram images, paper-trade PNGs, research
  charts and the sanity plot (the PNGs now use the dashboard's dark surface). Zoomed far out
  (< 5 px per bar) down bars turn mid grey (#6e6e6e) so direction stays readable.
- Tests: `tests/test_chartstyle.py` (tokens, renderer, no direction colours), browser check of
  the candle series options (normal and thin). Smoke PASS at 390 / 1440 / 2560 px.
  Deploy: restart `flowlevels-web` and `flowlevels-paper` (Telegram images and trade PNGs).
- 4H EMA50 → violet #d32dfd everywhere (D-067): chosen by ΔE / colour-blind simulation search
  against zones, variants, CVD venues, status and candle colours; contrast 3.4:1 on up and
  5.6:1 on down bodies. Amber / gold rejected (too close to the testing zone, variant e, OKX;
  1.3–2.2:1 on white candles). Daily EMA stays grey dashed. Test in `tests/test_chartstyle.py`.

## Variant g "Profesor 1m" + call annotator + 1m / 5m (owner, 2026-12-02) — D-068 (pre-registration), D-069
- `strategies/method9.py` implements rules R1–R11 in top-down order:
  1. daily bias;
  2. session volume profile from 13:30 UTC of the previous day, b / P shape;
  3. a 1h / 30m / 4H / D zone at VAH / VAL ± 0.25 ATR, with price inside it;
  4. 1m fractal sweep, 1m CVD divergence, 1m shift within 15 min;
  5. limit order at the broken level, maker, filled only when traded through by 1 tick;
  6. TP1 ≥ 3 R for 50 %, then BE + fees, a runner and a time stop.
- Paper ledger g, hash 741076df4992; hashes and ledgers of a–f unchanged. Telegram images and
  the trade PNG are on 1m; dashboard colour #f9a8d4.
- Backtest (informational, `flowlevels iter9-run`, `docs/research/ITER9-G.md`): A+B N 78, win
  17.9 %, mean −0.467 R (−10.3 bps); fill rate A 81.7 %, B 87.1 %; cost 0.345 R per trade.
- Replay: call #1 is blocked by R5 (no zone at the VAH). For call #2, g takes its own 12:04
  short inside the call zone, which is stopped out.
- `flowlevels calls annotate [--id N | --all]` writes a feature card per call (JSON + markdown)
  to `docs/research/calls/`, plus `SUMMARY.md`. No-lookahead test: `tests/test_annotate.py`.
- Porównanie:
  - an e / f / g table: match rate, trades, win rate, BE share, mean net R, cost R per trade,
    and g's limit fill rate;
  - the same lines in the weekly Telegram report;
  - an expandable card per call: a 1m chart (call zone, POIs, session VAH / POC / VAL, sweep,
    entry / SL / TP) and the 1m Binance perp CVD.
- 1m / 5m, BTC only:
  - chart page: POIs, HTF zones, session profile lines and a side card, AUTO / zakres 4H,
    markers, synced CVD and margin panes, lazy older bars;
  - a 1m / 5m switch in the BTC trade detail.
  - Render takes < 0.1 s after the data arrives at 390 / 1440 / 2560 px; smoke PASS.
- Tests: `tests/test_paper_g.py` (11), `tests/test_annotate.py`, and web tests for 1m / 5m,
  trade bars, the call chart and the compare table.
- Deploy: restart `flowlevels-paper` (ledger g, Telegram) and `flowlevels-web` (dashboard).

## Profesor plans, his zones vs ours, CVD by source (owner, 2026-12-02) — D-070, research tooling
- Journal: `flowlevels calls add --kind plan|entry` (default entry; the 2 logged calls are
  entries). Plans match our entries in the 48 h after them; the match rate counts entries only.
  Porównanie shows a "plan" badge and an overlap badge per call.
- Annotator cards (`flowlevels calls annotate --all`, `docs/research/calls/`) now include:
  - his zone vs every zone / level type of ours at the call;
  - for plans, the 48 h reach / MFE / MAE and the variants trading there;
  - the CVD condition at the sweep for 6 sources × 2 methods (aggressor, TradingView-style;
    Binance spot from 1s klines);
  - first / second sweep within 60 min.
- SUMMARY.md: coverage per zone type, "brak odpowiednika" cases with a 5m chart, and the
  source × method agreement table.
- Results (2 calls, descriptive only):
  - #1: covered 48 % by a touched 30m zone; no HTF / session-profile / level counterpart
    inside.
  - #2: covered 100 % by a 30m and a 1H zone plus the prior-day NY low inside.
  - H1/M30 covers 2/2; sesje high/low 1/2; HTF, session profile, pd/pw and nPOC 0/2; no
    "brak odpowiednika" case yet.
  - Entry sweep: #1 first; #2 third push within 60 min (19 min after the previous one; the swept
    swing was itself made by a sweep at 11:49).
  - CVD agreement: no source × method agrees on both calls. #1 "czerwone": Binance perp
    aggressor, Bybit perp aggressor, Binance spot TV (1s). #2 "bearish div 1m": OKX perp
    aggressor and combined perp aggressor only. For #2 the 5-min "red" check is unknown (sweep
    minute 12:21, call 12:22).
- Tests: `tests/test_calls_plans.py` (11, incl. CVD checks unchanged when minutes ≥ t change,
  and plan overlap unchanged when candles after t change), web compare kind / overlap.
- Deploy: restart `flowlevels-web` (Porównanie badges, card lines). `flowlevels-paper` gets the
  `kind` column on its next start (migration). No rule, hash or ledger change.

## His view of a call: perp CVD combinations, profile anchor, zone touches (owner, 2026-12-02) — D-071, research tooling
- Cards (`flowlevels calls annotate --all`, `docs/research/calls/`) add:
  - Binance perp CVD for 3 methods (aggressor, TV-1s, TV-1m) × 2 units (BTC, USDT) × 4 anchors
    (00:00, 20:00, 13:30 UTC, 6 h window), with divergence / "czerwone" checks and a chart
    `charts/call-N-cvd.png`. Aggressor / TV-1m from 1m klines with taker-buy; 1s bars
    (`research/perp1s.py`, cached in `data/research/perp_1s`) only ±45 min around the sweep,
    10-min fetch budget per call;
  - session profile per anchor (20:00, 00:00, 13:30, 22:00 UTC, rolling 24 h) vs his drawn VAH
    (`docs/research/calls/drawn.json`);
  - touch history of our overlapping zones and of his zone (7 d).
- SUMMARY.md: "Zone reuse", "Binance perp CVD … agrees", "His session-profile anchor"; the old
  per-venue table is kept as secondary reference.
- Results: #1 "czerwone" = aggressor and TV-1s in every unit / anchor (TV-1m no); #2 divergence
  not at our 12:07 swing (TV-1m shows it against the 11:57 high, exploratory). VAH: 20:00 UTC
  fits #2 (+10) / #3 (+30), not #1 (+280); 00:00 UTC lowest mean miss (67). Our overlapping
  zones: 0 prior touches each; his zones: 7 / 31 / 25 visits in the prior 7 days.
- Tests: `tests/test_hisview.py` (REST paging + window-only fetch + deadline, 1m/1s deltas,
  anchor periods, no lookahead, profiles, touches, taker fill).
- Deploy: nothing to restart (research tooling only).

## Readable chart, his indicators, divergence shadow log (owner, 2026-12-02) — D-072, display + shadow logging
- Zones: tag in every band ("▼ SHORT · 1H · świeża", "▲ LONG · 4H · testowana", "połączone ×n"),
  supply red / demand green everywhere, zones against the daily bias at 40 % and tagged
  "przeciw biasowi"; same tags in the side panel.
- Levels: session VAH/POC/VAL (now all six symbols) sky blue solid, pd grey dotted, pw light grey
  dashed, short names, labels < 14 px apart merge. "widok prosty" (default < 768 px) / "pełny";
  collapsible legend and indicator chips. One label space per pane: no text overlaps a pill or
  another label.
- His indicators (toggles): killzones + session high / low until taken, big trades (Binance perp
  prints ≥ BTC 1M etc.; live via the xflow service on the routed `/market` WS, 3 days from the
  archive), VRVP, 4H / D candle inset, VWAP ±1/2σ, Binance perp OI 5 min pane (shadow service,
  `data/oi/`, 29 days). Endpoint `/api/overlays/{symbol}/{tf}`.
- Divergences: confirmed 3/3 fractal, never repainted; 5m / 15m / 1h (+1m BTC); perp CVD, spot CVD,
  RSI, OI, spot vs perp; per-type toggles (default CVD + OI), ≤ 3 per type, "prosty" only at zones.
- Shadow log: `divergence_events` in data/shadow/shadow.sqlite, 40,389 events since 2026-09-28
  (backfill 71 s, 383 MB RSS); the shadow service refreshes it once per UTC hour.
  `docs/research/DIVERGENCES.md`: every type × tf "all" cell is 40–54 % hit, mean moves within
  ±0.3 ATR(1h): no edge visible; no conclusion drawn (BACKLOG: review at 30 trades).
- Fixes found on the way: big-trade WS default was the unrouted fstream root (silent for
  aggTrade, D-021) → `/market` + config check; the paper Store's shared connection now runs each
  statement under a lock (dashboard threads raced: sqlite3.InterfaceError).
- Screens: `docs/screens/d072/{before,after}-btc-{1m,15m,4h}-{390,1440,2560}.png`; renders
  33–98 ms (mobile < 1 s).
- Tests: `tests/test_divergence.py` (no repaint, no lookahead in context and overlays, OI paging,
  big-trade prints), `tests/test_web_smoke.py::test_simple_view_default_on_mobile_labels_apart`
  (≤ 8 level labels, no overlaps, render < 1 s, re-entering the page).
- a–g hashes unchanged (5f187deaebad … 741076df4992). Deploy: restart flowlevels-web,
  flowlevels-shadow, flowlevels-xflow.

## Chart readability v2 (owner, 2026-12-03) — D-073, display only
- Audit first: 156 screenshots (26 symbol × timeframe cases × desktop 1440 / wide 2560 / mobile
  390 × prosty / pełny) before and after, `docs/research/UI-AUDIT.md`; curated pairs in
  `docs/screens/ui-v2/`, full sets in `data/research/ui-audit/` (not in git).
- Price labels moved onto the price axis with a budget (≤ 10 pełny / ≤ 6 prosty, by priority;
  the rest on hover; phones: price only). Lines 1 px, dashed only for previous periods; layer
  order zones / VRVP / VWAP fill / levels below the candles, labels on top.
- Sessions today + yesterday in three muted hues, name once, high / low until taken. VWAP current
  session, σ bands as fills. VRVP right-aligned at the axis (≤ 15 %). HTF strip of 4H / D
  candles right of the newest candle on the same price scale (replaces the inset).
- Zones merged per side (POI + HTF), nearest 3 above / 3 below, tested lighter, against bias
  40 %. Big trades: top 30 (phones 12), tooltip. Divergences 1 px, ≤ 3 per type.
- One "Wskaźniki" panel + presets Profesor / Czysty / Orderflow; default ranges per timeframe;
  compact CVD legend row with warning icons and a "linie" menu; 11 / 13 px type scale.
- Bug fixed: XRP / DOGE session profile showed POC 5.0 / VAL 0.0 (variant g's BTC row size used
  for every symbol on the dashboard); now a price-share row for symbols g does not trade.
- After (156 shots): axis labels ≤ 10 / ≤ 6 everywhere (mean 9.8–9.9 pełny vs 11.5–12.6
  pills before), 0 overlaps, no errors, HTF strip in every shot with 12 px candles, render max
  397 ms (mobile ≤ 187 ms).
- Tests: `test_simple_view_default_on_mobile_labels_apart` (axis labels ≤ 6 / ≤ 10, no
  overlaps, HTF strip candles ≥ 10 px, mobile render < 1 s), `test_indicator_panel_and_presets`.
- a–g hashes unchanged (5f187deaebad … 741076df4992). Deploy: restart flowlevels-web.

## D-073 reverted, three targeted changes (owner, 2026-12-03) — D-074, display only
- The D-072 look (941e0e6) is back: `static/` and the web smoke tests restored; the D-073
  session-profile fix (per-symbol row; XRP / DOGE no longer POC 5.0 / VAL 0.0) is kept.
- Świece HTF: strip right of the newest candle on the same price scale, 4 × 4H + 3 × D (3 + 2 on
  narrower panes), 12 px candles, open time under each, forming candle outlined; not drawn when
  the candles would keep < 40 % of the pane (390 px phones).
- Session highs / lows: today and yesterday only; taken ones end at the taking candle, no label.
- Default ranges 1m 6 h · 5m 1 d · 15m 2 d · 30m 3 d · 1h 6 d · 4h 30 d.
- Used (tested / invalidated) zones: no labels in the chart body.
- Before / after BTC + ETH 30m (2560 / 1440 pełny, 390 prosty): `docs/screens/d074/`; no page
  errors, no overlapping texts, nothing drawn inside the strip.
- a–g hashes unchanged (5f187deaebad … 741076df4992). Deploy: restart flowlevels-web.

## Session levels labelled at the left (owner, 2026-12-04) — D-077, display only
- Session VAH / POC / VAL lines now start at the session anchor (13:30 UTC of the previous UTC
  day) and carry a small sky-blue pill at their left end ("sesja VAH 53,710.0"; "VAH s" on
  phones), pinned to the left edge (right of VRVP when it is on) when the anchor is out of view;
  close pills stack with a leader; off-scale ones are pinned with an arrow. They are no longer
  right-edge pills (before: "sesja POC · pd VAL 51.6k" merged on phones).
- `docs/research/LEVELS.md`: how session (volume profile) and pd / pw (TPO) levels are computed;
  all independent of the chart timeframe (checked live on every symbol and timeframe).
- Screens `docs/screens/d077/` (BTC 30m / 1h at 2560 and 390, ETH 30m at 2560, before / after;
  after also VRVP on, 4h, 1m, phone simple view, XRP 1h): no page errors, no overlapping labels.
- a–g hashes unchanged. Deploy: restart flowlevels-web.

## Zones by chart timeframe, effective stops, shadow exits (owner, 2026-12-04) — D-076, display + shadow
- Zones by chart timeframe: 1m / 5m 30M + the nearest 1H above / below, 15m / 30m 30M + 1H,
  1h 1H + 4H, 4h 4H + D. Overlapping same-side zones are merged ("▼ SHORT · 1H+4H ·
  połączone ×6" on BTC 1h, which used to show many overlapping SHORT 30M / 1H / 4H bands);
  at most 3 above / 3 below. "wszystkie strefy" shows every timeframe and is remembered.
  "Fresh POIs" shows the same set ("filtr: 1H + 4H · pokaż wszystkie").
- Open positions show the stop in force now: trail / break-even / initial, with "zabezpiecza" /
  "ryzyko" in net R, a marker on the rail and an amber dashed line on the chart. Telegram once
  when a trail first passes the entry. XRP short (c) at 14:52 UTC: trail 0.83684 (low 0.8082 +
  1.5 × ATR(1h) 0.019093), which locks in +1.55 R net. Variant c never moves the stop to
  break-even on its own (`docs/research/EXIT-SHADOW.md`).
- Shadow exit comparison E0–E7 for all 18 paper trades (`exit_shadow`, Performance table,
  weekly line). E3 / E1 reproduce a, c / e, f exactly. N ≤ 8 per variant, so the table is
  noise until the 30-trade review.
- Screens `docs/screens/d076/` (BTC 1h / 15m / 30m / 4h at 2560 and 390, before / after; ETH
  1h, BTC 1m / 5m, all zones, XRP 30m with the trail line, positions, performance): no page
  errors, no overlapping labels.
- Call #5 annotation (`docs/research/calls/call-5.*`, from the owner's annotate run) committed
  with this step.
- a–g hashes unchanged. Deploy: restart flowlevels-web, flowlevels-paper, flowlevels-shadow.

## HTF candles, volume bubbles, grouped toggles (owner, 2026-12-03) — D-075, display + shadow
- Świece HTF (off by default): two HTF sets by chart TF (1m 15m + 4H, 5m 1H + 4H, 15m–1h 4H + D,
  4h D + W), 4 candles each (3 on narrower panes), TF label and "zamknięcie za …" countdown
  under each set; linie HTF: forming open, previous high / low, CRT ▼ / ▲ marks.
  `docs/research/HTF-CANDLES.md` lists the indicator's features and what we replicate.
- Volume bubbles (duże transakcje): Binance + Bybit perp taker volume per bar × ≈ 5 bp bucket,
  over the day's top-0.5 % threshold (7 previous days); ≤ 30 per range (12 on phones), pie =
  buy share. Store `data/bubbles/`, 9 days backfilled for all six symbols (≈ 4 MB);
  live via flowlevels-xflow. Shadow table `big_bubbles` (889 rows 11-26 → 12-03 at first run).
- Toggle row: WIDOK / NAKŁADKI / PANELE / DYWERGENCJE frames, unique names, tooltips, equal
  chips, phones scroll sideways; unavailable chips hidden.
- Call cards re-annotated with bubbles around the entry (`docs/research/calls/`).
- Call #4 (BTC short 12-03 16:13, zone 54,750–55,050): "brak odpowiednika", no zone of ours on
  the same side covers his zone (nearest 30m supply 55,371–55,992, 0.23 ATR above); only the
  developing NY high 55,029.4 lies inside it. Session profile 20:00 / 00:00 anchors: VAH 56,130 /
  55,910, POC 52,925 for both, so his zone lies between POC and VAH, 0.6–0.8 ATR under VAH.
  CVD: Binance perp rose over the swing → sweep leg (+617 BTC; all perps +1,599), no
  divergence; over 60 min all perps +3,748, the last 30 min −1,091, so "CVD falling through the
  whole bounce" holds only for the last half hour; after the 16:05 sweep CVD fell in every
  source. Bubbles (Binance from 1s bars only; Bybit for 12-03 is not published yet, so sizes
  are understated): bounce bubbles buy-heavy (15:18–15:34, 64–73 % buy); at the 16:05 sweep of
  the NY high 497 BTC at 54,975–55,000 with 52 % buy (two-sided); 16:12 479 BTC at 54,325 with
  46 % buy. Stop 55,000 sat under the sweep extreme 55,029.4. Our e / f blocked (premium), g
  blocked (inside_poi). Re-run `flowlevels calls annotate --id 4` after the Bybit archive for 12-03.
- Screens `docs/screens/d075/` (row at 2560 / 1440 / 390; BTC 1m / 5m / 30m / 4h and ETH 30m at
  2560 / 1440, świece HTF on / off): no page errors, no overlapping chips or labels.
- a–g hashes unchanged. Deploy: restart flowlevels-web, flowlevels-xflow, flowlevels-shadow.
