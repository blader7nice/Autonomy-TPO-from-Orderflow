"""HTF zones, swing take-outs, spot/perp delta and the shadow log (D-058)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from flowlevels.config import load_config
from flowlevels.paper.variants import rules_hash
from flowlevels.shadow import cvd, htf, spot
from flowlevels.shadow.log import ZONE_KEY, ShadowDb, compute

MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000
H4 = 4 * HOUR
T0 = int(dt.datetime(2026, 10, 5, tzinfo=dt.UTC).timestamp() * 1000)  # Monday, after log_start
CFG = load_config(Path(__file__).resolve().parents[1] / "configs" / "default.yaml")


def minutes(bars: list[tuple[float, float, float, float]], t0: int = T0) -> pl.DataFrame:
    """4H bars (o, h, l, c) -> 1m candles: the first minute carries the bar's range, the other
    239 minutes are flat at the close."""
    rows = []
    for k, (o, h, lo, c) in enumerate(bars):
        b = t0 + k * H4
        rows.append((b, o, h, lo, c, 10.0, 6.0))
        rows += [(b + i * MIN, c, c, c, c, 10.0, 5.0) for i in range(1, 240)]
    return pl.DataFrame(rows, schema=["minute_ts", "open", "high", "low", "close", "volume",
                                      "taker_buy_volume"], orient="row")  # fmt: skip


FLAT = (100.0, 100.0, 100.0, 100.0)
BASE = (100.0, 101.5, 99.0, 101.0)  # demand base: near = 101 (top of body), far = 99 (low)
IMPULSE = (101.0, 110.0, 100.5, 110.0)
AFTER = (110.0, 112.0, 105.0, 111.0)  # low 105 > base high 101.5: FVG
HOLD = (111.0, 112.0, 103.0, 111.0)  # stays above the near edge


def demand_case(n_hold: int, touch: bool) -> pl.DataFrame:
    bars = [FLAT, FLAT, BASE, IMPULSE, AFTER] + [HOLD] * n_hold
    if touch:
        bars.append((111.0, 111.0, 100.8, 104.0))
    return minutes(bars)


# --------------------------------------------------------------------------- HTF zones


def test_htf_zone_has_no_expiry_and_ends_at_first_touch() -> None:
    created = T0 + 5 * H4  # close of bar i+1 (index 4)
    m = demand_case(n_hold=80, touch=False)  # 320 h after creation, > 168 h
    end = int(m["minute_ts"][-1]) + MIN
    zs = htf.zones(m, ["4h"], T0, end)
    z = next(z for z in zs if z.direction > 0)
    assert (z.near, z.far, z.created, z.touch) == (101.0, 99.0, created, None)
    assert z.as_dict()["status"] == "fresh"
    m2 = demand_case(n_hold=80, touch=True)
    z2 = next(z for z in htf.zones(m2, ["4h"], T0, end + H4) if z.direction > 0)
    assert z2.touch == T0 + 85 * H4  # first minute of the touching bar (low 100.8 <= 101)
    assert z2.as_dict()["status"] == "mitigated"


def test_htf_zone_needs_closed_bars_and_ignores_later_data() -> None:
    m = demand_case(n_hold=3, touch=True)
    created = T0 + 5 * H4
    # before the close of bar i+1 the zone does not exist yet
    assert not [z for z in htf.zones(m, ["4h"], T0, created) if z.direction > 0]  # [since, end)
    assert [z for z in htf.zones(m, ["4h"], T0, created + MIN) if z.direction > 0]
    # as of t, the result does not depend on candles at or after t (no lookahead)
    for t in (created + HOUR, T0 + 8 * H4, T0 + 8 * H4 + 1 * MIN):
        full = [z.as_dict() for z in htf.zones(m, ["4h"], T0, t)]
        cut = [z.as_dict() for z in htf.zones(m.filter(pl.col("minute_ts") < t), ["4h"], T0, t)]
        assert full == cut
    # touch at T0 + 8 * H4: unknown one minute before, known from that minute's close on
    z = next(z for z in htf.zones(m, ["4h"], T0, T0 + 8 * H4) if z.direction > 0)
    assert z.touch is None
    z = next(z for z in htf.zones(m, ["4h"], T0, T0 + 8 * H4 + MIN) if z.direction > 0)
    assert z.touch == T0 + 8 * H4


def test_htf_zone_end_capped_at_candle_coverage() -> None:
    """A bar whose last minutes are not stored yet never makes a zone."""
    m = demand_case(n_hold=0, touch=False).filter(pl.col("minute_ts") < T0 + 5 * H4 - 10 * MIN)
    assert not [z for z in htf.zones(m, ["4h"], T0, T0 + 10 * DAY) if z.direction > 0]


def test_excursions_in_atr_and_incomplete_horizon() -> None:
    m = demand_case(n_hold=10, touch=True)
    mins = htf.Minutes(m)
    t = T0 + 15 * H4  # the touch bar: low 100.8 at its first minute, then flat at 104
    x = htf.excursions(mins, t, 101.0, 1, 2.0, [4, 12, 24])
    assert x["mfe_4h"] == pytest.approx((111.0 - 101.0) / 2.0)  # first minute's high is 111
    assert x["mae_4h"] == pytest.approx((101.0 - 100.8) / 2.0)
    assert x["mfe_12h"] is None and x["mae_24h"] is None  # candles end 4 h after t


# --------------------------------------------------------------------------- swings


def test_swing_take_out_sfp_and_breakout() -> None:
    hi = [(100, 101, 99, 100), (100, 102, 99, 100), (100, 105, 99, 100), (100, 102, 99, 100),
          (100, 101, 99, 100)]  # fmt: skip
    sfp = minutes([tuple(map(float, b)) for b in hi] + [(100.0, 105.5, 99.5, 104.0)])  # type: ignore[misc]
    brk = minutes([tuple(map(float, b)) for b in hi] + [(100.0, 105.5, 99.5, 106.0)])  # type: ignore[misc]
    end = T0 + 6 * H4
    (e,) = [x for x in htf.swing_events(sfp, 2, T0, end) if x.side == "high"]
    assert (e.level, e.confirmed, e.event_ts) == (105.0, T0 + 5 * H4, T0 + 5 * H4)
    assert (e.kind, e.direction, e.classify_ts) == ("sfp", -1, end)
    (b,) = [x for x in htf.swing_events(brk, 2, T0, end) if x.side == "high"]
    assert (b.kind, b.direction) == ("breakout", 1)
    # the 4H bar of the take-out is not closed yet: pending, no direction
    (p,) = [x for x in htf.swing_events(sfp, 2, T0, end - HOUR) if x.side == "high"]
    assert p.kind is None and p.direction is None
    # not confirmed before the close of bar j + n: no event from a take-out during bar j + 2
    early = minutes([tuple(map(float, b)) for b in hi[:4]] + [(100.0, 106.0, 99.0, 100.0)])  # type: ignore[misc]
    assert not [x for x in htf.swing_events(early, 2, T0, T0 + 5 * H4) if x.side == "high"]


# --------------------------------------------------------------------------- delta


def test_delta_definition_and_half_open_windows() -> None:
    df = pl.DataFrame({"minute_ts": [T0 + i * MIN for i in range(5)],
                       "volume": [10.0, 10.0, 10.0, 10.0, 100.0],
                       "taker_buy_volume": [6.0, 4.0, 10.0, 0.0, 100.0]})  # fmt: skip
    d = cvd.Delta(df)
    assert d.window(T0, T0 + 4 * MIN) == (2.0 - 2.0 + 10.0 - 10.0, 40.0, 4)
    assert d.complete(T0 + 4 * MIN - 4 * MIN, T0 + 4 * MIN) == (0.0, 40.0)  # excludes minute 4
    assert d.complete(T0 + 4 * MIN, T0 + 5 * MIN) == (100.0, 100.0)
    gap = cvd.Delta(df.filter(pl.col("minute_ts") != T0 + 2 * MIN))
    assert gap.complete(T0, T0 + 4 * MIN) is None
    no_taker = df.with_columns(pl.lit(None, pl.Float64).alias("taker_buy_volume"))
    assert cvd.Delta(no_taker).end is None


def test_cvd_series_day_reset_and_rolling_24h() -> None:
    n = 2 * 1440
    df = pl.DataFrame({"minute_ts": [T0 + i * MIN for i in range(n)], "volume": [1.0] * n,
                       "taker_buy_volume": [1.0] * n})  # +1 per minute  # fmt: skip
    d = cvd.Delta(df)  # data [T0, T0 + 2 days)
    q = 15 * MIN
    pts = [T0, T0 + HOUR, T0 + DAY - q, T0 + DAY, T0 + DAY + q, T0 + 2 * DAY, T0 + 2 * DAY + q]
    # CVD at time t = delta of [UTC day start, t): every day starts at exactly 0 at 00:00;
    # T0 + 2 days has no stored minute yet, the point after it is past the data
    assert cvd.series(d, pts, "day", 1.0) == [0.0, 60.0, 1425.0, 0.0, 15.0, None, None]
    assert cvd.day_totals(d, pts, 1.0) == [None, None, None, 1440.0, None, 1440.0, None]
    assert cvd.series(d, pts, "24h", 1.0) == [None, None, None, 1440.0, 1440.0, 1440.0, None]
    assert cvd.series(d, [T0 + HOUR], "24h", 0.04) == [60.0]  # 60 of 1440 minutes >= 4 %
    gap = cvd.Delta(df.filter(pl.col("minute_ts") != T0 + DAY + 5 * MIN))  # one missing minute
    assert cvd.series(gap, [T0 + DAY + q], "day", 1.0) == [None]
    assert cvd.series(gap, [T0 + DAY + q], "day", 0.9) == [14.0]


def test_cvd_payload_resets_both_series_at_midnight(tmp_path: Path) -> None:
    """Every plotted point equals the delta summed minute by minute over [00:00, t); spot and
    perp are both exactly 0 at 00:00 and the previous day's line ends with the day total."""
    from flowlevels.shadow.view import cvd_payload

    start, n = T0 - DAY, 3 * 1440
    i = pl.int_range(0, n, eager=True)
    sp = pl.DataFrame({"minute_ts": start + i * MIN, "volume": 5.0 + i % 3,
                       "taker_buy_volume": 1.0 + i % 4})  # fmt: skip
    pp = pl.DataFrame({"minute_ts": start + i * MIN, "volume": 20.0 + i % 5,
                       "taker_buy_volume": 12.0 - i % 7 + (i % 11) * 0.5})  # fmt: skip
    month = dt.datetime.fromtimestamp(start / 1000, dt.UTC).strftime("%Y-%m")
    for sub, df in (("spot_klines", sp), ("klines_taker", pp)):
        (tmp_path / sub / "BTCUSDT").mkdir(parents=True)
        df.write_parquet(tmp_path / sub / "BTCUSDT" / f"{month}.parquet")
    step = 15 * MIN
    times = [(T0 - 2 * HOUR + k * step) // 1000 for k in range(16)]  # 22:00 .. 01:45
    c = cvd_payload(CFG, tmp_path, "BTCUSDT", step, times, "day", None)

    def total(df: pl.DataFrame, t0: int, t1: int) -> float:
        w = df.filter((pl.col("minute_ts") >= t0) & (pl.col("minute_ts") < t1))
        return float((2 * w["taker_buy_volume"] - w["volume"]).sum())

    mid = times.index(T0 // 1000)
    for key, df in (("spot", sp), ("perp", pp)):
        assert c[key][mid] == 0.0
        for k, t in enumerate(times):  # [UTC day start, t)
            assert c[key][k] == pytest.approx(total(df, t * 1000 // DAY * DAY, t * 1000))
        eod = c[f"{key}_eod"]
        assert eod[mid] == pytest.approx(total(df, T0 - DAY, T0))  # the full previous day
        assert [x for k, x in enumerate(eod) if k != mid] == [None] * (len(times) - 1)
    now = c["perp_now"]  # live value: up to the end of the last bar (02:00)
    assert now["to"] == T0 + 2 * HOUR and now["value"] == pytest.approx(
        total(pp, T0, T0 + 2 * HOUR)
    )


@pytest.mark.parametrize(
    ("rs", "rp", "state"),
    [(0.1, -0.1, "rozbieżne"), (0.1, 0.02, "spot prowadzi"), (0.1, -0.02, "spot prowadzi"),
     (-0.01, -0.2, "perp prowadzi"), (0.1, 0.08, "zgodne"), (0.01, -0.02, "zgodne")],
)  # fmt: skip
def test_badge_states(rs: float, rp: float, state: str) -> None:
    assert cvd.classify(rs, rp, 0.05, 2.0) == state


def test_badge_uses_the_last_common_hour() -> None:
    def mk(n: int, tb: float) -> pl.DataFrame:
        return pl.DataFrame({"minute_ts": [T0 + i * MIN for i in range(n)], "volume": [10.0] * n,
                             "taker_buy_volume": [tb] * n})  # fmt: skip

    b = cvd.badge(cvd.Delta(mk(120, 8.0)), cvd.Delta(mk(90, 5.0)), 60, 0.05, 2.0)
    assert b["end"] == T0 + 90 * MIN and b["state"] == "spot prowadzi"
    assert b["spot_delta"] == pytest.approx(60 * 6.0) and b["perp_delta"] == 0.0


# --------------------------------------------------------------------------- shadow log


def test_compute_logs_touch_with_flow_and_reaction(tmp_path: Path) -> None:
    m = demand_case(n_hold=10, touch=True)
    touch = T0 + 15 * H4
    # a huge buy minute exactly at the touch: in "post", never in "pre"
    perp = m.select("minute_ts", "volume", "taker_buy_volume").with_columns(
        pl.when(pl.col("minute_ts") == touch).then(1000.0).otherwise(pl.col("taker_buy_volume"))
        .alias("taker_buy_volume"),
        pl.when(pl.col("minute_ts") == touch).then(1000.0).otherwise(pl.col("volume"))
        .alias("volume"),
    )  # fmt: skip
    sp = m.select("minute_ts", "volume", "taker_buy_volume")
    end = int(m["minute_ts"][-1]) + MIN
    zrows, _ = compute(CFG, "BTCUSDT", m, sp, perp, end)
    (r,) = [x for x in zrows if x["side"] == "demand"]
    assert (r["touch_ts"], r["near"], r["far"], r["timeframe"]) == (touch, 101.0, 99.0, "4h")
    assert r["perp_delta_pre"] == pytest.approx(0.0)  # flat minutes: 2 x 5 - 10
    assert r["perp_delta_post"] == pytest.approx(1000.0)
    assert r["atr1h"] is not None and r["mfe_4h"] is not None and r["mfe_12h"] is None
    assert r["complete"] == 0
    # the pre-touch values do not change when the candles after the touch are cut off
    zc, _ = compute(CFG, "BTCUSDT", m.filter(pl.col("minute_ts") <= touch), sp, perp, touch + MIN)
    (rc,) = [x for x in zc if x["side"] == "demand"]
    assert (rc["perp_delta_pre"], rc["atr1h"]) == (r["perp_delta_pre"], r["atr1h"])
    db = ShadowDb(tmp_path / "s.sqlite")
    db.upsert("htf_zone_touches", ZONE_KEY, zrows)
    db.upsert("htf_zone_touches", ZONE_KEY, zrows)  # idempotent
    assert len(db.rows("SELECT * FROM htf_zone_touches")) == len(zrows)


def test_compute_never_logs_before_log_start() -> None:
    m = demand_case(n_hold=10, touch=True)
    late = CFG.model_copy(update={"shadow": CFG.shadow.model_copy(
        update={"log_start": dt.date(2026, 10, 9)})})  # fmt: skip
    end = int(m["minute_ts"][-1]) + MIN
    zrows, srows = compute(late, "BTCUSDT", m, m, m, end)
    start = int(dt.datetime(2026, 10, 9, tzinfo=dt.UTC).timestamp() * 1000)
    assert all(r["touch_ts"] >= start for r in zrows)
    assert all(r["event_ts"] >= start for r in srows)
    assert not [r for r in zrows if r["side"] == "demand"]  # touched 2026-10-07 12:00


def test_rule_hashes_unchanged_by_shadow_section() -> None:
    assert [rules_hash(CFG, v) for v in CFG.paper.variants] == [
        "5f187deaebad", "4212db816bd3", "8d6c2744357c", "b4d08eeff602", "ed15b337d52e",
        "bf7291f9c639", "741076df4992"]  # a-e frozen; f P8|v2 (D-062); g P9|g (D-068)  # fmt: skip


# --------------------------------------------------------------------------- spot store


def test_spot_archive_microseconds_and_rest_backfill(tmp_path: Path) -> None:
    us = (b"1795824000000000,1,2,0.5,1.5,10,1795824059999999,15,9,7,10.5,0\n"
          b"1795824060000000,1.5,2,1,1,4,1795824119999999,5,3,1,1,0\n")  # fmt: skip
    df = spot.parse_csv(us)
    assert df["minute_ts"].to_list() == [1795824000000, 1795824060000]
    assert df["taker_buy_volume"].to_list() == [7.0, 1.0]
    ms = us.replace(b"000000,", b"000,", 1).replace(b"060000000,", b"060000,", 1)
    assert spot.parse_csv(ms)["minute_ts"].to_list() == [1795824000000, 1795824060000]

    rows = [(T0 + i * MIN, 1.0, 1.0, 1.0, 1.0, 2.0, 1.0) for i in range(7)]  # minute 6 forming
    calls = []

    def fetch(symbol: str, start: int, limit: int) -> pl.DataFrame:
        calls.append(start)
        part = [r for r in rows if r[0] >= start][:limit]
        return pl.DataFrame(part, schema=spot.SCHEMA, orient="row")

    got = spot.backfill(fetch, "BTCUSDT", T0 - MIN, lambda: None, page=3)
    assert got["minute_ts"].to_list() == [T0 + i * MIN for i in range(6)]  # forming row dropped
    assert calls == [T0, T0 + 2 * MIN, T0 + 4 * MIN, T0 + 6 * MIN]
    spot.write_rows(tmp_path, "BTCUSDT", got)
    spot.write_rows(tmp_path, "BTCUSDT", got.tail(2))  # merge, no duplicates
    assert spot.last_minute(tmp_path, "BTCUSDT") == T0 + 5 * MIN
    assert cvd.load_spot(tmp_path, "BTCUSDT", T0, T0 + DAY).height == 6
    with spot.writer_lock(tmp_path), pytest.raises(BlockingIOError), spot.writer_lock(tmp_path):
        pass


def test_cvd_cross_check_against_trades(tmp_path: Path) -> None:
    """The aggTrades cross-check (D-059): seller-aggressor trades count negative, the plotted
    points match trade sums (absolute after midnight, steps before it)."""
    from flowlevels.shadow import validate
    from flowlevels.shadow.view import cvd_payload

    rng = np.random.default_rng(7)
    t0, t1 = T0 - HOUR, T0 + HOUR
    n = 20_000
    tr = pl.DataFrame({"ts_ms": np.sort(rng.integers(T0 - DAY, t1, n)),
                       "qty": rng.uniform(0.01, 2.0, n),
                       "aggressor": rng.choice(["B", "S"], n)})  # fmt: skip
    m = validate.minutes_from_trades(tr, T0 - DAY, t1)
    assert m["delta"].sum() == pytest.approx(
        float(tr.filter(pl.col("aggressor") == "B")["qty"].sum()
              - tr.filter(pl.col("aggressor") == "S")["qty"].sum()))  # fmt: skip
    # a store built from the same trades: klines carry volume + taker-buy (aggressor B) volume
    full = pl.DataFrame({"minute_ts": [T0 - DAY + i * MIN for i in range((t1 - T0 + DAY) // MIN)]})
    kl = (
        full.join(m, on="minute_ts", how="left")
        .with_columns(pl.col("volume", "delta").fill_null(0.0))
        .select(
            "minute_ts",
            "volume",
            ((pl.col("volume") + pl.col("delta")) / 2).alias("taker_buy_volume"),
        )
    )
    month = dt.datetime.fromtimestamp((T0 - DAY) / 1000, dt.UTC).strftime("%Y-%m")
    (tmp_path / "spot_klines" / "BTCUSDT").mkdir(parents=True)
    kl.write_parquet(tmp_path / "spot_klines" / "BTCUSDT" / f"{month}.parquet")
    step = 15 * MIN
    times = [t // 1000 for t in range(t0 - 2 * step, t1 + step, step)]
    c = cvd_payload(CFG, tmp_path, "BTCUSDT", step, times, "day", None)
    r = validate.compare_cvd(kl, validate.minutes_from_trades(tr, t0, t1), c, "spot", t0, t1)
    assert r["midnight_value"] == 0.0 and r["plotted_points_checked"] == 9
    assert r["max_abs_plotted_diff"] < 1e-9 and r["max_abs_minute_diff"] < 1e-9
