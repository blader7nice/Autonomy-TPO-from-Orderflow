"""D-076: effective stop of open positions and the shadow exit comparison (research only)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from flowlevels.config import load_config
from flowlevels.paper import notify, position
from flowlevels.research.trades import Path1m
from flowlevels.shadow import exits
from flowlevels.strategies import method5 as m5
from flowlevels.strategies import method8 as m8
from flowlevels.strategies import method9 as m9

MIN = 60_000
T0 = 1_796_000_000_000 // 86_400_000 * 86_400_000 + 8 * 3_600_000  # 08:00 UTC
CFG = load_config(Path(__file__).resolve().parents[1] / "configs" / "default.yaml")


def _path(seed: int, n: int = 3000, d: int = -1) -> Path1m:
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(0.02 * d, 0.25, n))
    o = np.r_[100.0, c[:-1]]
    h = np.maximum(o, c) + rng.uniform(0, 0.2, n)
    lo = np.minimum(o, c) - rng.uniform(0, 0.2, n)
    ts = T0 + MIN * np.arange(n, dtype=np.int64)
    return Path1m(ts, o, h, lo, c)


def _run(p: Path1m, i0: int, d: int, entry: float, stop: float, r: float, t1: float,
         t_end: int, runner: str, arg: float | None, t2: float | None, g: bool = False
         ) -> exits.Sim:  # fmt: skip
    return exits.simulate(p.ts, p.open, p.high, p.low, p.close, i0, d, entry, stop, r, t1,
                          t_end, runner, arg, t2, g)  # fmt: skip


@pytest.mark.parametrize("seed", range(12))
@pytest.mark.parametrize("d", [-1, 1])
def test_simulator_matches_the_variants_own_exits(seed: int, d: int) -> None:
    """E3 = method5 trail (a, c), 'tgt' with TP2 = method5 lvl (b, d), E1 = method8 be (e, f)
    and method9 (g: limit fill, no target in the fill minute), minute by minute."""
    p = _path(seed, d=d)
    i0, entry = 5, float(p.open[5])
    r = 1.0
    stop, tp1, tp2 = entry - d * r, entry + d * 1.2 * r, entry + d * 2.5 * r
    hold = 600
    t_end = int(p.ts[i0]) + hold * MIN
    a = m5.simulate_split(p, i0, d, stop, r, tp1, tp2, "trail", 1.5, hold)
    b = _run(p, i0, d, entry, stop, r, tp1, t_end, "trail", 1.5, None)
    assert (b.kind, b.x1_px, b.x2_ts, b.x2_px) == (a.kind, a.x1_px, a.x2_ts, a.x2_px)
    a = m5.simulate_split(p, i0, d, stop, r, tp1, tp2, "lvl", 0.0, hold)
    b = _run(p, i0, d, entry, stop, r, tp1, t_end, "tgt", tp2, None)
    assert (b.x2_ts, b.x2_px) == (a.x2_ts, a.x2_px)
    assert b.kind.replace("target", "tp2") == a.kind
    be = entry + d * 0.05
    e = m8.simulate_be(p, i0, d, stop, r, tp1, tp2, be, hold)
    b = _run(p, i0, d, entry, stop, r, tp1, t_end, "be", be, tp2)
    assert (b.kind, b.x2_ts, b.x2_px, b.x1_ts) == (e.kind, e.x2_ts, e.x2_px, e.x1_ts)
    gx = m9.simulate(p, i0, d, entry, stop, r, tp1, tp2, be, t_end)
    b = _run(p, i0, d, entry, stop, r, tp1, t_end, "be", be, tp2, g=True)
    assert (b.kind, b.x2_ts, b.x2_px) == (gx.kind, gx.x2_ts, gx.x2_px)


def test_conservative_stop_before_target_and_open_status() -> None:
    p = Path1m(T0 + MIN * np.arange(4, dtype=np.int64), np.array([100.0, 100, 100, 100]),
               np.array([100.5, 103, 100.5, 100.5]), np.array([99.5, 98, 99.5, 99.5]),
               np.array([100.0, 100, 100, 100]))  # fmt: skip
    s = _run(p, 0, 1, 100.0, 99.0, 1.0, 102.0, T0 + 600 * MIN, "full", None, None)
    assert (s.kind, s.x2_px, s.status) == ("stop", 99.0, "closed")  # both in minute 1: stop
    s = _run(p, 0, 1, 100.0, 97.0, 3.0, 106.0, T0 + 600 * MIN, "full", None, None)
    assert s.status == "open"  # the time stop is beyond the last candle


def _trade(**kw: Any) -> dict[str, Any]:
    t = {"id": 1, "variant": "c", "version": "v", "symbol": "XRPUSDT", "config": "T2|wick|trail",
         "trigger": "T2", "direction": -1, "entry_ts": T0, "entry": 0.8634,
         "stop": 0.8746092857142858, "r_unit": 0.01120928571428581, "tp1": 0.8518,
         "tp2": 0.8432, "atr1h": 0.019092857142857127, "status": "open", "tp1_hit": 1,
         "x1_ts": T0 + 30 * MIN, "x1_px": 0.8518}  # fmt: skip
    t.update(kw)
    return t


def _bars(lows: list[float]) -> pl.DataFrame:
    n = len(lows)
    lo = np.array(lows)
    return pl.DataFrame({"minute_ts": T0 + MIN * np.arange(n, dtype=np.int64), "open": lo + 0.002,
                         "high": lo + 0.004, "low": lo, "close": lo + 0.002})  # fmt: skip


def test_effective_stop_trail_be_and_initial() -> None:
    """c (trail): best low since the TP1 minute + 1.5 x ATR(1h); locks a profit once past the
    entry. e / f / g: break-even after TP1. b / d: the initial stop for the whole trade."""
    lows = [0.86] * 30 + [0.851] + [0.84] * 20 + [0.8107] + [0.82] * 10
    m = _bars(lows)
    e = position.effective_stop_df(CFG, _trade(), m)
    assert e is not None and e["kind"] == "trail" and e["past_entry"]
    assert e["stop_now"] == pytest.approx(0.8107 + 1.5 * 0.019092857142857127)
    assert e["locked_r"] > 1.0  # TP1 half + the rest at the trail, net
    e = position.effective_stop_df(CFG, _trade(tp1_hit=0, x1_ts=None), m)
    assert e is not None and e["kind"] == "initial" and e["locked_r"] < -1.0
    e = position.effective_stop_df(CFG, _trade(config="P8|primary", trigger="SFP"), m)
    assert e is not None and e["kind"] == "be" and e["stop_now"] < 0.8634
    e = position.effective_stop_df(CFG, _trade(config="T2|k0.5|lvl"), m)
    assert e is not None and e["kind"] == "initial" and e["stop_now"] == _trade()["stop"]
    assert notify.exit2(_trade(config="P9|g", trigger="P1M")) == "be"
    msg = notify.trail_locked(_trade(), 1.4431)
    assert "XRP short (c): trail zabezpiecza już zysk <b>+1.44R</b>" in msg


def test_exit_rows_stats_and_reference(tmp_path: Path) -> None:
    """Every trade gets E0 (the ledger's own result) + E1-E7; E3 reproduces a trail variant's
    closed result; stats count closed rows only."""
    p = _path(3, d=-1)
    m = pl.DataFrame({"minute_ts": p.ts, "open": p.open, "high": p.high, "low": p.low,
                      "close": p.close})  # fmt: skip
    i0 = 1500
    entry = float(p.open[i0])
    r = 1.0
    stop, tp1 = entry + r, entry - 1.2 * r
    f = m5.simulate_split(p, i0, -1, stop, r, tp1, None, "trail", 1.5 * 0.8, 2880)
    t = _trade(entry_ts=int(p.ts[i0]), entry=entry, stop=stop, r_unit=r, tp1=tp1, tp2=None,
               atr1h=0.8, symbol="BTCUSDT", status="closed", exit_ts=f.x2_ts,
               exit_px=0.5 * f.x1_px + 0.5 * f.x2_px, exit_kind=f.kind, net_r=0.123,
               gross_r=0.2, mfe_r=1.0, mae_r=0.5, x1_ts=f.x1_ts, x1_px=f.x1_px,
               x2_ts=f.x2_ts, x2_px=f.x2_px)  # fmt: skip
    rows = exits.trade_rows(CFG, t, m, 1)
    by = {x["method"]: x for x in rows}
    assert list(by) == list(exits.METHODS)
    assert by["E0"]["net_r"] == 0.123
    if f.kind != "time" and by["E3"]["status"] == "closed":
        assert by["E3"]["exit_ts"] == f.x2_ts and by["E3"]["x2_px"] == pytest.approx(f.x2_px)
    st = exits.stats(rows)["c"]
    assert st["E0"]["n"] == 1 and st["E0"]["mean_r"] == 0.123
    assert exits.own_of_key("T2|wick|trail") == "E3" and exits.own_of_key("P9|g") == "E1"
    assert exits.own_of_key("T2|k0.5|lvl") == ""
    assert exits.best_lines(exits.stats(rows))[0].startswith("c (N 1): najlepsze")


def _m15(lows: list[float]) -> tuple[pl.DataFrame, int]:
    n = len(lows) * 15
    lo = np.repeat(np.array(lows, float), 15)
    m = pl.DataFrame({"minute_ts": T0 + MIN * np.arange(n, dtype=np.int64), "open": lo + 1,
                      "high": lo + 2, "low": lo, "close": lo + 1})  # fmt: skip
    return m, T0 + n * MIN


def test_pool_level_untaken_swing_beyond_tp1() -> None:
    """Short: the nearest untaken 15m 2/2 fractal low below TP1, known at the entry; a swing
    traded through later is taken."""
    m, end = _m15([105, 104, 97, 104, 105, 104, 99, 104, 105, 106, 107, 108])
    assert exits.pool_level(m, end, -1, 100.0, 1.0) == (99.0, False)
    assert exits.pool_level(m, end, -1, 98.0, 1.0) == (97.0, False)
    assert exits.pool_level(m, end, -1, 96.0, 1.0) is None
    m, end = _m15([105, 104, 103, 104, 105, 104, 99, 104, 105, 104, 97, 104, 105, 106, 107])
    assert exits.pool_level(m, end, -1, 100.0, 1.0) == (97.0, False)  # 99 was taken by 97


def test_exit_shadow_table(tmp_path: Path) -> None:
    from flowlevels.shadow.log import ShadowDb

    db = ShadowDb(tmp_path / "s.sqlite")
    cols = {r[1] for r in db.db.execute("PRAGMA table_info(exit_shadow)")}
    assert {"trade_id", "variant", "method", "exit_ts", "exit_px", "net_r", "mfe_r",
            "mae_r"} <= cols  # fmt: skip
    db.close()
    assert sqlite3.connect(tmp_path / "s.sqlite").execute(
        "SELECT count(*) FROM exit_shadow").fetchone() == (0,)  # fmt: skip
