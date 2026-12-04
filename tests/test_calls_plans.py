"""Profesor plans in the call journal, zone overlap and CVD-by-source (D-070, research tooling):
journal kind + migration, plan matching, the TradingView-style CVD rule, the CVD checks without
lookahead, his written reading, first / second sweep, the 1s kline cache and the plan outcome."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from flowlevels.paper import calls as pc
from flowlevels.paper.store import Store
from flowlevels.research import annotate as an
from flowlevels.research import cvdsrc
from flowlevels.research import overlap as ov
from flowlevels.xflow import store as xstore
from tests.test_paper import CFG0, DAY, MIN, T0, _klines
from tests.test_paper_g import _relaxed, _with_taker

H = 60 * MIN


# --------------------------------------------------------------------------- journal


def test_old_journal_is_migrated_and_every_old_call_is_an_entry(tmp_path: Path) -> None:
    db = tmp_path / "p.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE profesor_calls (id INTEGER PRIMARY KEY AUTOINCREMENT, ts_utc "
                "INTEGER NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL, zone_low REAL NOT "
                "NULL, zone_high REAL NOT NULL, entry REAL, sl REAL, tp REAL, note TEXT, source "
                "TEXT, created_ts INTEGER NOT NULL)")  # fmt: skip
    con.execute("INSERT INTO profesor_calls (ts_utc, symbol, side, zone_low, zone_high, "
                "created_ts) VALUES (1, 'BTCUSDT', 'short', 1, 2, 0)")  # fmt: skip
    con.commit()
    con.close()
    ro = Store(db, readonly=True)  # a reader before the migration: kind defaults to entry
    assert [c["kind"] for c in pc.calls(ro)] == ["entry"]
    ro.close()
    st = Store(db)
    cols = [r[1] for r in st.db.execute("PRAGMA table_info(profesor_calls)").fetchall()]
    assert "kind" in cols
    pid = pc.add_call(st, 2, "btc", "long", (3, 4), kind="plan")
    assert [(c["id"], c["kind"]) for c in pc.calls(st)] == [(1, "entry"), (pid, "plan")]
    with pytest.raises(ValueError):
        pc.add_call(st, 3, "btc", "long", (3, 4), kind="idea")
    Store(db).close()  # migration is idempotent


def test_plan_matches_only_our_entries_in_the_48h_after_it() -> None:
    cfg = CFG0
    t0 = T0 + 10 * DAY
    plan = {"symbol": "BTCUSDT", "side": "short", "ts_utc": t0, "zone_low": 100.0,
            "zone_high": 110.0, "kind": "plan"}  # fmt: skip
    tr = {"symbol": "BTCUSDT", "direction": -1, "entry": 105.0, "extreme": None, "atr1h": 1.0}
    assert pc.matches(plan, {**tr, "entry_ts": t0 + 40 * H}, cfg)
    assert not pc.matches(plan, {**tr, "entry_ts": t0 - 2 * H}, cfg)  # before the plan
    assert not pc.matches(plan, {**tr, "entry_ts": t0 + 49 * H}, cfg)
    entry = {**plan, "kind": "entry"}
    assert pc.matches(entry, {**tr, "entry_ts": t0 - 2 * H}, cfg)  # entries: +/- window
    assert not pc.matches(entry, {**tr, "entry_ts": t0 + 40 * H}, cfg)


def test_match_rate_counts_entries_only(tmp_path: Path) -> None:
    st = Store(tmp_path / "p.sqlite")
    pc.add_call(st, T0, "BTC", "short", (1, 2))
    pc.add_call(st, T0 + H, "BTC", "short", (1, 2), kind="plan")
    st.db.execute("INSERT INTO versions (variant, version, key, spec, paper_start, run_start, "
                  "anchor, created_ts, active) VALUES ('a','v','k','{}',0,0,0,0,1)")  # fmt: skip
    st.db.commit()
    cmp = pc.compare(st, CFG0)
    assert cmp.rates["a"]["total"] == 1 and [c["kind"] for c in cmp.calls] == ["entry", "plan"]


# --------------------------------------------------------------------------- CVD methods


def test_tv_direction_rule() -> None:
    o = np.array([10.0, 11, 11, 11, 12, 12])
    c = np.array([11.0, 11, 10, 10, 12, 13])
    # up; doji above prev close? 11 == 11 -> carry +1; down; doji == prev -> carry -1;
    # doji 12 vs prev close 10 -> +1; up
    assert cvdsrc.tv_direction(o, c).tolist() == [1, 1, -1, -1, 1, 1]
    sub = pl.DataFrame({"ts": [0, 1000, 60_000], "open": [1.0, 2, 3], "close": [2.0, 1, 4],
                        "volume": [5.0, 2, 7]})  # fmt: skip
    want = [{"minute_ts": 0, "delta": 3.0}, {"minute_ts": 60_000, "delta": 7.0}]
    assert cvdsrc.tv_minutes(sub, 1000).to_dicts() == want


def _ser(deltas: dict[int, float]) -> pl.DataFrame:
    return pl.DataFrame({"minute_ts": list(deltas), "delta": list(deltas.values())},
                        schema={"minute_ts": pl.Int64, "delta": pl.Float64})  # fmt: skip


def test_cvd_checks_divergence_red_and_no_lookahead() -> None:
    a = T0
    sw, ex, t = a + 10 * MIN, a + 20 * MIN, a + 24 * MIN
    base = {a + k * MIN: 1.0 for k in range(40)}
    base.update({a + k * MIN: -0.5 for k in range(11, 21)})  # leg (after swing .. sweep): -5
    base.update({a + k * MIN: -2.0 for k in range(21, 40)})  # falling after the sweep
    ck = cvdsrc.checks({("binance_perp", "aggressor"): _ser(base)}, a, sw, ex, t, -1)
    v = ck["binance_perp|aggressor"]
    assert v["leg_delta"] == -5.0 and v["divergence"] is True
    assert v["after_minutes"] == 3 and v["after_delta"] == -6.0 and v["red"] is True
    assert v["cvd_swing"] == 11.0 and v["cvd_sweep"] == 6.0
    later = {**base, **{a + k * MIN: 99.0 for k in range(24, 40)}}  # minutes >= t changed
    assert cvdsrc.checks({("binance_perp", "aggressor"): _ser(later)}, a, sw, ex, t, -1) == ck
    gap = {k: x for k, x in base.items() if k != a + 15 * MIN}  # a missing minute: unknown
    g = cvdsrc.checks({("x", "aggressor"): _ser(gap)}, a, sw, ex, t, -1)["x|aggressor"]
    assert g["divergence"] is None and g["cvd_sweep"] is None
    long_ = cvdsrc.checks({("x", "tv"): _ser(base)}, a, sw, ex, t, 1)["x|tv"]
    assert long_["divergence"] is False and long_["red"] is False


def test_his_reading_and_agreement() -> None:
    st = cvdsrc.stated("SFP nad VAH, CVD czerwone, TS 15m")
    assert st["red"] is True and st["divergence"] is None
    st2 = cvdsrc.stated("POI w VAH, CVD bearish div 1m, TS 1m")
    assert st2["divergence"] is True and st2["red"] is None
    assert cvdsrc.stated("sweep lokalnego high")["text"] is None
    assert cvdsrc.agrees({"divergence": True, "red": False}, st2) is True
    assert cvdsrc.agrees({"divergence": None, "red": True}, st2) is None
    assert cvdsrc.agrees({"divergence": True, "red": False}, st) is False
    assert cvdsrc.agrees({"divergence": True}, cvdsrc.stated("")) is None


def test_combined_perp_uses_only_minutes_all_three_venues_hold(tmp_path: Path) -> None:
    ts = [T0 + k * MIN for k in range(5)]
    perp = pl.DataFrame({"minute_ts": ts, "open": [1.0] * 5, "close": [2.0] * 5,
                         "volume": [10.0] * 5, "taker_buy_volume": [6.0] * 5})  # fmt: skip
    for s, mins in (("bybit_perp", ts), ("okx_perp", ts[:3])):
        xstore.write_minutes(tmp_path / "xflow", s, pl.DataFrame(
            {"minute_ts": mins, "buy": [3.0] * len(mins), "sell": [1.0] * len(mins),
             "trades": [1] * len(mins), "src": ["live"] * len(mins)}))  # fmt: skip
    ser, meta = cvdsrc.series(tmp_path, "BTCUSDT", T0, T0 + 5 * MIN, perp)
    ps = ser[("perp_sum", "aggressor")]
    assert ps["minute_ts"].to_list() == ts[:3] and ps["delta"].to_list() == [6.0] * 3
    assert ser[("bybit_perp", "tv")]["delta"].to_list() == [4.0] * 5  # Binance perp candle up
    assert meta["spot_tv_subbar"] == "1m"


def test_sweep_order_counts_pushes_beyond_the_level() -> None:
    ts = T0 + np.arange(80) * MIN
    hi = np.full(80, 99.0)
    lo = hi - 1
    hi[[20, 21, 45, 46, 47]] = 101.0  # two pushes beyond 100: 20-21 and 45-47
    r = cvdsrc.sweep_order(ts, hi, lo, 100.0, -1, int(ts[46]), int(ts[60]))
    assert r["ordinal"] == 2 and r["minutes_between"] == 25
    r1 = cvdsrc.sweep_order(ts, hi, lo, 100.0, -1, int(ts[21]), int(ts[30]))
    assert r1["ordinal"] == 1 and r1["previous"] is None


class FakeRest:
    def __init__(self) -> None:
        self.calls = 0

    def get(self, path: str, q: dict[str, Any]) -> list[list[Any]]:
        self.calls += 1
        s, e = int(q["startTime"]), int(q["endTime"])
        n = min(int(q["limit"]), (e - s) // 1000 + 1)
        return [[s + k * 1000, "1", "2", "0.5", "2", "0.1", 0, "0", 1, "0.05", "0", "0"]
                for k in range(n)]  # fmt: skip


def test_spot_1s_pages_caches_ended_hours(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(cvdsrc, "S1_PACE_S", 0.0)
    r = FakeRest()
    a = T0
    df = cvdsrc.spot_1s(tmp_path, "BTCUSDT", a, a + 2 * H, r, now_ms=a + 10 * DAY)
    assert df is not None and df.height == 7200 and r.calls == 8  # 3600 s / 1000 per page
    assert cvdsrc.spot_1s(tmp_path, "BTCUSDT", a, a + 2 * H, None) is not None  # from cache
    assert cvdsrc.spot_1s(tmp_path, "BTCUSDT", a, a + 3 * H, None) is None  # hour 3 missing


# --------------------------------------------------------------------------- overlap / plans


def test_union_and_plan_outcome() -> None:
    assert ov._union([(0, 2), (1, 3), (5, 6)]) == 4
    m = _klines(3, seed=3)
    p = an.m8.prepare(m, T0, T0 + 3 * DAY, CFG0, "BTCUSDT").path  # type: ignore[attr-defined]
    t = T0 + DAY
    i = int(np.searchsorted(p.ts, t + 5 * H))
    px = float(p.high[i])
    plan = {"symbol": "BTCUSDT", "side": "short", "ts_utc": t, "zone_low": px - 5,
            "zone_high": px + 5, "kind": "plan"}  # fmt: skip
    tr = [{"id": 9, "variant": "c", "symbol": "BTCUSDT", "direction": -1, "entry_ts": t + 6 * H,
           "entry": px, "extreme": None, "atr1h": 50.0, "status": "closed",
           "net_r": 1.0}]  # fmt: skip
    o = ov.plan_outcome(plan, p, t, 50.0, tr, CFG0)
    assert o["reached"] and o["hours_to_reach"] <= 5 and o["mfe_atr"] >= 0 <= o["mae_atr"]
    assert list(o["variants"]) == ["c"]
    far = {**plan, "zone_low": px * 3, "zone_high": px * 3 + 1}
    assert ov.plan_outcome(far, p, t, 50.0, [], CFG0)["reached"] is False


def test_plan_card_overlap_uses_only_candles_before_it(tmp_path: Path) -> None:
    cfg = _relaxed()
    m = _with_taker(_klines(26, seed=13), 4)
    t = T0 + 24 * DAY + 11 * H + 10 * MIN
    px = float(m.filter(pl.col("minute_ts") == t - MIN)["close"][0])
    c = {"id": 3, "symbol": "BTCUSDT", "side": "short", "ts_utc": t, "zone_low": px + 100,
         "zone_high": px + 250, "entry": None, "sl": None, "tp": None, "note": "plan",
         "kind": "plan"}  # fmt: skip
    a = an.card(c, m, cfg, tmp_path, [])
    later = m.with_columns(
        *(pl.when(pl.col("minute_ts") >= t).then(pl.col(k) * f).otherwise(pl.col(k)).alias(k)
          for k, f in (("high", 1.02), ("low", 0.97), ("close", 1.01)))
    )  # fmt: skip
    b = an.card(c, later, cfg, tmp_path, [])
    assert a["overlap"] == b["overlap"] and a["kind"] == "plan" and a["risk"] == {}
    assert a["plan_after"] is not None and a["outcome_after"] is None
    o = a["overlap"]
    assert set(o["by_type"]) == set(ov.TYPES) and o["badge"]
    assert all(0 <= it["overlap"] <= 1 for it in o["items"])
    assert all(it["dist_atr"] is None or it["dist_atr"] <= ov.NEAR_ATR for it in o["items"])
    md = an.summary_md([a])
    assert "### Plans: did price come to his zone" in md
