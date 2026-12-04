"""Binance USD-M perp 1s bars from aggTrades (research tooling, D-071): USD-M has no 1s
klines, so the call annotator builds them from aggTrades, the source the trader reads his CVD
from ("Binance, Perps").

Per second: open / high / low / close, volume (base) and quote volume (USDT), and the taker
buy / sell parts of both (aggressor from `m`: buyer is maker => seller aggressor, D-005).
Cached per UTC hour under data/research/perp_1s/<SYMBOL>/<YYYY-MM-DDTHH>.parquet, a part of an
hour fetched by REST as <YYYY-MM-DDTHH>_<m0>-<m1>.parquet (minutes m0 to m1 exclusive); a span
is cached only once it ended 2 min ago. The annotator asks only for the 90 min around a sweep.

Sources, cheapest first:
- the data.binance.vision daily aggTrades archive (sha256-verified, no REST weight): the whole
  UTC day's hours are built and cached at once, the zip is deleted afterwards;
- REST `GET /fapi/v1/aggTrades` for a day not yet archived (only the last 48 h are queryable):
  `startTime` gives the first id of the hour (VERIFIED live 2026-12-02), then `fromId` pages of
  1000; weight 20 per request, at most one request per REST_PACE_S seconds (<= 600 / min) and a
  pause when the IP's used weight reaches REST_BUDGET (the IP is shared with the owner's bots).
  Only the requested span of each hour is fetched; a wall-clock deadline aborts the fetch
  (`BudgetExceededError`; what was fetched before it stays cached).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from pathlib import Path
from typing import Any

import polars as pl

log = logging.getLogger(__name__)

SEC = 1_000
MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
CACHE = Path("research") / "perp_1s"
REST_PACE_S = 2.0
REST_BUDGET = 1000
FAPI = "https://fapi.binance.com"
SCHEMA = {"ts": pl.Int64, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
          "close": pl.Float64, "volume": pl.Float64, "quote": pl.Float64,
          "buy": pl.Float64, "buy_quote": pl.Float64}  # fmt: skip


class BudgetExceededError(RuntimeError):
    """The 1s fetch ran past its wall-clock deadline."""


def bars_1s(trades: pl.DataFrame) -> pl.DataFrame:
    """aggTrades (ts_ms, trade_id, price, qty, aggressor 'B' / 'S') -> 1s bars (SCHEMA)."""
    if not trades.height:
        return pl.DataFrame(schema=SCHEMA)
    q = pl.col("price") * pl.col("qty")
    buy = pl.col("aggressor") == "B"
    return (
        trades.sort("trade_id")
        .with_columns((pl.col("ts_ms") // SEC * SEC).alias("ts"))
        .group_by("ts", maintain_order=True)
        .agg(pl.col("price").first().alias("open"), pl.col("price").max().alias("high"),
             pl.col("price").min().alias("low"), pl.col("price").last().alias("close"),
             pl.col("qty").sum().alias("volume"), q.sum().alias("quote"),
             pl.col("qty").filter(buy).sum().alias("buy"), q.filter(buy).sum().alias("buy_quote"))
        .sort("ts")
        .cast(SCHEMA)  # type: ignore[arg-type]
    )  # fmt: skip


def _file(root: Path, symbol: str, h: int, part: tuple[int, int] | None = None) -> Path:
    stem = dt.datetime.fromtimestamp(h / 1000, dt.UTC).strftime("%Y-%m-%dT%H")
    if part is not None:
        stem += f"_{(part[0] - h) // MIN:02d}-{(part[1] - h) // MIN:02d}"
    return root / symbol / (stem + ".parquet")


def _cached(root: Path, symbol: str, h: int, a: int, z: int) -> pl.DataFrame | None:
    """Bars of [a, z) inside hour h from the whole-hour file or a part file covering it."""
    f = _file(root, symbol, h)
    if f.exists():
        return pl.read_parquet(f)
    for g in sorted((root / symbol).glob(f.stem + "_*.parquet")):
        m0, m1 = (int(x) for x in g.stem.split("_")[1].split("-"))
        if h + m0 * MIN <= a and z <= h + m1 * MIN:
            return pl.read_parquet(g)
    return None


def _store_hours(root: Path, symbol: str, bars: pl.DataFrame, hours: list[int], now: int) -> None:
    for h in hours:
        if h + HOUR > now - 2 * MIN:
            continue
        f = _file(root, symbol, h)
        f.parent.mkdir(parents=True, exist_ok=True)
        bars.filter((pl.col("ts") >= h) & (pl.col("ts") < h + HOUR)).write_parquet(f)


def _from_archive(data_dir: Path, symbol: str, day: dt.date) -> pl.DataFrame | None:
    """The day's 1s bars from the daily aggTrades zip; None when it is not published yet."""
    from flowlevels.venues.base import DataNotAvailableError
    from flowlevels.venues.binance import BinanceUSDM, iter_aggtrades_zip

    tmp = data_dir / "tmp_raw" / "perp_1s"

    async def get() -> Path | None:
        ad = BinanceUSDM()
        try:
            return await ad.download_trades_day(symbol, day, tmp)
        except DataNotAvailableError:
            return None
        finally:
            await ad.aclose()

    z = asyncio.run(get())
    if z is None:
        return None
    try:
        parts = [bars_1s(b) for b in iter_aggtrades_zip(z, 500_000)]
    finally:
        z.unlink(missing_ok=True)
    # a second can straddle two batches: merge the split seconds again
    df = pl.concat(parts).sort("ts")
    return (df.group_by("ts", maintain_order=True)
            .agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(),
                 pl.col("close").last(), pl.col("volume").sum(), pl.col("quote").sum(),
                 pl.col("buy").sum(), pl.col("buy_quote").sum())
            .sort("ts"))  # fmt: skip


def _from_rest(rest: Any, symbol: str, a: int, z: int, pace_s: float,
               deadline: float | None = None) -> pl.DataFrame:  # fmt: skip
    """1s bars of [a, z) (within one hour) from REST aggTrades (startTime -> first id, then
    fromId pages); BudgetExceededError past the monotonic `deadline`."""
    from flowlevels.venues.binance import parse_rest_aggtrades

    def check() -> None:
        if deadline is not None and time.monotonic() > deadline:
            raise BudgetExceededError(f"1s fetch over budget at {_file(Path(), symbol, a).stem}")

    check()
    first = rest.get("/fapi/v1/aggTrades", {"symbol": symbol, "startTime": a,
                                             "endTime": z - 1, "limit": 1})  # fmt: skip
    time.sleep(pace_s)
    if not first:
        return pl.DataFrame(schema=SCHEMA)
    fid = int(first[0]["a"])
    parts = []
    while True:
        check()
        page = rest.get("/fapi/v1/aggTrades", {"symbol": symbol, "fromId": fid, "limit": 1000})
        time.sleep(pace_s)
        if not page:
            break
        df = parse_rest_aggtrades(page)
        parts.append(df.filter((pl.col("ts_ms") >= a) & (pl.col("ts_ms") < z)))
        if int(page[-1]["T"]) >= z or len(page) < 1000:
            break
        fid = int(page[-1]["a"]) + 1
    return bars_1s(pl.concat(parts)) if parts else pl.DataFrame(schema=SCHEMA)


def load(data_dir: Path, symbol: str, a: int, z: int, rest: Any | None = None,
         now_ms: int | None = None, pace_s: float = REST_PACE_S,
         deadline: float | None = None) -> pl.DataFrame | None:  # fmt: skip
    """1s bars over [a, z) (only seconds that traded). Without `rest` (a shadow.spot.SpotRest on
    the fapi base URL): cached spans only. With it, missing hours come from the daily archive,
    else only their [a, z) part from REST, until the monotonic `deadline` (then
    BudgetExceededError). None when a span stays unavailable (the card then says so)."""
    root = data_dir / CACHE
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    hours = list(range(a // HOUR * HOUR, z, HOUR))

    def span(h: int) -> tuple[int, int]:
        return max(h, a), min(h + HOUR, z)

    got: dict[int, pl.DataFrame] = {}
    for h in hours:
        b = _cached(root, symbol, h, *span(h))
        if b is not None:
            got[h] = b
    if rest is None and len(got) < len(hours):
        return None  # no fetching allowed (tests, --no-fetch): cached spans only
    for day in sorted({h // DAY * DAY for h in hours if h not in got}):
        dhours = [h for h in hours if h // DAY * DAY == day and h not in got]
        bars = None
        if day + DAY + 6 * HOUR <= now:  # the archive appears the next morning
            bars = _from_archive(
                data_dir, symbol, dt.datetime.fromtimestamp(day / 1000, dt.UTC).date()
            )
            if bars is not None:
                _store_hours(root, symbol, bars, list(range(day, day + DAY, HOUR)), now)
                for h in dhours:
                    got[h] = bars.filter((pl.col("ts") >= h) & (pl.col("ts") < h + HOUR))
        if bars is None:
            if rest is None:
                return None
            for h in dhours:
                sa, sz = span(h)
                if sa >= now:
                    continue
                b = _from_rest(rest, symbol, sa, sz, pace_s, deadline)
                if sz <= now - 2 * MIN:
                    f = _file(root, symbol, h, None if (sa, sz) == (h, h + HOUR) else (sa, sz))
                    f.parent.mkdir(parents=True, exist_ok=True)
                    b.write_parquet(f)
                got[h] = b
                log.info("perp 1s %s %s: %d bars (REST)", symbol, _file(root, symbol, h, (sa, sz)).stem,
                         b.height)  # fmt: skip
    if not got:
        return None
    return pl.concat([got[h] for h in sorted(got)]).filter((pl.col("ts") >= a) & (pl.col("ts") < z))
