"""Validate the xflow minutes against each exchange's own 1m candles (D-061, step 7).

Per source over [t0, t1): minutes in both, correlation of our volume with the candle volume,
median / max relative difference, and correlation of our taker delta with the candle's
close - open (a sign check on the side mapping: it must be clearly positive).
Candle endpoints (public, documented): Coinbase /products/<p>/candles (granularity 60, volume
BTC), Bybit /v5/market/kline (linear, volume BTC), OKX /api/v5/market/candles or history-candles
(volCcy = BTC for BTC-USDT-SWAP), Bitfinex /v2/candles/trade:1m:<sym>/hist (volume BTC).
"""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import polars as pl

from flowlevels.config import XflowConfig
from flowlevels.xflow import store

MIN = 60_000
CSCHEMA = {"minute_ts": pl.Int64, "c_vol": pl.Float64, "c_open": pl.Float64, "c_close": pl.Float64}


def _frame(rows: list[tuple[int, float, float, float]]) -> pl.DataFrame:
    return (
        pl.DataFrame(
            rows,
            schema=["minute_ts", "c_vol", "c_open", "c_close"],
            orient="row",
        )
        .unique("minute_ts")
        .sort("minute_ts")
    )


def candles(cfg: XflowConfig, source: str, t0: int, t1: int, http: httpx.Client) -> pl.DataFrame:
    rows: list[tuple[int, float, float, float]] = []
    if source == "coinbase_spot":
        a = t0
        while a < t1:
            b = min(a + 300 * MIN, t1)
            iso = [dt.datetime.fromtimestamp(x / 1000, dt.UTC).isoformat() for x in (a, b - MIN)]
            r = http.get(
                f"https://api.exchange.coinbase.com/products/{cfg.coinbase_product}/candles",
                params={"granularity": 60, "start": iso[0], "end": iso[1]},
            )
            r.raise_for_status()
            rows += [(int(c[0]) * 1000, float(c[5]), float(c[3]), float(c[4])) for c in r.json()]
            a = b
            time.sleep(0.4)
    elif source == "bybit_perp":
        a = t0
        while a < t1:
            r = http.get(
                "https://api.bybit.com/v5/market/kline",
                params={
                    "category": "linear",
                    "symbol": cfg.bybit_symbol,
                    "interval": "1",
                    "start": a,
                    "end": min(a + 999 * MIN, t1 - MIN),
                    "limit": 1000,
                },
            )
            r.raise_for_status()
            rows += [
                (int(c[0]), float(c[5]), float(c[1]), float(c[4]))
                for c in r.json()["result"]["list"]
            ]
            a += 1000 * MIN
            time.sleep(0.2)
    elif source == "okx_perp":
        after = t1
        while after > t0:
            r = http.get(
                f"{cfg.okx_rest_url}/api/v5/market/history-candles",
                params={"instId": cfg.okx_inst, "bar": "1m", "after": after, "limit": 100},
            )
            r.raise_for_status()
            got = r.json()["data"]
            if not got:
                break
            rows += [(int(c[0]), float(c[6]), float(c[1]), float(c[4])) for c in got]
            after = min(int(c[0]) for c in got)
            time.sleep(0.25)
    elif source == "bitfinex_spot":
        r = http.get(
            f"{cfg.bitfinex_rest_url}/v2/candles/trade:1m:{cfg.bitfinex_symbol}/hist",
            params={"start": t0, "end": t1 - MIN, "limit": 10000, "sort": 1},
        )
        r.raise_for_status()
        rows += [(int(c[0]), float(c[5]), float(c[1]), float(c[2])) for c in r.json()]
    df = _frame(rows) if rows else pl.DataFrame(schema=CSCHEMA)
    return df.filter((pl.col("minute_ts") >= t0) & (pl.col("minute_ts") < t1))


def compare(ours: pl.DataFrame, c: pl.DataFrame) -> dict[str, Any]:
    j = ours.join(c, on="minute_ts", how="inner")
    if j.height < 3:
        return {"minutes": int(j.height)}
    v = (j["buy"] + j["sell"]).to_numpy()
    cv = j["c_vol"].to_numpy()
    d = (j["buy"] - j["sell"]).to_numpy()
    ret = (j["c_close"] - j["c_open"]).to_numpy()
    rel = np.abs(v - cv) / np.maximum(cv, 1e-12)
    return {
        "minutes": int(j.height),
        "corr_volume": float(np.corrcoef(v, cv)[0, 1]),
        "median_rel_volume_diff": float(np.median(rel)),
        "max_rel_volume_diff": float(np.max(rel)),
        "sum_volume_ratio": float(v.sum() / max(cv.sum(), 1e-12)),
        "corr_delta_vs_return": float(np.corrcoef(d, ret)[0, 1]),
    }


def run(cfg: XflowConfig, root: Path, t0: int, t1: int) -> dict[str, Any]:
    out: dict[str, Any] = {}
    with httpx.Client(timeout=30) as http:
        for s in store.SOURCES:
            ours = store.load_minutes(root, s, t0, t1)
            res: dict[str, Any] = {"stored_minutes": int(ours.height)}
            if ours.height:
                res.update(compare(ours, candles(cfg, s, t0, t1, http)))
                res["src"] = sorted(set(ours["src"].to_list()))
            out[s] = res
    return out
