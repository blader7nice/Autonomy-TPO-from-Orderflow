"""Multi-exchange taker flow (D-061): side mapping per exchange, dedup, gaps, minute
aggregation without lookahead, archive parsing, store merge. No network."""

from __future__ import annotations

import datetime as dt
import io
import json
from pathlib import Path

import polars as pl
import pytest

from flowlevels.xflow import backfill, store
from flowlevels.xflow.agg import MinuteAgg
from flowlevels.xflow.sources import Bitfinex, Bybit, Coinbase, Okx, Parsed, Trade

MIN = 60_000
T0 = int(dt.datetime(2026, 12, 1, 14, tzinfo=dt.UTC).timestamp() * 1000)


def _iso(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def test_coinbase_side_is_the_maker_side() -> None:
    cb = Coinbase("BTC-USD")
    msg = {"type": "match", "trade_id": 10, "side": "sell", "size": "0.5", "price": "1",
           "time": _iso(T0 + 1500)}  # fmt: skip
    p = cb.parse(json.dumps(msg))
    assert p.trades == [Trade(T0 + 1500, True, 0.5)]  # maker sold => taker BOUGHT
    p = cb.parse(json.dumps({**msg, "trade_id": 11, "side": "buy", "size": "0.25"}))
    assert p.trades == [Trade(T0 + 1500, False, 0.25)] and not p.gap
    assert cb.parse(json.dumps({**msg, "trade_id": 13})).gap  # id 12 missed
    hb = {"type": "heartbeat", "last_trade_id": 20, "time": _iso(T0 + 3000)}
    assert cb.parse(json.dumps(hb)).gap  # the heartbeat knows trades we never received
    assert cb.parse(json.dumps({**hb, "time": _iso(T0 + 4000)})).seen_ts == T0 + 4000


def test_bybit_okx_bitfinex_taker_side_and_units() -> None:
    data = [{"T": T0 + 5, "S": "Buy", "v": "0.01"}, {"T": T0 + 7, "S": "Sell", "v": "0.2"}]
    by = Bybit("BTCUSDT").parse(
        json.dumps({"topic": "publicTrade.BTCUSDT", "ts": T0 + 9, "data": data})
    )
    assert (
        by.trades == [Trade(T0 + 5, True, 0.01), Trade(T0 + 7, False, 0.2)] and by.seen_ts == T0 + 9
    )
    okx = Okx("BTC-USDT-SWAP", 0.01)
    push = {"arg": {"channel": "trades"}, "data": [
        {"tradeId": "100", "ts": str(T0), "side": "sell", "sz": "25", "count": "1"}]}  # fmt: skip
    assert okx.parse(json.dumps(push)).trades == [Trade(T0, False, 0.25)]  # contracts x 0.01 BTC
    nxt = {"arg": {"channel": "trades"}, "data": [
        {"tradeId": "103", "ts": str(T0 + 1), "side": "buy", "sz": "1", "count": "3"}]}  # fmt: skip
    p = okx.parse(json.dumps(nxt))
    assert p.trades == [Trade(T0 + 1, True, 0.01)] and not p.gap  # 101..103 aggregated
    assert okx.parse(json.dumps(nxt)).trades == []  # repeated push: counted once
    nxt["data"][0].update(tradeId="110", count="2")
    assert okx.parse(json.dumps(nxt)).gap  # 104..108 missing
    bf = Bitfinex("tBTCUSD")
    bf.parse(json.dumps({"event": "subscribed", "channel": "trades", "chanId": 7}))
    assert bf.parse(json.dumps([7, [[1, T0 - 5, 0.3, 1.0]]])).trades == []  # snapshot: before us
    te = bf.parse(json.dumps([7, "te", [2, T0, -0.4, 1.0]]))
    assert te.trades == [Trade(T0, False, 0.4)]  # negative amount = taker sell
    assert bf.parse(json.dumps([7, "tu", [2, T0, -0.4, 1.0]])).trades == []  # same trade
    assert bf.parse(json.dumps([7, "tu", [3, T0 + 1, 0.1, 1.0]])).trades == [
        Trade(T0 + 1, True, 0.1)
    ]
    assert bf.parse(json.dumps([7, "hb"])).trades == []
    assert bf.parse(json.dumps({"event": "info", "code": 20051})).gap


def _p(ts: int, *trades: tuple[int, bool, float]) -> Parsed:
    return Parsed([Trade(t, b, q) for t, b, q in trades], ts)


def test_minute_rows_only_when_complete_no_lookahead() -> None:
    a = MinuteAgg(grace_ms=2000)
    a.feed(_p(T0 + 30_000, (T0 + 30_000, True, 9.0)))  # mid-minute connect: minute T0 partial
    a.feed(_p(T0 + MIN + 1, (T0 + MIN + 1, True, 1.0), (T0 + MIN + 2, False, 0.5)))
    a.feed(_p(T0 + 2 * MIN + 1000))  # 1 s after the minute's end: grace not over yet
    assert a.take() == []
    a.feed(_p(T0 + 2 * MIN + 2000))  # grace over: minute T0 + 1 min is final
    assert a.take() == [(T0 + MIN, 1.0, 0.5, 2)]
    a.feed(_p(T0 + 2 * MIN + 2500, (T0 + MIN + 59_000, True, 3.0)))  # late for a closed minute
    assert a.late == 1
    a.feed(_p(T0 + 5 * MIN + 2000))  # quiet minutes inside a session are zeros
    assert a.take() == [(T0 + 2 * MIN, 0.0, 0.0, 0), (T0 + 3 * MIN, 0.0, 0.0, 0),
                        (T0 + 4 * MIN, 0.0, 0.0, 0)]  # fmt: skip
    a.feed(_p(T0 + 5 * MIN + 10_000, (T0 + 5 * MIN + 10_000, False, 2.0)))
    a.break_session()  # disconnect: minute 5 is lost, never emitted partially
    a.feed(_p(T0 + 7 * MIN + 30_000, (T0 + 7 * MIN + 30_000, True, 1.0)))
    a.feed(_p(T0 + 9 * MIN + 2000, (T0 + 8 * MIN + 1, True, 4.0)))
    assert a.take() == [(T0 + 8 * MIN, 4.0, 0.0, 1)]  # minutes 5..7: a gap, not zeros


def test_archive_parsing_bybit_utc_day_okx_utc8_day_in_contracts() -> None:
    day = dt.date(2026, 11, 29)
    d0 = int(dt.datetime(2026, 11, 29, tzinfo=dt.UTC).timestamp() * 1000)
    csv = ("timestamp,symbol,side,size,price\n" + f"{(d0 + 1500) / 1000},BTCUSDT,Buy,0.5,1\n"
           + f"{(d0 + 61_000) / 1000},BTCUSDT,Sell,0.25,1\n").encode()  # fmt: skip
    r = backfill.bybit_day(io.BytesIO(csv), day)
    assert r.height == 1440 and r["src"].unique().to_list() == ["archive"]
    assert r.row(0)[:4] == (d0, 0.5, 0.0, 1) and r.row(1)[:4] == (d0 + MIN, 0.0, 0.25, 1)
    t_open = d0 - 8 * 3_600_000  # 2026-11-28 16:00 UTC
    okx = ("instrument_name,trade_id,side,price,size,created_time,source\n"
           f"BTC-USDT-SWAP,1,buy,1,250,{t_open - 1},0\n"  # previous file's day: excluded
           f"BTC-USDT-SWAP,2,sell,1,30,{t_open},0\n").encode()  # fmt: skip
    o = backfill.okx_day(io.BytesIO(okx), day, 0.01)
    assert o["minute_ts"][0] == t_open and o.height == 1440
    assert o.row(0)[:4] == (t_open, 0.0, pytest.approx(0.3), 1)  # 30 contracts = 0.3 BTC


def test_store_merge_new_rows_win(tmp_path: Path) -> None:
    rows = pl.DataFrame({"minute_ts": [T0, T0 + MIN], "buy": [1.0, 2.0], "sell": [0.5, 0.5],
                         "trades": [3, 4], "src": ["live", "live"]})  # fmt: skip
    store.write_minutes(tmp_path, "okx_perp", rows)
    arch = rows.head(1).with_columns(pl.lit(9.0).alias("buy"), pl.lit("archive").alias("src"))
    store.write_minutes(tmp_path, "okx_perp", arch)
    got = store.load_minutes(tmp_path, "okx_perp", T0, T0 + 2 * MIN)
    assert got["buy"].to_list() == [9.0, 2.0] and got["src"].to_list() == ["archive", "live"]
    assert not list((tmp_path / "okx_perp").glob(".*tmp"))


# ------------------------------------------------------------------ CVD coverage, views, shadow

DAY = 86_400_000
D0 = T0 // DAY * DAY  # 2026-12-01 00:00


def _delta_frame(ts: list[int], buy: float = 2.0, vol: float = 3.0) -> pl.DataFrame:
    return pl.DataFrame(
        {"minute_ts": ts, "volume": [vol] * len(ts), "taker_buy_volume": [buy] * len(ts)}
    )


def test_value_cov_shows_partial_windows_exact_when_complete() -> None:
    from flowlevels.shadow import cvd

    full = [D0 + k * MIN for k in range(120)]
    dl = cvd.Delta(_delta_frame([t for t in full if not D0 + 10 * MIN <= t < D0 + 13 * MIN]))
    v, c = cvd.value_cov(dl, D0 + 60 * MIN, "day")
    assert v == pytest.approx(57.0) and c == pytest.approx(57 / 60)  # 3 of 60 minutes missing
    assert cvd.value_at(dl, D0 + 60 * MIN, "day", 0.98) is None  # the old cut hid it
    v, c = cvd.value_cov(dl, D0 + 9 * MIN, "day")
    assert v == pytest.approx(9.0) and c == 1.0  # complete window: exact
    vals, covs = cvd.series_cov(dl, [D0, D0 + 30 * MIN], "day")
    assert vals[0] == 0.0 and covs[0] == 1.0  # a day starts at exactly 0
    assert cvd.classify(0.2, 0.01, 0.1, 2.0, ("Coinbase", "perp")) == "Coinbase prowadzi"


def test_perp_all_only_minutes_all_three_venues_hold(tmp_path: Path) -> None:
    from flowlevels.xflow import view as xview

    ts = [T0 + k * MIN for k in range(5)]
    for src, drop in (("bybit_perp", None), ("okx_perp", T0 + 2 * MIN)):
        rows = pl.DataFrame({"minute_ts": [t for t in ts if t != drop], "buy": 1.0, "sell": 0.5,
                             "trades": 1, "src": "live"})  # fmt: skip
        store.write_minutes(tmp_path, src, rows)
    f = xview.frames(tmp_path, T0, T0 + 5 * MIN, _delta_frame(ts))
    assert f["perp_all"]["minute_ts"].to_list() == [t for t in ts if t != T0 + 2 * MIN]
    assert f["perp_all"]["volume"][0] == pytest.approx(3.0 + 1.5 + 1.5)
    assert f["perp_all"]["taker_buy_volume"][0] == pytest.approx(2.0 + 1.0 + 1.0)
    assert f["coinbase_spot"].height == 0  # no Coinbase data: an empty line, not zeros


def test_margin_change_uses_samples_strictly_before_each_point(tmp_path: Path) -> None:
    from flowlevels.xflow import view as xview

    g = 5 * MIN
    ts = [D0 - g + k * g for k in range(30)]
    lo, sh = [100.0 + k for k in range(30)], [50.0 - k for k in range(30)]
    store.write_margin(tmp_path, pl.DataFrame({"ts": ts, "long": lo, "short": sh}))
    m = xview.margin(tmp_path, [D0, D0 + 30 * MIN], "day")
    # at D0 + 30 min the newest sample strictly before is D0 + 25 min (k = 6);
    # at the day start D0 it is D0 - 5 min (k = 0)
    assert m["long"] == [0.0, 6.0] and m["short"] == [0.0, -6.0]


def test_shadow_xflow_columns_windows_and_no_lookahead() -> None:
    from flowlevels.shadow import cvd
    from flowlevels.shadow.log import _xflow

    w = 60 * MIN
    t = D0 + 2 * w
    ts = [D0 + k * MIN for k in range(4 * 60)]
    cb = cvd.Delta(_delta_frame(ts, buy=2.0, vol=3.0))  # +1 per minute
    marg = pl.DataFrame({"ts": [D0 + k * 5 * MIN for k in range(48)],
                         "long": [float(k) for k in range(48)], "short": [0.0] * 48})  # fmt: skip
    x = _xflow({"deltas": {"coinbase_spot": cb}, "margin": marg}, t, w)
    assert x["cb_delta_pre"] == pytest.approx(60.0) and x["cb_delta_post"] == pytest.approx(60.0)
    assert x["bfx_delta_pre"] is None  # no Bitfinex data
    # newest samples strictly before t - w, t, t + w: k = 11, 23, 35
    assert x["bfx_long_chg_pre"] == 12.0 and x["bfx_long_chg_post"] == 12.0
    cut = cvd.Delta(_delta_frame([q for q in ts if q < t + 30 * MIN]))
    y = _xflow({"deltas": {"coinbase_spot": cut}, "margin": None}, t, w)
    assert y["cb_delta_post"] is None and y["cb_delta_pre"] == pytest.approx(60.0)  # never partial
    early = marg.filter(pl.col("ts") < t + 30 * MIN)  # margin samples only half-way into post
    z = _xflow({"deltas": {}, "margin": early}, t, w)
    assert z["bfx_long_chg_pre"] == 12.0 and z["bfx_long_chg_post"] is None


def test_shadow_db_adds_xflow_columns_to_an_existing_log(tmp_path: Path) -> None:
    import sqlite3

    from flowlevels.shadow.log import XFLOW, ShadowDb

    p = tmp_path / "shadow.sqlite"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE htf_zone_touches (id INTEGER PRIMARY KEY, symbol TEXT)")
    con.execute("CREATE TABLE htf_swing_events (id INTEGER PRIMARY KEY, symbol TEXT)")
    con.execute("INSERT INTO htf_zone_touches(symbol) VALUES('BTCUSDT')")
    con.commit()
    con.close()
    db = ShadowDb(p)
    for table in ("htf_zone_touches", "htf_swing_events"):
        cols = {r["name"] for r in db.rows(f"PRAGMA table_info({table})")}
        assert set(XFLOW) <= cols
    assert db.rows("SELECT symbol FROM htf_zone_touches") == [{"symbol": "BTCUSDT"}]  # kept
    db.close()
