"""Volume bubbles (D-075; display + shadow logging only, no rule, ledger or alert reads them).

Taker (aggressor) volume of two venues, Binance USD-M perp and Bybit linear perp, per 1-minute
bar and price bucket ("cell"), in base units (BTC for BTCUSDT): data/bubbles/<SYMBOL>/
<YYYY-MM-DD>.parquet (minute_ts, bucket, venue, buy, sell, src). bucket = floor(price / step),
step = `shadow.bubbles.bucket[symbol]`; the bucket's centre is (bucket + 0.5) x step.

A chart bar x bucket (cells summed over the bar's minutes and both venues) is a *bubble* when
its volume is at least the `quantile` of all bar x bucket volumes of the same bar size over the
`window_days` UTC days before the bar's day: a threshold relative to the symbol and the bar
size, known before the day starts (no lookahead). Fewer than `min_window_days` days with cells
in the window: no threshold (no bubbles yet).

Sources (aggressor sides as in D-005 / D-061):
- live: Binance, the combined aggTrade stream the xflow service already reads for big trades
  (`m` true => seller aggressor); Bybit, v5 publicTrade.<SYMBOL> for the six symbols (`S` =
  taker side, `v` base qty, `p` price). Minutes close on exchange time + `grace_s`; the first,
  partial minute after a (re)connect and the minute in progress at a disconnect are dropped;
- history: the data.binance.vision daily aggTrades zips (checksum-verified) and the Bybit daily
  trade files public.bybit.com/trading/<SYM>/<SYM><DATE>.csv.gz (T+1); an archive day replaces
  the venue's live cells of that day (the xflow service keeps the last `backfill_days` complete,
  CLI `flowlevels bubbles backfill`). Raw files are deleted after parsing.

Shadow log (research only): table `big_bubbles` in shadow.sqlite, the `log_timeframe` bubbles
with their location (bar high / low, session high / low, H1 / M30 zone, HTF zone) and forward
returns +1 h / +4 h in ATR(1h).
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import fcntl
import gzip
import io
import json
import logging
import math
import os
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO, Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig, BubblesConfig

log = logging.getLogger(__name__)
MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
VENUES = ("binance", "bybit")
SCHEMA = {
    "minute_ts": pl.Int64,
    "bucket": pl.Int64,
    "venue": pl.Utf8,
    "buy": pl.Float64,
    "sell": pl.Float64,
    "src": pl.Utf8,
}
TF_MS = {"1m": MIN, "5m": 5 * MIN, "15m": 15 * MIN, "30m": 30 * MIN, "1h": HOUR, "4h": 4 * HOUR}
EPS = 1e-9  # float guard of the bucket index (a price exactly on an edge)


def root(data_dir: Path) -> Path:
    return data_dir / "bubbles"


def _day(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts / 1000, dt.UTC).strftime("%Y-%m-%d")


def _day_ms(d: dt.date) -> int:
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.UTC).timestamp() * 1000)


def bucket_index(price: float, step: float) -> int:
    return math.floor(price / step + EPS)


def _empty() -> pl.DataFrame:
    return pl.DataFrame(schema=SCHEMA)


# --------------------------------------------------------------------------- cells


def cells(trades: pl.DataFrame, step: float, venue: str, src: str) -> pl.DataFrame:
    """Trades (ts_ms, price, qty, buy: taker buy) -> cells (SCHEMA), summed per minute x bucket."""
    if not trades.height:
        return _empty()
    g = trades.group_by(
        (pl.col("ts_ms") // MIN * MIN).alias("minute_ts"),
        (pl.col("price") / step + EPS).floor().cast(pl.Int64).alias("bucket"),
    ).agg(
        pl.col("qty").filter(pl.col("buy")).sum().alias("buy"),
        pl.col("qty").filter(~pl.col("buy")).sum().alias("sell"),
    )
    return (
        g.with_columns(pl.lit(venue).alias("venue"), pl.lit(src).alias("src"))
        .select(list(SCHEMA))
        .cast(SCHEMA)  # type: ignore[arg-type]
        .sort("minute_ts", "bucket")
    )


def merge(parts: list[pl.DataFrame]) -> pl.DataFrame:
    """Cells of several batches summed again (a minute can straddle two batches)."""
    parts = [p for p in parts if p.height]
    if not parts:
        return _empty()
    return (
        pl.concat(parts)
        .group_by("minute_ts", "bucket", "venue", "src")
        .agg(pl.col("buy").sum(), pl.col("sell").sum())
        .select(list(SCHEMA))
        .sort("minute_ts", "bucket", "venue")
    )


@contextlib.contextmanager
def _locked(d: Path) -> Iterator[None]:
    """The live flush (xflow main process) and the archive backfill (its child process or the
    CLI) may merge into the same day file."""
    d.mkdir(parents=True, exist_ok=True)
    fd = os.open(d / ".merge.lock", os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def write(data_dir: Path, symbol: str, df: pl.DataFrame) -> int:
    """Merge cells into their day files (atomic). Archive cells replace every cell of their
    venue in that day; live cells never overwrite a stored cell nor enter a venue-day that has
    archive cells. Returns the number of rows added."""
    if not df.height:
        return 0
    d = root(data_dir) / symbol
    n = 0
    df = df.with_columns(pl.col("minute_ts").map_elements(_day, return_dtype=pl.Utf8).alias("_d"))
    with _locked(d):
        for (day,), part in df.group_by("_d"):
            part = part.drop("_d").cast(SCHEMA)  # type: ignore[arg-type]
            f = d / f"{day}.parquet"
            old = pl.read_parquet(f) if f.exists() else _empty()
            arch = part.filter(pl.col("src") == "archive")["venue"].unique().to_list()
            if arch:
                old = old.filter(~pl.col("venue").is_in(arch))
            have = old.filter(pl.col("src") == "archive")["venue"].unique().to_list()
            part = part.filter(~((pl.col("src") == "live") & pl.col("venue").is_in(have)))
            new = (
                pl.concat([old, part])
                .unique(["minute_ts", "bucket", "venue"], keep="first")
                .sort("minute_ts", "bucket", "venue")
            )
            n += new.height - old.height
            tmp = f.with_suffix(".tmp")
            new.write_parquet(tmp)
            os.replace(tmp, f)
    return n


def load(data_dir: Path, symbol: str, start: int, end: int) -> pl.DataFrame:
    """Cells with start <= minute_ts < end."""
    parts = []
    for d in range(start // DAY * DAY, end, DAY):
        f = root(data_dir) / symbol / f"{_day(d)}.parquet"
        if f.exists():
            parts.append(pl.read_parquet(f))
    if not parts:
        return _empty()
    return pl.concat(parts).filter((pl.col("minute_ts") >= start) & (pl.col("minute_ts") < end))


def has_archive(data_dir: Path, symbol: str, day: dt.date, venue: str) -> bool:
    f = root(data_dir) / symbol / f"{day.isoformat()}.parquet"
    if not f.exists():
        return False
    x = pl.read_parquet(f, columns=["venue", "src"])
    return x.filter((pl.col("venue") == venue) & (pl.col("src") == "archive")).height > 0


def first_day(data_dir: Path, symbol: str) -> int | None:
    """Open (ms) of the first stored day."""
    d = root(data_dir) / symbol
    days = sorted(p.stem for p in d.glob("*.parquet")) if d.is_dir() else []
    return _day_ms(dt.date.fromisoformat(days[0])) if days else None


def _stamp(data_dir: Path, symbol: str, a: int, z: int) -> tuple[float, ...]:
    out = []
    for d in range(a, z, DAY):
        f = root(data_dir) / symbol / f"{_day(d)}.parquet"
        out.append(f.stat().st_mtime if f.exists() else 0.0)
    return tuple(out)


# --------------------------------------------------------------------------- live


class Cells:
    """Live trades of several venues -> closed 1-minute cells (exchange time only)."""

    def __init__(self, steps: dict[str, float], grace_ms: int) -> None:
        self.steps, self.grace = steps, grace_ms
        self.cur: dict[tuple[str, str, int], dict[int, list[float]]] = {}
        self.seen: dict[str, int] = {}  # venue -> newest exchange time
        self.first: dict[tuple[str, str], int] = {}  # (symbol, venue) -> partial first minute
        self.done: dict[tuple[str, str], int] = {}  # (symbol, venue) -> newest minute taken
        self.stats = {"trades": 0, "cells": 0, "late": 0}

    def feed(self, venue: str, symbol: str, ts: int, buy: bool, price: float, qty: float) -> None:
        step = self.steps.get(symbol)
        if step is None:
            return
        self.stats["trades"] += 1
        self.seen[venue] = max(self.seen.get(venue, 0), ts)
        m = ts // MIN * MIN
        if m <= self.done.get((symbol, venue), -1):  # its minute was written already
            self.stats["late"] += 1
            return
        self.first.setdefault((symbol, venue), m)
        c = self.cur.setdefault((symbol, venue, m), {})
        x = c.setdefault(bucket_index(price, step), [0.0, 0.0])
        x[0 if buy else 1] += qty

    def break_session(self, venue: str) -> None:
        """A disconnect: the minute in progress is incomplete, the next one after the reconnect
        is partial; both are dropped."""
        for ck in [x for x in self.cur if x[1] == venue]:
            del self.cur[ck]
        for fk in [x for x in self.first if x[1] == venue]:
            del self.first[fk]

    def take(self, final: bool = False) -> dict[str, pl.DataFrame]:
        """Closed minutes per symbol (`final`: also those still open, at shutdown - dropped)."""
        rows: dict[str, list[tuple[Any, ...]]] = {}
        for k in sorted(self.cur):
            s, v, m = k
            if not final and m + MIN + self.grace > self.seen.get(v, 0):
                continue
            c = self.cur.pop(k)
            self.done[(s, v)] = max(self.done.get((s, v), -1), m)
            if final or self.first.get((s, v)) == m:
                continue
            rows.setdefault(s, []).extend((m, b, v, x[0], x[1], "live") for b, x in c.items())
        out = {s: pl.DataFrame(r, schema=SCHEMA, orient="row") for s, r in rows.items()}
        self.stats["cells"] += sum(x.height for x in out.values())
        return out

    def flush(self, data_dir: Path, final: bool = False) -> int:
        n = 0
        for s, df in self.take(final).items():
            n += write(data_dir, s, df)
        return n


def bybit_subscribe(symbols: list[str]) -> str:
    return json.dumps({"op": "subscribe", "args": [f"publicTrade.{s}" for s in symbols]})


def parse_bybit(raw: str | bytes) -> list[tuple[str, int, bool, float, float]]:
    """(symbol, T ms, taker buy, price, base qty) of a Bybit v5 publicTrade message."""
    m: dict[str, Any] = json.loads(raw)
    if m.get("op") == "subscribe" and not m.get("success", True):
        raise RuntimeError(f"bybit subscribe failed: {str(m)[:200]}")
    if not str(m.get("topic", "")).startswith("publicTrade."):
        return []
    return [
        (str(d["s"]), int(d["T"]), d["S"] == "Buy", float(d["p"]), float(d["v"])) for d in m["data"]
    ]


class BybitFeed:
    """Bybit linear publicTrade of the symbols -> `Cells` (an asyncio task in the xflow service)."""

    def __init__(
        self, bc: BubblesConfig, symbols: list[str], cells_: Cells, reconnect_max_s: float
    ) -> None:
        self.bc, self.symbols, self.cells, self.reconnect_max_s = (
            bc,
            symbols,
            cells_,
            reconnect_max_s,
        )
        self.stats = {"msgs": 0, "sessions": 0, "errors": 0}

    async def run(self, stop: asyncio.Event) -> None:
        import websockets

        delay = 1.0
        while not stop.is_set():
            try:
                async with websockets.connect(
                    self.bc.bybit_ws_url,
                    max_size=2**22,
                    ping_interval=20,
                    open_timeout=20,
                    close_timeout=5,
                ) as ws:
                    await ws.send(bybit_subscribe(self.symbols))
                    self.stats["sessions"] += 1
                    last_ping = time.monotonic()
                    while not stop.is_set():
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=self.bc.bybit_ping_s)
                        except TimeoutError:
                            raw = None
                        if time.monotonic() - last_ping >= self.bc.bybit_ping_s:
                            await ws.send(json.dumps({"op": "ping"}))
                            last_ping = time.monotonic()
                        if raw is None:
                            continue
                        for t in parse_bybit(raw):
                            self.cells.feed("bybit", *t)
                        self.stats["msgs"] += 1
                        delay = 1.0
            except Exception as exc:  # reconnect with back-off
                self.stats["errors"] += 1
                log.warning("bubbles bybit: %s: %s", type(exc).__name__, str(exc)[:200])
            self.cells.break_session("bybit")
            if stop.is_set():
                break
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.reconnect_max_s)


# --------------------------------------------------------------------------- archives


def binance_day(data_dir: Path, symbol: str, day: dt.date, step: float) -> pl.DataFrame | None:
    """Cells of one UTC day from the Binance aggTrades zip (None: not published yet)."""
    from flowlevels.shadow.bigtrades import _download
    from flowlevels.venues.binance import iter_aggtrades_zip

    z = asyncio.run(_download(symbol, day, data_dir / "tmp_raw" / "bubbles"))
    if z is None:
        return None
    parts = []
    try:
        for b in iter_aggtrades_zip(z, 500_000):
            t = b.select("ts_ms", "price", "qty", (pl.col("aggressor") == "B").alias("buy"))
            parts.append(cells(t, step, "binance", "archive"))
    finally:
        z.unlink(missing_ok=True)
    return merge(parts)


def _csv_batches(fh: IO[bytes], chunk: int = 32 << 20) -> Iterator[pl.DataFrame]:
    """Bybit trade CSV in batches; size / price as floats (sizes can be in 1e+06 notation)."""
    header = fh.readline()
    rest = b""
    over = {"size": pl.Float64, "price": pl.Float64, "timestamp": pl.Float64}
    while True:
        block = fh.read(chunk)
        if not block and not rest:
            return
        data = rest + block
        cut = data.rfind(b"\n") + 1 if block else len(data)
        rest = data[cut:]
        if cut:
            yield pl.read_csv(
                io.BytesIO(header + data[:cut]),
                schema_overrides=over,
                columns=["timestamp", "side", "size", "price"],
            )
        if not block:
            return


def bybit_cells(fh: IO[bytes], day: dt.date, step: float) -> pl.DataFrame:
    t0 = _day_ms(day)
    parts = []
    for b in _csv_batches(fh):
        t = b.select(
            (pl.col("timestamp") * 1000).floor().cast(pl.Int64).alias("ts_ms"),
            "price",
            pl.col("size").alias("qty"),
            (pl.col("side") == "Buy").alias("buy"),
        )
        parts.append(
            cells(
                t.filter((pl.col("ts_ms") >= t0) & (pl.col("ts_ms") < t0 + DAY)),
                step,
                "bybit",
                "archive",
            )
        )
    return merge(parts)


def bybit_day(
    bc: BubblesConfig, data_dir: Path, symbol: str, day: dt.date, step: float
) -> pl.DataFrame | None:
    """Cells of one UTC day from the Bybit daily trade file (None: not published yet)."""
    import httpx

    tmp = data_dir / "tmp_raw" / "bubbles"
    tmp.mkdir(parents=True, exist_ok=True)
    f = tmp / f"bybit-{symbol}-{day}.csv.gz"
    url = f"{bc.bybit_archive_url}/{symbol}/{symbol}{day.isoformat()}.csv.gz"
    try:
        with httpx.Client(timeout=60, follow_redirects=True) as http, http.stream("GET", url) as r:
            if r.status_code == 404:
                return None
            r.raise_for_status()
            with open(f, "wb") as out:
                for chunk in r.iter_bytes(1 << 20):
                    out.write(chunk)
        with gzip.open(f, "rb") as fh:
            return bybit_cells(fh, day, step)  # type: ignore[arg-type]
    finally:
        f.unlink(missing_ok=True)


def backfill(
    cfg: AppConfig,
    data_dir: Path,
    symbols: list[str],
    days: list[dt.date],
    halt: Callable[[], bool] = lambda: False,
) -> dict[str, int]:
    """Archive cells of the days / symbols / venues not yet archived; {"<sym> <venue>": rows}."""
    bc = cfg.shadow.bubbles
    out: dict[str, int] = {}
    for day in days:
        for s in symbols:
            step = bc.bucket.get(s)
            if step is None:
                continue
            for v in VENUES:
                if halt():
                    return out
                if has_archive(data_dir, s, day, v):
                    continue
                df = (
                    binance_day(data_dir, s, day, step)
                    if v == "binance"
                    else bybit_day(bc, data_dir, s, day, step)
                )
                if df is None:
                    log.info("bubbles %s %s %s: archive not published yet", s, v, day)
                    continue
                n = write(data_dir, s, df)
                out[f"{s} {v}"] = out.get(f"{s} {v}", 0) + n
                log.info("bubbles %s %s %s: %d cells", s, v, day, df.height)
    return out


def recent_days(n: int, now_ms: int) -> list[dt.date]:
    """The n UTC days before today (exchange archives exist only for finished days)."""
    today = dt.datetime.fromtimestamp(now_ms / 1000, dt.UTC).date()
    return [today - dt.timedelta(days=k) for k in range(n, 0, -1)]


# --------------------------------------------------------------------------- bubbles


def bar_cells(c: pl.DataFrame, step_ms: int) -> pl.DataFrame:
    """Cells summed per bar (t = open, UTC-aligned) x bucket over both venues, with the venue
    split: t, bucket, buy, sell, size, binance, bybit, venues."""
    if not c.height:
        return pl.DataFrame(
            schema={
                "t": pl.Int64,
                "bucket": pl.Int64,
                "buy": pl.Float64,
                "sell": pl.Float64,
                "size": pl.Float64,
                "binance": pl.Float64,
                "bybit": pl.Float64,
                "venues": pl.UInt32,
            }
        )
    tot = pl.col("buy") + pl.col("sell")
    return (
        c.group_by((pl.col("minute_ts") // step_ms * step_ms).alias("t"), "bucket")
        .agg(
            pl.col("buy").sum(),
            pl.col("sell").sum(),
            tot.filter(pl.col("venue") == "binance").sum().alias("binance"),
            tot.filter(pl.col("venue") == "bybit").sum().alias("bybit"),
            pl.col("venue").n_unique().alias("venues"),
        )
        .with_columns((pl.col("buy") + pl.col("sell")).alias("size"))
        .sort("t", "bucket")
    )


_thr_cache: dict[tuple[str, str, int, int], tuple[tuple[float, ...], float | None]] = {}


def thresholds(
    data_dir: Path, bc: BubblesConfig, symbol: str, step_ms: int, days: list[int]
) -> dict[int, float | None]:
    """Threshold of each UTC day (ms): the `quantile` of bar x bucket volumes of `step_ms` bars
    over the `window_days` days before it; None with < `min_window_days` days of cells."""
    w = bc.window_days * DAY
    out: dict[int, float | None] = {}
    miss = []
    for d in days:
        st = _stamp(data_dir, symbol, d - w, d)
        hit = _thr_cache.get((str(data_dir), symbol, step_ms, d))
        if hit and hit[0] == st:
            out[d] = hit[1]
        else:
            miss.append((d, st))
    if miss:
        c = load(data_dir, symbol, min(d for d, _ in miss) - w, max(d for d, _ in miss))
        bcs = bar_cells(c, step_ms).with_columns((pl.col("t") // DAY * DAY).alias("day"))
        have = set((c["minute_ts"] // DAY * DAY).unique().to_list()) if c.height else set()
        for d, st in miss:
            nd = sum(1 for x in have if d - w <= x < d)
            v = bcs.filter((pl.col("day") >= d - w) & (pl.col("day") < d))["size"].to_numpy()
            thr = (
                float(np.quantile(v, bc.quantile)) if nd >= bc.min_window_days and len(v) else None
            )
            _thr_cache[(str(data_dir), symbol, step_ms, d)] = (st, thr)
            out[d] = thr
    return out


def bubbles(
    data_dir: Path, bc: BubblesConfig, symbol: str, step_ms: int, t0: int, t1: int
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Bubbles of the bars opening in [t0, t1) and meta (thresholds, venue coverage)."""
    days = list(range(t0 // DAY * DAY, t1, DAY))
    thr = thresholds(data_dir, bc, symbol, step_ms, days)
    c = load(data_dir, symbol, t0, t1)
    cov = {v: None for v in VENUES}
    for v in VENUES:
        x = c.filter(pl.col("venue") == v)["minute_ts"]
        cov[v] = [int(x.min()) // 1000, int(x.max()) // 1000] if len(x) else None  # type: ignore[assignment, arg-type]
    meta = {
        "thr": {str(d // 1000): t for d, t in thr.items()},
        "cov": cov,
        "first": (first_day(data_dir, symbol) or 0) // 1000 or None,
    }
    bcs = bar_cells(c, step_ms)
    if not bcs.height:
        return bcs, meta
    tdf = pl.DataFrame(
        {"day": list(thr), "thr": list(thr.values())}, schema={"day": pl.Int64, "thr": pl.Float64}
    )
    out = (
        bcs.with_columns((pl.col("t") // DAY * DAY).alias("day"))
        .join(tdf, on="day", how="left")
        .filter(pl.col("thr").is_not_null() & (pl.col("size") >= pl.col("thr")))
        .drop("day")
    )
    return out, meta


def payload(
    data_dir: Path, bc: BubblesConfig, symbol: str, step_ms: int, t0: int, t1: int
) -> dict[str, Any]:
    """The chart's bubbles: rows [t s, price, size, buy, sell, binance, bybit] + meta."""
    step = bc.bucket.get(symbol)
    if step is None:
        return {"rows": [], "meta": None}
    b, meta = bubbles(data_dir, bc, symbol, step_ms, t0, t1)
    rows = [
        [int(r[0]) // 1000, round((int(r[1]) + 0.5) * step, 10), r[2], r[3], r[4], r[5], r[6]]
        for r in b.select("t", "bucket", "size", "buy", "sell", "binance", "bybit").iter_rows()
    ]
    return {
        "rows": rows,
        "meta": {
            **meta,
            "step": step,
            "max": bc.max_view,
            "max_mobile": bc.max_view_mobile,
            "q": bc.quantile,
            "window": bc.window_days,
        },
    }


# --------------------------------------------------------------------------- shadow log

LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS big_bubbles (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL,
  timeframe TEXT NOT NULL,            -- bar size (shadow.bubbles.log_timeframe)
  bar_ts INTEGER NOT NULL,            -- bar open, ms UTC
  bucket INTEGER NOT NULL,            -- floor(price / step)
  price REAL NOT NULL,                -- bucket centre
  step REAL NOT NULL,                 -- bucket size (price units)
  size REAL NOT NULL,                 -- taker volume, base units (both venues)
  buy REAL NOT NULL, sell REAL NOT NULL,
  buy_share REAL NOT NULL,            -- buy / size
  binance REAL NOT NULL, bybit REAL NOT NULL,  -- venue split (base units)
  venues INTEGER NOT NULL,            -- venues with volume in the cell
  threshold REAL NOT NULL,            -- the day's threshold (window before the day)
  bar_high REAL, bar_low REAL, bar_close REAL,  -- Binance perp 1m candles of the bar
  at_bar_high INTEGER, at_bar_low INTEGER,      -- the bucket holds the bar's high / low
  session TEXT,                       -- asia | london | ny | off (UTC killzones)
  at_session_hl TEXT,                 -- e.g. "ny H": bucket holds the running high / low of the
                                      -- current killzone or of the last finished one (NULL: no)
  in_zone INTEGER,                    -- price inside a live H1 / M30 zone at the bar close
  in_htf_zone INTEGER,                -- inside a 4H / D zone on its first visit (24 h)
  atr1h REAL,                         -- ATR(1h) known at the bar close
  ret_1h REAL, ret_4h REAL,           -- (close at +h - bar close) / ATR(1h), signed (up > 0)
  complete INTEGER NOT NULL DEFAULT 0,
  updated_ts INTEGER NOT NULL,
  UNIQUE(symbol, timeframe, bar_ts, bucket)
);
"""
LOG_KEY = ("symbol", "timeframe", "bar_ts", "bucket")
KILLZONES = (("asia", 0, 7 * 60), ("london", 7 * 60, 12 * 60), ("ny", 13 * 60 + 30, 20 * 60))
NAMES = {"asia": "asia", "london": "london", "ny": "ny"}


def _session_levels(
    ts: np.ndarray, hi: np.ndarray, lo: np.ndarray, t: int, close: int
) -> list[tuple[str, float]]:
    """(label, level) of the killzone in progress at `t` (running high / low up to `close`) and
    of the last finished killzone before it."""
    out: list[tuple[str, float]] = []
    spans = []
    for d0 in (t // DAY * DAY - DAY, t // DAY * DAY):
        for name, a, z in KILLZONES:
            spans.append((name, d0 + a * MIN, d0 + z * MIN))
    cur = [x for x in spans if x[1] <= t < x[2]]
    done = [x for x in spans if x[2] <= t]
    pick = cur[-1:] + done[-1:]
    for name, a, z in pick:
        i0 = int(np.searchsorted(ts, a))
        i1 = int(np.searchsorted(ts, min(z, close)))
        if i1 > i0:
            out += [(f"{name} H", float(hi[i0:i1].max())), (f"{name} L", float(lo[i0:i1].min()))]
    return out


def log_rows(
    cfg: AppConfig, data_dir: Path, symbol: str, m: pl.DataFrame, end: int, now: int
) -> list[dict[str, Any]]:
    """big_bubbles rows of every `log_timeframe` bubble closed before `end` since the first
    stored day (and not before shadow.log_start)."""
    from flowlevels.shadow import divergence as dv
    from flowlevels.shadow.log import day_ms

    bc = cfg.shadow.bubbles
    step = bc.bucket.get(symbol)
    fd = first_day(data_dir, symbol)
    if step is None or fd is None or not m.height:
        return []
    tf_ms = TF_MS[bc.log_timeframe]
    start = max(fd + bc.min_window_days * DAY, day_ms(cfg.shadow.log_start))
    if start >= end:
        return []
    b, _ = bubbles(data_dir, bc, symbol, tf_ms, start, end)
    b = b.filter(pl.col("t") + tf_ms <= end)
    if not b.height:
        return []
    m = m.filter(pl.col("minute_ts") < end)
    ctx = dv.Context(cfg, symbol, m, start, end)
    ts = m["minute_ts"].to_numpy().astype(np.int64)
    hi, lo = m["high"].to_numpy().astype(float), m["low"].to_numpy().astype(float)
    cl = m["close"].to_numpy().astype(float)
    rows = []
    for r in b.iter_rows(named=True):
        t, k = int(r["t"]), int(r["bucket"])
        close_t = t + tf_ms
        i0, i1 = int(np.searchsorted(ts, t)), int(np.searchsorted(ts, close_t))
        bh = float(hi[i0:i1].max()) if i1 > i0 else None
        bl = float(lo[i0:i1].min()) if i1 > i0 else None
        bcl = float(cl[i1 - 1]) if i1 > i0 else None
        lv = [n for n, x in _session_levels(ts, hi, lo, t, close_t) if bucket_index(x, step) == k]
        atr = ctx.atr.at(close_t)
        row: dict[str, Any] = {
            "symbol": symbol,
            "timeframe": bc.log_timeframe,
            "bar_ts": t,
            "bucket": k,
            "price": (k + 0.5) * step,
            "step": step,
            "size": r["size"],
            "buy": r["buy"],
            "sell": r["sell"],
            "buy_share": r["buy"] / r["size"] if r["size"] else 0.0,
            "binance": r["binance"],
            "bybit": r["bybit"],
            "venues": int(r["venues"]),
            "threshold": r["thr"],
            "bar_high": bh,
            "bar_low": bl,
            "bar_close": bcl,
            "at_bar_high": None if bh is None else int(bucket_index(bh, step) == k),
            "at_bar_low": None if bl is None else int(bucket_index(bl, step) == k),
            "session": dv.session_of(close_t),
            "at_session_hl": ",".join(lv) or None,
            "in_zone": None if bcl is None else int(ctx.in_zone(close_t, bcl)),
            "in_htf_zone": None if bcl is None else int(ctx.in_htf(close_t, bcl)),
            "atr1h": atr,
        }
        for h in (1, 4):
            q = ctx.price_at(close_t + h * HOUR)
            ok = bcl is not None and q is not None and atr and ctx.mins.end >= close_t + h * HOUR
            row[f"ret_{h}h"] = round((q - bcl) / atr, 4) if ok else None  # type: ignore[operator]
        row["complete"] = int(row["ret_4h"] is not None)
        row["updated_ts"] = now
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- research


def around(
    data_dir: Path,
    cfg: AppConfig,
    symbol: str,
    t: int,
    before_min: int = 60,
    after_min: int = 30,
    binance_1s: pl.DataFrame | None = None,
) -> dict[str, Any]:
    """1m bubbles in [t - before, t + after) for a call card. `binance_1s` (perp 1s bars, D-071)
    stands in for Binance cells the store does not hold yet (a day not archived before the
    live feed ran): each second's volume at its VWAP, labelled as such."""
    bc = cfg.shadow.bubbles
    step = bc.bucket.get(symbol)
    a, z = t - before_min * MIN, t + after_min * MIN
    if step is None:
        return {"rows": [], "note": "no bucket for the symbol"}
    c = load(data_dir, symbol, a, z)
    notes = []
    have = set(c["venue"].unique().to_list()) if c.height else set()
    if "binance" not in have and binance_1s is not None and binance_1s.height:
        x = binance_1s.filter(pl.col("volume") > 0).select(
            pl.col("ts").alias("ts_ms"),
            (pl.col("quote") / pl.col("volume")).alias("price"),
            pl.col("buy"),
            (pl.col("volume") - pl.col("buy")).alias("sell"),
        )
        tr = pl.concat(
            [
                x.select("ts_ms", "price", pl.col("buy").alias("qty"), pl.lit(True).alias("buy")),
                x.select("ts_ms", "price", pl.col("sell").alias("qty"), pl.lit(False).alias("buy")),
            ]
        )
        c = merge([c, cells(tr, step, "binance", "rest-1s")])
        have.add("binance")
        notes.append("Binance z barów 1s (VWAP sekundy; archiwum dnia jeszcze niedostępne)")
    for v in VENUES:
        if v not in have:
            notes.append(f"{v}: brak danych w oknie (archiwum dnia publikowane T+1)")
    thr = thresholds(data_dir, bc, symbol, MIN, list(range(a // DAY * DAY, z, DAY)))
    bcs = bar_cells(c, MIN)
    rows = []
    for r in bcs.iter_rows(named=True):
        th = thr.get(int(r["t"]) // DAY * DAY)
        if th is None or r["size"] < th:
            continue
        rows.append(
            {
                "time_utc": _utc(int(r["t"])),
                "min_from_t": (int(r["t"]) - t) // MIN,
                "after_t": int(r["t"]) >= t,
                "price": (int(r["bucket"]) + 0.5) * step,
                "size": round(r["size"], 4),
                "buy": round(r["buy"], 4),
                "sell": round(r["sell"], 4),
                "buy_share": round(r["buy"] / r["size"], 3),
                "binance": round(r["binance"], 4),
                "bybit": round(r["bybit"], 4),
                "x_threshold": round(r["size"] / th, 2),
            }
        )
    return {
        "rows": rows,
        "notes": notes,
        "step": step,
        "window": [_utc(a), _utc(z)],
        "threshold": {_day(d): v for d, v in thr.items()},
        "quantile": bc.quantile,
    }


def _utc(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%Y-%m-%d %H:%M")
