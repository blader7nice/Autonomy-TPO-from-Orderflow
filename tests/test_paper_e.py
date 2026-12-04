"""Paper variant e (ITERATION-8 primary, D-055 / D-057): the engine trades exactly the research
rule code, the feed keeps the taker-buy volume, and the Profesor call journal / matching."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

from flowlevels.paper import calls as pc
from flowlevels.paper import notify
from flowlevels.paper.feed import SCHEMA, KlineFeed, load_store
from flowlevels.paper.store import Store
from flowlevels.paper.variants import is_m8, key_of, label_of, rules_hash
from flowlevels.strategies import method8 as m8
from flowlevels.venues.binance import parse_rest_klines
from tests.test_paper import CFG0, DAY, MIN, T0, FakeExchange, _engine, _klines, _nosleep

HOUR = 60 * MIN


def _with_taker(m: pl.DataFrame, seed: int) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    return m.with_columns(
        (pl.col("volume") * rng.uniform(0, 1, m.height)).alias("taker_buy_volume")
    )


def _cfg_e() -> Any:
    """Variant e only, with the looser ITERATION-8 thresholds of the method8 property test so
    that synthetic candles give trades."""
    i8 = CFG0.iteration8.model_copy(update={"poi_tol_k_atr": 2.0, "confirm_minutes": 180,
                                            "session_start_min": 0, "session_end_min": 1440,
                                            "weekend_block_from_min": 10080,
                                            "range_edge_k_atr": 0.0, "tp1_min_r": 0.3})  # fmt: skip
    i5 = CFG0.iteration5.model_copy(update={"warmup_days": 20, "symbols": ["BTCUSDT"]})
    e = [v for v in CFG0.paper.variants if v.id == "e"]
    pcfg = CFG0.paper.model_copy(
        update={"variants": e, "stall_alert_minutes": 10**9, "backfill_pace_s": 0.2}
    )
    return CFG0.model_copy(update={"iteration8": i8, "iteration5": i5, "paper": pcfg})


def test_variant_e_config() -> None:
    e = next(v for v in CFG0.paper.variants if v.id == "e")
    assert is_m8(e) and key_of(e) == "P8|primary"
    assert label_of("e") == "e — Profesor (replika)" and label_of("a") == "a"
    # a-d keep their rule versions; e has its own, which moves with the iteration8 rules only
    assert [rules_hash(CFG0, v) for v in CFG0.paper.variants if v.id not in "efg"] == [
        "5f187deaebad", "4212db816bd3", "8d6c2744357c", "b4d08eeff602"
    ]  # fmt: skip
    h = rules_hash(CFG0, e)
    i8 = CFG0.iteration8.model_copy(update={"stop_k_atr": 0.2})
    assert rules_hash(CFG0.model_copy(update={"iteration8": i8}), e) != h
    i8b = CFG0.iteration8.model_copy(update={"match_window_h": 12.0, "bootstrap_reps": 5})
    assert rules_hash(CFG0.model_copy(update={"iteration8": i8b}), e) == h


def test_engine_e_matches_research(tmp_path: Path) -> None:
    cfg = _cfg_e()
    full = _with_taker(_klines(60, seed=21), 2)
    hist_end = T0 + 40 * DAY
    (tmp_path / "klines" / "BTCUSDT").mkdir(parents=True)
    full.filter(pl.col("minute_ts") < hist_end).drop("taker_buy_volume").write_parquet(
        tmp_path / "klines" / "BTCUSDT" / "hist.parquet"
    )
    ex = FakeExchange(full, hist_end + 37 * MIN)
    eng = _engine(tmp_path, ex, cfg)
    asyncio.run(eng.start())
    lg = eng.ledgers[0]
    assert lg.key == "P8|primary"
    for _ in range(36):  # 9 days in 6-hour jumps
        ex.now += 6 * HOUR
        asyncio.run(eng.step())
    end = ex.now
    # what the engine saw: research candles (no taker column) + REST minutes (with taker)
    seen = full.with_columns(
        pl.when(pl.col("minute_ts") < hist_end)
        .then(None)
        .otherwise(pl.col("taker_buy_volume"))
        .alias("taker_buy_volume")
    )
    m = seen.filter((pl.col("minute_ts") >= lg.anchor) & (pl.col("minute_ts") < end))
    exp, _ = m8.run_symbol(m, lg.run_start, end, cfg, "BTCUSDT", [m8.SPECS["primary"]])
    exp = [r for r in exp if r["entry_ts"] >= lg.paper_start]
    got = eng.store.rows("SELECT * FROM trades ORDER BY entry_ts")
    assert exp, "synthetic data should give variant e trades"
    assert [r["entry_ts"] for r in exp] == [t["entry_ts"] for t in got]
    for r, t in zip(exp, got, strict=True):
        assert t["variant"] == "e" and t["trigger"] == "SFP"
        for f in ("direction", "entry", "stop", "tp1", "r_unit", "extreme"):
            assert t[f] == r[f]
        if t["status"] == "closed":
            assert (t["exit_ts"], t["exit_px"], t["exit_kind"]) == (
                r["exit_ts"], r["exit_px"], r["exit_kind"]
            )  # fmt: skip
    # the restart message names the new ledger with its rule version
    ver = rules_hash(cfg, cfg.paper.variants[0])
    txt = eng.store.rows("SELECT text FROM notifications WHERE kind='engine'")
    assert any(f"Nowe wersje reguł (nowe ledgery): e ({ver})" in r["text"] for r in txt), txt
    # dashboard "why it was taken" uses the ITERATION-8 rule list
    from flowlevels.web.app import _reasons

    assert [r["rule"] for r in _reasons(got[0])][:6] == [
        "Bias (4H + daily)", "Premium / discount", "POI", "SFP 15m", "Orderflow", "MSS 5m"
    ]  # fmt: skip
    assert notify.exit2(got[0]) == "be"
    # Polish entry message carries the variant label and the SFP trigger
    msg = notify.entry_text([got[0]], None)
    assert "e — Profesor (replika)" in msg and notify.TRIGGERS["SFP"] in msg


def test_feed_reads_old_store_files_without_taker(tmp_path: Path) -> None:
    m = _with_taker(_klines(2, seed=3), 1)
    root = tmp_path / "live" / "BTCUSDT"
    root.mkdir(parents=True)
    m.filter(pl.col("minute_ts") < T0 + DAY).drop("taker_buy_volume").write_parquet(
        root / "1970-01.parquet"
    )
    m.filter(pl.col("minute_ts") >= T0 + DAY).write_parquet(root / "1970-02.parquet")
    df = load_store(tmp_path / "live", "BTCUSDT", T0)
    assert df.schema == pl.Schema(SCHEMA) and df.height == m.height
    assert df["taker_buy_volume"].head(1440).is_null().all()
    assert df["taker_buy_volume"].tail(1440).null_count() == 0
    feed = KlineFeed(tmp_path / "none", tmp_path / "live", FakeExchange(m, T0).fetch, _nosleep)
    feed.load("BTCUSDT", T0)
    assert feed.feeds["BTCUSDT"].df.height == m.height


def test_rest_klines_keep_taker_buy_volume() -> None:
    row = [T0, "1", "2", "0.5", "1.5", "10", T0 + 59_999, "15", 7, "4", "6", "0"]
    df = parse_rest_klines([row])
    assert df["taker_buy_volume"].to_list() == [4.0] and df["volume"].to_list() == [10.0]


# --------------------------------------------------------------------------- call journal


def _trade(**kw: Any) -> dict[str, Any]:
    t = {"id": 1, "variant": "e", "symbol": "BTCUSDT", "direction": -1, "entry_ts": T0,
         "entry": 100.0, "stop": 101.0, "tp1": 98.0, "extreme": 100.8, "atr1h": 2.0,
         "status": "closed", "exit_kind": "stop", "net_r": -1.2}  # fmt: skip
    return {**t, **kw}


def test_parse_helpers() -> None:
    assert pc.parse_zone("97400-97000") == (97000.0, 97400.0)
    assert pc.parse_zone("0.081 - 0.082") == (0.081, 0.082)
    with pytest.raises(ValueError):
        pc.parse_zone("97000")
    assert pc.parse_ts("2026-11-27 15:07") == pc.parse_ts("2026-11-27T15:07:00Z")
    assert pc.parse_ts("2026-11-27T16:07+01:00") == pc.parse_ts("2026-11-27T15:07")
    assert pc.norm_symbol("btc") == "BTCUSDT" and pc.norm_symbol("ETH/USDT") == "ETHUSDT"


def test_call_matching_rules() -> None:
    c = {"symbol": "BTCUSDT", "side": "short", "ts_utc": T0, "zone_low": 100.5, "zone_high": 101.5}
    tol = CFG0.iteration8.match_zone_tol_k_atr * 2.0  # 0.5
    assert pc.matches(c, _trade(), CFG0)  # the sweep extreme 100.8 is inside the zone
    assert not pc.matches(c, _trade(direction=1), CFG0)
    assert not pc.matches(c, _trade(symbol="ETHUSDT"), CFG0)
    w = int(CFG0.iteration8.match_window_h * HOUR)
    assert pc.matches(c, _trade(entry_ts=T0 + w), CFG0)
    assert not pc.matches(c, _trade(entry_ts=T0 - w - MIN), CFG0)
    # entry or extreme within zone +/- 0.25 x ATR(1h)
    far = _trade(entry=100.5 - tol - 0.01, extreme=None)
    assert not pc.matches(c, far, CFG0)
    assert pc.matches(c, _trade(entry=100.5 - tol + 0.01, extreme=None), CFG0)


def test_journal_compare_and_his_outcome(tmp_path: Path) -> None:
    s = Store(tmp_path / "p.sqlite")
    s.ensure_version("e", "v1", "P8|primary", {}, 0, 0, -1)
    s.ensure_version("a", "v1", "T2|k0.5|trail", {}, 0, 0, -1)
    with s.tx() as db:
        for t in (_trade(id=1), _trade(id=2, entry_ts=T0 + 2 * DAY, entry=120.0, extreme=121.0)):
            db.execute(
                "INSERT INTO trades (id, variant, version, symbol, config, trigger, direction, "
                "entry_ts, entry, stop, r_unit, atr1h, tp1, tp1_r, extreme, status, exit_kind, "
                "net_r, detected_ts, updated_ts) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (t["id"], "e", "v1", t["symbol"], "P8|primary", "SFP", t["direction"],
                 t["entry_ts"], t["entry"], t["stop"], 1.0, t["atr1h"], t["tp1"], 2.0,
                 t["extreme"], t["status"], t["exit_kind"], t["net_r"], t["entry_ts"], 0),
            )  # fmt: skip
    pc.add_call(s, T0 + 2 * HOUR, "btc", "short", (100.5, 101.5), 100.6, 101.6, 98.6, "test")
    csv = tmp_path / "calls.csv"
    csv.write_text(
        "ts_utc,symbol,side,zone,entry,sl,tp,note,source\n"
        "1970-01-01T00:00,ETH,long,10-11,,,,no levels,discord 2026-11-27 15:07\n",
        encoding="utf-8",
    )
    assert pc.import_csv(s, csv) == 1
    cmp = pc.compare(s, CFG0)
    assert [c["symbol"] for c in cmp.calls] == ["ETHUSDT", "BTCUSDT"]
    btc = cmp.calls[1]
    assert btc["match"]["e"]["id"] == 1 and btc["match"]["a"] is None
    assert cmp.rates["e"] == {"matched": 1, "total": 2, "rate": 0.5}
    assert [t["id"] for t in cmp.unmatched["e"]] == [2]
    assert "1/2 (50%)" in pc.match_rate_line(s, CFG0)
    # his outcome on 1m candles: filled at 100.6, target 98.6 = +2R before the stop 101.6
    m = pl.DataFrame({"minute_ts": [T0, T0 + MIN, T0 + 2 * MIN], "open": [100.0, 100.4, 99.5],
                      "high": [100.3, 100.7, 99.8], "low": [99.9, 99.4, 98.5],
                      "close": [100.2, 99.5, 98.7], "volume": [1.0, 1.0, 1.0]})  # fmt: skip
    call = cmp.calls[1]
    assert pc.replay(call, m) == {"status": "target", "r": pytest.approx(2.0), "ts": T0 + 2 * MIN}
    assert pc.replay(call, m.head(1))["status"] == "not filled"  # type: ignore[index]
    assert pc.replay({**call, "sl": 100.0}, m)["status"] == "invalid"  # type: ignore[index]
    assert pc.replay(cmp.calls[0], m) is None
    # weekly Telegram summary carries the line
    txt = notify.weekly_text("2026-W48", [], None, extra=[pc.match_rate_line(s, CFG0)])
    assert "Zgodność wariantu e z callami Profesora: 1/2 (50%)" in txt


def test_match_rate_line_without_calls(tmp_path: Path) -> None:
    s = Store(tmp_path / "p.sqlite")
    assert "brak zapisanych calli" in pc.match_rate_line(s, CFG0)
