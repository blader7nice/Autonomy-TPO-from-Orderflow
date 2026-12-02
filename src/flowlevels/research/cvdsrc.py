"""CVD "as he might see it" (research tooling, D-070): the CVD condition at a call's sweep for
every orderflow source we hold, each in two methods.

Sources: Binance spot, Binance perp, Bybit perp, OKX perp, Coinbase spot, combined perp
(Binance + Bybit + OKX, only minutes all three hold, as the dashboard's "perp_all").

Methods:
- "aggressor": true taker delta per minute (buy - sell aggressor volume; our stored data).
- "tv": a TradingView-style approximation from candles. Each sub-bar's whole volume goes to
  buyers when it closes above its open, to sellers when below; a doji takes the direction of its
  close vs the previous close, else the previous sub-bar's direction. Sub-bars: Binance spot 1s
  klines (REST interval 1s, spot only; cached under data/research/spot_1s); for every other
  source the 1m candle. Bybit / OKX / Coinbase do not store their own candles here, so their
  minute volume takes the direction of the Binance 1m candle of the same market type (perp for
  Bybit / OKX, spot for Coinbase). This mirrors the idea of TradingView's up / down volume; its
  exact rule is not verified.

Checks at the sweep (the card's main 1m sweep: swing = the swept fractal's minute, sweep = the
minute of the sweep extreme), all from minutes before the call time t:
- divergence: CVD at the sweep <= CVD at the swing (short; long: >=), i.e. the summed delta of
  the minutes after the swing minute up to and including the sweep minute is <= 0;
- "CVD czerwone" (short; long: "zielone"): CVD falling over the 5 minutes after the sweep minute
  (only the minutes before t count; none -> unknown).
A window with any missing minute at a source gives "unknown", never a guess.
CVD values are cumulative from the session anchor (13:30 UTC of the previous day, as variant g).
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

log = logging.getLogger(__name__)

MIN = 60_000
SEC = 1_000
HOUR = 60 * MIN
SOURCES = ("binance_spot", "binance_perp", "bybit_perp", "okx_perp", "coinbase_spot", "perp_sum")
METHODS = ("aggressor", "tv")
LABELS = {"binance_spot": "Binance spot", "binance_perp": "Binance perp", "bybit_perp": "Bybit perp",
          "okx_perp": "OKX perp", "coinbase_spot": "Coinbase spot", "perp_sum": "perp suma",
          "aggressor": "agresor", "tv": "TV (świece)"}  # fmt: skip
RED_MIN = 5
SECOND_SWEEP_MIN = 60
S1_DIR = Path("research") / "spot_1s"
S1_PACE_S = 0.5  # one 1s-kline request (weight 2) per 0.5 s at most: <= 240 weight / min
S1_BUDGET = 300  # pause when the IP's used spot weight reaches this (shared with the bots)


# --------------------------------------------------------------------------- TV direction


def tv_direction(o: np.ndarray, c: np.ndarray) -> np.ndarray:
    """+1 / -1 per sub-bar: close vs open; a doji: close vs the previous close; else the
    previous sub-bar's direction (0 before any)."""
    s = np.sign(c - o)
    prev = np.r_[np.nan, c[:-1]]
    s2 = np.where(np.isnan(prev), 0.0, np.sign(c - prev))
    s = np.where(s == 0, s2, s)
    out = np.zeros(len(s))
    last = 0.0
    for i, x in enumerate(s):
        last = x if x != 0 else last
        out[i] = last
    return out


def tv_minutes(df: pl.DataFrame, step_ms: int) -> pl.DataFrame:
    """Sub-bars (ts, open, close, volume) of length step_ms -> minute frame (minute_ts, delta)
    with the TV rule."""
    if not df.height:
        return pl.DataFrame(schema={"minute_ts": pl.Int64, "delta": pl.Float64})
    d = df.sort("ts")
    sg = tv_direction(d["open"].to_numpy().astype(float), d["close"].to_numpy().astype(float))
    return (
        d.with_columns(
            (pl.Series(sg) * pl.col("volume").cast(pl.Float64)).alias("delta"),
            (pl.col("ts") // MIN * MIN).alias("minute_ts"),
        )
        .group_by("minute_ts")
        .agg(pl.col("delta").sum())
        .sort("minute_ts")
    )


# --------------------------------------------------------------------------- 1s spot klines


def _hour_file(root: Path, symbol: str, h: int) -> Path:
    import datetime as dt

    return (
        root
        / symbol
        / (dt.datetime.fromtimestamp(h / 1000, dt.UTC).strftime("%Y-%m-%dT%H") + ".parquet")
    )


def spot_1s(data_dir: Path, symbol: str, a: int, z: int, rest: Any | None,
            now_ms: int | None = None) -> pl.DataFrame | None:  # fmt: skip
    """Binance spot 1s klines (ts, open, close, volume) over [a, z): cached per UTC hour (only
    hours ended 2 min before now); missing hours fetched with `rest` (shadow.spot.SpotRest) if
    given. None when any hour is unavailable (then the caller falls back to 1m candles)."""
    root = data_dir / S1_DIR
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    parts = []
    for h in range(a // HOUR * HOUR, z, HOUR):
        f = _hour_file(root, symbol, h)
        if f.exists():
            parts.append(pl.read_parquet(f))
            continue
        if rest is None:
            return None
        rows: list[list[Any]] = []
        s = h
        while s < h + HOUR:
            got = rest.get("/api/v3/klines", {"symbol": symbol, "interval": "1s", "startTime": s,
                                              "endTime": h + HOUR - 1, "limit": 1000})  # fmt: skip
            time.sleep(S1_PACE_S)
            if not got:
                break
            rows += got
            s = int(got[-1][0]) + SEC
            if len(got) < 1000:
                break
        df = pl.DataFrame({"ts": [int(r[0]) for r in rows], "open": [float(r[1]) for r in rows],
                           "close": [float(r[4]) for r in rows],
                           "volume": [float(r[5]) for r in rows]},
                          schema={"ts": pl.Int64, "open": pl.Float64, "close": pl.Float64,
                                  "volume": pl.Float64})  # fmt: skip
        df = df.filter((pl.col("ts") >= h) & (pl.col("ts") < h + HOUR)).unique("ts").sort("ts")
        if h + HOUR <= now - 2 * MIN and df.height:
            f.parent.mkdir(parents=True, exist_ok=True)
            df.write_parquet(f)
        parts.append(df)
    if not parts:
        return None
    out = pl.concat(parts)
    return out.filter((pl.col("ts") >= a) & (pl.col("ts") < z))


# --------------------------------------------------------------------------- minute series


def _agg(df: pl.DataFrame) -> pl.DataFrame:
    """(minute_ts, volume, taker_buy_volume) -> (minute_ts, delta, volume)."""
    if not df.height:
        return pl.DataFrame(
            schema={"minute_ts": pl.Int64, "delta": pl.Float64, "volume": pl.Float64}
        )
    return (
        df.select(
            pl.col("minute_ts").cast(pl.Int64),
            (
                2 * pl.col("taker_buy_volume").cast(pl.Float64) - pl.col("volume").cast(pl.Float64)
            ).alias("delta"),
            pl.col("volume").cast(pl.Float64),
        )
        .drop_nulls()
        .unique("minute_ts", keep="first")
        .sort("minute_ts")
    )


def _tv_from(vol: pl.DataFrame, candles: pl.DataFrame) -> pl.DataFrame:
    """Venue minute volume x the TV direction of a reference 1m candle series."""
    if not vol.height or not candles.height:
        return pl.DataFrame(schema={"minute_ts": pl.Int64, "delta": pl.Float64})
    c = candles.sort("minute_ts")
    sg = tv_direction(c["open"].to_numpy().astype(float), c["close"].to_numpy().astype(float))
    dirs = pl.DataFrame({"minute_ts": c["minute_ts"].cast(pl.Int64), "dir": sg})
    return vol.join(dirs, on="minute_ts", how="inner").select(
        "minute_ts", (pl.col("dir") * pl.col("volume")).alias("delta")
    )


def series(data_dir: Path, symbol: str, a: int, z: int, perp_m: pl.DataFrame,
           rest: Any | None = None, now_ms: int | None = None
           ) -> tuple[dict[tuple[str, str], pl.DataFrame], dict[str, Any]]:  # fmt: skip
    """Per (source, method): minute frame (minute_ts, delta) over [a, z). perp_m = the Binance
    perp 1m klines (open, close, volume, taker_buy_volume). meta: the TV sub-bar of Binance spot
    ("1s" or "1m") and per-source errors."""
    from flowlevels.data import klines
    from flowlevels.xflow import store as xstore

    meta: dict[str, Any] = {"errors": {}}
    perp = perp_m.filter((pl.col("minute_ts") >= a) & (pl.col("minute_ts") < z))
    spot = klines.load(data_dir / "spot_klines", symbol, a, z,
                       cols=["minute_ts", "open", "close", "volume", "taker_buy_volume"])  # fmt: skip
    agg: dict[str, pl.DataFrame] = {"binance_perp": _agg(perp.select("minute_ts", "volume", "taker_buy_volume")),
                                    "binance_spot": _agg(spot.select("minute_ts", "volume", "taker_buy_volume")
                                                         if spot.height else spot)}  # fmt: skip
    for s in ("bybit_perp", "okx_perp", "coinbase_spot"):
        try:
            agg[s] = _agg(xstore.as_delta_frame(xstore.load_minutes(data_dir / "xflow", s, a, z)))
        except Exception as exc:  # no store for this source
            meta["errors"][s] = str(exc)[:120]
            agg[s] = _agg(pl.DataFrame())
    out: dict[tuple[str, str], pl.DataFrame] = {}
    for s in ("binance_spot", "binance_perp", "bybit_perp", "okx_perp", "coinbase_spot"):
        out[(s, "aggressor")] = agg[s].select("minute_ts", "delta")
    # TV: Binance spot from 1s sub-bars when available, else its 1m candles
    s1 = None
    try:
        s1 = spot_1s(data_dir, symbol, a, z, rest, now_ms)
    except Exception as exc:  # network / API error: fall back, recorded
        meta["errors"]["spot_1s"] = str(exc)[:160]
    if s1 is not None and s1.height:
        out[("binance_spot", "tv")] = tv_minutes(s1, SEC)
        meta["spot_tv_subbar"] = "1s"
    else:
        out[("binance_spot", "tv")] = (
            tv_minutes(spot.rename({"minute_ts": "ts"}), MIN)
            if spot.height
            else pl.DataFrame(schema={"minute_ts": pl.Int64, "delta": pl.Float64})
        )
        meta["spot_tv_subbar"] = "1m"
    pc = perp.select("minute_ts", "open", "close")
    out[("binance_perp", "tv")] = _tv_from(agg["binance_perp"].select("minute_ts", "volume"), pc)
    for s in ("bybit_perp", "okx_perp"):
        out[(s, "tv")] = _tv_from(agg[s].select("minute_ts", "volume"), pc)
    sc = spot.select("minute_ts", "open", "close") if spot.height else spot
    out[("coinbase_spot", "tv")] = _tv_from(agg["coinbase_spot"].select("minute_ts", "volume"), sc)
    for m in METHODS:  # combined perp: only minutes all three venues hold (as "perp_all")
        parts = [out[(s, m)] for s in ("binance_perp", "bybit_perp", "okx_perp")]
        j = parts[0]
        for k, f in enumerate(parts[1:], 1):
            j = j.join(f, on="minute_ts", how="inner", suffix=f"_{k}")
        out[("perp_sum", m)] = j.select(
            "minute_ts", pl.sum_horizontal(pl.col("^delta.*$")).alias("delta")
        ).sort("minute_ts")
    return out, meta


def _sum(f: pl.DataFrame, t0: int, t1: int) -> tuple[float | None, int]:
    """(summed delta, minutes present) of [t0, t1); None unless every minute is present."""
    n_need = max(0, (t1 - t0) // MIN)
    w = f.filter((pl.col("minute_ts") >= t0) & (pl.col("minute_ts") < t1))
    if n_need == 0 or w.height < n_need:
        return None, w.height
    return float(w["delta"].sum()), w.height


def checks(ser: dict[tuple[str, str], pl.DataFrame], anchor: int, swing_ts: int, ext_ts: int,
           t: int, d: int) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Per "source|method": CVD at the swing and at the sweep (from the anchor), divergence,
    the 5-minute move after the sweep and "red" (short) / "green" (long). Minutes >= t unused."""
    out: dict[str, dict[str, Any]] = {}
    e1 = ext_ts + MIN
    r1 = min(e1 + RED_MIN * MIN, t // MIN * MIN)
    for (s, m), f in ser.items():
        f = f.filter(pl.col("minute_ts") < t)
        cs, _ = _sum(f, anchor, swing_ts + MIN)
        ce, _ = _sum(f, anchor, e1)
        leg, n_leg = _sum(f, swing_ts + MIN, e1)
        aft, n_aft = _sum(f, e1, r1) if r1 > e1 else (None, 0)
        out[f"{s}|{m}"] = {
            "source": s, "method": m,
            "cvd_swing": None if cs is None else round(cs, 3),
            "cvd_sweep": None if ce is None else round(ce, 3),
            "leg_delta": None if leg is None else round(leg, 3), "leg_minutes": n_leg,
            "divergence": None if leg is None else bool(leg <= 0 if d < 0 else leg >= 0),
            "after_delta": None if aft is None else round(aft, 3), "after_minutes": n_aft,
            "red": None if aft is None else bool(aft < 0 if d < 0 else aft > 0),
        }  # fmt: skip
    return out


# --------------------------------------------------------------------------- his reading


def stated(note: str | None) -> dict[str, Any]:
    """His CVD reading as written in the call note: "div" / "dywergencja" -> divergence,
    "czerwone" / "red" (or "zielone" / "green") -> CVD moving with the trade after the sweep.
    Only what is written counts; nothing found -> both None."""
    x = (note or "").lower()
    cvd_part = " ".join(re.findall(r"cvd[^,;.]*", x)) or x
    div = bool(re.search(r"\bdiv|dywergenc", cvd_part))
    red = bool(re.search(r"czerwon|zielon|\bred\b|\bgreen\b", cvd_part))
    return {"divergence": True if div else None, "red": True if red else None,
            "text": cvd_part.strip() if (div or red) else None}  # fmt: skip


def agrees(ck: dict[str, Any], st: dict[str, Any]) -> bool | None:
    """A source x method agrees with his reading when every condition he wrote holds there;
    None when he wrote none or one of them is unknown at that source."""
    need = [k for k in ("divergence", "red") if st.get(k)]
    if not need:
        return None
    vals = [ck.get(k) for k in need]
    if any(v is None for v in vals):
        return None
    return all(vals)


# --------------------------------------------------------------------------- first / second


def sweep_order(ts: np.ndarray, high: np.ndarray, low: np.ndarray, level: float, d: int,
                ext_ts: int, t: int) -> dict[str, Any]:  # fmt: skip
    """Separate 1m pushes beyond the swept level (short: highs above it) before t: a push is a
    run of minutes beyond it, ended by a full minute back inside. The entry sweep = the push
    holding the sweep extreme; its ordinal among the pushes starting in the 60 min before it,
    and the minutes since the previous one."""
    i0, i1 = (int(v) for v in np.searchsorted(ts, [ext_ts - 3 * SECOND_SWEEP_MIN * MIN, t]))
    beyond = (high[i0:i1] > level) if d < 0 else (low[i0:i1] < level)
    pushes: list[tuple[int, int]] = []
    k = 0
    while k < len(beyond):
        if beyond[k]:
            j = k
            while j + 1 < len(beyond) and beyond[j + 1]:
                j += 1
            pushes.append((int(ts[i0 + k]), int(ts[i0 + j])))
            k = j + 1
        else:
            k += 1
    cur = next((p for p in pushes if p[0] <= ext_ts <= p[1]), None)
    if cur is None:
        return {"ordinal": None, "pushes_60m": 0, "previous": None, "minutes_between": None}
    win = [p for p in pushes if cur[0] - SECOND_SWEEP_MIN * MIN <= p[0] <= cur[0]]
    prev = win[-2] if len(win) >= 2 else None
    return {"ordinal": len(win), "pushes_60m": len(win), "push_starts": [int(p[0]) for p in win],
            "previous": None if prev is None else int(prev[0]),
            "minutes_between": None if prev is None else (cur[0] - prev[0]) // MIN,
            "start": cur[0]}  # fmt: skip
