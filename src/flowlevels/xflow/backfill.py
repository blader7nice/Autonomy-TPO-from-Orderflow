"""History from free public archives (D-061), aggregated to minutes on the fly; the raw file is
deleted after parsing and never kept.

- Bybit `public.bybit.com/trading/<SYM>/<SYM><YYYY-MM-DD>.csv.gz`: one UTC day per file (T+1);
  columns timestamp (s, fractional), side (taker), size (BTC). Verified 2026-12-01: per-minute
  size sum == Bybit 1m kline volume (max |diff| 1e-14), side vs tick test 98.2 %.
- OKX `/api/v5/public/market-data-history` module 1 (daily, T+2): file "<inst>-trades-<D>.zip"
  covers [D-1 16:00, D 16:00) UTC (UTC+8 days); columns created_time (ms), side (taker), size
  in CONTRACTS (x ctVal = BTC). Verified: size sum == candle `vol` (contracts) = 100 x volCcy.
- Bitfinex `stats1/pos.size:1m:<sym>:long|short/hist` (limit 10000, start/end, 15 req/min):
  margin longs / shorts in BTC, kept on the `margin_every_min` grid.
"""

from __future__ import annotations

import datetime as dt
import gzip
import io
import logging
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO, Any

import httpx
import polars as pl

from flowlevels.config import XflowConfig
from flowlevels.xflow import store

log = logging.getLogger(__name__)
MIN, DAY = 60_000, 86_400_000
CHUNK = 32 << 20  # bytes of CSV per parse batch


def _batches(fh: IO[bytes]) -> Iterator[pl.DataFrame]:
    """Parse a CSV stream in batches of ~CHUNK bytes (header repeated per batch)."""
    header = fh.readline()
    rest = b""
    while True:
        block = fh.read(CHUNK)
        if not block and not rest:
            return
        data = rest + block
        cut = data.rfind(b"\n") + 1 if block else len(data)
        rest = data[cut:]
        if cut:
            yield pl.read_csv(io.BytesIO(header + data[:cut]))
        if not block:
            return


def minutes_from_batches(
    batches: Iterator[pl.DataFrame], ts_ms: pl.Expr, buy: pl.Expr, qty: pl.Expr, t0: int, t1: int
) -> pl.DataFrame:
    """Per-minute taker buy / sell volume over [t0, t1), every minute present (zeros allowed)."""
    parts = []
    for b in batches:
        x = b.select(ts_ms.alias("ts"), buy.alias("is_buy"), qty.alias("q")).filter(
            (pl.col("ts") >= t0) & (pl.col("ts") < t1)
        )
        parts.append(
            x.group_by((pl.col("ts") // MIN * MIN).alias("minute_ts")).agg(
                pl.col("q").filter(pl.col("is_buy")).sum().alias("buy"),
                pl.col("q").filter(~pl.col("is_buy")).sum().alias("sell"),
                pl.len().alias("trades"),
            )
        )
    grid = pl.DataFrame({"minute_ts": pl.int_range(t0, t1, MIN, eager=True)})
    agg = (
        pl.concat(parts).group_by("minute_ts").agg(pl.all().sum())
        if parts
        else pl.DataFrame(
            schema={
                "minute_ts": pl.Int64,
                "buy": pl.Float64,
                "sell": pl.Float64,
                "trades": pl.UInt32,
            }
        )
    )
    return (
        grid.join(agg, on="minute_ts", how="left")
        .with_columns(
            pl.col("buy", "sell").fill_null(0.0),
            pl.col("trades").fill_null(0).cast(pl.Int64),
            pl.lit("archive").alias("src"),
        )
        .sort("minute_ts")
    )


def bybit_day(fh: IO[bytes], day: dt.date) -> pl.DataFrame:
    t0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC).timestamp() * 1000)
    ts = (pl.col("timestamp") * 1000).floor().cast(pl.Int64)
    return minutes_from_batches(
        _batches(fh), ts, pl.col("side") == "Buy", pl.col("size"), t0, t0 + DAY
    )


def okx_day(fh: IO[bytes], day: dt.date, ct_val: float) -> pl.DataFrame:
    """OKX file of `day` covers [day - 1 16:00, day 16:00) UTC."""
    t1 = int(dt.datetime(day.year, day.month, day.day, 16, tzinfo=dt.UTC).timestamp() * 1000)
    return minutes_from_batches(
        _batches(fh),
        pl.col("created_time").cast(pl.Int64),
        pl.col("side") == "buy",
        pl.col("size") * ct_val,
        t1 - DAY,
        t1,
    )


def _btc(rows: pl.DataFrame) -> float:
    return float(rows.select((pl.col("buy") + pl.col("sell")).sum()).item())


def archive_minutes(root: Path, source: str, t0: int, t1: int) -> int:
    df = store.load_minutes(root, source, t0, t1)
    return int(df.filter(pl.col("src") == "archive").height)


def _download(http: httpx.Client, url: str, dest: Path) -> Path | None:
    with http.stream("GET", url) as r:
        if r.status_code == 404:
            return None
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    return dest


def backfill_bybit(
    cfg: XflowConfig,
    root: Path,
    start: dt.date,
    end: dt.date,
    tmp: Path,
    http: httpx.Client,
    stop: Callable[[], bool] = lambda: False,
) -> int:
    n = 0
    day = start
    while day <= end and not stop():
        t0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC).timestamp() * 1000)
        if archive_minutes(root, "bybit_perp", t0, t0 + DAY) < 1440:
            url = f"{cfg.bybit_archive_url}/{cfg.bybit_symbol}/{cfg.bybit_symbol}{day}.csv.gz"
            f = _download(http, url, tmp / f"bybit-{day}.csv.gz")
            if f is None:
                log.info("bybit archive %s not published yet", day)
                break
            with gzip.open(f, "rb") as fh:
                rows = bybit_day(fh, day)  # type: ignore[arg-type]
            f.unlink()
            store.write_minutes(root, "bybit_perp", rows)
            n += rows.height
            log.info("bybit %s: %d minutes, %.1f BTC", day, rows.height, _btc(rows))
        day += dt.timedelta(days=1)
    return n


def okx_listing(
    cfg: XflowConfig, http: httpx.Client, start: dt.date, end: dt.date
) -> dict[dt.date, str]:
    """Day -> download URL from market-data-history (10-day windows, 5 req / 2 s limit)."""
    out: dict[dt.date, str] = {}
    a = start
    fam = cfg.okx_inst.removesuffix("-SWAP")
    while a <= end:
        b = min(a + dt.timedelta(days=9), end)
        ms = [
            int(dt.datetime(x.year, x.month, x.day, tzinfo=dt.UTC).timestamp() * 1000)
            for x in (a, b)
        ]
        r = http.get(
            f"{cfg.okx_rest_url}/api/v5/public/market-data-history",
            params={
                "module": "1",
                "instType": "SWAP",
                "instFamilyList": fam,
                "dateAggrType": "daily",
                "begin": ms[0],
                "end": ms[1],
            },
        )
        r.raise_for_status()
        j = r.json()
        if j.get("code") != "0":
            raise RuntimeError(f"okx market-data-history: {str(j)[:200]}")
        for det in j["data"][0]["details"]:
            for g in det["groupDetails"]:
                if g["filename"].startswith(f"{cfg.okx_inst}-trades-"):
                    d = dt.date.fromisoformat(g["filename"].removesuffix(".zip")[-10:])
                    out[d] = g["url"]
        a = b + dt.timedelta(days=1)
        time.sleep(0.5)
    return out


def backfill_okx(
    cfg: XflowConfig,
    root: Path,
    start: dt.date,
    end: dt.date,
    tmp: Path,
    http: httpx.Client,
    stop: Callable[[], bool] = lambda: False,
) -> int:
    n = 0
    files = okx_listing(cfg, http, start, end + dt.timedelta(days=1))
    for day in sorted(files):
        if stop():
            break
        t1 = int(dt.datetime(day.year, day.month, day.day, 16, tzinfo=dt.UTC).timestamp() * 1000)
        if archive_minutes(root, "okx_perp", t1 - DAY, t1) >= 1440:
            continue
        f = _download(http, files[day], tmp / f"okx-{day}.zip")
        if f is None:
            continue
        with zipfile.ZipFile(f) as z, z.open(z.namelist()[0]) as fh:
            rows = okx_day(fh, day, cfg.okx_ct_val)
        f.unlink()
        store.write_minutes(root, "okx_perp", rows)
        n += rows.height
        log.info("okx %s: %d minutes, %.1f BTC", day, rows.height, _btc(rows))
    return n


def margin_hist(
    cfg: XflowConfig, http: httpx.Client, start: int, end: int, limit: int = 10000
) -> pl.DataFrame:
    """Bitfinex margin longs / shorts (BTC) at MTS in [start, end], on the sample grid."""
    sides: dict[str, list[list[Any]]] = {}
    for side in ("long", "short"):
        rows: list[list[Any]] = []
        a = start
        while a <= end:
            r = http.get(
                f"{cfg.bitfinex_rest_url}/v2/stats1/pos.size:1m:{cfg.bitfinex_symbol}:{side}/hist",
                params={"start": a, "end": end, "limit": limit, "sort": 1},
            )
            r.raise_for_status()
            got = r.json()
            time.sleep(cfg.rest_pace_s)
            if not got:
                break
            rows += got
            if len(got) < limit:
                break
            a = int(got[-1][0]) + 1
        sides[side] = rows
    grid = cfg.margin_every_min * MIN
    frames = [
        pl.DataFrame(
            {"ts": [int(x[0]) for x in v], s: [float(x[1]) for x in v]},
            schema={"ts": pl.Int64, s: pl.Float64},
        )
        .filter(pl.col("ts") % grid == 0)
        .unique("ts")
        for s, v in sides.items()
    ]
    return frames[0].join(frames[1], on="ts", how="inner").sort("ts")
