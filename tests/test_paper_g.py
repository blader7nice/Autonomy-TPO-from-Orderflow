"""Paper variant g "Profesor 1m" (P9|g, DECISIONS D-068): its own rule version (a-f frozen), the
session volume profile, the 1m sweep scan, the exits and the per-leg (maker) costs, no
lookahead, and the engine trading exactly the research rule code."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.paper import notify
from flowlevels.paper.variants import is_custom, is_m8, is_m9, key_of, label_of, rules_hash
from flowlevels.research.report import apply_costs
from flowlevels.research.trades import Path1m
from flowlevels.strategies import method9 as m9
from tests.test_paper import CFG0, DAY, MIN, T0, FakeExchange, _engine, _klines

HOUR = 60 * MIN
FROZEN = ["5f187deaebad", "4212db816bd3", "8d6c2744357c", "b4d08eeff602", "ed15b337d52e",
          "bf7291f9c639"]  # fmt: skip


def _with_taker(m: pl.DataFrame, seed: int) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    return m.with_columns(
        (pl.col("volume") * rng.uniform(0, 1, m.height)).alias("taker_buy_volume")
    )


def _relaxed(only_g: bool = False) -> Any:
    """Looser thresholds so that random candles give g trades (tests only)."""
    i9 = CFG0.iteration9.model_copy(update={"session_start_min": 0, "session_end_min": 1440,
                                            "weekend_block_from_min": 10080,
                                            "zone_vah_tol_k_atr": 40.0, "tp1_min_r": 0.5,
                                            "max_trades_per_day": 3})  # fmt: skip
    i5 = CFG0.iteration5.model_copy(update={"warmup_days": 20, "symbols": ["BTCUSDT"]})
    upd: dict[str, Any] = {"iteration9": i9, "iteration5": i5}
    if only_g:
        g = [v for v in CFG0.paper.variants if v.id == "g"]
        upd["paper"] = CFG0.paper.model_copy(
            update={"variants": g, "stall_alert_minutes": 10**9, "backfill_pace_s": 0.2}
        )
    return CFG0.model_copy(update=upd)


def test_variant_g_config_and_hash() -> None:
    g = next(v for v in CFG0.paper.variants if v.id == "g")
    assert is_m9(g) and not is_m8(g) and is_custom(g) and key_of(g) == "P9|g"
    assert g.trigger == "P1M" and label_of("g") == "g — Profesor 1m"
    hs = [rules_hash(CFG0, v) for v in CFG0.paper.variants]
    assert hs[:6] == FROZEN and hs[6] not in FROZEN
    i9 = CFG0.iteration9.model_copy(update={"tp1_min_r": 2.0})
    c2 = CFG0.model_copy(update={"iteration9": i9})
    assert rules_hash(c2, g) != hs[6]  # g moves with its own section ...
    assert [rules_hash(c2, v) for v in CFG0.paper.variants if v.id != "g"] == FROZEN  # ... a-f not
    i9b = CFG0.iteration9.model_copy(update={"prior_configs": 5})
    assert rules_hash(CFG0.model_copy(update={"iteration9": i9b}), g) == hs[6]


def test_anchor_is_1330_utc_of_the_previous_day() -> None:
    d = T0 + 10 * DAY
    for t in (d, d + 5 * HOUR, d + 23 * HOUR + 59 * MIN):
        assert m9.anchor_of(t, CFG0) == d - DAY + 13 * HOUR + 30 * MIN


def test_session_profile_equals_brute_force() -> None:
    cfg = _relaxed()
    m = _klines(24, seed=3)
    ctx = m9.prepare(m, T0 + 21 * DAY, T0 + 24 * DAY, cfg, "BTCUSDT")
    tick, row = cfg.symbol("BTCUSDT").exchange_tick, cfg.iteration9.profile_row
    from flowlevels.levels.profile import Profile, price_to_row, value_area

    rng = np.random.default_rng(2)
    for t in (T0 + 22 * DAY + rng.integers(0, 1440, 8) * MIN).tolist():
        vp = m9.session_vp(ctx, cfg, t)
        x = m.filter((pl.col("minute_ts") >= m9.anchor_of(t, cfg)) & (pl.col("minute_ts") < t))
        acc: dict[int, float] = {}
        for lo, hi, v in zip(x["low"], x["high"], x["volume"], strict=True):
            a, b = int(price_to_row(lo, row, tick)), int(price_to_row(hi, row, tick))
            for r in range(a, b + 1):
                acc[r] = acc.get(r, 0.0) + v / (b - a + 1)
        rows = np.arange(min(acc), max(acc) + 1)
        p = Profile(rows, np.array([acc.get(int(r), 0.0) for r in rows]), row)
        va = value_area(p, cfg.levels.value_area_pct)
        assert vp is not None and va is not None
        assert (vp.vah, vp.poc, vp.val) == (va.vah, va.poc, va.val)
        assert (vp.hi, vp.lo) == (float(x["high"].max()), float(x["low"].min()))  # type: ignore[arg-type]
        assert vp.shape == ("b" if vp.poc < (vp.hi + vp.lo) / 2 else "P")


def test_sweeps_are_first_breaks_of_intact_confirmed_swings() -> None:
    cfg = _relaxed()
    m = _klines(23, seed=9)
    ctx = m9.prepare(m, T0 + 22 * DAY, T0 + 23 * DAY, cfg, "BTCUSDT")
    p = ctx.path
    i0 = int(np.searchsorted(p.ts, T0 + 22 * DAY))
    sws = m9.sweeps(ctx, cfg, i0)
    assert len(sws) > 50
    for w in sws:
        ext = p.high if w.d < 0 else p.low
        n = cfg.iteration9.swing_fractal_n
        # a strict fractal, confirmed (closed j + n) before k opens, at most 60 min old
        assert all(w.d * (ext[w.j] - ext[w.j + o]) < 0 for o in (-3, -2, -1, 1, 2, 3))
        assert w.k >= w.j + n + 1 and p.ts[w.k] - p.ts[w.j] <= 60 * MIN
        # k is the first minute beyond it after the confirmation
        seg = ext[w.j + n + 1 : w.k]
        assert (seg <= w.swing).all() if w.d < 0 else (seg >= w.swing).all()
        assert ext[w.k] > w.swing if w.d < 0 else ext[w.k] < w.swing


def test_simulate_stop_first_then_be_after_tp1() -> None:
    ts = T0 + np.arange(6) * MIN
    # short at 100, stop 101, TP1 98, TP2 96, BE 99.9
    hi = np.array([100.5, 100.2, 99.0, 99.95, 99.0, 99.0])
    lo = np.array([99.8, 97.9, 98.5, 98.9, 98.0, 95.0])
    op = np.array([100.0, 100.0, 98.6, 99.0, 99.0, 99.0])
    path = Path1m(ts, op, hi, lo, op)
    ex = m9.simulate(path, 0, -1, 100.0, 101.0, 1.0, 98.0, 96.0, 99.9, int(ts[-1]) + MIN)
    assert (ex.kind, ex.x1_px, ex.x1_maker, ex.x1_ts) == ("tp1+be", 98.0, True, int(ts[1]))
    assert (ex.x2_px, ex.x2_maker, ex.x2_ts) == (99.9, False, int(ts[3]))
    # the fill minute: only the stop
    hi2 = hi.copy()
    hi2[0] = 101.5
    ex2 = m9.simulate(Path1m(ts, op, hi2, lo, op), 0, -1, 100.0, 101.0, 1.0, 98.0, 96.0, 99.9,
                      int(ts[-1]) + MIN)  # fmt: skip
    assert ex2.kind == "stop" and ex2.x2_px == 101.0 and ex2.mae_r == 1.0
    # a minute touching stop and TP1: the stop
    hi3 = hi.copy()
    hi3[1] = 101.2
    ex3 = m9.simulate(Path1m(ts, op, hi3, lo, op), 0, -1, 100.0, 101.0, 1.0, 98.0, 96.0, 99.9,
                      int(ts[-1]) + MIN)  # fmt: skip
    assert ex3.kind == "stop" and ex3.x1_ts == int(ts[1])


def test_per_leg_costs_maker_entry_and_tp() -> None:
    cfg = CFG0
    fp = cfg.costs.fee_profiles[cfg.costs.fee_profile]
    slip = cfg.symbol("BTCUSDT").bucket * cfg.costs.slippage_scenarios[cfg.costs.slippage].amount
    base = {"symbol": "BTCUSDT", "direction": -1, "entry": 60_000.0, "r_unit": 100.0,
            "session": T0, "valid": True, "entry_maker": True, "tp1_frac": 0.5}  # fmt: skip
    rows = [
        {**base, "x1_px": 59_700.0, "x2_px": 59_990.0, "x1_maker": True, "x2_maker": False,
         "exit_px": 59_845.0},
        {**base, "x1_px": 60_100.0, "x2_px": 60_100.0, "x1_maker": False, "x2_maker": False,
         "exit_px": 60_100.0},
    ]  # fmt: skip
    out = apply_costs(pl.DataFrame(rows), cfg, only=("default",))["net_r_default"].to_list()
    e = 60_000.0
    leg1 = 0.5 * ((e - 59_700.0) - fp.maker_fee * 59_700.0)
    x2 = 59_990.0 + slip
    leg2 = 0.5 * ((e - x2) - fp.taker_fee * x2)
    assert abs(out[0] - (leg1 + leg2 - fp.maker_fee * e) / 100.0) < 1e-12
    xs = 60_100.0 + slip
    assert abs(out[1] - ((e - xs) - fp.taker_fee * xs - fp.maker_fee * e) / 100.0) < 1e-12
    # rows without the leg columns keep the old formula (a-f untouched)
    old = apply_costs(pl.DataFrame([{k: v for k, v in rows[1].items() if k not in
                                     ("x1_maker", "x2_maker", "entry_maker", "tp1_frac")}]),
                      cfg, only=("default",))["net_r_default"][0]  # fmt: skip
    ef = e - slip
    assert abs(old - ((ef - xs) - fp.taker_fee * ef - fp.taker_fee * xs) / 100.0) < 1e-12


ENTRY = ("direction", "entry", "stop", "tp1", "tp2", "extreme", "swing", "pois", "a_ts", "b_ts",
         "delta_sum", "tp1_kind", "vah", "poc", "val", "order_ts")  # fmt: skip


def _same(a: Any, b: Any) -> bool:
    return bool(a == b or (isinstance(a, float) and np.isnan(a) and np.isnan(b)))


def test_rules_and_no_lookahead_under_truncation() -> None:
    cfg = _relaxed()
    m = _with_taker(_klines(34, seed=21), 2)
    start, end = T0 + 22 * DAY, T0 + 34 * DAY
    sig: list[dict[str, Any]] = []
    funnel: dict[str, int] = {}
    ctx = m9.prepare(m, start, end, cfg, "BTCUSDT")
    rows = m9.trades(ctx, cfg, sig, funnel)
    assert len(rows) >= 3, f"the property needs trades: {funnel}"
    assert any(s["outcome"] == "not_filled" for s in sig)
    tick = cfg.symbol("BTCUSDT").exchange_tick
    for r in rows:
        d = r["direction"]
        assert r["biasd"] == d and r["config"] == "P9|g" and r["trigger"] == "P1M"
        assert (r["vp_shape"] == "b") if d < 0 else (r["vp_shape"] == "P")
        assert r["order_ts"] == r["b_ts"] + MIN and r["order_ts"] <= r["entry_ts"]
        assert r["entry_ts"] - r["b_ts"] <= 15 * MIN and r["b_ts"] - r["a_ts"] <= 15 * MIN
        assert r["entry"] == r["mss_level"] and d * r["delta_sum"] >= 0
        i = int(np.searchsorted(ctx.path.ts, r["entry_ts"]))
        assert (ctx.path.high[i] >= r["entry"] + tick) if d < 0 else (
            ctx.path.low[i] <= r["entry"] - tick)  # fmt: skip
        assert d * (r["tp1"] - r["entry"]) >= 0.5 * r["r_unit"] - 1e-9
        assert d * (r["entry"] - r["stop"]) >= 2 * m9.rt_cost(cfg, "BTCUSDT", r["entry"]) - 1e-6
    days = [r["entry_ts"] // DAY for r in rows]
    assert max(days.count(x) for x in days) <= cfg.iteration9.max_trades_per_day
    for r in rows[:8]:
        cut = int(r["entry_ts"]) + MIN
        mc = m.filter(pl.col("minute_ts") < cut)
        rc = m9.trades(m9.prepare(mc, start, cut, cfg, "BTCUSDT"), cfg)
        same = [x for x in rc if x["entry_ts"] == r["entry_ts"]]
        assert len(same) == 1
        for k in ENTRY:
            assert _same(r[k], same[0][k]), k
    rng = np.random.default_rng(4)
    for cut in (start + rng.integers(1, 12 * 1440, 3) * MIN).tolist():
        sc: list[dict[str, Any]] = []
        m9.trades(m9.prepare(m.filter(pl.col("minute_ts") < cut), start, cut, cfg, "BTCUSDT"),
                  cfg, sc)  # fmt: skip
        full = {(s["a_ts"], s["direction"]): s["outcome"] for s in sig if s["decision_ts"] < cut}
        part = {(s["a_ts"], s["direction"]): s["outcome"] for s in sc if s["decision_ts"] < cut}
        assert full == part


def test_other_symbols_get_no_g_trades() -> None:
    cfg = _relaxed()
    m = _with_taker(_klines(30, seed=21), 2)
    ctx = m9.prepare(m, T0 + 22 * DAY, T0 + 30 * DAY, cfg, "ETHUSDT")
    assert m9.trades(ctx, cfg) == []


def test_engine_g_matches_research(tmp_path: Path) -> None:
    cfg = _relaxed(only_g=True)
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
    assert lg.key == "P9|g" and lg.version == rules_hash(cfg, cfg.paper.variants[0])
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
    exp, _ = m9.run_symbol(m, lg.run_start, end, cfg, "BTCUSDT")
    exp = [r for r in exp if r["entry_ts"] >= lg.paper_start]
    got = eng.store.rows("SELECT * FROM trades ORDER BY entry_ts")
    assert exp, "synthetic data should give variant g trades"
    assert [r["entry_ts"] for r in exp] == [t["entry_ts"] for t in got]
    costed = apply_costs(pl.DataFrame(exp, infer_schema_length=None), cfg, only=("default",))
    for r, t, net in zip(exp, got, costed["net_r_default"].to_list(), strict=True):
        assert t["variant"] == "g" and t["trigger"] == "P1M" and t["config"] == "P9|g"
        for k in ("direction", "entry", "stop", "tp1", "r_unit", "extreme"):
            assert t[k] == r[k]
        if t["status"] == "closed":
            assert (t["exit_ts"], t["exit_px"], t["exit_kind"]) == (
                r["exit_ts"], r["exit_px"], r["exit_kind"]
            )  # fmt: skip
            assert abs(t["net_r"] - net) < 1e-12
        assert t["chart_json"] and '"tf":"1m"' in t["chart_json"]
    from flowlevels.web.app import _reasons

    assert [r["rule"] for r in _reasons(got[0])][:5] == [
        "Bias (daily)", "Session volume profile", "POI at VAH / VAL", "Sweep 1m + CVD",
        "Structure shift 1m",
    ]  # fmt: skip
    msg = notify.entry_text([got[0]], None)
    assert "g — Profesor 1m" in msg and notify.TRIGGERS["P1M"] in msg


def test_g_charts_render(tmp_path: Path) -> None:
    from flowlevels.paper import tgcharts
    from flowlevels.research.iter9 import chart_trade9

    cfg = _relaxed()
    m = _with_taker(_klines(34, seed=21), 2)
    ctx = m9.prepare(m, T0 + 22 * DAY, T0 + 34 * DAY, cfg, "BTCUSDT")
    r = m9.trades(ctx, cfg)[0]
    chart_trade9(r, m, tmp_path / "t.png", "test")
    assert (tmp_path / "t.png").stat().st_size > 10_000
    rec = {**r, "variant": "g", "net_r": 0.0}
    out = tgcharts.render_setup(tmp_path / "s.png", ctx, [rec], None, hours=3, step=MIN)
    assert Path(out).stat().st_size > 10_000


def test_variant_table_lines_and_fill_rate_definition() -> None:
    """Weekly Telegram / Porównanie lines (D-068 Part C): the fill rate only for g; an order
    skipped because another one is live was never placed (same rule in the backtest report)."""
    from flowlevels.paper import calls as pc
    from flowlevels.research import iter9

    base = {"match": {"matched": 1, "total": 2, "rate": 0.5}, "trades": 3, "closed": 2,
            "win": 0.5, "be": 0.0, "mean_r": -0.25, "cost_r": 0.34}  # fmt: skip
    rows = [{**base, "id": "f", "fill": None}, {"id": "e", "inactive": True},
            {**base, "id": "g", "fill": {"filled": 4, "placed": 5, "rate": 0.8}}]  # fmt: skip
    f_line, e_line, g_line = pc.table_lines(rows)
    assert "zgodność z callami 1/2 (50%)" in f_line and "wypełnienie" not in f_line
    assert "koszt 0.34R/transakcję" in f_line and "-0.25R" in f_line
    assert "jeszcze nie działa" in e_line
    assert g_line.endswith("wypełnienie limitów 4/5 (80%)")
    oc = {"taken": 3, "daily_limit": 1, "not_filled": 2, "no_target": 5, "order_live": 4}
    assert iter9._fill_rate(oc) == (6, 4, 4 / 6)
