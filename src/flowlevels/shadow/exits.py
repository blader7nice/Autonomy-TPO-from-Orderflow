"""Shadow exit comparison (D-076, research only): every paper trade of every variant replayed
on the real 1m candles with alternative exits from the SAME entry, stop and TP1, with the
ledger's cost model. Table `exit_shadow` in the shadow database; nothing here reaches a rule,
a ledger or a live decision.

Methods (50 % = the variant's own TP1 fraction):
  E0  the variant's actual exit (copied from the ledger: the reference)
  E1  TP1 50 % + runner stop to break-even (entry + round-trip cost) + the variant's own final
      target (its TP2; none -> time stop)
  E2  TP1 50 % + trail 1.0 x ATR(1h)       E3  ... 1.5 x ATR(1h)       E4  ... 2.0 x ATR(1h)
  E5  whole position at a fixed 2 R        E6  whole position at a fixed 3 R
  E7  TP1 50 % + runner at the next liquidity pool beyond TP1 (nearest untaken 15m 2/2
      fractal swing high / low known at the entry, equal highs / lows included), stop at the
      initial stop; no pool -> time stop

Same time stop as the variant (a-d 48 h, e / f 24 h, g min(20:00 UTC, fill + 8 h)). Within a
minute the stop comes before any target (conservative). As in the variants' simulators: the
phase-1 stop fills at the stop price; break-even and trail stops fill at the stop or at the
minute's open if it opened beyond it; the runner's break-even / trail starts the minute after
TP1, a fixed runner target (E7) may fill in the TP1 minute; variant g (limit entry) takes no
target in its fill minute. ATR(1h) = the value the trade recorded at its entry.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.paper import position as pos

MIN = 60_000
M15 = 15 * MIN
DAY = 86_400_000
POOL_LOOKBACK = 7 * DAY
EQ_TOL_ATR = 0.1  # swings within 0.1 x ATR(1h) of the pool = equal highs / lows (flag only)
METHODS = ("E0", "E1", "E2", "E3", "E4", "E5", "E6", "E7")
NAMES = {  # Polish (dashboard / Telegram)
    "E0": "faktyczne wyjście wariantu",
    "E1": "TP1 50% + BE + cel wariantu",
    "E2": "TP1 50% + trail 1.0 ATR(1h)",
    "E3": "TP1 50% + trail 1.5 ATR(1h)",
    "E4": "TP1 50% + trail 2.0 ATR(1h)",
    "E5": "całość na 2R",
    "E6": "całość na 3R",
    "E7": "TP1 50% + reszta na pulę płynności",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS exit_shadow (
  id INTEGER PRIMARY KEY,
  trade_id INTEGER NOT NULL,          -- paper.sqlite trades.id
  variant TEXT NOT NULL,
  version TEXT NOT NULL,
  symbol TEXT NOT NULL,
  direction INTEGER NOT NULL,
  entry_ts INTEGER NOT NULL,
  method TEXT NOT NULL,               -- E0 .. E7
  status TEXT NOT NULL,               -- closed | open (exit not reached by the last candle)
  exit_ts INTEGER,                    -- last leg's exit (open: last candle used)
  exit_px REAL,                       -- size-weighted exit price (open: marked at the last close)
  x1_ts INTEGER, x1_px REAL, x2_ts INTEGER, x2_px REAL,
  exit_kind TEXT,
  target REAL,                        -- E5 / E6 fixed target, E7 pool (NULL: none)
  gross_r REAL, net_r REAL,           -- R after the ledger's costs (default scenario)
  mfe_r REAL, mae_r REAL,
  updated_ts INTEGER NOT NULL,
  UNIQUE(variant, version, symbol, entry_ts, method)
);
"""
KEY = ("variant", "version", "symbol", "entry_ts", "method")


@dataclass
class Sim:
    status: str
    x1_ts: int
    x1_px: float
    x2_ts: int
    x2_px: float
    kind: str
    mfe_r: float
    mae_r: float
    x1_maker: bool = False
    x2_maker: bool = False
    full: bool = False  # one exit for the whole position


def time_end(cfg: AppConfig, t: dict[str, Any]) -> int:
    e = int(t["entry_ts"])
    if pos.is_g(t):
        from flowlevels.strategies.method9 import time_end as g_end

        return g_end(cfg, e)
    if pos.exit_mode(t) == "be":
        return e + cfg.iteration8.time_stop_minutes * MIN
    return e + cfg.iteration5.time_stop_minutes * MIN


def simulate(
    ts: np.ndarray, op: np.ndarray, hi: np.ndarray, lo: np.ndarray, cl: np.ndarray,
    i0: int, d: int, entry: float, stop: float, r: float, t1: float, t_end: int,
    runner: str, arg: float | None, tgt2: float | None, no_target_first: bool,
) -> Sim:  # fmt: skip
    """One exit method on the 1m arrays from the entry minute i0 with phase-1 target t1.
    runner: 'full' (whole position at t1), 'be' (runner stop `arg`, target `tgt2` or none),
    'trail' (distance `arg`), 'tgt' (initial stop, target `arg` or none -> time)."""
    i1 = int(np.searchsorted(ts, t_end))
    h, low, o, c, tt = hi[i0:i1], lo[i0:i1], op[i0:i1], cl[i0:i1], ts[i0:i1]
    n = len(h)
    if n == 0:
        return Sim("open", int(ts[min(i0, len(ts) - 1)]), entry, int(ts[min(i0, len(ts) - 1)]),
                   entry, "", 0.0, 0.0)  # fmt: skip
    complete = int(ts[-1]) >= t_end - MIN or i1 < len(ts)  # every minute up to the time stop
    adv, fav = (low, h) if d > 0 else (h, low)

    def first(mask: np.ndarray, frm: int = 0) -> int:
        mm = mask[frm:]
        return frm + int(np.argmax(mm)) if mm.any() else n

    def exc(k: int, stopped: bool) -> tuple[float, float]:
        mfe = float(np.max(d * (fav[: k + 1] - entry))) / r
        mae = float(np.max(-d * (adv[: k + 1] - entry))) / r
        return mfe, (min(mae, 1.0) if stopped else mae)

    hit_s = adv <= stop if d > 0 else adv >= stop
    hit_t = fav >= t1 if d > 0 else fav <= t1
    if no_target_first:
        hit_t[0] = False
    ks, kt = first(hit_s), first(hit_t)
    if ks <= kt and ks < n:
        mf, ma = exc(ks, True)
        return Sim("closed", int(tt[ks]), stop, int(tt[ks]), stop, "stop", mf, ma, full=True)
    if kt >= n:
        mf, ma = exc(n - 1, False)
        px = float(c[n - 1])
        st = "closed" if complete else "open"
        return Sim(st, int(tt[n - 1]), px, int(tt[n - 1]), px, "time" if complete else "",
                   mf, ma, full=True)  # fmt: skip
    if runner == "full":
        mf, ma = exc(kt, False)
        return Sim("closed", int(tt[kt]), t1, int(tt[kt]), t1, "target", mf, ma, True, True, True)
    k, px, kind, mk, done = n - 1, float(c[n - 1]), "tp1+time", False, False
    if runner == "trail" and kt + 1 < n:
        assert arg is not None
        best = np.maximum.accumulate(fav[kt : n - 1]) if d > 0 else np.minimum.accumulate(
            fav[kt : n - 1])  # fmt: skip
        trail = np.maximum(stop, best - arg) if d > 0 else np.minimum(stop, best + arg)
        hit = adv[kt + 1 : n] <= trail if d > 0 else adv[kt + 1 : n] >= trail
        if hit.any():
            q = int(np.argmax(hit))
            k = kt + 1 + q
            px = min(float(o[k]), float(trail[q])) if d > 0 else max(float(o[k]), float(trail[q]))
            kind, done = "tp1+trail", True
    elif runner == "be" and kt + 1 < n:
        assert arg is not None
        a, f = adv[kt + 1 :], fav[kt + 1 :]
        hb = a <= arg if d > 0 else a >= arg
        ht = (f >= tgt2 if d > 0 else f <= tgt2) if tgt2 is not None else np.zeros(len(f), bool)
        kb = int(np.argmax(hb)) if hb.any() else len(a)
        k2 = int(np.argmax(ht)) if ht.any() else len(a)
        if kb <= k2 and kb < len(a):
            k = kt + 1 + kb
            px = min(float(o[k]), arg) if d > 0 else max(float(o[k]), arg)
            kind, done = "tp1+be", True
        elif k2 < len(a):
            k, px, kind, mk, done = kt + 1 + k2, float(tgt2), "tp1+tp2", True, True  # type: ignore[arg-type]
    elif runner == "tgt":
        k2s = first(hit_s, kt)
        k2t = first(fav >= arg if d > 0 else fav <= arg, kt) if arg is not None else n
        if k2s <= k2t and k2s < n:
            k, px, kind, done = k2s, stop, "tp1+stop", True
        elif k2t < n:
            k, px, kind, mk, done = k2t, float(arg), "tp1+target", True, True  # type: ignore[arg-type]
    if not done and not complete:
        mf, ma = exc(n - 1, False)
        return Sim("open", int(tt[kt]), t1, int(tt[n - 1]), float(c[n - 1]), "", mf, ma, True)
    mf, ma = exc(k, False)
    return Sim("closed", int(tt[kt]), t1, int(tt[k]), px, kind, mf, ma, True, mk)


def pool_level(m: pl.DataFrame, entry_ts: int, d: int, tp1: float, atr: float
               ) -> tuple[float, bool] | None:  # fmt: skip
    """Nearest untaken 15m 2/2 fractal swing beyond TP1 (long: a high above TP1; short: a low
    below it) among the 15m bars closed by the entry in the last 7 days. `untaken` = no later
    bar up to the entry traded beyond it. Returns (price, equal highs / lows nearby)."""
    w = m.filter(
        (pl.col("minute_ts") >= entry_ts - POOL_LOOKBACK) & (pl.col("minute_ts") < entry_ts)
    )
    if not w.height:
        return None
    b = (
        w.with_columns((pl.col("minute_ts") // M15 * M15).alias("t"))
        .group_by("t", maintain_order=True)
        .agg(pl.col("high").max(), pl.col("low").min())
        .sort("t")
        .filter(pl.col("t") + M15 <= entry_ts)
    )
    h, lo = b["high"].to_numpy(), b["low"].to_numpy()
    k = len(h)
    cands: list[float] = []
    for j in range(2, k - 2):
        if d > 0:
            x = h[j]
            if x > h[j - 2 : j].max() and x > h[j + 1 : j + 3].max() and h[j + 1 :].max() < x:
                cands.append(float(x))
        else:
            x = lo[j]
            if x < lo[j - 2 : j].min() and x < lo[j + 1 : j + 3].min() and lo[j + 1 :].min() > x:
                cands.append(float(x))
    beyond = [x for x in cands if d * (x - tp1) > 0]
    if not beyond:
        return None
    p = min(beyond) if d > 0 else max(beyond)
    eq = sum(1 for x in cands if abs(x - p) <= EQ_TOL_ATR * atr) >= 2
    return p, eq


def _f(x: Any) -> float | None:
    if x is None:
        return None
    v = float(x)
    return v if np.isfinite(v) else None


def trade_rows(
    cfg: AppConfig, t: dict[str, Any], m: pl.DataFrame, now: int
) -> list[dict[str, Any]]:
    """The E0-E7 rows of one paper trade (`m` = its symbol's 1m candles, sorted)."""
    d, entry, stop, r = int(t["direction"]), float(t["entry"]), float(t["stop"]), float(t["r_unit"])
    tp1, tp2 = float(t["tp1"]), _f(t.get("tp2"))
    e_ts = int(t["entry_ts"])
    base = {k: t[k] for k in ("variant", "version", "symbol", "direction", "entry_ts")}
    base["trade_id"] = int(t["id"])
    out = [{
        **base, "method": "E0", "status": t["status"],
        "exit_ts": t["exit_ts"] if t["status"] == "closed" else t.get("last_ts"),
        "exit_px": t["exit_px"] if t["status"] == "closed" else t.get("last_px"),
        "x1_ts": t.get("x1_ts"), "x1_px": t.get("x1_px"), "x2_ts": t.get("x2_ts"),
        "x2_px": t.get("x2_px"), "exit_kind": t.get("exit_kind"), "target": None,
        "gross_r": t.get("gross_r"), "net_r": t.get("net_r"), "mfe_r": t.get("mfe_r"),
        "mae_r": t.get("mae_r"), "updated_ts": now,
    }]  # fmt: skip
    ts = m["minute_ts"].to_numpy()
    i0 = int(np.searchsorted(ts, e_ts))
    if i0 >= len(ts) or int(ts[i0]) != e_ts:
        return out  # no candle at the entry: only the reference row
    op, hi, lo, cl = (m[c].to_numpy().astype(float) for c in ("open", "high", "low", "close"))
    t_end = time_end(cfg, t)
    g = pos.is_g(t)
    fr = pos.tp1_fraction(cfg, t)
    pool = pool_level(m, e_ts, d, tp1, float(t["atr1h"]))
    specs: dict[str, tuple[str, float, float | None, float | None]] = {
        "E1": ("be", tp1, pos.be_price(cfg, t), tp2),
        "E2": ("trail", tp1, pos.trail_dist(cfg, t, 1.0), None),
        "E3": ("trail", tp1, pos.trail_dist(cfg, t, 1.5), None),
        "E4": ("trail", tp1, pos.trail_dist(cfg, t, 2.0), None),
        "E5": ("full", entry + d * 2 * r, None, None),
        "E6": ("full", entry + d * 3 * r, None, None),
        "E7": ("tgt", tp1, pool[0] if pool else None, None),
    }
    for meth, (runner, t1, arg, t2) in specs.items():
        s = simulate(ts, op, hi, lo, cl, i0, d, entry, stop, r, t1, t_end, runner, arg, t2, g)
        if s.full:
            legs = [(1.0, s.x2_px, s.x2_maker)]
            px = s.x2_px
        else:
            legs = [(fr, s.x1_px, s.x1_maker), (1 - fr, s.x2_px, s.x2_maker)]
            px = fr * s.x1_px + (1 - fr) * s.x2_px
        target = t1 if runner == "full" else (arg if runner == "tgt" else None)
        out.append({
            **base, "method": meth, "status": s.status, "exit_ts": s.x2_ts, "exit_px": px,
            "x1_ts": None if s.full else s.x1_ts, "x1_px": None if s.full else s.x1_px,
            "x2_ts": s.x2_ts, "x2_px": s.x2_px,
            "exit_kind": s.kind + (" (pula =)" if meth == "E7" and pool and pool[1] else ""),
            "target": target, "gross_r": d * (px - entry) / r,
            "net_r": pos.net_r(cfg, t, legs), "mfe_r": s.mfe_r, "mae_r": s.mae_r,
            "updated_ts": now,
        })  # fmt: skip
    return out


def own_of_key(key: str) -> str:
    """The E method equal to a ledger's own exit: trail (a, c) = E3, break-even (e, f, g:
    `P8|...`, `P9|...`) = E1; lvl (b, d: initial stop + TP2) has none among E1-E7."""
    if key.startswith(("P8|", "P9|")):
        return "E1"
    return "E3" if key.endswith("|trail") else ""


def compute(cfg: AppConfig, paper_db: Path, candles: Any, now: int) -> list[dict[str, Any]]:
    """Rows for every trade of every active ledger version (open and closed)."""
    db = sqlite3.connect(f"file:{paper_db}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        vers = {
            (r["variant"], r["version"])
            for r in db.execute("SELECT variant, version FROM versions")
        }
        trades = [dict(r) for r in db.execute(
            "SELECT * FROM trades ORDER BY symbol, entry_ts")]  # fmt: skip
    finally:
        db.close()
    trades = [t for t in trades if (t["variant"], t["version"]) in vers]
    out: list[dict[str, Any]] = []
    by_sym: dict[str, list[dict[str, Any]]] = {}
    for t in trades:
        by_sym.setdefault(str(t["symbol"]), []).append(t)
    for s, ts_ in by_sym.items():
        anchor = min(int(t["entry_ts"]) for t in ts_) - POOL_LOOKBACK - DAY
        m = candles.disk(s, anchor).sort("minute_ts")
        for t in ts_:
            out += trade_rows(cfg, t, m, now)
    return out


def stats(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """variant -> method -> N (closed), open, win rate, mean / median / total R, max DD (R,
    in exit order)."""
    from flowlevels.paper.stats import max_drawdown

    out: dict[str, dict[str, dict[str, Any]]] = {}
    for v in sorted({str(r["variant"]) for r in rows}):
        out[v] = {}
        for meth in METHODS:
            rs = [r for r in rows if r["variant"] == v and r["method"] == meth]
            cl = sorted((r for r in rs if r["status"] == "closed" and r["net_r"] is not None),
                        key=lambda r: (int(r["exit_ts"] or 0), int(r["entry_ts"])))  # fmt: skip
            x = [float(r["net_r"]) for r in cl]
            out[v][meth] = {
                "n": len(x), "open": len(rs) - len(cl),
                "win_rate": (sum(1 for y in x if y > 0) / len(x)) if x else None,
                "mean_r": float(np.mean(x)) if x else None,
                "median_r": float(np.median(x)) if x else None,
                "total_r": float(np.sum(x)) if x else 0.0,
                "max_dd_r": max_drawdown(x),
            }  # fmt: skip
    return out


def best_lines(st: dict[str, dict[str, dict[str, Any]]]) -> list[str]:
    """Weekly Telegram: one line per variant, the best method by mean R vs the actual (E0)."""
    lines = []
    for v, ms in st.items():
        e0 = ms["E0"]
        cand = [(k, x) for k, x in ms.items() if x["n"] and x["mean_r"] is not None]
        if not cand:
            lines.append(f"{v}: brak zamkniętych transakcji")
            continue
        bk, bx = max(cand, key=lambda kx: (kx[1]["mean_r"], kx[0] == "E0"))
        act = f"{e0['mean_r']:+.2f}R" if e0["mean_r"] is not None else "–"
        lines.append(f"{v} (N {e0['n']}): najlepsze {bk} {bx['mean_r']:+.2f}R/tr. · "
                     f"faktyczne E0 {act}/tr.")  # fmt: skip
    return lines


def weekly_lines(data_dir: Path, store: Any) -> list[str]:
    """`best_lines` of the active ledgers from the shadow database (read-only)."""
    from flowlevels.shadow.log import ShadowDb

    path = data_dir / "shadow" / "shadow.sqlite"
    if not path.exists():
        return []
    sdb = ShadowDb(path, readonly=True)
    try:
        rows = sdb.rows("SELECT * FROM exit_shadow")
    finally:
        sdb.close()
    active = {(v["variant"], v["version"]) for v in store.versions()}
    return best_lines(stats([r for r in rows if (r["variant"], r["version"]) in active]))
