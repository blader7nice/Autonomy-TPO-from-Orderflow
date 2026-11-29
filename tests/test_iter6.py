"""ITERATION-6 imbalance tags and the F1/F2 filter statistics (DECISIONS ITERATION-6)."""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl
import pytest

from flowlevels.research import iter6
from flowlevels.strategies import method4 as m4
from tests.test_paper import CFG0, DAY, MIN, T0, _klines

VA = m4.VA(vah=110.0, val=90.0, poc=100.0)


@pytest.mark.parametrize(
    ("p", "state"), [(89.99, "down"), (90.0, "balance"), (110.0, "balance"), (110.01, "up")]
)
def test_state_edges_are_inside_the_value_area(p: float, state: str) -> None:
    assert iter6.state_of(p, VA) == state
    assert iter6.state_of(p, None) == "unknown"


def test_relation_and_filters_truth_table() -> None:
    # (direction, daily state) -> (relation, F1 keeps, F2 keeps)
    table = {
        (1, "up"): ("with", True, True),
        (1, "down"): ("against", False, False),
        (1, "balance"): ("balance", True, False),
        (1, "unknown"): ("unknown", True, False),
        (-1, "down"): ("with", True, True),
        (-1, "up"): ("against", False, False),
        (-1, "balance"): ("balance", True, False),
        (-1, "unknown"): ("unknown", True, False),
    }
    for (d, s), (rel, f1, f2) in table.items():
        assert iter6.relation(d, s) == rel
        assert iter6.keep_f1(d, s) is f1
        assert iter6.keep_f2(d, s) is f2


def _trade(dts: int, direction: int, pois: str) -> dict[str, Any]:
    return {
        "window": "A", "symbol": "BTCUSDT", "config": "T2|k0.5|trail", "entry_ts": dts,
        "decision_ts": dts, "direction": direction, "a_ts": dts - 60 * MIN, "pois": pois,
    }  # fmt: skip


def test_tags_use_only_candles_before_the_decision() -> None:
    """Truncating the candles at the decision time changes no tag (no lookahead), and the
    price is the close of the minute just before the decision."""
    m = _klines(23, seed=3)
    start, end = T0 + 15 * DAY, T0 + 23 * DAY
    rng = np.random.default_rng(1)
    dts = [int(start + k * DAY + rng.integers(1, 1439) * MIN) for k in range(8)]
    full = pl.DataFrame([_trade(t, (-1) ** i, "zone_30m:1/0") for i, t in enumerate(dts)])
    a, chk = iter6.tag_symbol(full, m, start, end, CFG0, "BTCUSDT")
    assert chk["price_not_prev_minute"] == 0
    for t, ra in zip(dts, a, strict=True):
        cut = m.filter(pl.col("minute_ts") < t)
        rb = iter6.tag_symbol(full.filter(pl.col("decision_ts") == t), cut, start, end, CFG0,
                              "BTCUSDT")[0][0]  # fmt: skip
        assert ra == rb
        assert ra["state_px"] == float(m.filter(pl.col("minute_ts") == t - MIN)["close"][0])
        assert ra["d_state"] != "unknown" and ra["w_state"] != "unknown"
        # the levels are those of the prior UTC day / ISO week
        d0 = t // DAY * DAY
        va = m4.va_of(m.filter((pl.col("minute_ts") >= d0 - DAY) & (pl.col("minute_ts") < d0)),
                      CFG0, "BTCUSDT")  # fmt: skip
        assert va is not None and (ra["d_val"], ra["d_vah"]) == (va.val, va.vah)


def test_level_poi_self_check() -> None:
    m = _klines(23, seed=4)
    start, end = T0 + 15 * DAY, T0 + 23 * DAY
    t = start + 2 * DAY + 600 * MIN
    lv = m4.static_levels(m, list(range(start, end, DAY)), CFG0, "BTCUSDT")
    va = lv.day[t // DAY * DAY]
    good = pl.DataFrame([_trade(t, 1, f"day_val:{va.val:g}/{va.val:g};zone_1h:5/4")])
    bad = pl.DataFrame([_trade(t, 1, f"day_val:{va.val + 1:g}/{va.val + 1:g}")])
    assert iter6.tag_symbol(good, m, start, end, CFG0, "BTCUSDT")[1]["level_mismatch"] == 0
    c = iter6.tag_symbol(bad, m, start, end, CFG0, "BTCUSDT")[1]
    assert c == {"level_pois": 1, "level_mismatch": 1, "price_not_prev_minute": 0}
    # a merged setup whose first touch bar opened before midnight may hold a decision-day level
    t2 = t // DAY * DAY + DAY + 30 * MIN
    va2 = lv.day[t2 // DAY * DAY]
    cross = {**_trade(t2, 1, f"day_val:{va2.val:g}/{va2.val:g}"), "a_ts": t2 - 60 * MIN}
    c2 = iter6.tag_symbol(pl.DataFrame([cross]), m, start, end, CFG0, "BTCUSDT")[1]
    assert c2["level_mismatch"] == 0


def _frame(r: list[float], keep: list[bool], sess: list[int]) -> pl.DataFrame:
    return pl.DataFrame({"symbol": ["X"] * len(r), "session": sess, "net_r_default": r, "F": keep})


def test_uplift_point_and_paired_bootstrap() -> None:
    x = _frame([1.0, -1.0, 2.0, -2.0, 0.5, -0.5], [True, False, True, False, True, True],
               [0, 0, 1, 1, 2, 3])  # fmt: skip
    up, se, lo, hi, nd = iter6.uplift_ci(x, "F", 2000, 42, 1.645)
    assert up == pytest.approx((1 + 2 + 0.5 - 0.5) / 4 - 0.0)
    assert se > 0 and lo == pytest.approx(up - 1.645 * se) and hi == pytest.approx(up + 1.645 * se)
    assert nd == 0
    # keeping everything: uplift exactly 0 in every resample
    y = x.with_columns(pl.lit(True).alias("F"))
    up0, se0, *_ = iter6.uplift_ci(y, "F", 500, 42, 1.645)
    assert up0 == 0 and se0 == 0
    # a filter that keeps nothing has no uplift
    z = x.with_columns(pl.lit(False).alias("F"))
    assert np.isnan(iter6.uplift_ci(z, "F", 500, 42, 1.645)[0])


def test_verdict_needs_all_four_conditions() -> None:
    def st(n: int, a: float, b: float, ab: float) -> dict[str, Any]:
        def g(e: float, k: int) -> Any:
            return type("G", (), {"n": k, "exp_r": e})()

        return {"A": g(a, n // 2), "B": g(b, n - n // 2), "A+B": g(ab, n)}

    ok, _ = iter6.verdict(st(120, 0.1, 0.2, 0.15), 0.2, 0.05, 100)  # type: ignore[arg-type]
    assert ok
    for args in (
        (st(120, -0.1, 0.3, 0.1), 0.2, 0.05),  # sign differs
        (st(120, -0.1, -0.2, -0.15), 0.2, 0.05),  # A+B <= 0
        (st(90, 0.1, 0.2, 0.15), 0.2, 0.05),  # N < 100
        (st(120, 0.1, 0.2, 0.15), -0.01, -0.1),  # no uplift
        (st(120, 0.1, 0.2, 0.15), 0.2, -0.01),  # CI lower bound <= 0
    ):
        assert not iter6.verdict(*args, 100)[0]  # type: ignore[arg-type]
