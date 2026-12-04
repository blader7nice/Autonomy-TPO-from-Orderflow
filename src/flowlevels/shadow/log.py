"""Research shadow log (D-058): HTF zone first touches and 4H swing take-outs with their
reaction and the spot / perp delta around them. SQLite `data/shadow/shadow.sqlite`, separate
from the paper database; no rule, ledger or alert reads it.

The log is a pure function of the stored candles: every cycle recomputes the events of the
lookback and upserts them (an event's row only gains values as its horizons complete). Events
before `shadow.log_start` (the hold-out and earlier) are never written, and the spot / perp
deltas are read from `log_start` on only.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.shadow import htf
from flowlevels.shadow.cvd import Delta

MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
MARGIN_MAX_AGE = 15 * MIN  # a margin sample older than this does not count
METRICS = [f"{k}_{h}h" for h in (4, 12, 24) for k in ("mfe", "mae")]
FLOW = ["spot_delta_pre", "perp_delta_pre", "spot_delta_post", "perp_delta_post",
        "spot_vol_pre", "perp_vol_pre", "spot_vol_post", "perp_vol_post"]  # fmt: skip
# multi-exchange BTC flow around the event (D-061; NULL for other symbols or missing data):
# Coinbase / Bitfinex spot and Binance+Bybit+OKX perp delta, Bitfinex margin longs / shorts change
XFLOW = [f"{k}_{tag}" for k in ("cb_delta", "bfx_delta", "perpx_delta", "bfx_long_chg",
                                "bfx_short_chg") for tag in ("pre", "post")]  # fmt: skip
_M = ", ".join(f"{c} REAL" for c in METRICS + FLOW + XFLOW)
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS htf_zone_touches (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL,
  timeframe TEXT NOT NULL,            -- 4h | 1d
  side TEXT NOT NULL,                 -- demand | supply
  zone_low REAL NOT NULL,
  zone_high REAL NOT NULL,
  near REAL NOT NULL,                 -- edge price reaches first (demand: top, supply: bottom)
  far REAL NOT NULL,
  created_ts INTEGER NOT NULL,        -- zone exists from (close of bar i+1), ms UTC
  touch_ts INTEGER NOT NULL,          -- open of the first 1m candle reaching the near edge
  atr1h REAL,                         -- ATR(1h) known at touch_ts
  {_M},                               -- excursions from the near edge in ATR(1h); flow: base
  delta_window_min INTEGER NOT NULL,  -- pre = [t - w, t), post = [t, t + w)
  complete INTEGER NOT NULL DEFAULT 0,
  updated_ts INTEGER NOT NULL,
  UNIQUE(symbol, timeframe, side, created_ts, near, far)
);
CREATE TABLE IF NOT EXISTS htf_swing_events (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL,
  swing_side TEXT NOT NULL,           -- high | low (4H fractal)
  swing_ts INTEGER NOT NULL,          -- open of the fractal 4H bar
  swing_price REAL NOT NULL,
  confirmed_ts INTEGER NOT NULL,      -- close of bar j + n: known from
  event_ts INTEGER NOT NULL,          -- open of the take-out minute
  kind TEXT,                          -- sfp | breakout (at the close of the 4H bar), NULL = pending
  classify_ts INTEGER,
  direction INTEGER,                  -- expected: sfp against the take-out, breakout with it
  atr1h REAL,
  {_M},                               -- excursions from the swing level in the expected direction
  delta_window_min INTEGER NOT NULL,
  complete INTEGER NOT NULL DEFAULT 0,
  updated_ts INTEGER NOT NULL,
  UNIQUE(symbol, swing_side, swing_ts)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
ZONE_KEY = ("symbol", "timeframe", "side", "created_ts", "near", "far")
SWING_KEY = ("symbol", "swing_side", "swing_ts")


def now_ms() -> int:
    return int(dt.datetime.now(dt.UTC).timestamp() * 1000)


def day_ms(d: dt.date) -> int:
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.UTC).timestamp() * 1000)


class ShadowDb:
    def __init__(self, path: Path, readonly: bool = False) -> None:
        self.path = path
        if readonly:
            self.db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False,
                                      timeout=5)  # fmt: skip
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path, check_same_thread=False, timeout=30)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.executescript(SCHEMA)
            from flowlevels.shadow.divergence import SCHEMA as DIV_SCHEMA  # D-072

            self.db.executescript(DIV_SCHEMA)
            from flowlevels.shadow.bubbles import LOG_SCHEMA as BUB_SCHEMA  # D-075

            self.db.executescript(BUB_SCHEMA)
            from flowlevels.shadow.exits import SCHEMA as EXIT_SCHEMA  # D-076

            self.db.executescript(EXIT_SCHEMA)
            for table in ("htf_zone_touches", "htf_swing_events"):  # columns added later (D-061)
                have = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
                for c in XFLOW:
                    if c not in have:
                        self.db.execute(f"ALTER TABLE {table} ADD COLUMN {c} REAL")
            self.db.commit()
        self.db.row_factory = sqlite3.Row

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self.db:
            yield self.db

    def rows(self, sql: str, args: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def upsert(self, table: str, key: tuple[str, ...], rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        cols = list(rows[0])
        upd = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in key)
        sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
               f"ON CONFLICT({', '.join(key)}) DO UPDATE SET {upd}")  # fmt: skip
        with self.tx() as db:
            db.executemany(sql, [tuple(r[c] for c in cols) for r in rows])
        return len(rows)

    def set_meta(self, key: str, value: str) -> None:
        with self.tx() as db:
            db.execute("INSERT INTO meta VALUES(?,?) ON CONFLICT(key) DO UPDATE SET "
                       "value=excluded.value", (key, value))  # fmt: skip


# --------------------------------------------------------------------------- compute


def _flow(spot: Delta, perp: Delta, t: int, w: int) -> dict[str, float | None]:
    out: dict[str, float | None] = {}
    for name, dl in (("spot", spot), ("perp", perp)):
        for tag, (t0, t1) in (("pre", (t - w, t)), ("post", (t, t + w))):
            x = dl.complete(t0, t1)
            out[f"{name}_delta_{tag}"] = x[0] if x else None
            out[f"{name}_vol_{tag}"] = x[1] if x else None
    return out


def _xflow(x: dict[str, Any] | None, t: int, w: int) -> dict[str, float | None]:
    """D-061 columns: deltas of [t - w, t) / [t, t + w) when every minute is present; margin
    change between the newest samples strictly before t - w, t and t + w (Bitfinex MTS)."""
    out: dict[str, float | None] = dict.fromkeys(XFLOW)
    if not x:
        return out
    for col, key in (("cb_delta", "coinbase_spot"), ("bfx_delta", "bitfinex_spot"),
                     ("perpx_delta", "perp_all")):  # fmt: skip
        dl = x["deltas"].get(key)
        if dl is None:
            continue
        for tag, (t0, t1) in (("pre", (t - w, t)), ("post", (t, t + w))):
            c = dl.complete(t0, t1)
            out[f"{col}_{tag}"] = c[0] if c else None
    mg = x.get("margin")
    if mg is not None and mg.height:
        ts = mg["ts"].to_numpy()
        for side in ("long", "short"):
            v = mg[side].to_numpy()

            def at(q: int, _v: Any = v) -> float | None:
                i = int(np.searchsorted(ts, q, side="left")) - 1
                return None if i < 0 or q - int(ts[i]) > MARGIN_MAX_AGE else float(_v[i])

            # post only once a sample at or after t + w exists (the window is over)
            a, b = at(t - w), at(t)
            c = at(t + w) if int(ts[-1]) >= t + w else None
            out[f"bfx_{side}_chg_pre"] = None if a is None or b is None else b - a
            out[f"bfx_{side}_chg_post"] = None if b is None or c is None else c - b
    return out


def _complete(t: int, mins: htf.Minutes, spot: Delta, perp: Delta, w: int, hz: int) -> int:
    """1 when nothing can change any more: candles cover the longest horizon and both delta
    sources reach past the post window (a missing minute inside stays a permanent gap)."""
    ends = [mins.end, spot.end or 0, perp.end or 0]
    return int(mins.end >= t + hz * HOUR and min(ends[1:]) >= t + w)


def compute(
    cfg: AppConfig,
    symbol: str,
    m: pl.DataFrame,
    spot: pl.DataFrame,
    perp: pl.DataFrame,
    end: int,
    xflow: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(zone touch rows, swing event rows) of one symbol from 1m perp candles `m`, spot and
    perp minute deltas, as of `end` (exclusive). Only events at or after `log_start`.
    `xflow` (BTC, D-061): {"deltas": {name: Delta}, "margin": frame ts/long/short}, read
    before `end` only."""
    sc = cfg.shadow
    start = day_ms(sc.log_start)
    m = m.filter(pl.col("minute_ts") < end)
    if not m.height:
        return [], []
    mins = htf.Minutes(m)
    end = min(end, mins.end)
    sd = Delta(spot.filter((pl.col("minute_ts") >= start) & (pl.col("minute_ts") < end)))
    pd_ = Delta(perp.filter((pl.col("minute_ts") >= start) & (pl.col("minute_ts") < end)))
    atr = htf.Atr1h(m, cfg.levels.atr_period_1h)
    w = sc.delta_window_min * MIN
    hz = max(sc.horizons_h)
    if xflow is not None:  # nothing at or after `end`
        mg = xflow.get("margin")
        xflow = {"deltas": {k: Delta(_cut(d, start, end)) for k, d in xflow["deltas"].items()},
                 "margin": None if mg is None else mg.filter(pl.col("ts") < end)}  # fmt: skip
    upd = now_ms()
    zrows = []
    for z in htf.zones(m, list(sc.htf_timeframes), end - sc.lookback_days * DAY, end):
        if z.touch is None or z.touch < start:
            continue
        a = atr.at(z.touch)
        zrows.append({
            "symbol": symbol, "timeframe": z.tf, "side": "demand" if z.direction > 0 else "supply",
            "zone_low": z.low, "zone_high": z.high, "near": z.near, "far": z.far,
            "created_ts": z.created, "touch_ts": z.touch, "atr1h": a,
            **_metrics(mins, z.touch, z.near, z.direction, a, sc.horizons_h),
            **_flow(sd, pd_, z.touch, w), **_xflow(xflow, z.touch, w),
            "delta_window_min": sc.delta_window_min,
            "complete": _complete(z.touch, mins, sd, pd_, w, hz), "updated_ts": upd,
        })  # fmt: skip
    srows = []
    for e in htf.swing_events(m, sc.swing_fractal_n, start, end):
        a = atr.at(e.event_ts)
        d = e.direction
        met = (_metrics(mins, e.event_ts, e.level, d, a, sc.horizons_h) if d is not None
               else dict.fromkeys(METRICS))  # fmt: skip
        srows.append({
            "symbol": symbol, "swing_side": e.side, "swing_ts": e.swing_ts,
            "swing_price": e.level, "confirmed_ts": e.confirmed, "event_ts": e.event_ts,
            "kind": e.kind, "classify_ts": e.classify_ts, "direction": d, "atr1h": a,
            **met, **_flow(sd, pd_, e.event_ts, w), **_xflow(xflow, e.event_ts, w),
            "delta_window_min": sc.delta_window_min,
            "complete": int(d is not None) * _complete(e.event_ts, mins, sd, pd_, w, hz),
            "updated_ts": upd,
        })  # fmt: skip
    return zrows, srows


def _cut(df: pl.DataFrame, start: int, end: int) -> pl.DataFrame:
    return df.filter((pl.col("minute_ts") >= start) & (pl.col("minute_ts") < end))


def _metrics(mins: htf.Minutes, t: int, level: float, d: int, atr: float | None,
             hours: Sequence[int]) -> dict[str, float | None]:  # fmt: skip
    x = htf.excursions(mins, t, level, d, atr, hours)
    return {c: x.get(c) for c in METRICS}
