"""Binance SPOT 1m kline store with the taker-buy volume (D-058).

Layout: `<data_dir>/spot_klines/<SYMBOL>/<YYYY-MM>.parquet`, columns minute_ts (open time, ms),
open, high, low, close, volume, taker_buy_volume (base asset). One writer at a time (a lock
file): the `flowlevels shadow` service, or `flowlevels spot-fill` when the service is stopped.

- History: data.binance.vision spot 1m klines (monthly archive for whole months, daily files
  otherwise), sha256-verified, parsed and deleted. VERIFIED 2026-12-01: the spot archive CSV
  has no header and, unlike USD-M, its open/close times are in MICROseconds (the 2025 spot
  archive change); they are converted to ms here.
- Live: REST `GET /api/v3/klines` (weight 2 per request whatever the limit, VERIFIED
  2026-12-01 from the `X-MBX-USED-WEIGHT-1M` header); field 9 = taker-buy base volume. The
  newest row of every response is dropped (it may be the forming minute).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import io
import logging
import os
import shutil
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import polars as pl

from flowlevels.data import klines
from flowlevels.stream.types import MS_MAX, MS_MIN
from flowlevels.venues.binance import KLINES_CSV_COLUMNS

log = logging.getLogger(__name__)
MIN = 60_000
DAY = 86_400_000
COLS = ["minute_ts", "open", "high", "low", "close", "volume", "taker_buy_volume"]
SCHEMA = {c: (pl.Int64 if c == "minute_ts" else pl.Float64) for c in COLS}
WEIGHT_HEADER = "x-mbx-used-weight-1m"

FetchSpot = Callable[[str, int, int], pl.DataFrame]  # (symbol, start_ms, limit) -> rows


def monthly_path(symbol: str, year: int, month: int) -> str:
    return f"data/spot/monthly/klines/{symbol}/1m/{symbol}-1m-{year:04d}-{month:02d}.zip"


def daily_path(symbol: str, day: dt.date) -> str:
    return f"data/spot/daily/klines/{symbol}/1m/{symbol}-1m-{day.isoformat()}.zip"


def parse_csv(data: bytes) -> pl.DataFrame:
    """Spot archive CSV -> COLS. Times in microseconds (2025+) or milliseconds (older files)."""
    first = data.split(b"\n", 1)[0]
    header = first[:1].isalpha() or b"open_time" in first
    df = pl.read_csv(
        io.BytesIO(data), has_header=header, new_columns=KLINES_CSV_COLUMNS,
        schema_overrides={"open_time": pl.Int64, "close_time": pl.Int64, "count": pl.Int64,
                          **{c: pl.Float64 for c in KLINES_CSV_COLUMNS
                             if c not in ("open_time", "close_time", "count")}},
    )  # fmt: skip
    if not df.height:
        return pl.DataFrame(schema=SCHEMA)
    ts = df["open_time"]
    if int(ts.max()) >= MS_MAX:  # type: ignore[arg-type]
        df = df.with_columns(pl.col("open_time") // 1000)
    lo, hi = int(df["open_time"].min()), int(df["open_time"].max())  # type: ignore[arg-type]
    if lo < MS_MIN or hi >= MS_MAX or lo % MIN or hi % MIN:
        raise ValueError("spot kline open_time is neither whole minutes in ms nor in us")
    return conform(df.rename({"open_time": "minute_ts"}))


def parse_rest(payload: Any) -> pl.DataFrame:
    if not isinstance(payload, list):
        raise ValueError(f"Unexpected spot klines response: {str(payload)[:200]}")
    rows = [(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]),
             float(r[9])) for r in payload]  # fmt: skip
    return pl.DataFrame(rows, schema=SCHEMA, orient="row")


def conform(df: pl.DataFrame) -> pl.DataFrame:
    if not df.height:
        return pl.DataFrame(schema=SCHEMA)
    return df.select(COLS).cast(SCHEMA).unique("minute_ts", keep="last").sort("minute_ts")  # type: ignore[arg-type]


# --------------------------------------------------------------------------- store


def month_key(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts / 1000, dt.UTC).strftime("%Y-%m")


def write_rows(root: Path, symbol: str, df: pl.DataFrame) -> int:
    """Merge rows into their month files (new rows win), atomically. Returns files written."""
    df = conform(df)
    if not df.height:
        return 0
    d = root / symbol
    d.mkdir(parents=True, exist_ok=True)
    keys = df.with_columns(
        pl.col("minute_ts").map_elements(month_key, return_dtype=pl.String).alias("_m")
    )
    n = 0
    for (mk,), part in keys.group_by("_m"):
        f = d / f"{mk}.parquet"
        rows = part.drop("_m")
        if f.exists():
            rows = pl.concat([conform(pl.read_parquet(f)), rows])
        tmp = d / f".{mk}.parquet.tmp"
        conform(rows).write_parquet(tmp)
        tmp.replace(f)
        n += 1
    return n


def last_minute(root: Path, symbol: str) -> int | None:
    files = klines.month_files(root, symbol)
    for f in reversed(files):
        x = pl.read_parquet(f, columns=["minute_ts"])
        if x.height:
            return int(x["minute_ts"].max())  # type: ignore[arg-type]
    return None


def day_count(root: Path, symbol: str, day: dt.date) -> int:
    t0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC).timestamp() * 1000)
    return klines.load(root, symbol, t0, t0 + DAY, cols=["minute_ts"]).height


@contextlib.contextmanager
def writer_lock(root: Path) -> Iterator[None]:
    """Exclusive, non-blocking: raises BlockingIOError when another writer holds it."""
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root / ".writer.lock", os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


# --------------------------------------------------------------------------- history


async def fill_history(adapter: Any, root: Path, symbol: str, start: dt.date, end: dt.date,
                       tmp: Path) -> int:  # fmt: skip
    """Store spot minutes of days [start, end] from data.binance.vision: the monthly archive
    when the whole month is in range, else daily files. Complete days already stored (1440
    minutes) are skipped. Raw zips are deleted after parsing. Returns minutes written."""
    n = 0
    y, mo = start.year, start.month
    while (y, mo) <= (end.year, end.month):
        first = dt.date(y, mo, 1)
        last = dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1)
        days = [first + dt.timedelta(days=i) for i in range((last - first).days + 1)]
        days = [d for d in days if start <= d <= end and day_count(root, symbol, d) < 1440]
        if days:
            whole = days[0] == first and days[-1] == last and len(days) == last.day
            tmp.mkdir(parents=True, exist_ok=True)
            try:
                if whole:
                    try:
                        z = await adapter.download_vision(monthly_path(symbol, y, mo), tmp)
                        n += _store_zip(root, symbol, z)
                        days = []
                    except Exception as exc:  # not published yet: use the daily files
                        log.info("no monthly spot klines %s %04d-%02d: %s", symbol, y, mo, exc)
                for d in days:
                    try:
                        z = await adapter.download_vision(daily_path(symbol, d), tmp)
                    except Exception as exc:
                        log.warning("no daily spot klines %s %s: %s", symbol, d, exc)
                        continue
                    n += _store_zip(root, symbol, z)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return n


def _store_zip(root: Path, symbol: str, z: Path) -> int:
    import zipfile

    with zipfile.ZipFile(z) as zf:
        names = [x for x in zf.namelist() if x.lower().endswith(".csv")]
        if len(names) != 1:
            raise ValueError(f"{z}: expected one CSV, found {names}")
        df = parse_csv(zf.read(names[0]))
    z.unlink(missing_ok=True)
    write_rows(root, symbol, df)
    return df.height


# --------------------------------------------------------------------------- live REST


class SpotRest:
    """Blocking spot klines client with a used-weight guard (the IP is shared)."""

    def __init__(self, base_url: str, budget_1m: int, timeout_s: float = 10.0,
                 sleep: Callable[[float], None] = time.sleep) -> None:  # fmt: skip
        self.base = base_url.rstrip("/")
        self.budget = budget_1m
        self.client = httpx.Client(timeout=timeout_s)
        self.sleep = sleep
        self.used: int | None = None

    def get(self, path: str, params: dict[str, Any]) -> Any:
        for attempt in range(4):
            try:
                r = self.client.get(f"{self.base}{path}", params=params)
            except httpx.TransportError:
                if attempt == 3:
                    raise
                self.sleep(2.0 * (attempt + 1))
                continue
            if r.status_code in (418, 451):
                r.raise_for_status()  # ban / restricted: never retry
            if r.status_code == 429 or r.status_code >= 500:
                if attempt == 3:
                    r.raise_for_status()
                self.sleep(max(float(r.headers.get("Retry-After", 0) or 0), 5.0 * (attempt + 1)))
                continue
            r.raise_for_status()
            raw = r.headers.get(WEIGHT_HEADER)
            if raw is not None:
                self.used = int(raw)
                if self.used >= self.budget:
                    wait = 61.0 - time.time() % 60.0
                    log.warning("spot REST weight %d >= budget %d; pausing %.0fs", self.used,
                                self.budget, wait)  # fmt: skip
                    self.sleep(wait)
            return r.json()
        raise AssertionError("unreachable")

    def klines(self, symbol: str, start_ms: int, limit: int) -> pl.DataFrame:
        q = {"symbol": symbol, "interval": "1m", "startTime": start_ms, "limit": limit}
        return parse_rest(self.get("/api/v3/klines", q))


def backfill(fetch: FetchSpot, symbol: str, after: int, pace: Callable[[], None],
             page: int = 1000) -> pl.DataFrame:  # fmt: skip
    """Complete minutes after `after` (ms open time): pages from after + 1 min; the newest row
    of each response is dropped and fetched again by the next page."""
    got = []
    start = after + MIN
    while True:
        df = fetch(symbol, start, page)
        done = df.head(max(df.height - 1, 0))
        if done.height:
            got.append(done)
            start = int(done["minute_ts"][-1]) + MIN
        if df.height < page or not done.height:
            break
        pace()
    return conform(pl.concat(got)) if got else pl.DataFrame(schema=SCHEMA)
