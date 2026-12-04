"""`flowlevels shadow`: spot kline feed + research shadow log (D-058), one process.

Every minute (a few seconds after it closes) the new spot minutes of the six symbols are
fetched over REST (one request each, weight 2, paced; the IP is shared) and every
`spot_flush_minutes` written to the spot store. Every `loop_minutes` the shadow log is
recomputed from the stored candles (perp: research + paper live store, read-only) and upserted,
after polling the 5m open interest of the six symbols (D-072); the divergence log (D-072) is
recomputed in the same cycle.
At start, missing whole days since `log_start` come from data.binance.vision first (no REST
weight). It never touches the paper database, its kline store or the aggressor store.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from pathlib import Path
from typing import Any

import polars as pl

from flowlevels.config import AppConfig
from flowlevels.paper.verify import Candles
from flowlevels.shadow import cvd, oi, spot
from flowlevels.shadow import divergence as dv
from flowlevels.shadow.log import SWING_KEY, ZONE_KEY, ShadowDb, compute, day_ms, now_ms

log = logging.getLogger(__name__)
MIN = 60_000
HOUR = 3_600_000
DAY = 86_400_000


def spot_root(data_dir: Path) -> Path:
    return data_dir / "spot_klines"


def shadow_db_path(data_dir: Path) -> Path:
    return data_dir / "shadow" / "shadow.sqlite"


class SpotFeed:
    def __init__(self, root: Path, symbols: list[str], rest: spot.SpotRest, start_ms: int,
                 pace_s: float) -> None:  # fmt: skip
        self.root, self.symbols, self.rest = root, symbols, rest
        self.start_ms, self.pace_s = start_ms, pace_s
        self.last: dict[str, int | None] = {s: spot.last_minute(root, s) for s in symbols}
        self.mem: dict[str, list[pl.DataFrame]] = {s: [] for s in symbols}

    def pace(self) -> None:
        time.sleep(self.pace_s)

    def poll(self) -> int:
        n = 0
        for i, s in enumerate(self.symbols):
            if i:
                self.pace()
            last = self.last[s]
            after = last if last is not None else self.start_ms - MIN
            try:
                df = spot.backfill(self.rest.klines, s, after, self.pace)
            except Exception as exc:  # next minute retries from the same point
                log.warning("spot poll %s: %s", s, type(exc).__name__)
                continue
            if df.height:
                self.mem[s].append(df)
                self.last[s] = int(df["minute_ts"][-1])
                n += df.height
        return n

    def flush(self) -> int:
        n = 0
        for s in self.symbols:
            if self.mem[s]:
                n += spot.write_rows(self.root, s, pl.concat(self.mem[s]))
                self.mem[s] = []
        return n


def xflow_inputs(cfg: AppConfig, data_dir: Path, symbol: str, start: int, end: int,
                 perp: pl.DataFrame) -> dict[str, Any] | None:  # fmt: skip
    """Minute deltas of the multi-exchange lines and the Bitfinex margin samples (D-061)."""
    if symbol != cfg.shadow.xflow.symbol:
        return None
    from flowlevels.xflow import store
    from flowlevels.xflow import view as xview

    root = data_dir / "xflow"
    return {
        "deltas": xview.frames(root, start, end, perp),
        "margin": store.load_margin(root, start, end),
    }


def poll_oi(cfg: AppConfig, data_dir: Path, rest: Any) -> dict[str, int]:
    """New 5m open-interest samples of every symbol (D-072); failures retry next cycle."""
    out: dict[str, int] = {}
    for s in cfg.shadow.symbols:
        try:
            out[s] = oi.update(rest, data_dir, s, now_ms(), pace=lambda: time.sleep(1.0))
        except Exception as exc:
            log.warning("oi %s: %s", s, type(exc).__name__)
        time.sleep(1.0)
    return out


_div_hour: dict[str, int] = {}  # UTC hour of the last divergence-log run (this process)


def cycle(cfg: AppConfig, data_dir: Path, db: ShadowDb, candles: Candles,
          fapi: Any | None = None) -> dict[str, Any]:  # fmt: skip
    """Recompute and upsert the shadow log of every symbol (and poll open interest first)."""
    sc = cfg.shadow
    t0 = time.perf_counter()
    if fapi is not None and sc.oi_enabled:
        poll_oi(cfg, data_dir, fapi)
    end = now_ms() // MIN * MIN
    start = day_ms(sc.log_start)
    anchor = (end - (sc.lookback_days + 3) * DAY) // DAY * DAY
    out: dict[str, Any] = {}
    # the divergence log recomputes every event since log_start (~10 s / symbol on the VPS):
    # once per UTC hour, enough for its +1 h .. +24 h forward returns (D-072)
    div_due = sc.divergence_log and _div_hour.get("h") != end // HOUR
    for s in sc.symbols:
        m = candles.disk(s, anchor)
        sp = cvd.load_spot(spot_root(data_dir), s, start, end)
        pp = cvd.load_perp(data_dir, s, start, end)
        z, w = compute(cfg, s, m, sp, pp, end, xflow_inputs(cfg, data_dir, s, start, end, pp))
        db.upsert("htf_zone_touches", ZONE_KEY, z)
        db.upsert("htf_swing_events", SWING_KEY, w)
        out[s] = {"zone_touches": len(z), "swing_events": len(w)}
        if div_due:
            try:
                dr = dv.compute(cfg, data_dir, s, m, end, now_ms())
                db.upsert("divergence_events", dv.KEY, dr)
                out[s]["divergences"] = len(dr)
            except Exception:  # the divergence log never stops the other logs
                log.exception("divergence log %s", s)
            if sc.bubbles.enabled:  # D-075: big_bubbles, hourly with the divergence log
                try:
                    from flowlevels.shadow import bubbles

                    br = bubbles.log_rows(cfg, data_dir, s, m, end, now_ms())
                    db.upsert("big_bubbles", bubbles.LOG_KEY, br)
                    out[s]["bubbles"] = len(br)
                except Exception:
                    log.exception("bubbles log %s", s)
    if div_due:
        _div_hour["h"] = end // HOUR
    try:  # D-076: shadow exit comparison of every paper trade (research only)
        from flowlevels.shadow import exits

        er = exits.compute(cfg, data_dir / "paper" / "paper.sqlite", candles, now_ms())
        db.upsert("exit_shadow", exits.KEY, er)
        out["exit_shadow"] = len(er)
    except Exception:
        log.exception("exit shadow")
    db.set_meta("last_cycle_ms", str(now_ms()))
    log.info("shadow cycle %.1fs %s", time.perf_counter() - t0, out)
    return out


async def fill_gaps(cfg: AppConfig, adapter: Any, data_dir: Path, until: dt.date) -> int:
    """Whole missing spot days [log_start, until] from data.binance.vision."""
    root = spot_root(data_dir)
    n = 0
    for s in cfg.shadow.symbols:
        last = spot.last_minute(root, s)
        frm = cfg.shadow.log_start
        if last is not None:
            frm = max(frm, dt.datetime.fromtimestamp(last / 1000, dt.UTC).date())
        if frm <= until:
            tmp = data_dir / "tmp_raw" / "spot"
            n += await spot.fill_history(adapter, root, s, frm, until, tmp)
    return n


def run(cfg: AppConfig, data_dir: Path, adapter: Any, once: bool = False) -> int:
    sc = cfg.shadow
    root = spot_root(data_dir)
    with spot.writer_lock(root):
        yday = dt.datetime.now(dt.UTC).date() - dt.timedelta(days=1)
        try:
            n = asyncio.run(fill_gaps(cfg, adapter, data_dir, yday))
            log.info("spot history: %d minutes from data.binance.vision", n)
        except Exception as exc:  # REST backfill covers what the archive could not
            log.warning("spot history fill failed: %s", exc)
        rest = spot.SpotRest(sc.spot_rest_url, sc.spot_weight_budget_1m)
        feed = SpotFeed(root, list(sc.symbols), rest, day_ms(sc.log_start), sc.spot_pace_s)
        feed.poll()
        feed.flush()
        db = ShadowDb(shadow_db_path(data_dir))
        candles = Candles(data_dir, None)
        fapi = spot.SpotRest(sc.fapi_rest_url, sc.fapi_weight_budget_1m)
        cycle(cfg, data_dir, db, candles, fapi)
        if once:
            return 0
        while True:
            now = time.time()
            time.sleep(60.0 - now % 60.0 + sc.spot_poll_offset_s)
            minute = int(time.time() // 60)
            feed.poll()
            if minute % sc.spot_flush_minutes == 0:
                feed.flush()
            if minute % sc.loop_minutes == 0:
                try:
                    feed.flush()
                    cycle(cfg, data_dir, db, candles, fapi)
                except Exception:  # never let the research log stop the spot feed
                    log.exception("shadow cycle failed")
