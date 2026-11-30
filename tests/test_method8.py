"""ITERATION-8 rules (DECISIONS D-055): SFP swings, the volume baseline (= add_baselines),
the break-even exit, the time filters, and no lookahead under truncation."""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl
import pytest

from flowlevels.research.trades import Path1m
from flowlevels.signals.features import add_baselines
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method8 as m8
from tests.test_paper import CFG0, DAY, MIN, T0, _klines

M15 = 15 * MIN


def _with_taker(m: pl.DataFrame, seed: int) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    return m.with_columns(
        (pl.col("volume") * rng.uniform(0, 1, m.height)).alias("taker_buy_volume")
    )


def _bars(h: list[float], lo: list[float], c: list[float]) -> m4.Bars:
    n = len(h)
    ts = T0 + np.arange(n) * M15
    o = np.r_[c[0], c[:-1]]
    return m4.Bars(M15, ts, o, np.array(h, float), np.array(lo, float), np.array(c, float))


def test_sfp_swings_short_and_long() -> None:
    # bar 2 is a 2/2 fractal high (105); bar 7 trades above it and closes back below
    h = [100, 101, 105, 102, 101, 100, 101, 106, 100]
    lo = [99, 99.5, 101, 100, 99.8, 99, 99.5, 100, 98]
    c = [100, 100.5, 102, 101, 100, 99.5, 100, 104, 99]
    b = _bars(h, lo, c)
    sv, sj = m8.sfp_swings(b, 2, 48, -1)
    assert sv[7] == 105 and sj[7] == 2
    assert np.isnan(sv[:7]).all() and np.isnan(sv[8])
    # closing above the swing is no SFP
    b2 = _bars(h, lo, [*c[:7], 105.5, 99])
    assert np.isnan(m8.sfp_swings(b2, 2, 48, -1)[0][7])
    # a swing already traded through between j and i is not intact
    h3 = [100, 101, 105, 102, 101, 100, 105.2, 106, 100]  # bar 6 trades through 105
    assert np.isnan(m8.sfp_swings(_bars(h3, lo, c), 2, 48, -1)[0][7])
    # older than the lookback
    assert np.isnan(m8.sfp_swings(b, 2, 4, -1)[0][7])
    # long mirror
    sv_l, _ = m8.sfp_swings(_bars([-x for x in lo], [-x for x in h], [-x for x in c]), 2, 48, 1)
    assert sv_l[7] == -105


@pytest.mark.parametrize("res", [1, 5])
def test_volume_z_equals_add_baselines(res: int) -> None:
    m = _with_taker(_klines(30, seed=11), 1)
    start, end = T0 + 25 * DAY, T0 + 30 * DAY
    ctx = m8.prepare(m, start, end, CFG0, "BTCUSDT")
    bars = (
        m.with_columns((pl.col("minute_ts") // (res * MIN) * (res * MIN)).alias("bar_ts"))
        .group_by("bar_ts")
        .agg(pl.col("volume").sum())
        .sort("bar_ts")
    )
    ref = add_baselines(bars, CFG0.footprint, cols=("volume",))
    rng = np.random.default_rng(res)
    rows = ref.filter(pl.col("bar_ts") >= T0 + 21 * DAY)
    for k in rng.integers(0, rows.height, 40).tolist():
        r = rows.row(k, named=True)
        z = m8.volume_z(ctx, int(r["bar_ts"]), res, CFG0)
        if r["volume_z"] is None:
            assert z is None
        else:
            assert z == pytest.approx(r["volume_z"], rel=1e-9, abs=1e-12)


def _path(rows: list[tuple[float, float, float, float]]) -> Path1m:
    a = np.array(rows, float)
    ts = T0 + np.arange(len(rows)) * MIN
    return Path1m(ts, a[:, 0], a[:, 1], a[:, 2], a[:, 3])


def test_simulate_be_paths() -> None:
    # long, entry 100, stop 99, TP1 101, TP2 103, BE 100.1
    p = _path([(100, 100.5, 99.5, 100.2), (100.2, 101.2, 100.1, 101), (101, 101.1, 100.0, 100.4)])
    f = m8.simulate_be(p, 0, 1, 99.0, 1.0, 101.0, 103.0, 100.1, 60)
    assert (f.kind, f.x1_px, f.x2_px, f.x2_ts) == ("tp1+be", 101.0, 100.1, T0 + 2 * MIN)
    # the runner minute opens below BE: filled at the open
    p2 = _path([(100, 101.5, 99.9, 101), (100.05, 100.2, 99.0, 99.5)])
    assert m8.simulate_be(p2, 0, 1, 99.0, 1.0, 101.0, None, 100.1, 60).x2_px == 100.05
    # TP2
    p3 = _path([(100, 101.5, 99.9, 101), (101, 103.5, 100.9, 103)])
    f3 = m8.simulate_be(p3, 0, 1, 99.0, 1.0, 101.0, 103.0, 100.1, 60)
    assert (f3.kind, f3.x2_px) == ("tp1+tp2", 103.0)
    # stop before TP1 in the same minute
    p4 = _path([(100, 101.5, 98.9, 100)])
    assert m8.simulate_be(p4, 0, 1, 99.0, 1.0, 101.0, 103.0, 100.1, 60).kind == "stop"
    # time stop without TP1; the runner without TP2 runs to the time stop
    p5 = _path([(100, 100.5, 99.5, 100.3)] * 5)
    f5 = m8.simulate_be(p5, 0, 1, 99.0, 1.0, 101.0, None, 100.1, 3)
    assert (f5.kind, f5.x2_px, f5.x2_ts) == ("time", 100.3, T0 + 2 * MIN)
    p6 = _path([(100, 101.2, 99.9, 101)] + [(101, 101.5, 100.5, 101.2)] * 4)
    f6 = m8.simulate_be(p6, 0, 1, 99.0, 1.0, 101.0, None, 100.1, 5)
    assert (f6.kind, f6.x2_px) == ("tp1+time", 101.2)
    # short mirror
    p7 = _path([(100, 100.5, 98.8, 99), (99, 99.95, 99.5, 99.9)])
    f7 = m8.simulate_be(p7, 0, -1, 101.0, 1.0, 99.0, 97.0, 99.9, 60)
    assert (f7.kind, f7.x2_px) == ("tp1+be", 99.9)


def test_blocked_time() -> None:
    mon = T0 + DAY * ((7 - ((T0 // DAY + 3) % 7)) % 7)  # first Monday 00:00 UTC on/after T0
    h = 60 * MIN
    assert m8._blocked_time(mon + 7 * h, CFG0) == ""
    assert m8._blocked_time(mon + 7 * h - MIN, CFG0) == "filter_session"
    assert m8._blocked_time(mon + 20 * h, CFG0) == "filter_session"
    fri = mon + 4 * DAY
    assert m8._blocked_time(fri + 18 * h - MIN, CFG0) == ""
    assert m8._blocked_time(fri + 18 * h, CFG0) == "filter_weekend"
    assert m8._blocked_time(fri + 2 * DAY + 19 * h, CFG0) == "filter_weekend"  # Sunday


def _relaxed() -> Any:
    """Looser thresholds so that random candles produce trades for the property test."""
    i8 = CFG0.iteration8.model_copy(update={"poi_tol_k_atr": 2.0, "confirm_minutes": 180,
                                            "session_start_min": 0, "session_end_min": 1440,
                                            "weekend_block_from_min": 10080,
                                            "range_edge_k_atr": 0.0, "tp1_min_r": 0.3})  # fmt: skip
    i5 = CFG0.iteration5.model_copy(update={"warmup_days": 20})
    return CFG0.model_copy(update={"iteration8": i8, "iteration5": i5})


ENTRY = ("direction", "entry", "stop", "tp1", "tp2", "extreme", "swing", "pois", "a_ts", "b_ts")


def test_no_lookahead_under_truncation() -> None:
    """A trade decided at t is identical when the candles end right after t, and the setup
    signals before a cut are unchanged by later data."""
    cfg = _relaxed()
    m = _with_taker(_klines(34, seed=21), 2)
    start, end = T0 + 22 * DAY, T0 + 34 * DAY
    sl = list(m8.SPECS.values())
    sig: list[dict[str, Any]] = []
    ctx = m8.prepare(m, start, end, cfg, "BTCUSDT")
    rows = m8.trades(ctx, cfg, sl, sig)
    assert len(rows) >= 3, "the property needs trades"
    for r in rows[:12]:
        cut = int(r["entry_ts"]) + MIN
        mc = m.filter(pl.col("minute_ts") < cut)
        rc = m8.trades(m8.prepare(mc, start, cut, cfg, "BTCUSDT"), cfg, sl)
        same = [x for x in rc if x["config"] == r["config"] and x["entry_ts"] == r["entry_ts"]]
        assert len(same) == 1
        for k in ENTRY:
            a, b = r[k], same[0][k]
            assert (a == b) or (isinstance(a, float) and np.isnan(a) and np.isnan(b)), k
    rng = np.random.default_rng(3)
    for cut in (start + rng.integers(1, 12 * 1440, 4) * MIN).tolist():
        sc: list[dict[str, Any]] = []
        m8.trades(m8.prepare(m.filter(pl.col("minute_ts") < cut), start, cut, cfg, "BTCUSDT"), cfg,
                  sl, sc)  # fmt: skip
        full = {(s["config"], s["decision_ts"], s["direction"]): s["outcome"] for s in sig
                if s["decision_ts"] < cut - MIN}  # fmt: skip
        part = {(s["config"], s["decision_ts"], s["direction"]): s["outcome"] for s in sc
                if s["decision_ts"] < cut - MIN}  # fmt: skip
        # outcomes before the cut agree, except a daily slot freed by a later-entry setup
        diff = {k for k in full.keys() | part.keys() if full.get(k) != part.get(k)}
        assert not diff, diff


def test_delta_unknown_without_taker() -> None:
    m = _klines(3, seed=1)
    assert np.isnan(m8.delta_of(m)).all()
    mt = _with_taker(m, 1)
    d = m8.delta_of(mt)
    assert np.allclose(d, 2 * mt["taker_buy_volume"].to_numpy() - mt["volume"].to_numpy())
