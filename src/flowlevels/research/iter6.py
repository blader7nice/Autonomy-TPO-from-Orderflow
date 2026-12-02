"""ITERATION-6: Market Profile imbalance as a context filter (DECISIONS `ITERATION-6`).

Research only, on the stored ITERATION-5 and paper-reference trades (no re-simulation, so a
filter is a subset of the same trades). Nothing here touches the paper engine, its ledgers or
the hold-out.

State at the decision time t (no lookahead): price p = close of the last 1m candle before t
(the decision bar's close), against the rule code's prior-day / prior-week TPO value area
(`method4.static_levels`, built from candles before the day / week start <= t):
down if p < VAL, up if p > VAH, balance otherwise, unknown without a value area.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.research.iter5 import C_RNG, C_SWING, _utc, chart_trade, load_window5
from flowlevels.research.plan import by_window, survives, windows
from flowlevels.research.report import _f, stats_of
from flowlevels.research.stats import GroupStats
from flowlevels.strategies import method4 as m4

DAY, MIN = m4.DAY, m4.MIN
STATES = ("down", "balance", "up", "unknown")
RELS = ("with", "against", "balance", "unknown")


# --------------------------------------------------------------------------- state


def state_of(p: float, va: m4.VA | None) -> str:
    if va is None:
        return "unknown"
    if p < va.val:
        return "down"
    if p > va.vah:
        return "up"
    return "balance"


def relation(direction: int, state: str) -> str:
    """'with' = long in up / short in down; 'against' = long in down / short in up."""
    if state in ("balance", "unknown"):
        return state
    up = state == "up"
    return "with" if (direction > 0) == up else "against"


def keep_f1(direction: int, state: str) -> bool:
    """F1 'no counter-imbalance': drop shorts in daily up and longs in daily down."""
    return relation(direction, state) != "against"


def keep_f2(direction: int, state: str) -> bool:
    """F2 'with imbalance only': keep shorts in daily down and longs in daily up."""
    return relation(direction, state) == "with"


FILTERS: dict[str, Callable[[int, str], bool]] = {"F1": keep_f1, "F2": keep_f2}
FILTER_NAMES = {"F1": "no counter-imbalance", "F2": "with imbalance only"}


def tag_symbol(
    tr: pl.DataFrame, m: pl.DataFrame, start: int, end: int, cfg: AppConfig, symbol: str
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """State tags for one symbol-window's trades. `m` = 1m candles; only candles before each
    trade's decision time are read (the levels come from complete prior days / weeks)."""
    ts = m["minute_ts"].to_numpy()
    close = m["close"].to_numpy()
    lv = m4.static_levels(m, list(range(start, end, DAY)), cfg, symbol)
    out: list[dict[str, Any]] = []
    chk = {"level_pois": 0, "level_mismatch": 0, "price_not_prev_minute": 0}
    for t in tr.iter_rows(named=True):
        dts = int(t["decision_ts"])
        k = int(np.searchsorted(ts, dts)) - 1  # last minute with minute_ts < t
        if k < 0:
            raise ValueError(f"no candle before {dts}")
        if int(ts[k]) != dts - MIN:
            chk["price_not_prev_minute"] += 1
        p = float(close[k])
        d0 = dts // DAY * DAY
        va, wv = lv.day.get(d0), lv.week.get(m4.week_start(d0))
        sd, sw = state_of(p, va), state_of(p, wv)
        d = int(t["direction"])
        # self-check: a prior-day / prior-week level POI equals the rule code's level of a day
        # from the first touch bar's day to the decision day (a merged T2 setup can start
        # before midnight and hold a POI of the decision day)
        span = range(int(t["a_ts"]) // DAY * DAY, d0 + 1, DAY)
        for poi in str(t["pois"]).split(";"):
            kind, rest = poi.split(":")
            src = {
                "day_val": ("day", "val"),
                "day_vah": ("day", "vah"),
                "day_poc": ("day", "poc"),
                "week_val": ("week", "val"),
                "week_vah": ("week", "vah"),
            }.get(kind)
            if src is None:
                continue
            chk["level_pois"] += 1
            refs = [
                lv.day.get(x) if src[0] == "day" else lv.week.get(m4.week_start(x)) for x in span
            ]
            vals = {f"{getattr(r, src[1]):g}" for r in refs if r is not None}
            if rest.split("/")[0] not in vals:
                chk["level_mismatch"] += 1
        out.append(
            {
                "window": t["window"],
                "symbol": t["symbol"],
                "config": t["config"],
                "entry_ts": t["entry_ts"],
                "state_px": p,
                "d_vah": va.vah if va else np.nan,
                "d_poc": va.poc if va else np.nan,
                "d_val": va.val if va else np.nan,
                "w_vah": wv.vah if wv else np.nan,
                "w_val": wv.val if wv else np.nan,
                "d_state": sd,
                "w_state": sw,
                "d_rel": relation(d, sd),
                "w_rel": relation(d, sw),
                "F1": keep_f1(d, sd),
                "F2": keep_f2(d, sd),
            }
        )
    return out, chk


def tag_all(
    tr_raw: pl.DataFrame, cfg: AppConfig, kroot: Path
) -> tuple[pl.DataFrame, dict[str, int]]:
    """Tag every trade; candles are loaded one symbol-window at a time (memory)."""
    rows: list[dict[str, Any]] = []
    chk: dict[str, int] = {}
    for w, (start, end) in windows(cfg).items():
        for s in cfg.iteration5.symbols:
            x = tr_raw.filter((pl.col("window") == w) & (pl.col("symbol") == s))
            if x.height == 0:
                continue
            m = load_window5(kroot, s, cfg, w)
            r, c = tag_symbol(x, m, start, end, cfg, s)
            rows += r
            for k, v in c.items():
                chk[k] = chk.get(k, 0) + v
            del m
    tags = pl.DataFrame(rows, infer_schema_length=None)
    key = ["window", "symbol", "config", "entry_ts"]
    out = tr_raw.join(tags, on=key, how="left", validate="1:1")
    assert out.height == tr_raw.height and out["d_state"].null_count() == 0
    return out, chk


# --------------------------------------------------------------------------- statistics


def uplift_ci(
    x: pl.DataFrame, keep: str, reps: int, seed: int, z: float
) -> tuple[float, float, float, float, int]:
    """Uplift = mean net R of the kept trades - mean of all trades (A+B), with a paired
    session-clustered bootstrap (clusters = symbol x UTC entry day of all trades; both means on
    the same resampled clusters). Returns (uplift, SE, lo, hi, dropped resamples)."""
    if x.height < 2 or not x[keep].any():
        return float("nan"), float("nan"), float("nan"), float("nan"), 0
    r = pl.col("net_r_default")
    g = x.group_by("symbol", "session").agg(
        r.sum().alias("s"),
        pl.len().alias("n"),
        r.filter(pl.col(keep)).sum().alias("sk"),
        pl.col(keep).sum().alias("nk"),
    )
    s, n = g["s"].to_numpy(), g["n"].to_numpy().astype(float)
    sk, nk = g["sk"].to_numpy(), g["nk"].to_numpy().astype(float)
    point = float(sk.sum() / nk.sum() - s.sum() / n.sum())
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), size=(reps, len(s)))
    den = nk[idx].sum(1)
    ok = den > 0
    up = sk[idx].sum(1)[ok] / den[ok] - s[idx].sum(1)[ok] / n[idx].sum(1)[ok]
    se = float(up.std(ddof=1))
    return point, se, point - z * se, point + z * se, int((~ok).sum())


def verdict(st: dict[str, GroupStats], up: float, lo: float, min_n: int) -> tuple[bool, str]:
    """Pre-registered kill criterion (DECISIONS ITERATION-6)."""
    ok, why = survives(st)  # A+B > 0 and the same sign in A and B
    fails = [] if ok else [why]
    if st["A+B"].n < min_n:
        fails.append(f"N {st['A+B'].n} < {min_n}")
    if not (np.isfinite(up) and up > 0):
        fails.append(f"uplift {_f(up)} R ≤ 0")
    if not (np.isfinite(lo) and lo > 0):
        fails.append(f"uplift CI lower bound {_f(lo)} R ≤ 0")
    return not fails, "; ".join(fails) if fails else "all four conditions hold"


# --------------------------------------------------------------------------- report

HEAD = (
    "| group | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps |\n"
    "|---|---|---|---|---|---|---|---|---|"
)


def _row(name: str, x: pl.DataFrame) -> str:
    st = by_window(x)
    a, b, ab = st["A"], st["B"], st["A+B"]
    if ab.n == 0:
        return f"| {name} | 0 | | 0 | | 0 | | | |"
    return (
        f"| {name} | {a.n} | {_f(a.exp_r) if a.n else ''} | {b.n} | {_f(b.exp_r) if b.n else ''} | "
        f"{ab.n} | {ab.win_rate:.1%} | {_f(ab.exp_r)} | {ab.exp_bps:+.1f} |"
    )


def _group_table(
    x: pl.DataFrame, col: str, values: tuple[str, ...], configs: list[str]
) -> list[str]:
    L = [HEAD]
    for c in [*configs, "all 8 pooled"]:
        y = x if c == "all 8 pooled" else x.filter(pl.col("config") == c)
        for v in values:
            z = y.filter(pl.col(col) == v)
            if z.height or v != "unknown":
                L.append(
                    _row(f"`{c}` · {v}", z) if c != "all 8 pooled" else _row(f"**pooled** · {v}", z)
                )
    return L


def report(tr: pl.DataFrame, chk: dict[str, int], cfg: AppConfig) -> tuple[str, dict[str, Any]]:
    """`tr` = tagged trades with costs (all 9 configurations)."""
    i6, rc = cfg.iteration6, cfg.research
    z = NormalDist().inv_cdf(0.5 + rc.ci_level / 2)
    i5_keys = sorted(k for k in tr["config"].unique() if k != "T2|wick|trail")
    i5 = tr.filter(pl.col("config").is_in(i5_keys))
    out: dict[str, Any] = {"checks": chk, "step2": {}}
    L = [
        "## Step 1 — descriptive: ITERATION-5 trades by imbalance state (no parameter is chosen here)",
        "",
    ]
    L += [
        f"All 8 ITERATION-5 configurations, windows A and B, 6 symbols, default costs; "
        f"{i5.height} trades. The pooled rows count the same setup once per configuration "
        "(the 8 configurations share most setups), so they are not independent samples.",
        "",
    ]
    dist = i5.group_by("d_state").len().sort("d_state").iter_rows()
    L.append(
        "Daily state over all 8 configurations: " + ", ".join(f"{a} {b}" for a, b in dist) + "."
    )
    L.append("")
    for title, col, vals in (
        ("1a. Daily state (prior-day value area)", "d_state", STATES),
        ("1b. Direction relative to the daily imbalance", "d_rel", RELS),
        ("1c. Weekly state (prior-week value area)", "w_state", STATES),
        ("1d. Direction relative to the weekly imbalance", "w_rel", RELS),
    ):
        L += [f"### {title}", ""] + _group_table(i5, col, vals, i5_keys) + [""]
    L += ["### 1e. Daily relation × direction (all 8 pooled)", "", HEAD]
    for d, dn in ((1, "long"), (-1, "short")):
        for v in RELS[:3]:
            L.append(
                _row(f"{dn} · {v}", i5.filter((pl.col("direction") == d) & (pl.col("d_rel") == v)))
            )
    L.append("")
    L += ["### 1f. POI kinds behind the trades by daily state (all 8 pooled, trade counts)", ""]
    pk = i5.with_columns(
        pl.col("pois").str.split(";").list.eval(pl.element().str.split(":").list.first()).alias("k")
    ).explode("k")
    kinds = sorted(pk["k"].unique().to_list())
    L += ["| POI kind | " + " | ".join(STATES[:3]) + " |", "|---|---|---|---|"]
    for k in kinds:
        y = pk.filter(pl.col("k") == k)
        L.append(
            f"| {k} | "
            + " | ".join(str(y.filter(pl.col("d_state") == s).height) for s in STATES[:3])
            + " |"
        )
    L.append("")

    # ------------------------------------------------------------------ step 2
    L += ["## Step 2 — pre-registered filter test (4 configurations)", ""]
    L += [
        "F1 *no counter-imbalance* drops shorts in a daily up-imbalance and longs in a daily "
        "down-imbalance (balance kept). F2 *with imbalance only* keeps shorts in a daily "
        "down-imbalance and longs in a daily up-imbalance (balance dropped). Each filter is a "
        "subset of the unfiltered trades. Uplift = filtered − unfiltered net exp R (A+B); "
        f"90 % CI = uplift ± {z:.3f} × SE of a paired session-clustered bootstrap "
        f"({i6.bootstrap_reps:,} resamples, seed {rc.seed}).",
        "",
        "Candidate only if: (1) net exp > 0 R on A+B, (2) the same sign in A and B, "
        f"(3) N ≥ {i6.min_trades}, (4) uplift > 0 with the CI lower bound > 0.",
        "",
        "| config | filter | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps | PF | max DD R | uplift R | 90 % CI | verdict |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    reasons: list[str] = []
    for c in i6.filter_configs:
        x = tr.filter(pl.col("config") == c)
        for f in ["none", *i6.filters]:
            y = x if f == "none" else x.filter(pl.col(f))
            st = by_window(y)
            a, b, ab = st["A"], st["B"], st["A+B"]
            base = (
                f"| `{c}` | {'unfiltered' if f == 'none' else f + ' ' + FILTER_NAMES[f]} | {a.n} | {_f(a.exp_r)} | "
                f"{b.n} | {_f(b.exp_r)} | {ab.n} | {ab.win_rate:.1%} | {_f(ab.exp_r)} | "
                f"{ab.exp_bps:+.1f} | {ab.pf:.2f} | {ab.max_dd_r:.1f} |"
            )
            if f == "none":
                L.append(base + " | | |")
                continue
            up, se, lo, hi, nd = uplift_ci(x, f, i6.bootstrap_reps, rc.seed, z)
            ok, why = verdict(st, up, lo, i6.min_trades)
            L.append(
                base
                + f" {_f(up)} | [{_f(lo)}, {_f(hi)}] | "
                + ("**CANDIDATE**" if ok else "**rejected**")
                + " |"
            )
            reasons.append(f"- `{c}` {f}: {'CANDIDATE' if ok else 'rejected'} — {why}."
                           + (f" ({nd} resamples without a kept trade dropped.)" if nd else ""))  # fmt: skip
            drop = x.filter(~pl.col(f))
            ds = stats_of(drop)
            out["step2"][f"{c} {f}"] = {
                "n": ab.n, "n_a": a.n, "n_b": b.n, "exp_r": ab.exp_r, "exp_a": a.exp_r,
                "exp_b": b.exp_r, "exp_bps": ab.exp_bps, "win": ab.win_rate, "uplift": up,
                "se": se, "ci": [lo, hi], "candidate": ok, "why": why,
                "dropped_n": ds.n, "dropped_exp_r": ds.exp_r,
            }  # fmt: skip
    L += ["", *reasons, ""]
    n_cand = sum(1 for v in out["step2"].values() if v["candidate"])
    L += [f"**Result: {n_cand} of {len(out['step2'])} filtered configurations meet the "
          "pre-registered criterion.**", ""]  # fmt: skip
    L += ["### Dropped vs kept trades (A+B)", "", HEAD]
    for c in i6.filter_configs:
        x = tr.filter(pl.col("config") == c)
        for f in i6.filters:
            L.append(_row(f"`{c}` {f} kept", x.filter(pl.col(f))))
            L.append(_row(f"`{c}` {f} dropped", x.filter(~pl.col(f))))
    L.append("")
    L += ["### The two configurations by daily state (descriptive)", "", HEAD]
    for c in i6.filter_configs:
        x = tr.filter(pl.col("config") == c)
        for d, dn in ((1, "long"), (-1, "short")):
            for s in STATES:
                y = x.filter((pl.col("direction") == d) & (pl.col("d_state") == s))
                if y.height or s != "unknown":
                    L.append(_row(f"`{c}` {dn} · {s} ({relation(d, s)})", y))
    L.append("")
    L += ["### Per symbol, A+B (N / net exp R)", "",
          "| config filter | " + " | ".join(cfg.iteration5.symbols) + " |",
          "|---|" + "---|" * len(cfg.iteration5.symbols)]  # fmt: skip
    for c in i6.filter_configs:
        x = tr.filter(pl.col("config") == c)
        for f in ["none", *i6.filters]:
            y = x if f == "none" else x.filter(pl.col(f))
            cells = []
            for s in cfg.iteration5.symbols:
                g = stats_of(y.filter(pl.col("symbol") == s))
                cells.append(f"{g.n} / {_f(g.exp_r)}" if g.n else "0")
            L.append(f"| `{c}` {'unfiltered' if f == 'none' else f} | " + " | ".join(cells) + " |")
    L.append("")
    out["candidates"] = n_cand
    out["cumulative_configs"] = i6.prior_configs + len(i6.filter_configs) * len(i6.filters)
    return "\n".join(L) + "\n", out


# --------------------------------------------------------------------------- charts


def pick_examples(tr: pl.DataFrame, cfg: AppConfig) -> list[tuple[str, str, dict[str, Any]]]:
    """Per filter, from the trades it drops (both configurations pooled): best, worst and the
    one nearest the median net R, one per distinct symbol + decision time."""
    picks: list[tuple[str, str, dict[str, Any]]] = []
    x = tr.filter(pl.col("config").is_in(cfg.iteration6.filter_configs))
    for f in cfg.iteration6.filters:
        d = x.filter(~pl.col(f)).sort("net_r_default", "symbol", "decision_ts", "config")
        if d.height == 0:
            continue
        med = float(d["net_r_default"].median())  # type: ignore[arg-type]
        rows = d.to_dicts()
        order = {
            "best": rows[::-1],
            "worst": rows,
            "median": sorted(rows, key=lambda r: (abs(r["net_r_default"] - med), r["decision_ts"])),
        }
        used: set[tuple[str, int]] = set()
        for kind in ("best", "worst", "median"):
            for r in order[kind]:
                k = (r["symbol"], int(r["decision_ts"]))
                if k not in used:
                    used.add(k)
                    picks.append((f, kind, r))
                    break
    return picks


def example_charts(tr: pl.DataFrame, cfg: AppConfig, kroot: Path, out_dir: Path) -> str:
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("trade-*.png"):
        old.unlink()
    cache: dict[tuple[str, str], pl.DataFrame] = {}
    L: list[str] = []
    for n, (f, kind, t) in enumerate(pick_examples(tr, cfg), 1):
        key = (t["window"], t["symbol"])
        if key not in cache:
            cache.clear()  # one symbol-window in memory at a time
            cache[key] = load_window5(kroot, t["symbol"], cfg, t["window"])
        side = "LONG" if t["direction"] > 0 else "SHORT"
        when = _utc(int(t["entry_ts"]), "%Y-%m-%d %H:%M")
        title = (f"#{n} {f} drops ({kind}): {t['symbol']} {side} {when} UTC, window {t['window']}, "
                 f"{t['config']}, net {t['net_r_default']:+.2f} R; daily {t['d_state']} "
                 f"(price {t['state_px']:,.6g}), weekly {t['w_state']}")  # fmt: skip
        fn = f"trade-{n:02d}-{f}-{kind}.png"
        extra = [(t["d_vah"], C_SWING, "pd VAH"), (t["d_poc"], C_RNG, "pd POC"),
                 (t["d_val"], C_SWING, "pd VAL")]  # fmt: skip
        chart_trade(
            t, cache[key], cfg, out_dir / fn, title, [e for e in extra if np.isfinite(e[0])]
        )
        L += [
            f"### {n}. {f} ({FILTER_NAMES[f]}) drops — {kind}: {t['symbol']} {side}, {when} UTC (window {t['window']}, `{t['config']}`)",
            "",
            f"![trade {n}]({out_dir.name}/{fn})",
            "",
            f"- Decision-bar close {t['state_px']:,.6g} vs prior-day VA {t['d_val']:,.6g} – {t['d_vah']:,.6g} "
            f"(POC {t['d_poc']:,.6g}) → daily **{t['d_state']}**, trade is **{t['d_rel']}** the imbalance; "
            f"prior-week VA {t['w_val']:,.6g} – {t['w_vah']:,.6g} → weekly {t['w_state']} ({t['w_rel']}).",
            f"- POI(s) `{t['pois']}`; entry {t['entry']:,.6g}, stop {t['stop']:,.6g}, TP1 {t['tp1']:,.6g} "
            f"({t['tp1_r']:.2f} R); exit {t['exit_kind']}; net {t['net_r_default']:+.2f} R "
            f"({t['bps_default']:+.1f} bps).",
            "",
        ]
    return "\n".join(L) + "\n"


def load_inputs(cfg: AppConfig, runs: Path) -> pl.DataFrame:
    """The stored ITERATION-5 trades (8 configurations) + the stored `T2|wick|trail` reference
    trades, valid trades, default costs."""
    i6 = cfg.iteration6
    a = pl.read_parquet(runs / i6.iter5_run / "trades.parquet")
    b = pl.read_parquet(runs / i6.paperref_run / "trades.parquet").filter(
        pl.col("config") == "T2|wick|trail"
    )
    a = a.with_columns(pl.lit(None, dtype=pl.Float64).alias("stop_anchor"))
    raw = pl.concat([a, b.select(a.columns)], how="vertical")
    return raw
