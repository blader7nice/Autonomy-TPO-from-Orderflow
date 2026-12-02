"""ITERATION-7: Initial Balance (IB) as a direction filter (DECISIONS `ITERATION-7`).

Research only, on the stored ITERATION-5 and paper-reference trades (the inputs of ITERATION-6;
no re-simulation, so a filter is a subset of the same trades). Nothing here touches the paper
engine, its ledgers or the hold-out.

At the decision time t, for a session type with open offset `off` (UTC 00:00, London 08:00,
New York 13:30): s = the most recent open <= t; IB = high / low of the 1m candles in
[s, s + 60 min); breaks = closes of 30m bars that open >= s + 60 min and close <= t. Only candles
before t are read (`ib_state` takes arrays and a test cuts them at t).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.research.iter5 import C_SWING, _utc, chart_trade, load_window5
from flowlevels.research.iter6 import HEAD, _row, uplift_ci, verdict
from flowlevels.research.plan import by_window, windows
from flowlevels.research.report import _f, stats_of
from flowlevels.strategies import method4 as m4

DAY, MIN = m4.DAY, m4.MIN
RELS = ("forming", "no break", "with", "against", "rotation", "unknown")
NARROW = ("narrow", "normal", "unknown")
SESSION_NAMES = {
    "utc": "UTC day (00:00)",
    "london": "London (08:00 UTC)",
    "ny": "New York (13:30 UTC)",
}


# --------------------------------------------------------------------------- IB state


@dataclass
class Candles:
    """1m arrays (sorted by minute_ts)."""

    ts: np.ndarray
    h: np.ndarray
    lo: np.ndarray
    c: np.ndarray

    @classmethod
    def of(cls, m: pl.DataFrame) -> Candles:
        return cls(*(m[k].to_numpy() for k in ("minute_ts", "high", "low", "close")))

    def before(self, t: int) -> Candles:
        k = int(np.searchsorted(self.ts, t))
        return Candles(self.ts[:k], self.h[:k], self.lo[:k], self.c[:k])


def session_open(t: int, off_min: int) -> int:
    off = off_min * MIN
    return (t - off) // DAY * DAY + off


def ib_of(cd: Candles, s: int, ib_min: int) -> tuple[float, float] | None:
    """(IB high, IB low) of [s, s + ib_min); None if any minute is missing or not yet known."""
    a, b = np.searchsorted(cd.ts, [s, s + ib_min * MIN])
    if b - a != ib_min:
        return None
    return float(cd.h[a:b].max()), float(cd.lo[a:b].min())


def ib_state(cd: Candles, t: int, off_min: int, cfg: AppConfig) -> dict[str, Any]:
    """IB, break state and narrow flag at t for one session type. Reads only candles < t."""
    i7 = cfg.iteration7
    s = session_open(t, off_min)
    out: dict[str, Any] = {"s": s, "hi": np.nan, "lo": np.nan, "state": "unknown",
                           "narrow": "unknown", "rng": np.nan, "med": np.nan}  # fmt: skip
    if t < s + i7.ib_minutes * MIN:
        out["state"] = "forming"
    else:
        ib = ib_of(cd, s, i7.ib_minutes)
        if ib is not None:
            hi, lo = ib
            step = i7.break_tf_minutes * MIN
            up = dn = False
            b0 = s + i7.ib_minutes * MIN
            for b in range(b0, t - step + 1, step):  # bars closing <= t
                k = int(np.searchsorted(cd.ts, b + step)) - 1
                if k < 0 or cd.ts[k] < b:
                    continue  # empty bar
                up |= bool(cd.c[k] > hi)
                dn |= bool(cd.c[k] < lo)
            state = "rotation" if up and dn else "up" if up else "down" if dn else "no break"
            out.update(hi=hi, lo=lo, state=state, rng=hi - lo)
            prev = [ib_of(cd, s - k * DAY, i7.ib_minutes) for k in range(1, i7.narrow_lookback + 1)]
            if all(p is not None for p in prev):
                med = float(np.median([p[0] - p[1] for p in prev if p is not None]))
                out.update(med=med, narrow="narrow" if hi - lo < med else "normal")
    return out


def relation(direction: int, state: str) -> str:
    if state in ("up", "down"):
        return "with" if (state == "up") == (direction > 0) else "against"
    return state


def keep_g1(rel: str, narrow: str) -> bool:
    """G1 'IB direction': only after the IB broke in the trade direction (and not the other)."""
    return rel == "with"


def keep_g2(rel: str, narrow: str) -> bool:
    """G2 'narrow IB break': G1 and the IB was narrow."""
    return rel == "with" and narrow == "narrow"


FILTERS: dict[str, Callable[[str, str], bool]] = {"G1": keep_g1, "G2": keep_g2}
FILTER_NAMES = {"G1": "IB direction", "G2": "narrow IB break"}


def tag_symbol(
    tr: pl.DataFrame, m: pl.DataFrame, cfg: AppConfig, check: bool = True
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    cd = Candles.of(m)
    out: list[dict[str, Any]] = []
    chk = {"trades": 0, "cut_mismatch": 0}
    for t in tr.iter_rows(named=True):
        dts, d = int(t["decision_ts"]), int(t["direction"])
        row: dict[str, Any] = {k: t[k] for k in ("window", "symbol", "config", "entry_ts")}
        cut = cd.before(dts) if check else None
        for name, off in cfg.iteration7.sessions.items():
            st = ib_state(cd, dts, off, cfg)
            if cut is not None and not _same(st, ib_state(cut, dts, off, cfg)):
                chk["cut_mismatch"] += 1
            rel = relation(d, st["state"])
            row |= {
                f"{name}_s": st["s"], f"{name}_hi": st["hi"], f"{name}_lo": st["lo"],
                f"{name}_state": st["state"], f"{name}_rel": rel, f"{name}_narrow": st["narrow"],
                f"{name}_rng": st["rng"], f"{name}_med": st["med"],
            }  # fmt: skip
        p = next(iter(cfg.iteration7.sessions))
        for f, fn in FILTERS.items():
            row[f] = fn(row[f"{p}_rel"], row[f"{p}_narrow"])
        chk["trades"] += 1
        out.append(row)
    return out, chk


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Equal dicts, NaN equal to NaN."""

    def eq(x: Any, y: Any) -> bool:
        if isinstance(x, float) and isinstance(y, float) and np.isnan(x) and np.isnan(y):
            return True
        return bool(x == y)

    return a.keys() == b.keys() and all(eq(a[k], b[k]) for k in a)


def tag_all(
    tr_raw: pl.DataFrame, cfg: AppConfig, kroot: Path
) -> tuple[pl.DataFrame, dict[str, int]]:
    rows: list[dict[str, Any]] = []
    chk: dict[str, int] = {}
    for w in windows(cfg):
        for s in cfg.iteration5.symbols:
            x = tr_raw.filter((pl.col("window") == w) & (pl.col("symbol") == s))
            if x.height == 0:
                continue
            m = load_window5(kroot, s, cfg, w)
            r, c = tag_symbol(x, m, cfg)
            rows += r
            for k, v in c.items():
                chk[k] = chk.get(k, 0) + v
            del m
    tags = pl.DataFrame(rows, infer_schema_length=None)
    key = ["window", "symbol", "config", "entry_ts"]
    out = tr_raw.join(tags, on=key, how="left", validate="1:1")
    assert out.height == tr_raw.height and out["utc_state"].null_count() == 0
    return out, chk


# --------------------------------------------------------------------------- report


def _table(
    x: pl.DataFrame, col: str, values: tuple[str, ...], groups: list[str], pooled: str
) -> list[str]:
    L = [HEAD]
    for c in [*groups, pooled]:
        y = x if c == pooled else x.filter(pl.col("config") == c)
        name = f"**{pooled}**" if c == pooled else f"`{c}`"
        for v in values:
            z = y.filter(pl.col(col) == v)
            if z.height or v not in ("unknown", "forming"):
                L.append(_row(f"{name} · {v}", z))
    return L


def _cross(x: pl.DataFrame, a: str, av: tuple[str, ...], b: str, bv: tuple[str, ...]) -> list[str]:
    L = [HEAD]
    for u in av:
        for v in bv:
            z = x.filter((pl.col(a) == u) & (pl.col(b) == v))
            if z.height:
                L.append(_row(f"{u} · {v}", z))
    return L


def report(tr: pl.DataFrame, chk: dict[str, int], cfg: AppConfig) -> tuple[str, dict[str, Any]]:
    i7, rc = cfg.iteration7, cfg.research
    z = NormalDist().inv_cdf(0.5 + rc.ci_level / 2)
    i5_keys = sorted(k for k in tr["config"].unique() if k != "T2|wick|trail")
    i5 = tr.filter(pl.col("config").is_in(i5_keys))
    prim = next(iter(i7.sessions))
    out: dict[str, Any] = {"checks": chk, "step2": {}}
    L = [
        "## Step 1 — descriptive: ITERATION-5 trades by UTC-session IB state (not used for selection)",
        "",
    ]
    L += [
        f"All 8 ITERATION-5 configurations, windows A and B, 6 symbols, default costs; {i5.height} "
        "trades. Pooled rows count a shared setup once per configuration, so they are not "
        "independent samples. Relation: *with* = only the IB side in the trade direction has "
        "broken by the decision; *against* = only the other side; *rotation* = both; *no break* "
        "= IB complete, no 30m close outside it yet; *forming* = the decision falls in the first "
        "60 minutes of the session.",
        "",
        "Relation over all 8 configurations: "
        + ", ".join(f"{a} {b}" for a, b in i5.group_by(f"{prim}_rel").len().sort(f"{prim}_rel").iter_rows())
        + "; narrow IB: "
        + ", ".join(f"{a} {b}" for a, b in i5.group_by(f"{prim}_narrow").len().sort(f"{prim}_narrow").iter_rows())
        + ".",
        "",
        "### 1a. IB relation to the trade direction (UTC session)", "",
        *_table(i5, f"{prim}_rel", RELS, i5_keys, "all 8 pooled"), "",
        "### 1b. Narrow vs normal IB (UTC session)", "",
        *_table(i5, f"{prim}_narrow", NARROW, i5_keys, "all 8 pooled"), "",
        "### 1c. Relation × narrow (UTC session, all 8 pooled)", "",
        *_cross(i5, f"{prim}_rel", RELS, f"{prim}_narrow", NARROW), "",
        "### 1d. Relation × direction (UTC session, all 8 pooled)", "",
        *_cross(i5.with_columns(pl.when(pl.col("direction") > 0).then(pl.lit("long"))
                                .otherwise(pl.lit("short")).alias("side")),
                "side", ("long", "short"), f"{prim}_rel", RELS), "",
    ]  # fmt: skip
    # secondary sessions
    L += ["## Step 1 (secondary) — London and New York sessions, reported separately", ""]
    L += ["Same definitions with the session opening at 08:00 UTC (London) or 13:30 UTC (New York) "
          "and running 24 h. Descriptive only; the step-2 filters use the UTC session.", ""]  # fmt: skip
    for name in list(i7.sessions)[1:]:
        L += [f"### {SESSION_NAMES.get(name, name)}", ""]
        L += ["Relation (8 configurations pooled, then the two step-2 configurations):", ""]
        L += _table(i5, f"{name}_rel", RELS, [], "all 8 pooled")
        L += _table(tr.filter(pl.col("config").is_in(i7.filter_configs)), f"{name}_rel", RELS,
                    list(i7.filter_configs), "both step-2 configs pooled")[1:]  # fmt: skip
        L += ["", "Narrow vs normal IB:", ""]
        L += _table(i5, f"{name}_narrow", NARROW, [], "all 8 pooled")
        L += _table(tr.filter(pl.col("config").is_in(i7.filter_configs)), f"{name}_narrow", NARROW,
                    list(i7.filter_configs), "both step-2 configs pooled")[1:]  # fmt: skip
        L += ["", "Relation × narrow (8 configurations pooled):", ""]
        L += _cross(i5, f"{name}_rel", RELS, f"{name}_narrow", NARROW) + [""]

    # step 2
    L += ["## Step 2 — pre-registered filter test (4 configurations, UTC session)", ""]
    L += [
        "G1 *IB direction* keeps a trade only if, by the decision, the IB has broken (30m close "
        "outside) on the trade's side and not on the other side. G2 *narrow IB break* is G1 "
        f"plus an IB range below the median of the previous {i7.narrow_lookback} sessions. Each "
        "filter is a subset of the unfiltered trades. Uplift = filtered − unfiltered net exp R "
        f"(A+B); 90 % CI = uplift ± {z:.3f} × SE of a paired session-clustered bootstrap "
        f"({i7.bootstrap_reps:,} resamples, seed {rc.seed}).",
        "",
        "Candidate only if: (1) net exp > 0 R on A+B, (2) the same sign in A and B, "
        f"(3) N ≥ {i7.min_trades}, (4) uplift > 0 with the CI lower bound > 0.",
        "",
        "| config | filter | N A | exp A R | N B | exp B R | N A+B | win | exp A+B R | bps | PF | max DD R | uplift R | 90 % CI | verdict |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    reasons: list[str] = []
    for c in i7.filter_configs:
        x = tr.filter(pl.col("config") == c)
        for f in ["none", *i7.filters]:
            y = x if f == "none" else x.filter(pl.col(f))
            st = by_window(y)
            a, b, ab = st["A"], st["B"], st["A+B"]
            lab = "unfiltered" if f == "none" else f"{f} {FILTER_NAMES[f]}"
            base = (
                f"| `{c}` | {lab} | {a.n} | {_f(a.exp_r) if a.n else ''} | {b.n} | "
                f"{_f(b.exp_r) if b.n else ''} | {ab.n} | "
                + (f"{ab.win_rate:.1%} | {_f(ab.exp_r)} | {ab.exp_bps:+.1f} | {ab.pf:.2f} | {ab.max_dd_r:.1f} |"
                   if ab.n else " | | | | |")
            )  # fmt: skip
            if f == "none":
                L.append(base + " | | |")
                continue
            up, se, lo, hi, nd = uplift_ci(x, f, i7.bootstrap_reps, rc.seed, z)
            ok, why = verdict(st, up, lo, i7.min_trades)
            signs = a.n and b.n and np.sign(a.exp_r) != np.sign(b.exp_r)
            L.append(base + f" {_f(up)} | [{_f(lo)}, {_f(hi)}] | "
                     + ("**CANDIDATE**" if ok else "**rejected**") + " |")  # fmt: skip
            extra = " A and B also differ in sign." if signs and "sign differs" not in why else ""
            reasons.append(f"- `{c}` {f}: {'CANDIDATE' if ok else 'rejected'} — {why}.{extra}"
                           + (f" ({nd} resamples without a kept trade dropped.)" if nd else ""))  # fmt: skip
            ds = stats_of(x.filter(~pl.col(f)))
            out["step2"][f"{c} {f}"] = {
                "n": ab.n, "n_a": a.n, "n_b": b.n, "exp_r": ab.exp_r, "exp_a": a.exp_r,
                "exp_b": b.exp_r, "exp_bps": ab.exp_bps, "win": ab.win_rate, "uplift": up,
                "se": se, "ci": [lo, hi], "candidate": ok, "why": why, "dropped_n": ds.n,
                "dropped_exp_r": ds.exp_r, "resamples_dropped": nd,
            }  # fmt: skip
    L += ["", *reasons, ""]
    n_cand = sum(1 for v in out["step2"].values() if v["candidate"])
    L += [f"**Result: {n_cand} of {len(out['step2'])} filtered configurations meet the "
          "pre-registered criterion.**", ""]  # fmt: skip
    L += ["### Kept vs dropped trades (A+B)", "", HEAD]
    for c in i7.filter_configs:
        x = tr.filter(pl.col("config") == c)
        for f in i7.filters:
            L.append(_row(f"`{c}` {f} kept", x.filter(pl.col(f))))
            L.append(_row(f"`{c}` {f} dropped", x.filter(~pl.col(f))))
    L += ["", "### The two configurations by UTC-session relation and IB width (descriptive)", ""]
    L += _table(tr.filter(pl.col("config").is_in(i7.filter_configs)), f"{prim}_rel", RELS,
                list(i7.filter_configs), "both pooled")  # fmt: skip
    L += [""] + _table(tr.filter(pl.col("config").is_in(i7.filter_configs)), f"{prim}_narrow",
                       NARROW, list(i7.filter_configs), "both pooled") + [""]  # fmt: skip
    syms = cfg.iteration5.symbols
    L += ["### Per symbol, A+B (N / net exp R)", "",
          "| config filter | " + " | ".join(syms) + " |", "|---|" + "---|" * len(syms)]  # fmt: skip
    for c in i7.filter_configs:
        x = tr.filter(pl.col("config") == c)
        for f in ["none", *i7.filters]:
            y = x if f == "none" else x.filter(pl.col(f))
            cells = []
            for s in syms:
                g = stats_of(y.filter(pl.col("symbol") == s))
                cells.append(f"{g.n} / {_f(g.exp_r)}" if g.n else "0")
            L.append(f"| `{c}` {'unfiltered' if f == 'none' else f} | " + " | ".join(cells) + " |")
    L.append("")
    out["candidates"] = n_cand
    out["cumulative_configs"] = i7.prior_configs + len(i7.filter_configs) * len(i7.filters)
    return "\n".join(L) + "\n", out


# --------------------------------------------------------------------------- charts


def pick_examples(tr: pl.DataFrame, cfg: AppConfig) -> list[tuple[str, str, dict[str, Any]]]:
    """G1: from the trades G1 drops; G2: from the trades G2 drops in addition to G1 (with but
    not narrow). Per set the best, the worst and the one nearest the median net R; both
    configurations pooled, one per distinct symbol + decision time."""
    x = tr.filter(pl.col("config").is_in(cfg.iteration7.filter_configs))
    sets = {"G1": x.filter(~pl.col("G1")), "G2": x.filter(pl.col("G1") & ~pl.col("G2"))}
    picks: list[tuple[str, str, dict[str, Any]]] = []
    for f, d in sets.items():
        d = d.sort("net_r_default", "symbol", "decision_ts", "config")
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
            cache.clear()
            cache[key] = load_window5(kroot, t["symbol"], cfg, t["window"])
        side = "LONG" if t["direction"] > 0 else "SHORT"
        when = _utc(int(t["entry_ts"]), "%Y-%m-%d %H:%M")
        what = "drops" if f == "G1" else "drops beyond G1 (IB not narrow)"
        title = (f"#{n} {f} {what} ({kind}): {t['symbol']} {side} {when} UTC, window {t['window']}, "
                 f"{t['config']}, net {t['net_r_default']:+.2f} R; UTC IB {t['utc_state']} "
                 f"({t['utc_rel']}), {t['utc_narrow']}")  # fmt: skip
        fn = f"trade-{n:02d}-{f}-{kind}.png"
        extra = [(t["utc_hi"], C_SWING, "IB high"), (t["utc_lo"], C_SWING, "IB low")]
        chart_trade(
            t, cache[key], cfg, out_dir / fn, title, [e for e in extra if np.isfinite(e[0])]
        )
        ib_end = int(t["utc_s"]) + cfg.iteration7.ib_minutes * MIN
        rng = (f"range {t['utc_rng']:,.6g} vs 20-session median {t['utc_med']:,.6g} → {t['utc_narrow']}"
               if np.isfinite(t["utc_rng"]) else "IB not available")  # fmt: skip
        L += [
            f"### {n}. {f} ({FILTER_NAMES[f]}) {what} — {kind}: {t['symbol']} {side}, {when} UTC (window {t['window']}, `{t['config']}`)",
            "",
            f"![trade {n}]({out_dir.name}/{fn})",
            "",
            f"- UTC session {_utc(int(t['utc_s']), '%Y-%m-%d')}: IB {_utc(int(t['utc_s']), '%H:%M')}–"
            f"{_utc(ib_end, '%H:%M')} high {t['utc_hi']:,.6g} / low {t['utc_lo']:,.6g} ({rng}); "
            f"at the decision ({_utc(int(t['decision_ts']))}) state **{t['utc_state']}**, "
            f"trade is **{t['utc_rel']}**. London {t['london_rel']}, New York {t['ny_rel']}.",
            f"- POI(s) `{t['pois']}`; entry {t['entry']:,.6g}, stop {t['stop']:,.6g}, TP1 {t['tp1']:,.6g} "
            f"({t['tp1_r']:.2f} R); exit {t['exit_kind']}; net {t['net_r_default']:+.2f} R "
            f"({t['bps_default']:+.1f} bps).",
            "",
        ]
    return "\n".join(L) + "\n"
