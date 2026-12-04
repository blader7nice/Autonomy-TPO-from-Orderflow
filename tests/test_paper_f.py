"""Paper variant f "Profesor v2" (P8|v2, DECISIONS D-062): its own rule version (a-e frozen),
the liquidity levels and the developing value area, no lookahead, D-055 untouched by the
extension, and the engine trading exactly the research rule code."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.paper import calls as pc
from flowlevels.paper import notify
from flowlevels.paper.store import Store
from flowlevels.paper.variants import is_m8, key_of, label_of, rules_hash
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method8 as m8
from tests.test_paper import CFG0, DAY, MIN, T0, FakeExchange, _engine, _klines

HOUR = 60 * MIN
M15 = 15 * MIN
FROZEN = ["5f187deaebad", "4212db816bd3", "8d6c2744357c", "b4d08eeff602", "ed15b337d52e"]
G_HASH = "741076df4992"  # variant g (D-068): not moved by the f / v2 sections


def _with_taker(m: pl.DataFrame, seed: int) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    return m.with_columns(
        (pl.col("volume") * rng.uniform(0, 1, m.height)).alias("taker_buy_volume")
    )


def _relaxed(only_f: bool = False) -> Any:
    """Looser thresholds so that random candles give P8|v2 trades (tests only)."""
    i8 = CFG0.iteration8.model_copy(update={"poi_tol_k_atr": 2.0, "session_start_min": 0,
                                            "session_end_min": 1440,
                                            "weekend_block_from_min": 10080,
                                            "range_edge_k_atr": 0.0, "tp1_min_r": 0.3})  # fmt: skip
    v2 = CFG0.iteration8v2.model_copy(update={"confirm_minutes": 240})
    i5 = CFG0.iteration5.model_copy(update={"warmup_days": 20, "symbols": ["BTCUSDT"]})
    upd: dict[str, Any] = {"iteration8": i8, "iteration8v2": v2, "iteration5": i5}
    if only_f:
        f = [v for v in CFG0.paper.variants if v.id == "f"]
        upd["paper"] = CFG0.paper.model_copy(
            update={"variants": f, "stall_alert_minutes": 10**9, "backfill_pace_s": 0.2}
        )
    return CFG0.model_copy(update=upd)


def test_variant_f_config() -> None:
    f = next(v for v in CFG0.paper.variants if v.id == "f")
    assert is_m8(f) and key_of(f) == "P8|v2" and f.trigger == "SFP2"
    assert label_of("f") == "f — Profesor v2"
    hashes = [rules_hash(CFG0, v) for v in CFG0.paper.variants]
    assert hashes == [*FROZEN, "bf7291f9c639", G_HASH]
    h = rules_hash(CFG0, f)
    # f moves with its own section and with the shared ITERATION-8 rules ...
    v2 = CFG0.iteration8v2.model_copy(update={"confirm_minutes": 60})
    c2 = CFG0.model_copy(update={"iteration8v2": v2})
    assert rules_hash(c2, f) != h
    # ... but e and a-d do not move with the new section
    assert [rules_hash(c2, v) for v in CFG0.paper.variants if v.id != "f"] == [*FROZEN, G_HASH]
    i8 = CFG0.iteration8.model_copy(update={"stop_k_atr": 0.2})
    assert rules_hash(CFG0.model_copy(update={"iteration8": i8}), f) != h
    # statistics / matching fields are not rules
    v2b = CFG0.iteration8v2.model_copy(update={"prior_configs": 1})
    i8b = CFG0.iteration8.model_copy(update={"match_window_h": 12.0})
    assert rules_hash(CFG0.model_copy(update={"iteration8v2": v2b, "iteration8": i8b}), f) == h


def test_dev_va_equals_va_of() -> None:
    cfg = _relaxed()
    m = _klines(24, seed=5)
    ctx = m8.prepare(m, T0 + 21 * DAY, T0 + 24 * DAY, cfg, "BTCUSDT")
    rng = np.random.default_rng(1)
    for t in (T0 + 21 * DAY + rng.integers(1, 3 * 96, 40) * M15).tolist():
        d0 = t // DAY * DAY
        a = m8.dev_va(ctx, d0, t, cfg)
        b = m4.va_of(m.filter((pl.col("minute_ts") >= d0) & (pl.col("minute_ts") < t)), cfg,
                     "BTCUSDT")  # fmt: skip
        assert a is not None and b is not None and (a.vah, a.val, a.poc) == (b.vah, b.val, b.poc)
    assert m8.dev_va(ctx, T0 + 21 * DAY, T0 + 21 * DAY, cfg) is None


def test_liquidity_levels_known_before_t() -> None:
    cfg = _relaxed()
    m = _klines(24, seed=7)
    ctx = m8.prepare(m, T0 + 21 * DAY, T0 + 24 * DAY, cfg, "BTCUSDT")
    d0 = T0 + 22 * DAY
    t = d0 + 10 * HOUR + 15 * MIN  # Asia done, London developing, NY not started

    def ext(a: int, b: int) -> tuple[float, float]:
        x = m.filter((pl.col("minute_ts") >= a) & (pl.col("minute_ts") < b))
        return float(x["high"].max()), float(x["low"].min())  # type: ignore[arg-type]

    lv = {x.kind: x for x in m8.liquidity(ctx, cfg, t)}
    assert "ny_hi" not in lv and "pd_ny_hi" in lv
    assert (lv["asia_hi"].price, lv["asia_lo"].price) == ext(d0, d0 + 7 * HOUR)
    assert lv["asia_hi"].known == d0 + 7 * HOUR and lv["asia_hi"].sides == (-1,)
    assert (lv["london_hi"].price, lv["london_lo"].price) == ext(d0 + 7 * HOUR, t)
    assert lv["london_hi"].known == -1  # developing
    assert (lv["pd_ny_hi"].price, lv["pd_ny_lo"].price) == ext(
        d0 - DAY + 810 * MIN, d0 - DAY + 1200 * MIN
    )
    assert lv["pd_vah"].price == ctx.lv.day[d0].vah and lv["pd_vah"].sides == (-1, 1)
    dv = m8.dev_va(ctx, d0, t, cfg)
    assert dv is not None and lv["dev_val"].price == dv.val
    # nothing at or after t is read: changing later candles changes no level
    later = m.with_columns(
        pl.when(pl.col("minute_ts") >= t)
        .then(pl.col("high") * 2)
        .otherwise(pl.col("high"))
        .alias("high")
    )  # fmt: skip
    ctx2 = m8.prepare(later, T0 + 21 * DAY, T0 + 24 * DAY, cfg, "BTCUSDT")
    assert m8.liquidity(ctx2, cfg, t) == m8.liquidity(ctx, cfg, t)
    # the intact rule: a fixed high stops counting once a later candle trades above it
    hi = lv["asia_hi"]
    a, b = np.searchsorted(ctx.path.ts, [hi.known, t])
    assert m8.intact(ctx, hi, -1, t) == bool(ctx.path.high[a:b].max() <= hi.price)
    assert m8.intact(ctx, lv["london_hi"], -1, t)


def test_d055_unchanged_by_v2_and_mixed_specs() -> None:
    cfg = _relaxed()
    m = _with_taker(_klines(34, seed=21), 2)
    ctx = m8.prepare(m, T0 + 22 * DAY, T0 + 34 * DAY, cfg, "BTCUSDT")
    prim = m8.trades(ctx, cfg, [m8.SPECS["primary"]])
    v2 = m8.trades(ctx, cfg, [m8.SPEC_V2])
    assert v2, "synthetic data should give P8|v2 trades"
    both = m8.trades(ctx, cfg, [m8.SPECS["primary"], m8.SPEC_V2])
    assert [(r["config"], r["entry_ts"]) for r in both] == [
        (r["config"], r["entry_ts"]) for r in prim + v2
    ]
    assert {r["trigger"] for r in v2} == {"SFP2"} and {r["config"] for r in v2} == {"P8|v2"}
    for r in v2:
        assert r["mss_step"] == M15 and (r["entry_ts"] - r["b_ts"]) == M15
        assert r["entry_ts"] - (r["a_ts"] + M15) <= cfg.iteration8v2.confirm_minutes * MIN
        assert r["biasd"] == r["direction"]
        assert any(p in r["pattern"] for p in ("div", "abs", "delta"))


ENTRY = ("direction", "entry", "stop", "tp1", "tp2", "extreme", "swing", "pois", "a_ts", "b_ts",
         "sfp_refs", "delta_sum", "tp1_kind")  # fmt: skip


def test_v2_no_lookahead_under_truncation() -> None:
    cfg = _relaxed()
    m = _with_taker(_klines(34, seed=21), 2)
    start, end = T0 + 22 * DAY, T0 + 34 * DAY
    sl = [m8.SPEC_V2]
    sig: list[dict[str, Any]] = []
    rows = m8.trades(m8.prepare(m, start, end, cfg, "BTCUSDT"), cfg, sl, sig)
    assert len(rows) >= 3, "the property needs trades"
    for r in rows[:10]:
        cut = int(r["entry_ts"]) + MIN
        mc = m.filter(pl.col("minute_ts") < cut)
        rc = m8.trades(m8.prepare(mc, start, cut, cfg, "BTCUSDT"), cfg, sl)
        same = [x for x in rc if x["entry_ts"] == r["entry_ts"]]
        assert len(same) == 1
        for k in ENTRY:
            a, b = r[k], same[0][k]
            assert (a == b) or (isinstance(a, float) and np.isnan(a) and np.isnan(b)), k
    rng = np.random.default_rng(4)
    for cut in (start + rng.integers(1, 12 * 1440, 3) * MIN).tolist():
        sc: list[dict[str, Any]] = []
        m8.trades(m8.prepare(m.filter(pl.col("minute_ts") < cut), start, cut, cfg, "BTCUSDT"), cfg,
                  sl, sc)  # fmt: skip
        full = {(s["decision_ts"], s["direction"]): s["outcome"] for s in sig
                if s["decision_ts"] < cut - MIN}  # fmt: skip
        part = {(s["decision_ts"], s["direction"]): s["outcome"] for s in sc
                if s["decision_ts"] < cut - MIN}  # fmt: skip
        assert full == part


def test_engine_f_matches_research(tmp_path: Path) -> None:
    cfg = _relaxed(only_f=True)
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
    assert lg.key == "P8|v2" and lg.version == rules_hash(cfg, cfg.paper.variants[0])
    for _ in range(36):  # 9 days in 6-hour jumps
        ex.now += 6 * HOUR
        asyncio.run(eng.step())
    end = ex.now
    seen = full.with_columns(
        pl.when(pl.col("minute_ts") < hist_end)
        .then(None)
        .otherwise(pl.col("taker_buy_volume"))
        .alias("taker_buy_volume")
    )
    m = seen.filter((pl.col("minute_ts") >= lg.anchor) & (pl.col("minute_ts") < end))
    exp, _ = m8.run_symbol(m, lg.run_start, end, cfg, "BTCUSDT", [m8.SPEC_V2])
    exp = [r for r in exp if r["entry_ts"] >= lg.paper_start]
    got = eng.store.rows("SELECT * FROM trades ORDER BY entry_ts")
    assert exp, "synthetic data should give variant f trades"
    assert [r["entry_ts"] for r in exp] == [t["entry_ts"] for t in got]
    for r, t in zip(exp, got, strict=True):
        assert t["variant"] == "f" and t["trigger"] == "SFP2" and t["config"] == "P8|v2"
        for k in ("direction", "entry", "stop", "tp1", "r_unit", "extreme"):
            assert t[k] == r[k]
        if t["status"] == "closed":
            assert (t["exit_ts"], t["exit_px"], t["exit_kind"]) == (
                r["exit_ts"], r["exit_px"], r["exit_kind"]
            )  # fmt: skip
    from flowlevels.web.app import _reasons

    assert [r["rule"] for r in _reasons(got[0])][:6] == [
        "Bias (daily)", "Premium / discount", "POI / liquidity", "SFP 15m", "Orderflow", "MSS 15m"
    ]  # fmt: skip
    assert notify.exit2(got[0]) == "be"
    msg = notify.entry_text([got[0]], None)
    assert "f — Profesor v2" in msg and notify.TRIGGERS["SFP2"] in msg


def test_weekly_match_line_for_f(tmp_path: Path) -> None:
    st = Store(tmp_path / "p.sqlite")
    assert pc.match_rate_line(st, CFG0, "f") == (
        "Zgodność wariantu f z callami Profesora: brak zapisanych calli"
    )
