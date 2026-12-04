#!/bin/sh
# Daily (user cron): swap data/klines_taker/<SYM>/2026-11.partial-29.parquet for the November
# monthly archive once Binance publishes it, after checking Nov 1-29 match the partial.
# No-op once every symbol has its month file. Log: logs/klines-finalize.log (gitignored).
cd "$(dirname "$0")/../.." || exit 1
mkdir -p logs
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" PYTHONDONTWRITEBYTECODE=1
{
  date -u +"%Y-%m-%dT%H:%M:%SZ start"
  nice -n 10 uv run --frozen flowlevels klines-finalize --taker --month 2026-11 \
    --symbols BTCUSDT ETHUSDT SOLUSDT BNBUSDT XRPUSDT DOGEUSDT
  echo "exit $?"
} >> logs/klines-finalize.log 2>&1
