"""D-075: volume bubbles (Binance + Bybit perp aggressor volume per bar x price bucket) and the
HTF candle strip / CRT marks of the chart overlays."""

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from flowlevels.config import BubblesConfig
from flowlevels.shadow import bubbles as bb
from flowlevels.web import overlays as ov

MIN, DAY = 60_000, 86_400_000
D0 = 1_796_256_000_000 // DAY * DAY  # a UTC midnight


def _trades(rows: list[tuple[int, float, float, bool]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema={"ts_ms": pl.Int64, "price": pl.Float64, "qty": pl.Float64,
                                      "buy": pl.Boolean}, orient="row")  # fmt: skip


def test_cells_bucket_and_side() -> None:
    c = bb.cells(_trades([(D0 + 5, 100.0, 1.0, True), (D0 + 9, 124.9, 2.0, False),
                          (D0 + 10, 125.0, 4.0, True), (D0 + MIN, 100.0, 8.0, True)]), 25, "bybit",
                 "archive")  # fmt: skip
    got = {(r["minute_ts"], r["bucket"]): (r["buy"], r["sell"]) for r in c.iter_rows(named=True)}
    assert got == {(D0, 4): (1.0, 2.0), (D0, 5): (4.0, 0.0), (D0 + MIN, 4): (8.0, 0.0)}
    assert set(c["venue"]) == {"bybit"} and bb.bucket_index(0.3, 0.1) == 3  # float edge


def test_write_archive_replaces_live_never_overwrites(tmp_path: Path) -> None:
    def one(buy: float, venue: str, src: str, m: int = D0) -> pl.DataFrame:
        return bb.cells(_trades([(m, 100.0, buy, True)]), 25, venue, src)

    assert bb.write(tmp_path, "X", one(1, "binance", "live")) == 1
    assert bb.write(tmp_path, "X", one(5, "binance", "live")) == 0  # live never overwrites
    bb.write(tmp_path, "X", one(2, "bybit", "live"))
    bb.write(tmp_path, "X", one(3, "binance", "archive"))  # replaces binance of that day
    bb.write(tmp_path, "X", one(9, "binance", "live", D0 + MIN))  # archived venue-day: dropped
    c = bb.load(tmp_path, "X", D0, D0 + DAY)
    got = {(r["venue"], r["src"], r["minute_ts"]): r["buy"] for r in c.iter_rows(named=True)}
    assert got == {("binance", "archive", D0): 3.0, ("bybit", "live", D0): 2.0}


def test_live_cells_drop_partial_minutes() -> None:
    """The first minute after a (re)connect is partial and the minute open at a disconnect is
    incomplete: neither is written; a closed minute waits for grace on the venue's own clock."""
    c = bb.Cells({"BTCUSDT": 25.0}, grace_ms=2000)
    feed = lambda ts, q: c.feed("bybit", "BTCUSDT", ts, True, 100.0, q)  # noqa: E731
    feed(D0 + 30_000, 1)  # partial first minute
    feed(D0 + MIN + 1, 2)
    feed(D0 + 2 * MIN + 1000, 3)  # minute 1 closed but within grace
    assert c.take() == {}
    feed(D0 + 2 * MIN + 2500, 3)
    out = c.take()
    assert out["BTCUSDT"]["minute_ts"].to_list() == [D0 + MIN]
    assert out["BTCUSDT"]["buy"].to_list() == [2.0]
    feed(D0 + MIN + 5, 7)  # late trade of a written minute
    assert c.stats["late"] == 1
    c.break_session("bybit")  # minute 2 incomplete
    feed(D0 + 3 * MIN + 1, 1)  # partial again
    feed(D0 + 4 * MIN + 1, 1)
    feed(D0 + 5 * MIN + 3000, 1)
    assert c.take()["BTCUSDT"]["minute_ts"].to_list() == [D0 + 4 * MIN]
    assert c.take(final=True) == {}  # still-open minute at shutdown: dropped


def test_parse_bybit() -> None:
    msg = {"topic": "publicTrade.BTCUSDT", "type": "snapshot", "ts": 1, "data": [
        {"T": 1796256000123, "s": "BTCUSDT", "S": "Sell", "v": "0.5", "p": "54000.1", "i": "x"},
        {"T": 1796256000124, "s": "BTCUSDT", "S": "Buy", "v": "1", "p": "54000.2", "i": "y"},
    ]}  # fmt: skip
    assert bb.parse_bybit(json.dumps(msg)) == [
        ("BTCUSDT", 1796256000123, False, 54000.1, 0.5),
        ("BTCUSDT", 1796256000124, True, 54000.2, 1.0),
    ]
    assert bb.parse_bybit('{"op":"pong","success":true}') == []
    with pytest.raises(RuntimeError):
        bb.parse_bybit('{"op":"subscribe","success":false,"ret_msg":"bad"}')


def test_bar_cells_and_threshold_without_lookahead(tmp_path: Path) -> None:
    bc = BubblesConfig(quantile=0.6, window_days=3, min_window_days=2)
    rows = []
    for d in range(4):  # days D0-3d .. D0: one cell per minute in the first 10 minutes
        for i in range(10):
            rows.append((D0 + (d - 3) * DAY + i * MIN, 100.0, float(i + 1), i % 2 == 0))
    bb.write(tmp_path, "X", bb.cells(_trades(rows), 25, "binance", "archive"))
    bb.write(tmp_path, "X", bb.cells(_trades([(D0 + 3 * MIN, 100.0, 50.0, False)]), 25, "bybit",
                                     "archive"))  # fmt: skip
    t5 = bb.bar_cells(bb.load(tmp_path, "X", D0, D0 + DAY), 5 * MIN)
    r = t5.row(0, named=True)
    assert (r["t"], r["size"], r["binance"], r["bybit"], r["venues"]) == (D0, 65.0, 15.0, 50.0, 2)
    thr = bb.thresholds(tmp_path, bc, "X", MIN, [D0 - 2 * DAY, D0 - DAY, D0])
    assert thr[D0 - 2 * DAY] is None  # one day of history < min_window_days
    assert thr[D0] == pytest.approx(6.4) and thr[D0 - DAY] == pytest.approx(6.4)  # D0's 50: unused
    got, meta = bb.bubbles(tmp_path, bc, "X", MIN, D0, D0 + DAY)
    assert 50 + 4 in got["size"].to_list() and min(got["size"]) >= 6.4
    assert meta["cov"]["bybit"] == [(D0 + 3 * MIN) // 1000] * 2


def test_htf_sets_and_week_open() -> None:
    mon = int(dt.datetime(2026, 11, 30, tzinfo=dt.UTC).timestamp() * 1000)
    assert dt.datetime.fromtimestamp(mon / 1000, dt.UTC).weekday() == 0
    assert ov.htf_open(mon + 3 * DAY + 5, "1w") == mon
    assert ov.htf_open(mon - 1, "1w") == mon - 7 * DAY
    n = 3 * 24 * 60
    t = [D0 - n * MIN + i * MIN for i in range(n)]
    df = pl.DataFrame({"minute_ts": t, "open": [float(i) for i in range(n)],
                       "high": [i + 1.0 for i in range(n)], "low": [i - 1.0 for i in range(n)],
                       "close": [i + 0.5 for i in range(n)]})  # fmt: skip
    end = D0 - 90 * MIN  # forming 4H candle: 20:00 - 22:30
    s = {x["label"]: x for x in ov.htf_sets(df, "30m", end)}
    assert list(s) == ["4H", "D"] and len(s["4H"]["candles"]) == ov.HTF_N
    last = s["4H"]["candles"][-1]
    assert last[0] * 1000 == D0 - 4 * 3_600_000 and last[4] == n - 90 - 1 + 0.5  # no lookahead
    assert [x["label"] for x in ov.htf_sets(df, "1m", end)] == ["15m", "4H"]
    assert [x["label"] for x in ov.htf_sets(df, "4h", end)] == ["D", "W"]


def test_crt_mark_on_sweep_and_close_back_inside() -> None:
    """5m chart, CRT against 4H. Previous 4H candle 100..110; in the next one bars trade to 115
    and close outside (no mark), then a bar closes back inside: one CRT ▼ there, no second
    one in the same 4H candle after a later sweep."""
    h4 = 4 * 3_600_000
    a = D0 - 2 * h4
    rows = []
    for i in range(2 * 240):
        t = a + i * MIN
        hi, lo, c = 110.0, 100.0, 105.0
        if i >= 240 + 60 and i < 240 + 90:  # bar 2 of the 2nd 4H: sweeps, closes outside
            hi, c = 115.0, 114.0
        if i >= 240 + 120 and i < 240 + 150:  # bar 4: sweeps, closes inside
            hi, c = 112.0, 108.0
        rows.append((t, 105.0, hi, lo, c, 1.0))
    df = pl.DataFrame(rows, schema=["minute_ts", "open", "high", "low", "close", "volume"],
                      orient="row")  # fmt: skip
    m = ov.crt_marks(df, "5m", 5 * MIN, a + h4, D0)
    assert [(x["t"] * 1000 - a - h4, x["dir"], x["level"]) for x in m] == [(90 * MIN, -1, 110.0)]
