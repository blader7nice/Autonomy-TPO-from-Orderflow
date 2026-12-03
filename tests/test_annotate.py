"""Call annotator (research tooling): the features "at the call" read only candles before the
call time; the variant diagnostics and the outcome replay are the only parts after it."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl

from flowlevels.research import annotate as an
from tests.test_paper import DAY, MIN, T0, _klines
from tests.test_paper_g import _relaxed, _with_taker

AFTER = ("variants", "outcome_after", "data_end", "plan_after")


def test_card_features_use_only_candles_before_the_call(tmp_path: Path) -> None:
    cfg = _relaxed()
    m = _with_taker(_klines(26, seed=13), 4)
    t = T0 + 24 * DAY + 11 * 60 * MIN + 10 * MIN
    px = float(m.filter(pl.col("minute_ts") == t - MIN)["close"][0])
    c = {"id": 7, "symbol": "BTCUSDT", "side": "short", "ts_utc": t, "zone_low": px - 50,
         "zone_high": px + 50, "entry": px, "sl": px + 120, "tp": px - 600,
         "note": "x"}  # fmt: skip
    a = an.card(c, m, cfg, tmp_path)
    later = m.with_columns(
        *(pl.when(pl.col("minute_ts") >= t).then(pl.col(k) * f).otherwise(pl.col(k)).alias(k)
          for k, f in (("high", 1.02), ("low", 0.97), ("close", 1.01), ("volume", 3.0)))
    )  # fmt: skip
    b = an.card(c, later, cfg, tmp_path)
    for k in a:
        if k not in AFTER:
            assert a[k] == b[k], k
    assert a["session_profile"] is not None and a["bias"]["daily_b1"] in (-1, 0, 1)
    assert set(a["sweeps"]) == {"1m", "5m", "15m"}
    rk = a["risk"]
    assert abs(rk["stop_bps"] - 120 / px * 1e4) < 1e-9 and abs(rk["target_r"] - 5.0) < 1e-9
    cr = rk["cost_r"]
    assert cr["maker_maker"] < cr["maker_taker"] < cr["taker_taker"]
    paths = an.write([a], tmp_path / "calls")
    assert {p.name for p in paths} == {"call-7.json", "call-7.md"}
    md = an.summary_md([a])
    # main, overlap, zone-reuse, bubbles (D-075) and CVD tables
    assert md.count("\n| 7 |") == 5 and np.isfinite(a["atr1h"])
