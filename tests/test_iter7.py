"""ITERATION-7 Initial Balance state, narrow flag and G1/G2 filters (DECISIONS ITERATION-7)."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from flowlevels.research import iter7
from flowlevels.research.iter7 import Candles
from tests.test_paper import CFG0, DAY, MIN, T0, _klines

H = 60 * MIN


def _flat(days: int, ib_range: list[float] | None = None) -> Candles:
    """Price 100; the first hour of UTC day k has high 100 + r_k / 2 and low 100 - r_k / 2."""
    n = days * 1440
    ts = T0 + np.arange(n) * MIN
    h, lo, c = np.full(n, 100.0), np.full(n, 100.0), np.full(n, 100.0)
    for k, r in enumerate(ib_range or [2.0] * days):
        h[k * 1440 + 10] = 100 + r / 2
        lo[k * 1440 + 20] = 100 - r / 2
    return Candles(ts, h, lo, c)


def test_session_open_per_type() -> None:
    t = T0 + 5 * H  # 05:00 UTC
    assert iter7.session_open(t, 0) == T0
    assert iter7.session_open(t, 480) == T0 - DAY + 8 * H  # London of the previous day
    assert iter7.session_open(T0 + 8 * H, 480) == T0 + 8 * H
    assert iter7.session_open(T0 + 14 * H, 810) == T0 + 13 * H + 30 * MIN


def test_ib_states_by_hand() -> None:
    cd = _flat(30)
    d = T0 + 25 * DAY
    st = lambda t: iter7.ib_state(cd, t, 0, CFG0)["state"]  # noqa: E731
    assert st(d + 30 * MIN) == "forming"
    assert st(d + H) == "no break"
    # a 30m close above the IB high (101) in the bar 02:00-02:30
    cd.c[(d + 2 * H + 29 * MIN - T0) // MIN] = 101.5
    assert st(d + 2 * H + 29 * MIN) == "no break"  # bar not closed yet
    assert st(d + 2 * H + 30 * MIN) == "up"
    # a close above the high inside a bar (not its last minute) is no break
    cd.c[(d + 3 * H + 5 * MIN - T0) // MIN] = 90.0
    assert st(d + 4 * H) == "up"
    cd.c[(d + 4 * H + 29 * MIN - T0) // MIN] = 98.9
    assert st(d + 5 * H) == "rotation"
    assert iter7.relation(1, "up") == "with" and iter7.relation(-1, "up") == "against"
    assert iter7.relation(-1, "down") == "with" and iter7.relation(1, "rotation") == "rotation"
    # a missing IB minute -> unknown
    k = int((d + 7 * MIN - T0) // MIN)
    gap = Candles(*(np.delete(a, k) for a in (cd.ts, cd.h, cd.lo, cd.c)))
    assert iter7.ib_state(gap, d + 5 * H, 0, CFG0)["state"] == "unknown"


def test_narrow_against_previous_20_sessions() -> None:
    r = [2.0] * 21 + [1.0, 3.0]
    cd = _flat(23, r)
    a = iter7.ib_state(cd, T0 + 21 * DAY + 2 * H, 0, CFG0)
    assert (a["narrow"], a["rng"], a["med"]) == ("narrow", 1.0, 2.0)
    b = iter7.ib_state(cd, T0 + 22 * DAY + 2 * H, 0, CFG0)
    assert b["narrow"] == "normal"  # 3.0 vs median 2.0
    # fewer than 20 previous IBs -> unknown
    assert iter7.ib_state(cd, T0 + 19 * DAY + 2 * H, 0, CFG0)["narrow"] == "unknown"


@pytest.mark.parametrize("off", [0, 480, 810])
def test_ib_state_uses_only_candles_before_t(off: int) -> None:
    m = _klines(30, seed=5)
    cd = Candles.of(m)
    rng = np.random.default_rng(off)
    for t in (T0 + 22 * DAY + rng.integers(0, 1440, 25) * MIN).tolist():
        a = iter7.ib_state(cd, t, off, CFG0)
        b = iter7.ib_state(cd.before(t), t, off, CFG0)
        assert iter7._same(a, b)
    assert not iter7._same({"x": 1.0}, {"x": 2.0}) and iter7._same({"x": np.nan}, {"x": np.nan})


def test_filters_truth_table() -> None:
    for rel in iter7.RELS:
        for nar in iter7.NARROW:
            assert iter7.keep_g1(rel, nar) is (rel == "with")
            assert iter7.keep_g2(rel, nar) is (rel == "with" and nar == "narrow")


def test_tag_symbol_columns_and_self_check() -> None:
    m = _klines(30, seed=6)
    ts = [T0 + 25 * DAY + k * 97 * MIN for k in range(6)]
    tr = pl.DataFrame({"window": "A", "symbol": "BTCUSDT", "config": "T2|k0.5|trail",
                       "entry_ts": ts, "decision_ts": ts, "direction": [1, -1] * 3})  # fmt: skip
    rows, chk = iter7.tag_symbol(tr, m, CFG0)
    assert chk == {"trades": 6, "cut_mismatch": 0}
    for r in rows:
        assert r["G1"] is iter7.keep_g1(r["utc_rel"], r["utc_narrow"])
        assert r["G2"] is iter7.keep_g2(r["utc_rel"], r["utc_narrow"])
        assert {"london_rel", "ny_rel", "ny_narrow"} <= r.keys()
