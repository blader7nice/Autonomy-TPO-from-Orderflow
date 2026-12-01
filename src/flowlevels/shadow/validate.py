"""Spot kline delta vs spot aggTrades (D-058 step 5).

For the last N complete minutes, per minute: delta from the spot klines (2 x taker-buy - volume)
and from the spot aggTrades (sum of qty, signed by the aggressor: `m` = buyer is maker =>
seller-aggressor => negative). Reports the correlation, sign agreement and differences.
REST cost: one klines request (weight 2) and ceil(trades / 1000) aggTrades requests (weight 4
each), paced, under the spot weight budget.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import polars as pl

from flowlevels.shadow.spot import SpotRest

MIN = 60_000


def agg_minutes(trades: list[dict[str, Any]], t0: int, t1: int) -> pl.DataFrame:
    """Per-minute (delta, volume) of aggTrades with T in [t0, t1)."""
    if not trades:
        return pl.DataFrame(schema={"minute_ts": pl.Int64, "delta": pl.Float64,
                                    "volume": pl.Float64})  # fmt: skip
    df = pl.DataFrame({
        "T": [int(x["T"]) for x in trades], "q": [float(x["q"]) for x in trades],
        "m": [bool(x["m"]) for x in trades],
    }).filter((pl.col("T") >= t0) & (pl.col("T") < t1))  # fmt: skip
    signed = pl.when(pl.col("m")).then(-pl.col("q")).otherwise(pl.col("q"))
    return (
        df.with_columns((pl.col("T") // MIN * MIN).alias("minute_ts"), signed.alias("s"))
        .group_by("minute_ts")
        .agg(pl.col("s").sum().alias("delta"), pl.col("q").sum().alias("volume"))
        .sort("minute_ts")
    )


def compare(kl: pl.DataFrame, ag: pl.DataFrame) -> dict[str, Any]:
    k = kl.select("minute_ts", (2 * pl.col("taker_buy_volume") - pl.col("volume")).alias("kd"),
                  pl.col("volume").alias("kv"))  # fmt: skip
    j = k.join(ag, on="minute_ts", how="left").fill_null(0.0)
    kd, ad = j["kd"].to_numpy(), j["delta"].to_numpy()
    kv, av = j["kv"].to_numpy(), j["volume"].to_numpy()
    nz = (np.abs(kd) > 0) | (np.abs(ad) > 0)
    return {
        "minutes": int(j.height),
        "corr_delta": float(np.corrcoef(kd, ad)[0, 1]) if j.height > 2 else None,
        "sign_agree": float(np.mean(np.sign(kd[nz]) == np.sign(ad[nz]))) if nz.any() else None,
        "max_abs_delta_diff": float(np.max(np.abs(kd - ad))) if j.height else None,
        "max_rel_volume_diff": float(np.max(np.abs(kv - av) / np.maximum(kv, 1e-12))),
        "sum_kline_delta": float(kd.sum()), "sum_aggtrade_delta": float(ad.sum()),
        "sum_volume": float(kv.sum()),
    }  # fmt: skip


def run(rest: SpotRest, symbol: str, minutes: int, pace_s: float = 0.3) -> dict[str, Any]:
    if not 1 <= minutes <= 60:
        raise ValueError("minutes must be 1..60 (aggTrades startTime/endTime span <= 1 h)")
    t1 = int(time.time() * 1000) // MIN * MIN - MIN  # the newest minute is still forming
    t0 = t1 - minutes * MIN
    kl = rest.klines(symbol, t0, minutes + 1).filter(pl.col("minute_ts") < t1)
    trades: list[dict[str, Any]] = rest.get(
        "/api/v3/aggTrades", {"symbol": symbol, "startTime": t0, "endTime": t1 - 1, "limit": 1000}
    )
    calls = 1
    while trades and int(trades[-1]["T"]) < t1:
        time.sleep(pace_s)
        q = {"symbol": symbol, "fromId": int(trades[-1]["a"]) + 1, "limit": 1000}
        more = rest.get("/api/v3/aggTrades", q)
        calls += 1
        if not more:
            break
        trades.extend(more)
    res = compare(kl, agg_minutes(trades, t0, t1))
    return {"symbol": symbol, "from_ms": t0, "to_ms": t1, "aggtrades": len(trades),
            "aggtrade_requests": calls, **res}  # fmt: skip
