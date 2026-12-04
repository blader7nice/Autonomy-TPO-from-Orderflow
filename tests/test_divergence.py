"""Divergences, open interest and big trades (D-072; display and shadow logging only):
confirmed-only divergences that never repaint, context without lookahead, the OI store and
the big-trade prints."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.shadow import bigtrades as bt
from flowlevels.shadow import divergence as dv
from flowlevels.shadow import oi
from tests.test_paper import CFG0, DAY, MIN, T0, _klines


def _walk(n: int, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    c = 100 + np.cumsum(rng.normal(0, 1, n))
    h = c + rng.uniform(0.1, 1, n)
    lo = c - rng.uniform(0.1, 1, n)
    ind = np.cumsum(rng.normal(0, 1, n))
    return T0 + np.arange(n) * 5 * MIN, h, lo, c, ind


def test_divergences_confirmed_only_and_never_repaint() -> None:
    ts, h, lo, c, ind = _walk(600, 7)
    step = 5 * MIN
    full = dv.find(ts, h, lo, step, ind, "cvd_perp") + dv.find(ts, h, lo, step, dv.rsi(c), "rsi")
    assert full and {x.kind for x in full} == {"regular", "hidden"}
    for x in full:
        assert x.confirmed_ts == int(ts[x.j + dv.N]) + step  # close of bar j + 3
        assert dv.MIN_SPAN <= x.j - x.i <= dv.MAX_SPAN
        hi = x.direction < 0
        assert (x.p1, x.p2) == ((h[x.i], h[x.j]) if hi else (lo[x.i], lo[x.j]))
    for k in range(40, 600, 37):  # every prefix shows exactly the events known by its end
        r = dv.rsi(c[:k])
        part = dv.find(ts[:k], h[:k], lo[:k], step, ind[:k], "cvd_perp") + dv.find(
            ts[:k], h[:k], lo[:k], step, r, "rsi"
        )
        end = int(ts[k - 1]) + step
        assert sorted(map(str, part)) == sorted(str(x) for x in full if x.confirmed_ts <= end)


def test_divergence_kinds_and_spot_perp() -> None:
    n = 40
    ts = T0 + np.arange(n) * MIN
    h = np.full(n, 10.0)
    lo = np.full(n, 9.0)
    h[[10, 20]] = [12.0, 13.0]  # higher high
    ind = np.zeros(n)
    ind[10], ind[20] = 5.0, 3.0  # lower indicator high
    (x,) = dv.find(ts, h, lo, MIN, ind, "cvd_perp")
    assert (x.kind, x.direction, x.i, x.j) == ("regular", -1, 10, 20)
    assert dv.find(ts, h, lo, MIN, np.where(np.arange(n) == 15, np.nan, ind), "cvd_perp") == []
    spot = np.zeros(n)
    spot[10], spot[20] = 2.0, 1.0
    perp = np.zeros(n)
    perp[10], perp[20] = 1.0, 2.0  # perp up, spot down at the higher high
    (y,) = dv.find(ts, h, lo, MIN, perp, "spot_perp", spot)
    assert (y.kind, y.direction, y.v1, y.v2) == ("regular", -1, 2.0, 1.0)
    assert dv.find(ts[:23], h[:23], lo[:23], MIN, ind[:23], "cvd_perp") == []  # j + 3 not closed


def test_rsi_wilder() -> None:
    c = np.r_[np.arange(15.0), [13.0]]
    r = dv.rsi(c)
    assert np.isnan(r[:14]).all() and r[14] == 100.0 and 0 < r[15] < 100


def test_cvd_at_close_marks_bars_with_a_missing_minute() -> None:
    mins = pl.DataFrame({"minute_ts": [T0 + k * MIN for k in range(10) if k != 7],
                         "volume": [2.0] * 9, "taker_buy_volume": [1.5] * 9})  # fmt: skip
    v = dv.cvd_at_close(mins, T0 + np.arange(2) * 5 * MIN, 5 * MIN)
    assert v[0] == 5 * 1.0 and np.isnan(v[1])


def test_session_of_and_daily_bias() -> None:
    assert dv.session_of(T0 + 3 * 3600_000) == "asia"
    assert dv.session_of(T0 + 7 * 3600_000 + MIN) == "london"
    assert dv.session_of(T0 + 13 * 3600_000 + 30 * MIN) == "off"  # 13:29 is the last minute
    assert dv.session_of(T0 + 14 * 3600_000) == "ny" and dv.session_of(T0 + 21 * 3600_000) == "off"


def test_shadow_rows_context_has_no_lookahead(tmp_path: Path) -> None:
    m = _klines(12, seed=11)
    end = int(m["minute_ts"].max()) + MIN  # type: ignore[arg-type]
    cfg = CFG0.model_copy(update={"shadow": CFG0.shadow.model_copy(
        update={"log_start": dt.date(2024, 1, 6)})})  # fmt: skip
    rows = dv.compute(cfg, tmp_path, "ETHUSDT", m, end, 0)
    assert rows and {r["type"] for r in rows} == {"rsi"}  # no CVD / OI stored in tmp_path
    start = int(dt.datetime(2024, 1, 6, tzinfo=dt.UTC).timestamp() * 1000)
    assert all(r["t1"] >= start for r in rows)
    ctx_cols = ("price", "atr1h", "in_zone", "in_htf_zone", "session", "daily_bias", "with_bias")
    r0 = rows[len(rows) // 2]
    c = r0["confirmed_ts"]
    later = m.with_columns(pl.when(pl.col("minute_ts") >= c).then(pl.col("close") * 1.5)
                           .otherwise(pl.col("close")).alias("close"),
                           pl.when(pl.col("minute_ts") >= c).then(pl.col("high") * 1.5)
                           .otherwise(pl.col("high")).alias("high"))  # fmt: skip
    again = {(r["timeframe"], r["t1"], r["t2"], r["kind"]): r
             for r in dv.compute(cfg, tmp_path, "ETHUSDT", later, end, 0)}  # fmt: skip
    r1 = again[(r0["timeframe"], r0["t1"], r0["t2"], r0["kind"])]
    assert {k: r0[k] for k in ctx_cols} == {k: r1[k] for k in ctx_cols}
    md = dv.report(rows, "test")
    assert "| RSI | all |" in md and "N < 30" in md


# --------------------------------------------------------------------------- open interest


class FakeOi:
    def __init__(self, t_end: int) -> None:
        self.t_end, self.calls = t_end, []  # type: ignore[var-annotated]

    def get(self, path: str, q: dict[str, Any]) -> list[dict[str, Any]]:
        self.calls.append(q)
        t = -(-int(q["startTime"]) // oi.PERIOD) * oi.PERIOD
        rows = []
        while t < self.t_end and t <= int(q["endTime"]) and len(rows) < int(q["limit"]):
            rows.append({"timestamp": t, "sumOpenInterest": str(t % 997),
                         "sumOpenInterestValue": "1.5"})  # fmt: skip
            t += oi.PERIOD
        return rows


def test_oi_pages_backfill_then_increments(tmp_path: Path) -> None:
    now = T0 + 40 * DAY
    r = FakeOi(now)
    n = oi.update(r, tmp_path, "BTCUSDT", now, pace=lambda: None)
    assert n == oi.BACKFILL_DAYS * 288 and len(r.calls) == -(-n // oi.PAGE)
    assert all(
        int(q["endTime"]) - int(q["startTime"]) <= (oi.PAGE - 1) * oi.PERIOD for q in r.calls
    )
    assert int(r.calls[0]["startTime"]) == now - oi.BACKFILL_DAYS * DAY
    assert oi.update(r, tmp_path, "BTCUSDT", now, pace=lambda: None) == 0
    df = oi.load(tmp_path, "BTCUSDT")
    t = int(df["ts"][10])
    assert oi.at(df, [t, t + 4 * MIN, t - 1]) == [float(t % 997)] * 2 + [
        float((t - oi.PERIOD) % 997)
    ]
    assert oi.at(df, [now + 11 * MIN]) == [None]  # stale


# --------------------------------------------------------------------------- big trades


def _agg(rows: list[tuple[int, float, float, str]]) -> pl.DataFrame:
    return pl.DataFrame({"ts_ms": [r[0] for r in rows], "trade_id": list(range(len(rows))),
                         "price": [r[1] for r in rows], "qty": [r[2] for r in rows],
                         "aggressor": [r[3] for r in rows]})  # fmt: skip


def test_big_trade_prints_merge_one_taker_order() -> None:
    rows = [(1000, 100.0, 6000, "B"), (1000, 101.0, 5000, "B"),  # one order: 1.105M
            (1000, 101.0, 1000, "S"), (2000, 99.0, 12000, "S"), (3000, 98.0, 100, "S")]  # fmt: skip
    p = bt.prints(_agg(rows), 1_000_000, "archive")
    assert p.select("ts", "side", "n").rows() == [(1000, "B", 2), (2000, "S", 1)]
    assert abs(p["usd"][0] - 1_105_000) < 1e-6 and abs(p["price"][0] - 1_105_000 / 11000) < 1e-9
    # an archive batch boundary inside an order: carried over, same prints
    a, b = _agg(rows[:1]), _agg(rows[1:]).with_columns(pl.col("trade_id") + 1)
    body, carry = bt._split_last(a)
    assert body.height == 0 and carry.height == 1
    joined = bt.prints(pl.concat([carry, b]), 1_000_000, "archive")
    assert joined.drop("src").equals(p.drop("src"))
    # the live aggregator gives the same prints (m = true -> seller aggressor)
    agg = bt.PrintAgg({"BTCUSDT": 1_000_000})
    for ts, px, q, side in rows:
        msg = {"stream": "btcusdt@aggTrade", "data": {"e": "aggTrade", "s": "BTCUSDT", "T": ts,
               "p": str(px), "q": str(q), "m": side == "S"}}  # fmt: skip
        parsed = bt.parse(json.dumps(msg))
        assert parsed is not None
        agg.feed(*parsed)
    agg.close_stale(agg.seen + bt.CLOSE_AFTER_MS)
    live = agg.take()["BTCUSDT"]
    assert live.select("ts", "side", "n").rows() == [(1000, "B", 2), (2000, "S", 1)]


def test_big_trades_store_dedupes(tmp_path: Path) -> None:
    p = bt.prints(
        _agg([(T0 + 5, 100.0, 20000, "B"), (T0 + DAY + 9, 100.0, 20000, "S")]), 1e6, "live"
    )
    assert bt.write(tmp_path, "BTCUSDT", p) == 2 and bt.write(tmp_path, "BTCUSDT", p) == 0
    assert bt.load(tmp_path, "BTCUSDT", T0, T0 + 2 * DAY).height == 2
    assert bt.load(tmp_path, "BTCUSDT", T0 + DAY, T0 + 2 * DAY)["side"].to_list() == ["S"]


def test_overlay_payload_has_no_lookahead() -> None:
    """VWAP, sessions, OI and RSI of a bar never change when later candles arrive."""
    from flowlevels.web import overlays as ovl

    m = _klines(4, seed=5)
    step = 15 * MIN
    t_last = int(m["minute_ts"].max())  # type: ignore[arg-type]
    times = [t // 1000 for t in range(T0 + DAY, t_last - step, step)]
    end_a = times[-40] * 1000 + step
    cut = m.filter(pl.col("minute_ts") < end_a)
    a = ovl.payload(CFG0, Path("/nonexistent"), "ETHUSDT", "15m", step, times[:-39], cut, end_a)
    b = ovl.payload(CFG0, Path("/nonexistent"), "ETHUSDT", "15m", step, times, m, t_last + MIN)
    n = len(a["times"])
    assert a["vwap"] == b["vwap"][:n] and a["vwap_sd"] == b["vwap_sd"][:n]
    assert a["rsi"] == b["rsi"][:n] and a["vol"] == b["vol"][:n]
    done = [s for s in a["sessions"] if s["done"]]
    assert done and all(s in b["sessions"] for s in done if s["high_taken"] and s["low_taken"])
    assert all(s["high"] == t["high"] and s["low"] == t["low"]
               for s in done for t in b["sessions"] if t["from"] == s["from"])  # fmt: skip
