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


# --------------------------------------------------------------------------- CVD cross-check
# Independent check of the plotted CVD (D-059): the delta of every minute and of every plotted
# point, recomputed from aggTrades, over a window [t0, t1) that contains one UTC midnight.
# Perp: the day before midnight from the data.binance.vision daily aggTrades archive; after
# midnight from REST `fromId` continuing at the archive's last id + 1 (weight 20, paced).
# Spot: REST `/api/v3/aggTrades` by time (startTime/endTime <= 1 h, weight 4, paced).

DAY = 86_400_000


def minutes_from_trades(df: pl.DataFrame, t0: int, t1: int) -> pl.DataFrame:
    """Per-minute (delta, volume) of normalized trades (ts_ms, qty, aggressor 'B'/'S')."""
    signed = pl.when(pl.col("aggressor") == "S").then(-pl.col("qty")).otherwise(pl.col("qty"))
    return (
        df.filter((pl.col("ts_ms") >= t0) & (pl.col("ts_ms") < t1))
        .with_columns((pl.col("ts_ms") // MIN * MIN).alias("minute_ts"), signed.alias("s"))
        .group_by("minute_ts")
        .agg(pl.col("s").sum().alias("delta"), pl.col("qty").sum().alias("volume"))
        .sort("minute_ts")
    )


async def perp_minutes(
    adapter: Any, symbol: str, t0: int, t1: int, tmp: Any, pace_s: float = 2.0
) -> tuple[pl.DataFrame, dict[str, Any]]:
    import asyncio
    import datetime as dt

    mid = t1 // DAY * DAY
    if not t0 < mid < t1:
        raise ValueError("the window must contain one UTC midnight")
    day = dt.datetime.fromtimestamp((mid - DAY) / 1000, dt.UTC).date()
    z = await adapter.download_trades_day(symbol, day, tmp)
    parts, last_id = [], -1
    for ch in adapter.iter_trades_file(z, 500_000):
        last_id = max(last_id, int(ch["trade_id"].max()))
        parts.append(minutes_from_trades(ch, t0, mid))
    z.unlink()
    before = pl.concat(parts).group_by("minute_ts").agg(pl.all().sum()).sort("minute_ts")
    rest, fid, calls, ids_ok = [], last_id + 1, 0, True
    while True:
        ch = await adapter.fetch_trades_from_id(symbol, fid)
        calls += 1
        if not ch.height:
            break
        ids_ok &= int(ch["trade_id"][0]) == fid and ch["trade_id"].diff().drop_nulls().eq(1).all()
        rest.append(ch.filter(pl.col("ts_ms") < t1))
        fid = int(ch["trade_id"].max()) + 1
        if int(ch["ts_ms"].max()) >= t1:
            break
        await asyncio.sleep(pace_s)
    after = minutes_from_trades(pl.concat(rest), mid, t1)
    first_rest_ts = int(rest[0]["ts_ms"].min()) if rest and rest[0].height else None
    meta = {"archive_day": str(day), "archive_last_id": last_id, "rest_requests": calls,
            "rest_ids_contiguous": bool(ids_ok), "first_rest_trade_ms": first_rest_ts}  # fmt: skip
    return pl.concat([before, after]), meta


def spot_minutes(
    rest: SpotRest, symbol: str, t0: int, t1: int, pace_s: float = 0.3
) -> pl.DataFrame:
    trades: list[dict[str, Any]] = []
    for h in range(t0, t1, 3_600_000):
        h1 = min(h + 3_600_000, t1)
        got = rest.get("/api/v3/aggTrades", {"symbol": symbol, "startTime": h, "endTime": h1 - 1,
                                             "limit": 1000})  # fmt: skip
        while got:  # keep only this hour: the continuation may run past it
            trades.extend(x for x in got if int(x["T"]) < h1)
            if int(got[-1]["T"]) >= h1 or len(got) < 1000:
                break
            time.sleep(pace_s)
            got = rest.get("/api/v3/aggTrades", {"symbol": symbol, "fromId": int(got[-1]["a"]) + 1,
                                                 "limit": 1000})  # fmt: skip
    return agg_minutes(trades, t0, t1)


def compare_cvd(
    store: pl.DataFrame, agg: pl.DataFrame, payload: dict[str, Any], key: str, t0: int, t1: int
) -> dict[str, Any]:
    """Store minutes vs aggTrade minutes, and the plotted points vs aggTrade sums: absolute
    for points after midnight (window [00:00, t)), increments between consecutive points
    before it (their window starts the previous midnight, outside the sample)."""
    mid = t1 // DAY * DAY
    k = store.filter((pl.col("minute_ts") >= t0) & (pl.col("minute_ts") < t1)).select(
        "minute_ts", (2 * pl.col("taker_buy_volume") - pl.col("volume")).alias("kd")
    )
    j = k.join(agg, on="minute_ts", how="full", coalesce=True).fill_null(0.0)
    ts = agg["minute_ts"].to_numpy()
    cs = np.r_[0.0, np.cumsum(agg["delta"].to_numpy())]

    def agg_sum(a: int, b: int) -> float:
        return float(cs[np.searchsorted(ts, b)] - cs[np.searchsorted(ts, a)])

    times = [int(t) * 1000 for t in payload["times"]]
    vals, eod = payload[key], payload.get(f"{key}_eod") or [None] * len(times)
    absolute, steps, rows = [], [], []
    for i, t in enumerate(times):
        if t < t0 or t > t1:
            continue
        if t >= mid and vals[i] is not None:
            exp = agg_sum(mid, t)
            absolute.append(abs(vals[i] - exp))
            rows.append({"t": t, "plotted": vals[i], "aggtrades": exp})
        prev = i - 1
        if t <= mid and prev >= 0 and times[prev] >= t0:
            cur = eod[i] if t == mid else vals[i]
            if cur is not None and vals[prev] is not None:
                exp = agg_sum(times[prev], t)
                steps.append(abs((cur - vals[prev]) - exp))
                rows.append({"t": t, "step_from": times[prev], "plotted_step": cur - vals[prev],
                             "aggtrades": exp})  # fmt: skip
    vol = float(agg["volume"].sum())
    worst = max(absolute + steps) if absolute or steps else None
    diff = j["kd"].to_numpy() - j["delta"].to_numpy()
    return {
        "minutes_store": int(k.height), "minutes_aggtrades": int(agg.height),
        "max_abs_minute_diff": float(np.max(np.abs(diff))) if j.height else None,
        "sum_store": float(j["kd"].sum()), "sum_aggtrades": float(j["delta"].sum()),
        "volume": vol,
        "midnight_value": vals[times.index(mid)] if mid in times else None,
        "plotted_points_checked": len(absolute) + len(steps),
        "max_abs_plotted_diff": worst,
        "max_rel_plotted_diff": worst / vol if worst is not None and vol else None,
        "points": rows,
    }  # fmt: skip
