"""Big trades: Binance USD-M perp aggressor prints of at least a per-symbol notional (D-072;
display only, no rule reads them).

A "print" = consecutive aggTrades of one symbol with the same trade time T and the same taker
side: one taker order filling across several price levels arrives as several aggTrades with
one T (aggressor from `m`: buyer is maker => seller aggressor, D-005). Its price is the
volume-weighted price of its fills, its notional the sum of price x qty. Only prints with
notional >= `shadow.big_trades_usd[symbol]` are stored: data/bigtrades/<SYMBOL>/<YYYY-MM-DD>
.parquet (ts, side 'B'/'S', price, qty, usd, n, src), unique on (ts, side).

Sources: live, the combined Binance USD-M aggTrade stream of the six symbols (run inside the
xflow service, `Feed`); history, the data.binance.vision daily aggTrades archive (`backfill`,
CLI `flowlevels bigtrades backfill`), streamed in batches, the zip deleted afterwards.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
from pathlib import Path
from typing import Any

import polars as pl

log = logging.getLogger(__name__)
DAY = 86_400_000
SCHEMA = {"ts": pl.Int64, "side": pl.Utf8, "price": pl.Float64, "qty": pl.Float64,
          "usd": pl.Float64, "n": pl.Int64, "src": pl.Utf8}  # fmt: skip
CLOSE_AFTER_MS = 2_000  # an open print closes once the stream's exchange time is this far past it


def root(data_dir: Path) -> Path:
    return data_dir / "bigtrades"


def _day(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts / 1000, dt.UTC).strftime("%Y-%m-%d")


def write(data_dir: Path, symbol: str, df: pl.DataFrame) -> int:
    """Merge prints into their day files (atomic); return the number of new rows."""
    if not df.height:
        return 0
    n = 0
    df = df.with_columns(pl.col("ts").map_elements(_day, return_dtype=pl.Utf8).alias("_d"))
    for (d,), part in df.group_by("_d"):
        f = root(data_dir) / symbol / f"{d}.parquet"
        f.parent.mkdir(parents=True, exist_ok=True)
        old = pl.read_parquet(f) if f.exists() else pl.DataFrame(schema=SCHEMA)
        new = (pl.concat([old, part.drop("_d").cast(SCHEMA)])  # type: ignore[arg-type]
               .unique(["ts", "side"], keep="first").sort("ts"))  # fmt: skip
        n += new.height - old.height
        tmp = f.with_suffix(".tmp")
        new.write_parquet(tmp)
        os.replace(tmp, f)
    return n


def load(data_dir: Path, symbol: str, start: int, end: int) -> pl.DataFrame:
    parts = []
    for d in range(start // DAY * DAY, end, DAY):
        f = root(data_dir) / symbol / f"{_day(d)}.parquet"
        if f.exists():
            parts.append(pl.read_parquet(f))
    if not parts:
        return pl.DataFrame(schema=SCHEMA)
    return pl.concat(parts).filter((pl.col("ts") >= start) & (pl.col("ts") < end)).sort("ts")


# --------------------------------------------------------------------------- prints


def prints(trades: pl.DataFrame, min_usd: float, src: str) -> pl.DataFrame:
    """aggTrades (ts_ms, trade_id, price, qty, aggressor) -> prints >= min_usd (SCHEMA)."""
    if not trades.height:
        return pl.DataFrame(schema=SCHEMA)
    t = trades.sort("trade_id")
    key = (pl.col("ts_ms") != pl.col("ts_ms").shift(1)) | (
        pl.col("aggressor") != pl.col("aggressor").shift(1)
    )
    g = (
        t.with_columns(key.fill_null(True).cum_sum().alias("_g"), (pl.col("price") * pl.col("qty")).alias("_u"))
        .group_by("_g", maintain_order=True)
        .agg(pl.col("ts_ms").first().alias("ts"), pl.col("aggressor").first().alias("side"),
             pl.col("qty").sum().alias("qty"), pl.col("_u").sum().alias("usd"),
             pl.len().cast(pl.Int64).alias("n"))
        .filter(pl.col("usd") >= min_usd)
        .with_columns((pl.col("usd") / pl.col("qty")).alias("price"), pl.lit(src).alias("src"))
    )  # fmt: skip
    return g.select(list(SCHEMA)).cast(SCHEMA)  # type: ignore[arg-type]


def _split_last(df: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """(rows before the last (T, side) run, the last run): a run can continue in the next
    batch of an archive, so it is carried over."""
    if not df.height:
        return df, df
    ts, side = int(df["ts_ms"][-1]), str(df["aggressor"][-1])
    k = df.height
    tv, sv = df["ts_ms"].to_list(), df["aggressor"].to_list()
    while k > 0 and tv[k - 1] == ts and sv[k - 1] == side:
        k -= 1
    return df.head(k), df.slice(k)


async def _download(symbol: str, day: dt.date, tmp: Path) -> Path | None:
    from flowlevels.venues.base import DataNotAvailableError
    from flowlevels.venues.binance import BinanceUSDM

    ad = BinanceUSDM()
    try:
        return await ad.download_trades_day(symbol, day, tmp)
    except DataNotAvailableError:
        return None
    finally:
        await ad.aclose()


def backfill_day(data_dir: Path, symbol: str, day: dt.date, min_usd: float) -> int | None:
    """Prints of one UTC day from the daily archive (None: not published)."""
    from flowlevels.venues.binance import iter_aggtrades_zip

    z = asyncio.run(_download(symbol, day, data_dir / "tmp_raw" / "bigtrades"))
    if z is None:
        return None
    out, carry = [], None
    try:
        for b in iter_aggtrades_zip(z, 500_000):
            if carry is not None and carry.height:
                b = pl.concat([carry, b])
            body, carry = _split_last(b)
            out.append(prints(body, min_usd, "archive"))
        if carry is not None and carry.height:
            out.append(prints(carry, min_usd, "archive"))
    finally:
        z.unlink(missing_ok=True)
    return write(data_dir, symbol, pl.concat(out)) if out else 0


def have_day(data_dir: Path, symbol: str, day: dt.date) -> bool:
    """True when the day's file holds archive rows (a whole day was backfilled)."""
    f = root(data_dir) / symbol / f"{day.isoformat()}.parquet"
    return f.exists() and pl.read_parquet(f).filter(pl.col("src") == "archive").height > 0


# --------------------------------------------------------------------------- live


class PrintAgg:
    """Live aggTrade messages -> closed prints >= the symbol's threshold."""

    def __init__(self, thresholds: dict[str, float]) -> None:
        self.thr = thresholds
        self.cur: dict[str, dict[str, Any]] = {}
        self.done: dict[str, list[dict[str, Any]]] = {s: [] for s in thresholds}
        self.seen = 0  # newest exchange trade time seen (stale prints close against it)

    def feed(self, symbol: str, ts: int, buy: bool, price: float, qty: float) -> None:
        self.seen = max(self.seen, ts)
        c = self.cur.get(symbol)
        side = "B" if buy else "S"
        if c is not None and c["ts"] == ts and c["side"] == side:
            c["qty"] += qty
            c["usd"] += price * qty
            c["n"] += 1
            return
        if c is not None:
            self._close(symbol, c)
        self.cur[symbol] = {"ts": ts, "side": side, "qty": qty, "usd": price * qty, "n": 1}

    def _close(self, symbol: str, c: dict[str, Any]) -> None:
        if c["usd"] >= self.thr.get(symbol, float("inf")):
            self.done.setdefault(symbol, []).append(
                {**c, "price": c["usd"] / c["qty"], "src": "live"}
            )

    def close_stale(self, now_ms: int) -> None:
        for s, c in list(self.cur.items()):
            if now_ms - c["ts"] >= CLOSE_AFTER_MS:
                self._close(s, c)
                del self.cur[s]

    def take(self) -> dict[str, pl.DataFrame]:
        out = {s: pl.DataFrame(rows, schema=SCHEMA) for s, rows in self.done.items() if rows}
        self.done = {s: [] for s in self.thr}
        return out


def stream_url(base: str, symbols: list[str]) -> str:
    return f"{base.rstrip('/')}/stream?streams=" + "/".join(
        f"{s.lower()}@aggTrade" for s in symbols
    )


def parse(raw: str | bytes) -> tuple[str, int, bool, float, float] | None:
    """(symbol, T, taker buy, price, qty) of one combined-stream aggTrade message."""
    d = json.loads(raw)
    x = d.get("data", d)
    if x.get("e") != "aggTrade":
        return None
    return str(x["s"]), int(x["T"]), not bool(x["m"]), float(x["p"]), float(x["q"])


class Feed:
    """The live collector (an asyncio task inside the xflow service)."""

    def __init__(self, url: str, thresholds: dict[str, float], reconnect_max_s: float) -> None:
        self.url, self.agg, self.reconnect_max_s = url, PrintAgg(thresholds), reconnect_max_s
        self.stats = {"msgs": 0, "sessions": 0, "errors": 0, "prints": 0}
        self.taps: list[Any] = []  # D-075: `bubbles.Cells` fed with every trade ("binance")

    async def run(self, stop: asyncio.Event) -> None:
        import websockets

        delay = 1.0
        while not stop.is_set():
            try:
                async with websockets.connect(self.url, max_size=2**22, ping_interval=20,
                                              open_timeout=20, close_timeout=5) as ws:  # fmt: skip
                    self.stats["sessions"] += 1
                    while not stop.is_set():
                        raw = await asyncio.wait_for(ws.recv(), timeout=60.0)
                        p = parse(raw)
                        if p is not None:
                            self.agg.feed(*p)
                            for tap in self.taps:
                                tap.feed("binance", *p)
                            self.stats["msgs"] += 1
                        delay = 1.0
            except Exception as exc:  # reconnect with back-off; open prints are closed
                self.stats["errors"] += 1
                log.warning("bigtrades: %s: %s", type(exc).__name__, str(exc)[:200])
            self.agg.close_stale(2**62)
            for tap in self.taps:
                tap.break_session("binance")
            if stop.is_set():
                break
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.reconnect_max_s)

    def flush(self, data_dir: Path) -> int:
        self.agg.close_stale(self.agg.seen)  # exchange time, never the local clock
        n = 0
        for s, df in self.agg.take().items():
            n += write(data_dir, s, df)
        self.stats["prints"] += n
        return n
