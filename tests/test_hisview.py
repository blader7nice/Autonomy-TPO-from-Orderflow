"""His own view of a call (D-071, research tooling): Binance perp 1s bars from aggTrades,
perp CVD per method x unit x anchor (no lookahead, anchor resets), the session profile per
anchor and the touch history of zones."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import polars as pl

from flowlevels.research import hisview as hv
from flowlevels.research import overlap as ov
from flowlevels.research import perp1s
from tests.test_paper import CFG0, DAY, MIN, T0, _klines

H = 60 * MIN


def _trades(rows: list[tuple[int, float, float, str]]) -> pl.DataFrame:
    return pl.DataFrame({"ts_ms": [r[0] for r in rows], "trade_id": list(range(len(rows))),
                         "price": [r[1] for r in rows], "qty": [r[2] for r in rows],
                         "aggressor": [r[3] for r in rows]})  # fmt: skip


def test_bars_1s_ohlc_volume_and_aggressor_split() -> None:
    b = perp1s.bars_1s(_trades([(1000, 10.0, 1, "B"), (1500, 12.0, 2, "S"), (1999, 11.0, 1, "B"),
                                (2000, 9.0, 3, "S")]))  # fmt: skip
    r = b.to_dicts()
    assert r[0] == {"ts": 1000, "open": 10.0, "high": 12.0, "low": 10.0, "close": 11.0,
                    "volume": 4.0, "quote": 45.0, "buy": 2.0, "buy_quote": 21.0}  # fmt: skip
    assert r[1]["buy"] == 0.0 and r[1]["quote"] == 27.0


class FakeFapi:
    """aggTrades every 100 ms from T0 (id = index): startTime -> first id, fromId pages."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def row(self, i: int) -> dict[str, Any]:
        return {"a": i, "p": str(100 + i % 7), "q": "0.5", "f": i, "l": i, "T": T0 + i * 100,
                "m": i % 3 == 0}  # fmt: skip

    def get(self, path: str, q: dict[str, Any]) -> list[dict[str, Any]]:
        self.calls.append(q)
        if "startTime" in q:
            return [self.row((int(q["startTime"]) - T0) // 100)]
        i0 = int(q["fromId"])
        return [self.row(i) for i in range(i0, i0 + int(q["limit"]))]


def test_perp_1s_rest_pages_an_hour_and_caches_it(tmp_path: Path) -> None:
    r = FakeFapi()
    # the day is not archived yet (6 h after its end): REST; an hour = 36,000 trades
    df = perp1s.load(tmp_path, "BTCUSDT", T0, T0 + H, r, now_ms=T0 + 3 * H, pace_s=0)
    assert df is not None and df.height == 3600
    assert len(r.calls) == 1 + 37  # startTime, then 36 full pages + the page crossing the hour
    assert float(df["volume"].sum()) == 0.5 * 36_000
    sells = sum(1 for i in range(36_000) if i % 3 == 0)
    assert float(df["buy"].sum()) == 0.5 * (36_000 - sells)
    assert perp1s.load(tmp_path, "BTCUSDT", T0, T0 + H, None) is not None  # cached
    assert perp1s.load(tmp_path, "BTCUSDT", T0, T0 + 2 * H, None) is None  # no fetch, not cached


def test_perp_1s_rest_fetches_only_the_window_and_respects_the_deadline(tmp_path: Path) -> None:
    import time

    import pytest

    r = FakeFapi()
    a, z = T0 + 2 * H - 10 * MIN, T0 + 2 * H + 5 * MIN  # straddles an hour: two part files
    df = perp1s.load(tmp_path, "BTCUSDT", a, z, r, now_ms=T0 + 5 * H, pace_s=0)
    assert df is not None and df.height == 15 * 60 and int(df["ts"].min()) == a
    # per part: startTime, then the full pages and the page crossing its end (10 min = 6,000
    # trades: 6 + 1; 5 min = 3,000: 3 + 1), never the rest of either hour
    assert len(r.calls) == (1 + 7) + (1 + 4)
    names = sorted(f.name for f in (tmp_path / perp1s.CACHE / "BTCUSDT").iterdir())
    assert [n.split("T")[1] for n in names] == ["01_50-60.parquet", "02_00-05.parquet"]
    assert perp1s.load(tmp_path, "BTCUSDT", a + MIN, z, None) is not None  # inside the parts
    assert perp1s.load(tmp_path, "BTCUSDT", a - MIN, z, None) is None
    with pytest.raises(perp1s.BudgetExceededError):
        perp1s.load(tmp_path, "BTCUSDT", T0 + 3 * H, T0 + 3 * H + 30 * MIN, FakeFapi(),
                    now_ms=T0 + 5 * H, pace_s=0, deadline=time.monotonic() - 1)  # fmt: skip


def _s1(n_s: int, seed: int) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    o = 100 + np.cumsum(rng.normal(0, 0.05, n_s))
    c = o + rng.normal(0, 0.03, n_s)
    v = rng.uniform(0.1, 2, n_s)
    b = v * rng.uniform(0, 1, n_s)
    return pl.DataFrame({"ts": T0 + np.arange(n_s) * 1000, "open": o,
                         "high": np.maximum(o, c) + .01, "low": np.minimum(o, c) - .01,
                         "close": c, "volume": v, "quote": v * c,
                         "buy": b, "buy_quote": b * c})  # fmt: skip


def _k1(s1: pl.DataFrame) -> pl.DataFrame:
    return (s1.with_columns((pl.col("ts") // MIN * MIN).alias("minute_ts"))
            .group_by("minute_ts").agg(pl.col("open").first(), pl.col("high").max(),
                                       pl.col("low").min(), pl.col("close").last(),
                                       pl.col("volume").sum(),
                                       pl.col("buy").sum().alias("taker_buy_volume"))
            .sort("minute_ts"))  # fmt: skip


def test_minute_deltas_from_1m_klines_and_a_1s_window() -> None:
    s1 = _s1(300, 1)
    k1 = _k1(s1)
    ser = hv.minute_deltas(k1)
    assert set(ser) == {(m, u) for m in ("aggressor", "tv1m") for u in hv.UNITS}  # no 1s: no tv1s
    r0 = k1.row(0, named=True)
    d0 = 2 * r0["taker_buy_volume"] - r0["volume"]
    assert abs(ser[("aggressor", "btc")]["delta"][0] - d0) < 1e-9
    tp = (r0["high"] + r0["low"] + r0["close"]) / 3
    assert abs(ser[("aggressor", "usdt")]["delta"][0] - d0 * tp) < 1e-6
    one = ser[("tv1m", "btc")]["delta"][0]  # first 1m bar: close vs open decides
    assert abs(abs(one) - r0["volume"]) < 1e-9 and (one > 0) == (r0["close"] > r0["open"])
    # a missing taker-buy minute is unknown, not zero
    tb = pl.col("taker_buy_volume")
    k_gap = k1.with_columns(
        pl.when(pl.col("minute_ts") == T0 + MIN).then(None).otherwise(tb).alias("taker_buy_volume")
    )
    assert T0 + MIN not in hv.minute_deltas(k_gap)[("aggressor", "btc")]["minute_ts"].to_list()
    # tv1s: 1s rule inside the window [T0 + 1m, T0 + 3m), tv1m minutes outside it
    w = hv.minute_deltas(k1, s1, (T0 + MIN, T0 + 3 * MIN))
    v1s, v1m = w[("tv1s", "btc")], w[("tv1m", "btc")]
    assert v1s["minute_ts"].to_list() == v1m["minute_ts"].to_list()
    assert v1s["delta"][0] == v1m["delta"][0] and v1s["delta"][4] == v1m["delta"][4]
    m1 = s1.filter((pl.col("ts") >= T0 + MIN) & (pl.col("ts") < T0 + 2 * MIN))
    assert abs(v1s["delta"][1]) <= float(m1["volume"].sum()) + 1e-9
    assert abs(w[("tv1s", "usdt")]["delta"][1]) <= float(m1["quote"].sum()) + 1e-9


def test_anchor_periods() -> None:
    d = T0 + 10 * DAY
    t = d + 11 * H
    assert hv.period_start("utc_day", d + 5 * H, t) == d
    assert hv.period_start("s20", d + 5 * H, t) == d - 4 * H
    assert hv.period_start("s20", d + 21 * H, t) == d + 20 * H
    assert hv.period_start("ny1330", d + 5 * H, t) == d - DAY + 13 * H + 30 * MIN
    assert hv.period_start("w6h", d + 9 * H, t) == t - 6 * H
    assert hv.profile_anchor("roll24", t) == t - DAY and hv.profile_anchor("s22", t) == d - 2 * H


def _ser(deltas: dict[int, float]) -> dict[tuple[str, str], pl.DataFrame]:
    f = pl.DataFrame({"minute_ts": list(deltas), "delta": list(deltas.values())},
                     schema={"minute_ts": pl.Int64, "delta": pl.Float64})  # fmt: skip
    return {("aggressor", "btc"): f}


def test_perp_checks_no_lookahead_resets_and_missing_minutes() -> None:
    d0 = T0 + 10 * DAY
    t = d0 + 30 * MIN
    a = hv.coverage_start(t)
    base = {k: 1.0 for k in range(a, t + 3 * H, MIN)}
    for k in range(d0 + 6 * MIN, d0 + 21 * MIN, MIN):
        base[k] = -1.0  # CVD falls from 00:06 on
    sw, ex = d0 - 10 * MIN, d0 + 20 * MIN  # the swing before midnight, the sweep after it
    ck = hv.checks(_ser(base), sw, ex, t, -1)
    # 00:00 UTC anchor: the swing is in the previous day's period, the sweep in today's
    u = ck["aggressor|btc|utc_day"]
    assert hv.coverage_start(t) == d0 - DAY - 4 * H  # 20:00 two days back holds 18:30's period
    assert u["cvd_sweep"] == 6.0 - 15.0 and u["cvd_swing"] == 24 * 60 - 10 + 1
    assert u["divergence"] is True
    s = ck["aggressor|btc|s20"]  # one period from 20:00 holds both: plain leg sum
    assert s["cvd_sweep"] - s["cvd_swing"] == 9 + 6 - 15
    assert u["after_minutes"] == 5 and u["red"] is False and u["after_move"] == 5.0
    later = {**base, **{k: -50.0 for k in range(t, t + 3 * H, MIN)}}
    assert hv.checks(_ser(later), sw, ex, t, -1) == ck
    gap = {k: v for k, v in base.items() if k != d0 + 3 * MIN}
    g = hv.checks(_ser(gap), sw, ex, t, -1)["aggressor|btc|utc_day"]
    assert g["cvd_sweep"] is None and g["divergence"] is None
    early = hv.checks(_ser(base), sw, ex, ex + MIN, -1)["aggressor|btc|w6h"]
    assert early["after_minutes"] == 0 and early["red"] is None  # no minute between sweep and t


def test_profiles_per_anchor_use_candles_before_t_only() -> None:
    m = _klines(3, seed=5)
    t = T0 + 2 * DAY + 11 * H
    zone = (float(m["close"][100]), float(m["close"][100]) + 50)
    a = hv.profiles(m.filter(pl.col("minute_ts") < t), CFG0, "BTCUSDT", t, zone, 40.0, 61000.0, 20)
    b = hv.profiles(m, CFG0, "BTCUSDT", t, zone, 40.0, 61000.0, 20)
    assert a == b and set(a) == set(hv.PROFILE_ANCHORS)
    v = a["s20"]
    assert v is not None and v["anchor_ts"] == T0 + DAY + 20 * H and v["minutes"] == 15 * 60
    assert v["val"] <= v["poc"] <= v["vah"] and v["vah_vs_drawn"] == round(v["vah"] - 61000.0, 1)
    assert v["vah_matches_drawn"] == (abs(v["vah"] - 61000.0) <= 20)
    assert hv.load_drawn(Path("/nonexistent/drawn.json"))["calls"] == {}


def test_zone_touch_history() -> None:
    ts = T0 + np.arange(200) * MIN
    hi = np.full(200, 90.0)
    lo = hi - 2
    cl = hi - 1
    hi[[10, 11, 20]] = [101.0, 104.0, 102.0]  # one visit (gap 9 min < 15): depth 0.4
    hi[[60, 61]] = [111.0, 103.0]  # a wick beyond the far edge, one close beyond
    cl[60] = 110.5
    hi[198] = 105.0  # at the call
    p = SimpleNamespace(ts=ts, high=hi, low=lo, close=cl)
    h = ov.touches(p, 100.0, 110.0, -1, int(ts[0]), int(ts[199]) + MIN)
    assert [(x["minutes"], x["depth"], x["closes_beyond"], x["at_call"]) for x in h] == [
        (3, 0.4, 0, False),
        (2, 1.1, 1, False),
        (1, 0.5, 0, True),
    ]
    assert ov.touches(p, 100.0, 110.0, -1, int(ts[0]), int(ts[5])) == []


def test_fill_taker_from_cached_1s_bars_only_where_null() -> None:
    s1 = _s1(180, 3)
    k1 = _k1(s1)
    gap = k1.with_columns(
        pl.when(pl.col("minute_ts") == T0 + MIN)
        .then(None)
        .otherwise(pl.col("taker_buy_volume"))
        .alias("taker_buy_volume")
    )
    assert hv.fill_taker(gap, None)["taker_buy_volume"].null_count() == 1
    f = hv.fill_taker(gap, s1.filter(pl.col("ts") < T0 + 2 * MIN))
    assert f["taker_buy_volume"].to_list() == k1["taker_buy_volume"].to_list()
    assert (
        hv.fill_taker(gap, s1.filter(pl.col("ts") < T0 + MIN))["taker_buy_volume"].null_count() == 1
    )
