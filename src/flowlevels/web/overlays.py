"""Chart overlays of the trader's indicators (D-072; display only, no rule reads them).

One payload per symbol / timeframe for the bars the chart shows (`/api/overlays`):
- "vol": per-bar volume (Binance perp 1m candles), for the visible-range profile (VRVP) the
  browser builds from the bars in view;
- "vwap": UTC-day-anchored VWAP and its volume-weighted standard deviation at each bar's close
  (bands = vwap +- 1 / 2 sigma), from the 1m candles that closed by then;
- "sessions": ICT killzones (UTC) Asia 00:00-07:00, London 07:00-12:00, NY 13:30-20:00 with
  their high / low and the first minute after the session that traded beyond each (taken);
- "htf": two higher timeframes per chart timeframe (D-075, HTF_PAIRS), the last HTF_N candles
  of each (the newest forming), and "crt": the chart bars where price swept the previous HTF
  candle's high / low (the larger HTF) and closed back inside (first per period and side);
- "oi": Binance perp open interest at each bar's close (`shadow.oi`);
- "bub": volume bubbles of the bars (D-075, `shadow.bubbles`: Binance + Bybit perp taker volume
  per bar x price bucket in the top 0.5 % of the previous 7 days);
- "rsi": RSI(14) at each bar's close; "div": confirmed divergences (`shadow.divergence`).

Everything at a bar uses only the candles / samples up to that bar's close, so a past bar never
changes when newer data arrives (the forming bar is excluded from the divergences).
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.shadow import bubbles, oi
from flowlevels.shadow import divergence as dv
from flowlevels.strategies import method4 as m4

MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
HTF_N = 4  # candles per HTF set, the forming one included (the browser shows 3 on narrow panes)
# chart timeframe -> its two HTFs (D-075; the trader's 1m chart shows 15m + 4H)
HTF_PAIRS = {"1m": ("15m", "4h"), "5m": ("1h", "4h"), "15m": ("4h", "1d"), "30m": ("4h", "1d"),
             "1h": ("4h", "1d"), "4h": ("1d", "1w")}  # fmt: skip
HTF_STEP = {"15m": 15 * MIN, "1h": HOUR, "4h": 4 * HOUR, "1d": DAY, "1w": 7 * DAY}
HTF_LABEL = {"15m": "15m", "1h": "1H", "4h": "4H", "1d": "D", "1w": "W"}
WEEK_OFFSET = 4 * DAY  # weeks open Monday 00:00 UTC (1970-01-01 was a Thursday)
DIV_WARMUP_BARS = 120  # RSI warm-up before the first shown bar
KILLZONES = (("asia", 0, 7 * 60), ("london", 7 * 60, 12 * 60), ("ny", 13 * 60 + 30, 20 * 60))
_lock = threading.Lock()
_cache: dict[tuple[str, str], tuple[tuple[Any, ...], dict[str, Any]]] = {}


def bar_volume(df: pl.DataFrame, times_ms: list[int], step: int) -> list[float | None]:
    """Summed 1m volume of each bar (None: no candle in it)."""
    if not df.height or not times_ms:
        return [None] * len(times_ms)
    ts = df["minute_ts"].to_numpy()
    cv = np.r_[0.0, np.cumsum(df["volume"].to_numpy().astype(float))]
    t = np.asarray(times_ms, dtype=np.int64)
    i0, i1 = np.searchsorted(ts, t), np.searchsorted(ts, t + step)
    return [None if b == a else float(cv[b] - cv[a]) for a, b in zip(i0, i1, strict=True)]


def vwap_bands(
    df: pl.DataFrame, closes_ms: list[int]
) -> tuple[list[float | None], list[float | None]]:
    """(UTC-day VWAP, volume-weighted sigma of the typical price) after the 1m candles that
    closed by each time; None when the day has no candle with volume yet."""
    if not df.height or not closes_ms:
        return [None] * len(closes_ms), [None] * len(closes_ms)
    lo = (min(closes_ms) - 1) // DAY * DAY
    d = df.filter(pl.col("minute_ts") >= lo)
    ts = d["minute_ts"].to_numpy()
    v = d["volume"].to_numpy().astype(float)
    tp = (d["high"].to_numpy() + d["low"].to_numpy() + d["close"].to_numpy()) / 3.0
    cv, cp, cq = (
        np.r_[0.0, np.cumsum(v)],
        np.r_[0.0, np.cumsum(tp * v)],
        np.r_[0.0, np.cumsum(tp * tp * v)],
    )
    out_v: list[float | None] = []
    out_s: list[float | None] = []
    for t in closes_ms:
        i = int(np.searchsorted(ts, t - MIN, side="right"))  # minutes closed by t: [.., i)
        a = int(np.searchsorted(ts, (t - 1) // DAY * DAY))
        vol = cv[i] - cv[a]
        if i <= a or vol <= 0:
            out_v.append(None)
            out_s.append(None)
            continue
        mu = (cp[i] - cp[a]) / vol
        var = max((cq[i] - cq[a]) / vol - mu * mu, 0.0)
        out_v.append(float(mu))
        out_s.append(float(np.sqrt(var)))
    return out_v, out_s


def sessions(df: pl.DataFrame, t0: int, t1: int) -> list[dict[str, Any]]:
    """Killzones overlapping [t0, t1) with high / low (so far, while open) and the first minute
    after the session's end that traded above its high / below its low (None: not yet)."""
    if not df.height:
        return []
    ts = df["minute_ts"].to_numpy()
    h, lo = df["high"].to_numpy(), df["low"].to_numpy()
    cov = int(ts[-1]) + MIN
    out = []
    for d0 in range(t0 // DAY * DAY, t1, DAY):
        for name, a, z in KILLZONES:
            s, e = d0 + a * MIN, d0 + z * MIN
            if e <= t0 or s >= min(t1, cov):
                continue
            i0, i1 = int(np.searchsorted(ts, s)), int(np.searchsorted(ts, min(e, cov)))
            if i1 <= i0:
                continue
            hi, lw = float(h[i0:i1].max()), float(lo[i0:i1].min())
            done = cov >= e
            ht = lt = None
            if done:
                j = int(np.searchsorted(ts, e))
                up = np.flatnonzero(h[j:] > hi)
                dn = np.flatnonzero(lo[j:] < lw)
                ht = int(ts[j + up[0]]) // 1000 if len(up) else None
                lt = int(ts[j + dn[0]]) // 1000 if len(dn) else None
            out.append({"name": name, "from": s // 1000, "to": e // 1000, "high": hi, "low": lw,
                        "done": done, "high_taken": ht, "low_taken": lt})  # fmt: skip
    return out


def htf_open(t: int, tf: str) -> int:
    """Open (ms) of the `tf` candle containing t (UTC-aligned; weeks from Monday)."""
    step, off = HTF_STEP[tf], WEEK_OFFSET if tf == "1w" else 0
    return (t - off) // step * step + off


def htf_bars(df: pl.DataFrame, tf: str, a: int, end: int) -> pl.DataFrame:
    """`tf` candles (t, open, high, low, close) of the 1m candles in [htf_open(a), end)."""
    x = df.filter((pl.col("minute_ts") >= htf_open(a, tf)) & (pl.col("minute_ts") < end))
    step, off = HTF_STEP[tf], WEEK_OFFSET if tf == "1w" else 0
    return (x.group_by(((pl.col("minute_ts") - off) // step * step + off).alias("t"))
            .agg(pl.col("open").sort_by("minute_ts").first(), pl.col("high").max(),
                 pl.col("low").min(), pl.col("close").sort_by("minute_ts").last())
            .sort("t"))  # fmt: skip


def htf_sets(df: pl.DataFrame, tf: str, end: int) -> list[dict[str, Any]]:
    """The last HTF_N candles of each HTF of the chart timeframe (the newest forming):
    [{tf, label, step (s), candles: [[open s, o, h, l, c], ...]}]."""
    out = []
    for h in HTF_PAIRS.get(tf, ()):
        step = HTF_STEP[h]
        b = htf_bars(df, h, htf_open(end - 1, h) - (HTF_N - 1) * step, end)
        out.append({"tf": h, "label": HTF_LABEL[h], "step": step // 1000,
                    "candles": [[int(r[0]) // 1000, float(r[1]), float(r[2]), float(r[3]), float(r[4])]
                                for r in b.iter_rows()][-HTF_N:]})  # fmt: skip
    return out


def crt_marks(df: pl.DataFrame, tf: str, step: int, t0: int, end: int) -> list[dict[str, Any]]:
    """CRT marks (candle range theory): within an HTF candle, the first closed chart bar that
    closes back inside the previous HTF candle's range after price traded beyond its high (dir
    -1, "CRT ▼") or low (dir +1, "CRT ▲"). Only against the larger HTF of the pair (4H on a 1m
    chart): the smaller one (15m) is swept and reclaimed every few candles. Bars use only
    candles up to their close."""
    out: list[dict[str, Any]] = []
    for h in HTF_PAIRS.get(tf, ())[-1:]:
        hs = HTF_STEP[h]
        hb = htf_bars(df, h, htf_open(t0, h) - hs, end)
        if hb.height < 2:
            continue
        prev = {int(hb["t"][i + 1]): (float(hb["high"][i]), float(hb["low"][i]))
                for i in range(hb.height - 1) if int(hb["t"][i + 1]) - int(hb["t"][i]) == hs}  # fmt: skip
        x = df.filter((pl.col("minute_ts") >= t0) & (pl.col("minute_ts") < end))
        if not x.height:
            continue
        b = m4.make_bars(x, step)
        state: dict[tuple[int, int], int] = {}  # (period, side) -> 0 untouched, 1 swept, 2 marked
        for t, hi, lo, c in zip(b.ts, b.h, b.l, b.c, strict=True):
            t = int(t)
            if t + step > end:
                break  # the forming chart bar
            p = htf_open(t, h)
            if p not in prev:
                continue
            ph, plo = prev[p]
            for side, swept, back in ((-1, hi > ph, plo <= c < ph), (1, lo < plo, plo < c <= ph)):
                k = (p, side)
                st = state.get(k, 0)
                if st == 2:
                    continue
                if swept:
                    st = 1
                if st == 1 and back:
                    out.append({"t": t // 1000, "dir": side, "tf": HTF_LABEL[h],
                                "price": float(hi if side < 0 else lo),
                                "level": ph if side < 0 else plo})  # fmt: skip
                    st = 2
                state[k] = st
    return out


def divergences(cfg: AppConfig, data_dir: Path, symbol: str, df: pl.DataFrame, step: int,
                t_first: int, end: int) -> list[dict[str, Any]]:  # fmt: skip
    """Confirmed divergences whose first pivot is in the shown bars (closed bars only)."""
    start = t_first - DIV_WARMUP_BARS * step
    b = dv.closed_bars(df, step, start, end)
    if b is None or len(b.ts) < 2 * dv.N + dv.MIN_SPAN:
        return []
    types = dv.types_for(cfg, symbol)
    ind = dv.indicators(cfg, data_dir, symbol, b, start, types)
    return [{"type": x.type, "kind": x.kind, "dir": x.direction, "t1": x.t1 // 1000,
             "t2": x.t2 // 1000, "p1": x.p1, "p2": x.p2, "v1": x.v1, "v2": x.v2,
             "confirmed": x.confirmed_ts // 1000}
            for x in dv.detect(b, ind, types) if x.t1 >= t_first]  # fmt: skip


def payload(cfg: AppConfig, data_dir: Path, symbol: str, tf: str, step: int,
            times_s: list[int], df: pl.DataFrame, end: int) -> dict[str, Any]:  # fmt: skip
    """The overlay payload of the bars `times_s` (open times, s) up to `end` (ms)."""
    if not times_s:
        return {"times": []}
    last = int(df["minute_ts"][-1]) if df.height else 0
    key = (times_s[0], times_s[-1], len(times_s), end, last)
    with _lock:
        hit = _cache.get((symbol, tf))
    if hit and hit[0] == key:
        return hit[1]
    pts = [int(t) * 1000 for t in times_s]
    t0, t1 = pts[0], min(pts[-1] + step, end)
    d = df.filter((pl.col("minute_ts") >= t0 // DAY * DAY - DAY) & (pl.col("minute_ts") < end))
    closes = [min(t + step, end) for t in pts]
    vw, sd = vwap_bands(d, closes)
    oid = oi.load(data_dir, symbol, t0 - HOUR, t1)
    rs = dv.rsi(np.array([float(x) for x in _closes(d, pts, step)]))
    out: dict[str, Any] = {
        "times": [int(t) for t in times_s],
        "vol": bar_volume(d, pts, step),
        "vwap": vw, "vwap_sd": sd,
        "sessions": sessions(d, t0, t1),
        "htf": htf_sets(df, tf, end),
        "crt": crt_marks(df, tf, step, t0, end),
        "oi": oi.at(oid, closes), "oi_first": int(oid["ts"][0]) // 1000 if oid.height else None,
        "rsi": [None if not np.isfinite(x) else round(float(x), 2) for x in rs],
        "bub": (bubbles.payload(data_dir, cfg.shadow.bubbles, symbol, step, t0, t1)
                if cfg.shadow.bubbles.enabled else {"rows": [], "meta": None}),
        "div": [],
    }  # fmt: skip
    if tf in dv.TF_MS and (tf != "1m" or symbol == cfg.shadow.xflow.symbol):
        out["div"] = divergences(cfg, data_dir, symbol, df, step, t0, end)
    with _lock:
        _cache[(symbol, tf)] = (key, out)
    return out


def _closes(d: pl.DataFrame, pts: list[int], step: int) -> list[float]:
    """Close of each bar (the last 1m close in it; the previous one carried over)."""
    ts = d["minute_ts"].to_numpy()
    c = d["close"].to_numpy().astype(float)
    out, prev = [], float("nan")
    for t in pts:
        i = int(np.searchsorted(ts, t + step)) - 1
        if i >= 0 and ts[i] >= t:
            prev = float(c[i])
        out.append(prev)
    return out
