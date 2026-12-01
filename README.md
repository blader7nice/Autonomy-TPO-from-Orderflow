# FLOWLEVELS

Orderflow confirmation at key levels (TPO / volume profile / VWAP / prior ranges) for
BTCUSDT and ETHUSDT perpetuals on Binance USD-M Futures.

The research question: does an orderflow confirmation at a level (absorption, exhaustion,
imbalances, delta divergence) improve trade outcomes compared with an unconfirmed touch of
the same level? The answer comes from a historical out-of-sample hold-out (primary
decision) and is then confirmed by a live forward test. See `docs/SPEC.md`.

Start here: `AGENTS.md` (hard rules), `PROGRESS.md` (status), `docs/SPEC.md` (design).

## Development

```bash
uv sync                 # install pinned env (uv.lock)
make check              # ruff + mypy + pytest
uv run flowlevels info  # version, commit, config hash
```

Everything in this repo is built and tested against recorded/synthetic fixtures. Real
Binance data is only processed on the VPS (see below).

## Running on the VPS

Real-data steps run on the Hetzner VPS (EU; Binance futures blocks some regions). Run them
in this order, from the repository root, after `cp .env.example .env` and editing it.

| Step | Command | What it does | Phase |
|---|---|---|---|
| 0 | `uv sync --frozen` | Install the pinned environment | 0 |
| 1 | `make verify-api` | Probes the real Binance REST/WS/data.binance.vision endpoints and checks every assumption marked UNVERIFIED in `docs/DATA_SOURCES.md`. **Must pass before anything else.** | 1 |
| 2 | `make bootstrap` | Downloads the last 30 days of aggTrades for BTCUSDT and ETHUSDT (with checksum verification), builds 1m footprint and 1m OHLCV, deletes raw files, prints the ID-gap report, disk use and timing | 1 |
| 3 | `make validate-klines` | Compares 1m OHLCV rebuilt from aggTrades with Binance 1m klines for the bootstrapped days | 1 |
| 4 | `make live-smoke` | Runs the live collector for 1 hour (default), with gap backfill, and writes a gap/reconnect report | 1 |
| 5 | `make levels TS=2026-11-20T14:00` | Prints levels, zones and the footprint of the bar at a timestamp | 2 |
| 6 | `make sanity-plots` | Writes PNGs of 3 random clean days (plus 2026-11-17) with levels and VWAP bands to `docs/sanity/` | 2 |
| 7 | `make levels-stats` | Levels/zones per day and zone widths over all clean sessions, to `docs/sanity/levels-stats-<date>.md` | 2 |
| 8 | `make bootstrap DAYS=88` | Extends history to the 60-day tuning window plus ~4 weeks of warm-up (levels, baselines); repairs archive holes from the raw trades archive (D-032) | 3 |
| 9 | `make backtest` | 60-day tuning run: 36-config grid, in-sample `data/research/runs/<id>/REPORT.md` (copied to `docs/research/`). Never touches the hold-out | 3 |
| 10 | `make holdout` | **Single** hold-out run on the 9 months before the tuning window, frozen thresholds | 3b |

Environment variables are documented in `.env.example`. Variables can be overridden per
command, for example `make bootstrap DAYS=7 SYMBOLS=BTCUSDT`.

The commands for later phases are added here as each phase is completed.

### Paper forward test (ITERATION-5 variants a–d + ITERATION-8 variants e and f, no orders)

Rules and decision rules: `docs/PAPER_TEST.md`. Install, Tailscale and `.env`: `docs/DEPLOY.md`.

| Command | What it does |
|---|---|
| `flowlevels paper-run` | Paper engine (systemd unit `flowlevels-paper`): 1m REST klines every minute → research code → SQLite ledger, Telegram alerts |
| `flowlevels web` | Read-only dashboard on 127.0.0.1:8080 (unit `flowlevels-web`), opened through `tailscale serve` |
| `flowlevels telegram-test` | Sends one test message with the `.env` Telegram settings |
| `flowlevels telegram-preview [--dry-run] [--symbol SOLUSDT] [--only entry exit weekly]` | Renders and sends one sample entry, exit and weekly Telegram message (marked PODGLĄD) from the newest ledger trade |
| `flowlevels verify [--no-rest] [--json]` | Independent cross-check of the engine's chart values (bars, EMA50s, TPO levels, zones, bias) and of the stored candles vs Binance REST; exit 1 on a mismatch |
| `flowlevels zones [--symbols ...] [--days N] [--json]` | Zone audit: every H1/M30 demand/supply zone of the last N days (default `paper.zone_history_days`) with creation, bounds, state and the time and reason of its last change, checked against the independent reference; exit 1 on a mismatch |
| `flowlevels p8-explain --variant f --symbol BTC --side short --from 2026-12-01T10:00 --to 2026-12-01T12:30` | Rule-by-rule result of variant e or f per 15m bar on the stored candles (why a logged call was or was not taken; diagnostics only) |
| `flowlevels iter8v2-run` | Variant f (`P8\|v2`, D-062): informational backtest on A and B → `docs/research/ITER8-V2.md` |
| `flowlevels iter6-run` | ITERATION-6: imbalance state tags of the stored trades + the pre-registered F1/F2 filter test (D-052) |
| `flowlevels iter7-run` | ITERATION-7: Initial Balance state tags (UTC, London, New York) of the stored trades + the pre-registered G1/G2 filter test (D-053) |
| `flowlevels klines-fill --taker` | 1m taker-buy volume from the Binance kline archives into `data/klines_taker/` (ITERATION-8 orderflow, D-054) |
| `flowlevels klines-finalize --taker --month 2026-11 --symbols …` | Swap a month's partial file for the monthly archive once published, after checking it matches (daily user cron `deploy/cron/klines-finalize.sh`, log `logs/klines-finalize.log`; no-op when done, D-059) |
| `flowlevels cvd-check --start 2026-11-30T23:00 --end 2026-12-01T01:00` | Plotted CVD (day mode) vs spot / perp aggTrades over a window containing midnight (archive + paced REST; D-060) |
| `python -m flowlevels.web.smoke --url http://127.0.0.1:8080` | Dashboard smoke test: every tab, iPhone + desktop viewports, fails on console errors / failed requests (Playwright Chromium in `.cache/`) |
| `flowlevels iter8-run` | ITERATION-8 "El Profesor replica": data check, the pre-registered backtest (primary + 2 diagnostics), funnel, verdict, report `docs/research/ITER8-PROFESOR.md` (D-055, D-056) |
| `flowlevels calls add --ts 2026-11-27T15:07 --symbol BTC --side short --zone 97000-97400 [--entry --sl --tp] --note "..." [--source "discord 2026-11-27 15:07"]` | Add one Profesor call to the journal (`profesor_calls` in the paper DB, D-057) |
| `flowlevels calls list` · `flowlevels calls import FILE.csv` | List the calls with their matches per variant and match rates · import a CSV (`ts_utc,symbol,side,zone,entry,sl,tp,note,source`) |
| `flowlevels shadow [--once]` | Spot 1m kline feed (`data/spot_klines/`, REST `/api/v3/klines` every minute) + research shadow log `data/shadow/shadow.sqlite` (HTF zone first touches and 4H swing take-outs with reaction and spot / perp delta); systemd unit `flowlevels-shadow`; display / research only (D-058) |
| `flowlevels xflow [--no-backfill]` | Multi-exchange BTC taker flow (D-061): Coinbase / Bybit / OKX / Bitfinex public trade streams -> 1m taker buy / sell (`data/xflow/<source>/`), Bitfinex margin longs / shorts every 5 min, Bybit / OKX archive backfill every 6 h in a child process; systemd unit `flowlevels-xflow`; display / research only |
| `flowlevels xflow-backfill [--start --end --sources bybit okx margin]` | One-off archive / margin history fill (stop `flowlevels-xflow` first: one writer) |
| `flowlevels xflow-validate --start 2026-12-01T13:50 --end 2026-12-01T14:23 [--out]` | xflow minutes vs each exchange's own 1m candles: volume correlation / relative difference, delta vs candle return |
| `flowlevels spot-fill --start 2026-09-28 --end 2026-11-30` | Spot 1m klines + taker-buy volume from data.binance.vision (stop `flowlevels-shadow` first; refuses days before `shadow.log_start`) |
| `flowlevels spot-validate [--symbols BTCUSDT ETHUSDT] [--minutes 60] [--out FILE]` | Spot kline delta vs spot aggTrades over the last N minutes (D-058) |
| `flowlevels paper-ref-run` | The one-time reference backtest of the four variants on A and B (D-046) |
| `flowlevels paper-demo-db` + `flowlevels web --db data/paper/demo/paper/paper.sqlite --port 8090 --demo` | DEMO dashboard (window B replayed) for screenshots |
| `PLAYWRIGHT_BROWSERS_PATH=.cache/playwright uv run python -m flowlevels.web.screens --url http://127.0.0.1:8090` | Design QA screenshots (desktop 1440 px, mobile 390 px) to `docs/screens/` |

Screenshot tooling on the VPS (no root): `uv run playwright install chromium-headless-shell` with
`PLAYWRIGHT_BROWSERS_PATH=.cache/playwright`; the missing system libraries were unpacked from
`apt-get download` packages into `.cache/pwlibs/` and are passed with
`LD_LIBRARY_PATH=.cache/pwlibs/usr/lib/x86_64-linux-gnu` (`.cache/` is gitignored).

## Test fixtures

All files under `tests/` are synthetic tapes built by `tests/helpers.py` in the
(UNVERIFIED) Binance formats. They are not market data and are used only to test parsing,
aggregation, gap handling and the live state machine.
