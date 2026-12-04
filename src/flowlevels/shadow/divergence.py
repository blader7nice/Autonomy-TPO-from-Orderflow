"""Confirmed divergences (D-072; display and shadow logging only, no rule reads them).

Pivots: strict 3/3 fractals on the timeframe's closed bars (`method4.fractals`, n = 3): a pivot
at bar j is knowable only at the close of bar j + 3, and a divergence is shown and logged from
that close on (never earlier, never moved later: no repaint). Each new pivot is compared with
the previous pivot of the same kind (high with high, low with low) MIN_SPAN to MAX_SPAN bars
before it.

Types (indicator value at each pivot bar's close):
- "cvd_perp": Binance perp CVD from the 1m taker-buy volume (continuous cumulative delta; only
  the difference between the two pivots matters, so no anchor is involved; a bar with a missing
  minute anywhere between the pivots -> no event);
- "cvd_spot": Binance spot CVD (BTC), the same from the spot store;
- "rsi": RSI(14), Wilder smoothing of the closes;
- "oi": Binance perp open interest (`shadow.oi`: the newest 5m sample at or before the close);
- "spot_perp": spot CVD vs perp CVD at price pivots (BTC): at two highs perp CVD higher while
  spot CVD lower -> bearish (perp buying that spot does not confirm); mirrored at two lows.

Kinds: regular bearish = price higher high, indicator lower high; hidden bearish = price lower
high, indicator higher high; regular bullish = price lower low, indicator higher low; hidden
bullish = price higher low, indicator lower low ("spot_perp": regular only).

Shadow log (`divergence_events` in data/shadow/shadow.sqlite): every event confirmed at or after
`shadow.log_start` whose pivots are too (the hold-out is never read: indicators start there),
with its context at the confirmation (the close inside a live H1 / M30 zone, inside an HTF
zone on its first visit, the ICT session, the daily bias) and the move after it in ATR(1h).
"""

from __future__ import annotations

import itertools
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.strategies import method4 as m4

MIN = 60_000
HOUR = 60 * MIN
DAY = 24 * HOUR
N = 3
MIN_SPAN = 5
MAX_SPAN = 60
TYPES = ("cvd_perp", "cvd_spot", "rsi", "oi", "spot_perp")
SPOT_TYPES = ("cvd_spot", "spot_perp")  # BTC only (spot store, D-058)
TF_MS = {"1m": MIN, "5m": 5 * MIN, "15m": 15 * MIN, "1h": HOUR}
LABELS = {"cvd_perp": "CVD", "cvd_spot": "CVD spot", "rsi": "RSI", "oi": "OI",
          "spot_perp": "spot/perp"}  # fmt: skip
HORIZONS_H = (1, 4, 12, 24)
FIRST_VISIT = DAY  # an HTF zone counts while its first touch is at most this old
SESSIONS = (("asia", 0, 7 * 60), ("london", 7 * 60, 12 * 60), ("ny", 13 * 60 + 30, 20 * 60))


@dataclass
class Divergence:
    type: str
    kind: str  # regular | hidden
    direction: int  # -1 bearish, +1 bullish
    i: int  # first pivot bar index
    j: int  # second pivot bar index
    t1: int  # open of the first pivot bar (ms)
    t2: int  # open of the second pivot bar
    p1: float
    p2: float
    v1: float
    v2: float
    confirmed_ts: int  # close of bar j + N: known from

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def rsi(close: np.ndarray, n: int = 14) -> np.ndarray:
    """Wilder RSI; NaN for the first n bars."""
    out = np.full(len(close), np.nan)
    if len(close) <= n:
        return out
    d = np.diff(close)
    up, dn = np.clip(d, 0, None), np.clip(-d, 0, None)
    au, ad = float(up[:n].mean()), float(dn[:n].mean())
    for k in range(n, len(close)):
        if k > n:
            au = (au * (n - 1) + up[k - 1]) / n
            ad = (ad * (n - 1) + dn[k - 1]) / n
        out[k] = 100.0 if ad == 0 else 100 - 100 / (1 + au / ad)
    return out


def _pairs(piv: np.ndarray) -> list[tuple[int, int]]:
    idx = np.flatnonzero(piv)
    return [(int(a), int(b)) for a, b in itertools.pairwise(idx)
            if MIN_SPAN <= b - a <= MAX_SPAN]  # fmt: skip


def find(ts: np.ndarray, high: np.ndarray, low: np.ndarray, step_ms: int, ind: np.ndarray,
         typ: str, ind2: np.ndarray | None = None) -> list[Divergence]:  # fmt: skip
    """Divergences of one type on closed bars (ts = bar opens). ind: the indicator at each
    bar's close (NaN = unknown); for "spot_perp" ind = perp CVD and ind2 = spot CVD."""
    fh, fl = m4.fractals(high, low, N)
    out: list[Divergence] = []
    n = len(ts)
    for piv, price, d in ((fh, high, -1), (fl, low, 1)):
        for i, j in _pairs(piv):
            if j + N >= n:
                continue  # not confirmed yet
            a, b = ind[i], ind[j]
            if not (np.isfinite(a) and np.isfinite(b)) or np.isnan(ind[i : j + 1]).any():
                continue
            p1, p2 = float(price[i]), float(price[j])
            kind = None
            if typ == "spot_perp":
                if ind2 is None:
                    continue
                s1, s2 = ind2[i], ind2[j]
                if not (np.isfinite(s1) and np.isfinite(s2)) or np.isnan(ind2[i : j + 1]).any():
                    continue
                if (d < 0 and b > a and s2 < s1) or (d > 0 and b < a and s2 > s1):
                    kind = "regular"
                a, b = float(s1), float(s2)
            elif d < 0:
                kind = "regular" if p2 > p1 and b < a else "hidden" if p2 < p1 and b > a else None
            else:
                kind = "regular" if p2 < p1 and b > a else "hidden" if p2 > p1 and b < a else None
            if kind is None:
                continue
            out.append(Divergence(typ, kind, d, i, j, int(ts[i]), int(ts[j]), p1, p2, float(a),
                                  float(b), int(ts[j + N]) + step_ms))  # fmt: skip
    out.sort(key=lambda x: (x.confirmed_ts, x.type, x.direction))
    return out


# --------------------------------------------------------------------------- indicators


def closed_bars(m: pl.DataFrame, step: int, start: int, end: int) -> m4.Bars | None:
    """Bars with open in [start, end) that closed by the candles' coverage and by `end`."""
    x = m.filter((pl.col("minute_ts") >= start // step * step) & (pl.col("minute_ts") < end))
    if not x.height:
        return None
    cov = min(end, int(x["minute_ts"].max()) + MIN)  # type: ignore[arg-type]
    b = m4.make_bars(x, step)
    k = int(np.searchsorted(b.ts + step, cov, side="right"))
    keep = slice(0, k)
    return m4.Bars(step, b.ts[keep], b.o[keep], b.h[keep], b.l[keep], b.c[keep])


def cvd_at_close(minutes: pl.DataFrame, ts: np.ndarray, step: int) -> np.ndarray:
    """Continuous CVD (from the first stored minute) at each bar's close; NaN for a bar with a
    missing minute (`minutes`: minute_ts, volume, taker_buy_volume, as `shadow.cvd`)."""
    from flowlevels.shadow.cvd import Delta

    dl = Delta(minutes)
    out = np.full(len(ts), np.nan)
    if dl.end is None or not len(ts):
        return out
    i0 = np.searchsorted(dl.ts, ts)
    i1 = np.searchsorted(dl.ts, ts + step)
    full = (i1 - i0) == step // MIN
    out[full] = dl.cd[i1[full]]
    return out


def indicators(cfg: AppConfig, data_dir: Path, symbol: str, b: m4.Bars, start: int,
               types: tuple[str, ...] = TYPES) -> dict[str, np.ndarray]:  # fmt: skip
    """Indicator arrays at each bar's close, read from `start` on (never before it)."""
    from flowlevels.shadow import cvd, oi

    end = int(b.ts[-1]) + b.step if len(b.ts) else start
    out: dict[str, np.ndarray] = {}
    if "cvd_perp" in types or "spot_perp" in types:
        out["cvd_perp"] = cvd_at_close(cvd.load_perp(data_dir, symbol, start, end), b.ts, b.step)
    if symbol == cfg.shadow.xflow.symbol and any(t in types for t in SPOT_TYPES):
        sp = cvd.load_spot(data_dir / "spot_klines", symbol, start, end)
        out["cvd_spot"] = cvd_at_close(sp, b.ts, b.step)
    if "rsi" in types:
        out["rsi"] = rsi(b.c)
    if "oi" in types:
        v = oi.at(oi.load(data_dir, symbol, start, end), [int(t) + b.step for t in b.ts])
        out["oi"] = np.array([np.nan if x is None else x for x in v], dtype=float)
    return out


def types_for(cfg: AppConfig, symbol: str) -> tuple[str, ...]:
    return TYPES if symbol == cfg.shadow.xflow.symbol else ("cvd_perp", "rsi", "oi")


def detect(b: m4.Bars, ind: dict[str, np.ndarray], types: tuple[str, ...]) -> list[Divergence]:
    out: list[Divergence] = []
    for t in types:
        if t == "spot_perp":
            if "cvd_perp" in ind and "cvd_spot" in ind:
                out += find(b.ts, b.h, b.l, b.step, ind["cvd_perp"], t, ind["cvd_spot"])
        elif t in ind:
            out += find(b.ts, b.h, b.l, b.step, ind[t], t)
    out.sort(key=lambda x: (x.confirmed_ts, x.type, x.direction))
    return out


# --------------------------------------------------------------------------- context


def session_of(t: int) -> str:
    """ICT session of the minute ending at t (UTC): asia / london / ny / off."""
    mod = ((t - 1) % DAY) // MIN
    for name, a, z in SESSIONS:
        if a <= mod < z:
            return name
    return "off"


def daily_bias(m: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(close time of each daily bar, sign of close - EMA50 of daily closes)."""
    b = m4.make_bars(m, DAY)
    ema = pl.Series(b.c).ewm_mean(span=50, adjust=False).to_numpy()
    return b.ts + DAY, np.sign(b.c - ema).astype(int)


class Context:
    """Zones, daily bias and price path of one symbol for the shadow log."""

    def __init__(self, cfg: AppConfig, symbol: str, m: pl.DataFrame, start: int, end: int) -> None:
        from flowlevels.shadow import htf
        from flowlevels.web import readout

        self.m = m.filter(pl.col("minute_ts") < end)
        days = int((end - start) // DAY) + 10
        self.zones = readout.rule_zones(cfg, symbol, self.m, end, days)
        self.htf = htf.zones(self.m, list(cfg.shadow.htf_timeframes),
                             start - cfg.shadow.lookback_days * DAY, end)  # fmt: skip
        self.bias_t, self.bias = daily_bias(self.m)
        self.mins = htf.Minutes(self.m)
        self.atr = htf.Atr1h(self.m, cfg.levels.atr_period_1h)

    def price_at(self, t: int) -> float | None:
        """Close of the last 1m candle closing at or before t (None past the coverage)."""
        if t > self.mins.end:
            return None
        i = int(np.searchsorted(self.mins.ts, t - MIN, side="right")) - 1
        return float(self.mins.c[i]) if i >= 0 else None

    def in_zone(self, t: int, px: float) -> bool:
        for z in self.zones:
            lo, hi = min(z["near"], z["far"]), max(z["near"], z["far"])
            gone = min(z["expires"], z["broken"] or 2**62)
            if z["created"] <= t < gone and lo <= px <= hi:
                return True
        return False

    def in_htf(self, t: int, px: float) -> bool:
        return any(z.created <= t and z.low <= px <= z.high
                   and (z.touch is None or z.touch >= t - FIRST_VISIT) for z in self.htf)  # fmt: skip

    def bias_at(self, t: int) -> int:
        k = int(np.searchsorted(self.bias_t, t, side="right")) - 1
        return int(self.bias[k]) if k >= 0 else 0

    def row(self, symbol: str, tf: str, x: Divergence, now: int) -> dict[str, Any]:
        from flowlevels.shadow import htf

        c = x.confirmed_ts
        px = self.price_at(c)
        atr = self.atr.at(c)
        bias = self.bias_at(c)
        r: dict[str, Any] = {
            "symbol": symbol, "timeframe": tf, "type": x.type, "kind": x.kind,
            "direction": x.direction, "t1": x.t1, "t2": x.t2, "p1": x.p1, "p2": x.p2,
            "v1": x.v1, "v2": x.v2, "confirmed_ts": c, "price": px, "atr1h": atr,
            "in_zone": None if px is None else int(self.in_zone(c, px)),
            "in_htf_zone": None if px is None else int(self.in_htf(c, px)),
            "session": session_of(c), "daily_bias": bias,
            "with_bias": None if bias == 0 else int(bias == x.direction),
        }  # fmt: skip
        for h in HORIZONS_H:
            q = self.price_at(c + h * HOUR)
            ok = px is not None and q is not None and atr and self.mins.end >= c + h * HOUR
            r[f"ret_{h}h"] = round(x.direction * (q - px) / atr, 4) if ok else None  # type: ignore[operator]
        ex = (htf.excursions(self.mins, c, px, x.direction, atr, (4, 24)) if px is not None
              else {})  # fmt: skip
        for k in ("mfe_4h", "mae_4h", "mfe_24h", "mae_24h"):
            v = ex.get(k)
            r[k] = None if v is None else round(v, 4)
        r["complete"] = int(r["ret_24h"] is not None)
        r["updated_ts"] = now
        return r


# --------------------------------------------------------------------------- shadow log

SCHEMA = """
CREATE TABLE IF NOT EXISTS divergence_events (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL,
  timeframe TEXT NOT NULL,            -- 1m (BTC) | 5m | 15m | 1h
  type TEXT NOT NULL,                 -- cvd_perp | cvd_spot | rsi | oi | spot_perp
  kind TEXT NOT NULL,                 -- regular | hidden
  direction INTEGER NOT NULL,         -- -1 bearish, +1 bullish
  t1 INTEGER NOT NULL,                -- open of the first pivot bar, ms UTC
  t2 INTEGER NOT NULL,                -- open of the second pivot bar
  p1 REAL, p2 REAL,                   -- pivot prices (highs / lows)
  v1 REAL, v2 REAL,                   -- indicator at the pivot closes (spot_perp: spot CVD)
  confirmed_ts INTEGER NOT NULL,      -- close of bar j + 3: known from
  price REAL,                         -- last 1m close at confirmed_ts
  atr1h REAL,                         -- ATR(1h) known at confirmed_ts
  in_zone INTEGER,                    -- close inside a live H1 / M30 zone
  in_htf_zone INTEGER,                -- close inside a 4H / D zone on its first visit (24 h)
  session TEXT,                       -- asia | london | ny | off (UTC killzones)
  daily_bias INTEGER,                 -- sign(daily close - daily EMA50), last closed day
  with_bias INTEGER,                  -- direction == daily_bias (NULL when 0)
  ret_1h REAL, ret_4h REAL, ret_12h REAL, ret_24h REAL,  -- direction x move / ATR(1h)
  mfe_4h REAL, mae_4h REAL, mfe_24h REAL, mae_24h REAL,  -- excursions from price, ATR(1h)
  complete INTEGER NOT NULL DEFAULT 0,
  updated_ts INTEGER NOT NULL,
  UNIQUE(symbol, timeframe, type, kind, direction, t1, t2)
);
"""
KEY = ("symbol", "timeframe", "type", "kind", "direction", "t1", "t2")


def timeframes(cfg: AppConfig, symbol: str) -> list[str]:
    return (["1m"] if symbol == cfg.shadow.xflow.symbol else []) + ["5m", "15m", "1h"]


def compute(cfg: AppConfig, data_dir: Path, symbol: str, m: pl.DataFrame, end: int,
            now: int) -> list[dict[str, Any]]:  # fmt: skip
    """Rows of every divergence of one symbol confirmed in [log_start, end)."""
    from flowlevels.shadow.log import day_ms

    start = day_ms(cfg.shadow.log_start)
    m = m.filter(pl.col("minute_ts") < end)
    if not m.height:
        return []
    ctx = Context(cfg, symbol, m, start, end)
    rows: list[dict[str, Any]] = []
    for tf in timeframes(cfg, symbol):
        b = closed_bars(m, TF_MS[tf], start, end)
        if b is None or len(b.ts) < 2 * N + MIN_SPAN:
            continue
        types = types_for(cfg, symbol)
        for x in detect(b, indicators(cfg, data_dir, symbol, b, start, types), types):
            if x.t1 >= start and x.confirmed_ts < end:
                rows.append(ctx.row(symbol, tf, x, now))
    return rows


# --------------------------------------------------------------------------- report

CONTEXTS: tuple[tuple[str, str], ...] = (
    ("all", "all"), ("in_zone", "in H1/M30 zone"), ("in_htf_zone", "in HTF zone (first visit)"),
    ("with_bias", "with daily bias"), ("against_bias", "against daily bias"),
    ("asia", "Asia"), ("london", "London"), ("ny", "NY"), ("off", "off-session"),
)  # fmt: skip
MIN_N = 30


def _ctx_filter(df: pl.DataFrame, c: str) -> pl.DataFrame:
    if c == "all":
        return df
    if c in ("in_zone", "in_htf_zone"):
        return df.filter(pl.col(c) == 1)
    if c == "with_bias":
        return df.filter(pl.col("with_bias") == 1)
    if c == "against_bias":
        return df.filter(pl.col("with_bias") == 0)
    return df.filter(pl.col("session") == c)


def report(rows: list[dict[str, Any]], generated: str) -> str:
    """docs/research/DIVERGENCES.md: per type x timeframe x context, N, hit rate (signed move
    > 0) and mean signed move at each horizon, MFE / MAE over 24 h. No reading below N = 30."""
    L = ["# Divergences: shadow log (D-072)", "",
         f"Generated {generated} by `flowlevels divergences --report` from "
         "`divergence_events` (data/shadow/shadow.sqlite). Display and shadow logging only: no "
         "rule, variant or ledger reads these events.", "",
         "Events: confirmed 3/3-fractal divergences (regular + hidden) since 2026-09-28 (the "
         "hold-out is never read). Moves are signed in the divergence's direction, in ATR(1h) "
         "from the last 1m close at the confirmation; hit = signed move > 0 at that horizon; "
         "N counts events whose horizon is complete. **No conclusion is drawn for a cell with "
         f"N < {MIN_N}** (marked ·).", ""]  # fmt: skip
    if not rows:
        return "\n".join(L + ["No events logged yet.", ""])
    df = pl.DataFrame(rows, infer_schema_length=None)

    def cell(x: pl.DataFrame, h: int) -> tuple[int, str, str]:
        v = x[f"ret_{h}h"].drop_nulls()
        n = v.len()
        if not n:
            return 0, "–", "–"
        return n, f"{100 * float((v > 0).mean()):.0f}%", f"{float(v.mean()):+.2f}"  # type: ignore[arg-type]

    for tf in ("1m", "5m", "15m", "1h"):
        part = df.filter(pl.col("timeframe") == tf)
        if not part.height:
            continue
        L += [f"## {tf}", "",
              "| type | context | events | N 4h | hit 1h | hit 4h | hit 24h | mean 1h | mean 4h | mean 12h | mean 24h | MFE 24h | MAE 24h |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for typ in TYPES:
            pt = part.filter(pl.col("type") == typ)
            if not pt.height:
                continue
            for c, cname in CONTEXTS:
                x = _ctx_filter(pt, c)
                if not x.height:
                    continue
                n4 = x["ret_4h"].drop_nulls().len()
                low = n4 < MIN_N
                cs = {h: cell(x, h) for h in HORIZONS_H}
                mf, ma = x["mfe_24h"].drop_nulls(), x["mae_24h"].drop_nulls()
                mark = " ·" if low else ""
                L.append(f"| {LABELS[typ]} | {cname} | {x.height} | {n4}{mark} | {cs[1][1]} | {cs[4][1]} | "
                         f"{cs[24][1]} | {cs[1][2]} | {cs[4][2]} | {cs[12][2]} | {cs[24][2]} | "
                         f"{'–' if not mf.len() else f'{float(mf.mean()):.2f}'} | "  # type: ignore[arg-type]
                         f"{'–' if not ma.len() else f'{float(ma.mean()):.2f}'} |")  # type: ignore[arg-type]  # fmt: skip
        L.append("")
    L += ["Reading: none yet. Cells marked · have fewer than 30 events with a complete 4 h "
          "horizon and are descriptive only. The question \"which divergence types could serve "
          "as a confirmation filter\" is in the BACKLOG for the 30-trade review.", ""]  # fmt: skip
    return "\n".join(L)
