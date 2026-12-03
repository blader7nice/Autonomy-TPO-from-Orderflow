"""`flowlevels xflow`: live multi-exchange BTC taker flow (D-061).

Four public WebSocket trade streams (Coinbase spot, Bybit perp, OKX perp, Bitfinex spot), each
aggregated to closed 1-minute rows in memory (no raw trade is stored) and flushed every
`flush_s`; Bitfinex margin longs / shorts every `margin_every_min` minutes; Bybit / OKX archive
backfill at start and every `backfill_every_h` hours (in a worker thread). Display / shadow
logging only. One writer at a time (`data/xflow/.writer.lock`). Also (D-072) the Binance perp
big-trade prints of the six symbols (`shadow.bigtrades`, data/bigtrades). Also (D-075) the
volume-bubble cells of Binance perp (the same aggTrade stream) and Bybit perp (publicTrade of the
six symbols), data/bubbles, and their archive backfill in the same child process cycle.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import logging
import multiprocessing
import resource
import signal
import time
from pathlib import Path
from typing import Any

import httpx
import polars as pl
import websockets

from flowlevels.config import AppConfig, XflowConfig
from flowlevels.shadow.spot import writer_lock
from flowlevels.xflow import backfill, store
from flowlevels.xflow.agg import MinuteAgg
from flowlevels.xflow.sources import Bitfinex, Bybit, Coinbase, Okx

log = logging.getLogger(__name__)
MIN = 60_000


def check_okx_ct_val(cfg: XflowConfig) -> None:
    """Fail fast when OKX changed the contract size the BTC conversion relies on."""
    r = httpx.get(
        f"{cfg.okx_rest_url}/api/v5/public/instruments",
        params={"instType": "SWAP", "instId": cfg.okx_inst},
        timeout=20,
    )
    r.raise_for_status()
    d = r.json()["data"][0]
    if float(d["ctVal"]) != cfg.okx_ct_val or d["ctValCcy"] != "BTC":
        raise RuntimeError(
            f"OKX {cfg.okx_inst} ctVal {d['ctVal']} {d['ctValCcy']} != config {cfg.okx_ct_val} BTC"
        )


class Feed:
    def __init__(
        self, src: Any, url: str, cfg: XflowConfig, ping: tuple[float, str] | None = None
    ) -> None:
        self.src, self.url, self.cfg, self.ping = src, url, cfg, ping
        self.agg = MinuteAgg(int(cfg.grace_s * 1000))
        self.stats = {"msgs": 0, "trades": 0, "sessions": 0, "gaps": 0, "errors": 0}

    async def run(self, stop: asyncio.Event) -> None:
        delay = 1.0
        while not stop.is_set():
            try:
                async with websockets.connect(
                    self.url, max_size=2**22, ping_interval=20, open_timeout=20, close_timeout=5
                ) as ws:
                    await ws.send(self.src.subscribe())
                    self.stats["sessions"] += 1
                    last_ping = time.monotonic()
                    while not stop.is_set():
                        timeout = self.ping[0] if self.ping else 60.0
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
                        except TimeoutError:
                            raw = None
                        if self.ping and time.monotonic() - last_ping >= self.ping[0]:
                            await ws.send(self.ping[1])
                            last_ping = time.monotonic()
                        if raw is None:
                            if not self.ping:
                                raise TimeoutError("no message for 60 s")
                            continue
                        p = self.src.parse(raw)
                        self.stats["msgs"] += 1
                        self.stats["trades"] += len(p.trades)
                        self.stats["gaps"] += int(p.gap)
                        self.agg.feed(p)
                        delay = 1.0
            except Exception as exc:  # reconnect with back-off; the minute in progress is lost
                self.stats["errors"] += 1
                log.warning("%s: %s: %s", self.src.name, type(exc).__name__, str(exc)[:200])
            self.agg.break_session()
            if hasattr(self.src, "last_id"):
                self.src.last_id = None
            if stop.is_set():
                break
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.cfg.reconnect_max_s)

    def flush(self, root: Path) -> int:
        rows = self.agg.take()
        if not rows:
            return 0
        df = pl.DataFrame(rows, schema=["minute_ts", "buy", "sell", "trades"], orient="row")
        store.write_minutes(root, self.src.name, df.with_columns(pl.lit("live").alias("src")))
        return len(rows)


async def margin_loop(cfg: XflowConfig, root: Path, stop: asyncio.Event) -> None:
    every = cfg.margin_every_min * MIN
    with httpx.Client(timeout=30) as http:
        last = store.load_margin(root, 0, 2**62)
        start = (
            int(last["ts"].to_numpy().max()) + 1
            if last.height
            else int(dt.datetime.combine(cfg.backfill_start, dt.time(), dt.UTC).timestamp() * 1000)
        )
        while not stop.is_set():
            try:
                end = int(time.time() * 1000)  # request bound only; stored times are Bitfinex MTS
                df = await asyncio.to_thread(backfill.margin_hist, cfg, http, start, end)
                if df.height:
                    store.write_margin(root, df)
                    start = int(df["ts"].to_numpy().max()) + 1
            except Exception as exc:
                log.warning("bitfinex margin: %s", str(exc)[:200])
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=every / 1000)


def run_backfill(cfg: XflowConfig, root: Path, stop: asyncio.Event | None = None) -> dict[str, int]:
    tmp = root / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    for f in tmp.iterdir():  # downloads left by an interrupted run
        f.unlink()
    halt = (lambda: stop.is_set()) if stop else (lambda: False)
    yday = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=1)  # request range only
    out = {}
    with httpx.Client(timeout=httpx.Timeout(120, connect=20), follow_redirects=True) as http:
        for name, fn in (
            ("bybit_perp", backfill.backfill_bybit),
            ("okx_perp", backfill.backfill_okx),
        ):
            try:
                out[name] = fn(cfg, root, cfg.backfill_start, yday, tmp, http, halt)
            except Exception as exc:
                log.warning("%s backfill: %s", name, str(exc)[:300])
    return out


def _bubbles_child(cfg_json: str, data_dir: str) -> None:
    """D-075: the last `backfill_days` archive days of the bubble cells (both venues)."""
    from flowlevels.shadow import bubbles

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cfg = AppConfig.model_validate_json(cfg_json)
    days = bubbles.recent_days(cfg.shadow.bubbles.backfill_days, int(time.time() * 1000))
    try:
        res = bubbles.backfill(cfg, Path(data_dir), list(cfg.shadow.symbols), days)
    except Exception as exc:
        log.warning("bubbles backfill: %s", str(exc)[:300])
        return
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    log.info("bubbles backfill: %s (child peak RSS %.0f MB)", res, rss)


def _backfill_child(xc_json: str, root: str) -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    res = run_backfill(XflowConfig.model_validate_json(xc_json), Path(root))
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    log.info("archive backfill: %s (child peak RSS %.0f MB)", res, rss)


async def run(cfg: AppConfig, data_dir: Path, backfill_on: bool = True) -> None:
    xc = cfg.shadow.xflow
    root = data_dir / "xflow"
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per REST request otherwise
    check_okx_ct_val(xc)
    with writer_lock(root):
        feeds = [
            Feed(Coinbase(xc.coinbase_product), xc.coinbase_ws_url, xc),
            Feed(Bybit(xc.bybit_symbol), xc.bybit_ws_url, xc, (xc.bybit_ping_s, Bybit.ping())),
            Feed(Okx(xc.okx_inst, xc.okx_ct_val), xc.okx_ws_url, xc, (xc.okx_ping_s, "ping")),
            Feed(Bitfinex(xc.bitfinex_symbol), xc.bitfinex_ws_url, xc),
        ]
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        tasks = [asyncio.create_task(f.run(stop)) for f in feeds]
        big = None  # D-072: Binance perp aggressor prints >= notional, six symbols
        if cfg.shadow.big_trades_enabled:
            from flowlevels.shadow import bigtrades

            thr = {s: float(cfg.shadow.big_trades_usd[s]) for s in cfg.shadow.symbols
                   if s in cfg.shadow.big_trades_usd}  # fmt: skip
            big = bigtrades.Feed(bigtrades.stream_url(cfg.shadow.big_trades_ws_url, list(thr)), thr,
                                 xc.reconnect_max_s)  # fmt: skip
            tasks.append(asyncio.create_task(big.run(stop)))
        cells = None  # D-075: volume-bubble cells, Binance (tap on `big`) + Bybit perp
        bb_feed = None
        if cfg.shadow.bubbles.enabled:
            from flowlevels.shadow import bubbles

            bc = cfg.shadow.bubbles
            syms = [s for s in cfg.shadow.symbols if s in bc.bucket]
            cells = bubbles.Cells({s: bc.bucket[s] for s in syms}, int(bc.grace_s * 1000))
            if big is None:  # the aggTrade stream without big-trade prints
                from flowlevels.shadow import bigtrades

                big = bigtrades.Feed(bigtrades.stream_url(cfg.shadow.big_trades_ws_url, syms), {},
                                     xc.reconnect_max_s)  # fmt: skip
                tasks.append(asyncio.create_task(big.run(stop)))
            big.taps.append(cells)
            bb_feed = bubbles.BybitFeed(bc, syms, cells, xc.reconnect_max_s)
            tasks.append(asyncio.create_task(bb_feed.run(stop)))
        tasks.append(asyncio.create_task(margin_loop(xc, root, stop)))

        async def backfill_loop() -> None:
            # in a child process: archive parsing needs a few hundred MB that a long-running
            # feed would otherwise keep; the child returns it to the OS when it exits
            mp = multiprocessing.get_context("spawn")
            while not stop.is_set():
                p = mp.Process(target=_backfill_child, args=(xc.model_dump_json(), str(root)),
                               daemon=True)  # fmt: skip
                p.start()
                while p.is_alive() and not stop.is_set():
                    await asyncio.sleep(2)
                if p.is_alive():
                    p.terminate()
                await asyncio.to_thread(p.join, 30)
                if cells is not None and not stop.is_set():
                    args = (cfg.model_dump_json(), str(data_dir))
                    q = mp.Process(target=_bubbles_child, args=args, daemon=True)
                    q.start()
                    while q.is_alive() and not stop.is_set():
                        await asyncio.sleep(2)
                    if q.is_alive():
                        q.terminate()
                    await asyncio.to_thread(q.join, 30)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=xc.backfill_every_h * 3600)

        if backfill_on:
            tasks.append(asyncio.create_task(backfill_loop()))
        last_report = time.monotonic()
        try:
            while not stop.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=xc.flush_s)
                for f in feeds:
                    f.flush(root)
                if big is not None:
                    big.flush(data_dir)
                if cells is not None:
                    cells.flush(data_dir)
                if time.monotonic() - last_report >= 600:
                    last_report = time.monotonic()
                    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
                    log.info(
                        "xflow: peak RSS %.0f MB; %s",
                        rss,
                        {f.src.name: {**f.stats, "late": f.agg.late} for f in feeds},
                    )
                    if big is not None:
                        log.info("bigtrades: %s", big.stats)
                    if cells is not None and bb_feed is not None:
                        log.info("bubbles: %s bybit %s", cells.stats, bb_feed.stats)
        finally:
            stop.set()
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for f in feeds:
                f.flush(root)
            if big is not None:
                big.flush(data_dir)
            if cells is not None:
                cells.flush(data_dir)
                cells.take(final=True)  # minutes still open are incomplete: dropped
            log.info("xflow stopped")
