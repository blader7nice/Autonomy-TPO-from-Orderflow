"""P8|v3 (D-064, research only): double sweep after the London open and the internal 15m TS.
The variants a-f are untouched; v3 rows obey the pre-registered rules and use no data from
after their entry."""

from __future__ import annotations

from typing import Any

import numpy as np
import polars as pl

from flowlevels.paper.variants import rules_hash
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method8 as m8
from tests.test_paper import CFG0, DAY, MIN, T0, _klines
from tests.test_paper_f import ENTRY, FROZEN, _relaxed, _with_taker

M15 = 15 * MIN
SEEDS = (5, 9)


def _rows(seed: int, cfg: Any) -> tuple[Any, list[dict[str, Any]], pl.DataFrame]:
    m = _with_taker(_klines(34, seed=seed), 2)
    ctx = m8.prepare(m, T0 + 22 * DAY, T0 + 34 * DAY, cfg, "BTCUSDT")
    return ctx, m8.trades(ctx, cfg, [m8.SPEC_V3]), m


def test_v3_section_moves_no_variant_hash() -> None:
    hashes = [rules_hash(CFG0, v) for v in CFG0.paper.variants]
    assert hashes == [*FROZEN, "bf7291f9c639", "741076df4992"]  # e, f, g (D-068)
    v3 = CFG0.iteration8v3.model_copy(update={"min_bars_between": 5, "second_sweep_from_min": 0})
    c2 = CFG0.model_copy(update={"iteration8v3": v3})
    assert [rules_hash(c2, v) for v in CFG0.paper.variants] == hashes
    assert "SFP3" not in {v.trigger for v in CFG0.paper.variants}  # not in paper (KILL, D-065)


def test_v3_rows_follow_the_preregistered_rules() -> None:
    cfg = _relaxed()
    v3c = cfg.iteration8v3
    n = cfg.iteration8v2.mss_fractal_n
    seen = 0
    for seed in SEEDS:
        ctx, rows, _ = _rows(seed, cfg)
        b = ctx.b15
        fh, fl = m4.fractals(b.h, b.l, n)
        for r in rows:
            seen += 1
            assert r["config"] == "P8|v3" and r["trigger"] == "SFP3"
            a = int(np.searchsorted(b.ts, r["first_sweep_ts"]))
            i = int(np.searchsorted(b.ts, r["a_ts"]))
            d = int(r["direction"])
            # change 1: second sweep of a London high / low or VAH / VAL, same UTC day, from
            # 10:00 UTC, at least 2 bars after the first; every bar between stays on its side
            assert r["a_ts"] // DAY == r["first_sweep_ts"] // DAY
            assert r["a_ts"] % DAY >= v3c.second_sweep_from_min * MIN
            assert i - a >= v3c.min_bars_between
            refs = [x.split(":") for x in r["sfp_refs"].split(",")]
            assert refs and all(k in v3c.levels for k, _ in refs)
            for _, px in refs:
                h = float(px)
                for k in (a, i):
                    hit = b.h[k] > h if d < 0 else b.l[k] < h
                    assert hit and ((b.c[k] < h) if d < 0 else (b.c[k] > h))
                mid = b.c[a + 1 : i]
                assert not len(mid) or ((mid.max() <= h) if d < 0 else (mid.min() >= h))
            # change 2: TS = the internal fractal swing between the two sweeps nearest to the
            # price; the shift is a 15m close beyond it
            flag, val = (fl, b.l) if d < 0 else (fh, b.h)
            js = np.nonzero(flag[: max(i - n + 1, 0)])[0]
            js = js[js > a]
            assert len(js)
            assert r["mss_level"] == float(val[js].max() if d < 0 else val[js].min())
            j = int(np.searchsorted(b.ts, r["b_ts"]))
            assert (b.c[j] < r["mss_level"]) if d < 0 else (b.c[j] > r["mss_level"])
            assert r["entry_ts"] - (r["a_ts"] + M15) <= cfg.iteration8v2.confirm_minutes * MIN
    assert seen >= 2, "synthetic data should give P8|v3 trades"


def test_v3_no_lookahead_under_truncation() -> None:
    cfg = _relaxed()
    start = T0 + 22 * DAY
    for seed in SEEDS:
        _, rows, m = _rows(seed, cfg)
        for r in rows:
            cut = int(r["entry_ts"]) + MIN
            ctx = m8.prepare(m.filter(pl.col("minute_ts") < cut), start, cut, cfg, "BTCUSDT")
            same = [x for x in m8.trades(ctx, cfg, [m8.SPEC_V3]) if x["entry_ts"] == r["entry_ts"]]
            assert len(same) == 1
            for k in (*ENTRY, "first_sweep_ts", "mss_level"):
                x, y = r[k], same[0][k]
                assert (x == y) or (isinstance(x, float) and np.isnan(x) and np.isnan(y)), k


def test_v2_and_primary_unchanged_when_mixed_with_v3() -> None:
    cfg = _relaxed()
    m = _with_taker(_klines(34, seed=9), 2)
    ctx = m8.prepare(m, T0 + 22 * DAY, T0 + 34 * DAY, cfg, "BTCUSDT")
    alone = m8.trades(ctx, cfg, [m8.SPECS["primary"], m8.SPEC_V2])
    v3 = m8.trades(ctx, cfg, [m8.SPEC_V3])
    mixed = m8.trades(ctx, cfg, [m8.SPECS["primary"], m8.SPEC_V2, m8.SPEC_V3])
    key = [(r["config"], r["entry_ts"], r["exit_px"]) for r in alone + v3]
    assert sorted(key) == sorted((r["config"], r["entry_ts"], r["exit_px"]) for r in mixed)
