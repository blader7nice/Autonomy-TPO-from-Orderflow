"""His zones vs ours (research tooling, D-070): for a call or plan at time t, how well his zone
is covered by each of our zone / level types known at t (candles before t only).

Zone types (same side as his zone: supply for a short, demand for a long; not invalidated before
t): H1 / M30 zones (created in the last 7 days) and HTF 4H / D zones (last
`iteration9.htf_runner_days` days), as in variant g (`method9.zones_of`).
Level types: the session volume profile VAH / POC / VAL (from 13:30 UTC of the previous day),
prior-day and prior-week VAH / VAL / POC, naked POCs, and the Asia / London / NY session highs
and lows of the prior and the current UTC day (`method8.liquidity`; a session still running at t
gives its developing high / low).

Measures: a zone's overlap = intersection with his zone / his zone's width (%); a level inside
his zone counts as 100 %. Without overlap: the gap to his zone in ATR(1h) at t. Fresh = not
touched by a 1m candle between its creation (level: the time it became known) and t.
"Brak odpowiednika": no zone of ours overlaps his zone by >= 30 % and no level lies inside it.
A session high / low still developing at t is listed but never counts (at the call it is usually
made by the very move into his zone).

Plans (after t, labelled as outcome): whether price reached his zone within 48 h, the largest
favourable and adverse move from the zone's near edge after that touch (ATR(1h) at t), whether a
1m candle closed beyond its far edge, and which variants (a-g) traded there.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from flowlevels.config import AppConfig
from flowlevels.strategies import method4 as m4
from flowlevels.strategies import method8 as m8
from flowlevels.strategies import method9 as m9

MIN = 60_000
HOUR = 60 * MIN
DAY = 86_400_000
COVER_MIN = 0.30
NEAR_ATR = 3.0  # items listed in the card: overlapping or within 3 x ATR(1h) of his zone
PLAN_H = 48
TOUCH_GAP_MIN = 15  # 1m candles meeting a zone with shorter gaps are one touch
HIS_TOUCH_DAYS = 7  # his zone's own visits are listed for the 7 days before his time

TYPES = {  # summary group -> kinds
    "H1/M30": ("zone_1h", "zone_30m"),
    "HTF 4H/D": ("zone_4h", "zone_1d"),
    "sesja VAH/POC/VAL": ("session_vah", "session_poc", "session_val"),
    "pd/pw VAH/VAL/POC": ("pd_vah", "pd_val", "pd_poc", "pw_vah", "pw_val", "pw_poc"),
    "nPOC": ("npoc",),
    "sesje high/low": tuple(f"{p}{s}_{e}" for p in ("", "pd_") for s in ("asia", "london", "ny")
                            for e in ("hi", "lo")),
}  # fmt: skip
NAMES = {"zone_1h": "strefa 1H", "zone_30m": "strefa 30m", "zone_4h": "strefa 4H",
         "zone_1d": "strefa D", "session_vah": "VAH sesji", "session_poc": "POC sesji",
         "session_val": "VAL sesji", "pd_vah": "pdVAH", "pd_val": "pdVAL", "pd_poc": "pdPOC",
         "pw_vah": "pwVAH", "pw_val": "pwVAL", "pw_poc": "pwPOC", "npoc": "nPOC"}  # fmt: skip
_SES = {"asia": "Azji", "london": "Londynu", "ny": "NY"}


def name_of(kind: str) -> str:
    if kind in NAMES:
        return NAMES[kind]
    pre = kind.startswith("pd_")
    k = kind[3:] if pre else kind
    s, e = k.rsplit("_", 1)
    return f"{'high' if e == 'hi' else 'low'} {_SES.get(s, s)}{' (wczoraj)' if pre else ''}"


def type_of(kind: str) -> str:
    return next((g for g, ks in TYPES.items() if kind in ks), "inne")


def _utc(ms: int | None) -> str | None:
    return (
        None
        if ms is None
        else dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%Y-%m-%d %H:%M")
    )


def _touch(p: Any, lo: float, hi: float, a: int, b: int) -> int | None:
    i0, i1 = (int(v) for v in np.searchsorted(p.ts, [a, b]))
    if i1 <= i0:
        return None
    hit = (p.high[i0:i1] >= lo) & (p.low[i0:i1] <= hi)
    return int(p.ts[i0 + int(np.argmax(hit))]) if hit.any() else None


def touches(p: Any, lo: float, hi: float, d: int, a: int, t: int) -> list[dict[str, Any]]:
    """Every visit of 1m candles in [a, t) to the zone [lo, hi] (D-071): candles meeting the zone
    with gaps of less than TOUCH_GAP_MIN minutes form one touch. Per touch: first / last minute,
    minutes in the zone, penetration from the near edge (share of the zone's width; > 1 = a wick
    beyond the far edge), 1m closes beyond the far edge, and whether it lasts to t (at the call).
    d = the zone's trade side: -1 supply (near edge = low), +1 demand (near edge = high)."""
    i0, i1 = (int(v) for v in np.searchsorted(p.ts, [a, t]))
    if i1 <= i0:
        return []
    hi_, lo_, cl = p.high[i0:i1], p.low[i0:i1], p.close[i0:i1]
    idx = np.flatnonzero((hi_ >= lo) & (lo_ <= hi))
    if not len(idx):
        return []
    ts = p.ts[i0:i1]
    cut = np.flatnonzero(np.diff(ts[idx]) > TOUCH_GAP_MIN * MIN) + 1
    w = max(hi - lo, 1e-9)
    out = []
    for run in np.split(idx, cut):
        s, e = int(run[0]), int(run[-1])
        if d < 0:
            depth = (float(hi_[s : e + 1].max()) - lo) / w
            beyond = int((cl[s : e + 1] > hi).sum())
        else:
            depth = (hi - float(lo_[s : e + 1].min())) / w
            beyond = int((cl[s : e + 1] < lo).sum())
        out.append({"start": _utc(int(ts[s])), "end": _utc(int(ts[e])), "minutes": len(run),
                    "depth": round(depth, 2), "closes_beyond": beyond,
                    "at_call": bool(int(ts[e]) >= t - TOUCH_GAP_MIN * MIN)})  # fmt: skip
    return out


def _gap(lo: float, hi: float, a: float, b: float) -> float:
    """Distance between [lo, hi] and [a, b] (0 when they meet)."""
    return max(0.0, a - hi, lo - b)


def _union(iv: list[tuple[float, float]]) -> float:
    tot, cur = 0.0, None
    for a, b in sorted(iv):
        if cur is None or a > cur[1]:
            if cur is not None:
                tot += cur[1] - cur[0]
            cur = [a, b]
        else:
            cur[1] = max(cur[1], b)
    return tot + (cur[1] - cur[0] if cur is not None else 0.0)


def analyse(c: dict[str, Any], ctx8: m8.Context, ctx9: m9.Context, mm: pl.DataFrame,
            cfg: AppConfig, t: int, atr: float) -> dict[str, Any]:  # fmt: skip
    """Overlap of his zone with every zone / level type of ours known at t (mm = 1m candles
    before t; ctx8 / ctx9 prepared on mm)."""
    p = ctx8.path
    d = 1 if c["side"] == "long" else -1
    zl, zh = float(c["zone_low"]), float(c["zone_high"])
    w = max(zh - zl, 1e-9)
    items: list[dict[str, Any]] = []
    for z in m9.zones_of(mm, ["1h", "30m", "4h", "1d"]):
        age = 7 * DAY if z.tf in ("1h", "30m") else cfg.iteration9.htf_runner_days * DAY
        if z.direction != d or not (t - age <= z.start <= t) or z.invalid <= t:
            continue
        inter = max(0.0, min(zh, z.high) - max(zl, z.low))
        gap = _gap(zl, zh, z.low, z.high)
        if inter <= 0 and gap > NEAR_ATR * atr:
            continue
        tch = _touch(p, z.low, z.high, z.start, t)
        hist = touches(p, z.low, z.high, d, z.start, t)
        items.append({"touches": hist, "prior_touches": sum(1 for x in hist if not x["at_call"]),
                      "kind": f"zone_{z.tf}", "low": z.low, "high": z.high, "known_from": _utc(z.start),
                      "overlap": round(inter / w, 3), "inter": (max(zl, z.low), min(zh, z.high)) if inter > 0 else None,
                      "dist_atr": None if inter > 0 else round(gap / atr, 2) if atr > 0 else None,
                      "fresh": tch is None, "first_touch": _utc(tch)})  # fmt: skip
    lv: list[tuple[str, float, int]] = []
    vp = m9.session_vp(ctx9, cfg, t)
    if vp is not None:
        lv += [("session_vah", vp.vah, t), ("session_poc", vp.poc, t), ("session_val", vp.val, t)]
    d0 = t // DAY * DAY
    va = ctx8.lv.day.get(d0)
    if va is not None:
        lv += [("pd_vah", va.vah, d0), ("pd_val", va.val, d0), ("pd_poc", va.poc, d0)]
    w0 = m4.week_start(d0)
    wa = ctx8.lv.week.get(w0)
    if wa is not None:
        lv += [("pw_vah", wa.vah, w0), ("pw_val", wa.val, w0), ("pw_poc", wa.poc, w0)]
    for np_ in ctx8.npoc.get(d0, []):
        lv.append(("npoc", float(np_.near), d0))
    for x in m8.liquidity(ctx8, cfg, t):
        if x.kind.endswith(("_hi", "_lo")):
            lv.append((x.kind, float(x.price), x.known))  # known -1: developing
    for kind, px, known in lv:
        inside = zl <= px <= zh
        gap = _gap(zl, zh, px, px)
        if not inside and gap > NEAR_ATR * atr:
            continue
        tch = _touch(p, px, px, known + 1, t) if 0 <= known < t else None
        items.append({"kind": kind, "price": px,
                      "known_from": "rozwijający się" if known < 0 else _utc(known) if known < t else "przy callu",
                      "overlap": 1.0 if inside else 0.0,
                      "dist_atr": None if inside else round(gap / atr, 2) if atr > 0 else None,
                      "fresh": None if known < 0 or known >= t else tch is None,
                      "first_touch": _utc(tch)})  # fmt: skip
    for it in items:
        it["name"], it["type"] = name_of(it["kind"]), type_of(it["kind"])
    zones = [it for it in items if "low" in it]
    cover = _union([it.pop("inter") for it in zones if it.get("inter")]) / w
    for it in zones:
        it.pop("inter", None)
    # a developing session high / low counts as context only: at the call it is usually the
    # very move into his zone (circular), so it is never his zone's counterpart
    for it in items:
        it["developing"] = it["known_from"] == "rozwijający się"
    good = sorted((it for it in items if it["overlap"] >= COVER_MIN and not it["developing"]),
                  key=lambda it: (-it["overlap"], "price" in it))  # fmt: skip
    by_type: dict[str, Any] = {}
    for g in TYPES:
        mine = [it for it in items if it["type"] == g]
        if not mine:
            by_type[g] = None
            continue
        best = max(
            mine, key=lambda it: (not it["developing"], it["overlap"], -(it["dist_atr"] or 0.0))
        )
        by_type[g] = {"covered": best["overlap"] >= COVER_MIN and not best["developing"],
                      "best": best["name"] + (" (rozwijający się)" if best["developing"] else ""),
                      "overlap": best["overlap"], "dist_atr": best["dist_atr"],
                      "fresh": best["fresh"]}  # fmt: skip
    names = list(dict.fromkeys(it["name"] for it in good))
    if not good:
        badge = "brak odpowiednika"
    elif cover >= COVER_MIN or any("low" in it for it in good):
        badge = f"pokrycie {100 * cover:.0f}% · " + " + ".join(names[:3])
    else:
        badge = "poziom w strefie · " + " + ".join(names[:3])
    items.sort(
        key=lambda it: (-it["overlap"], it["dist_atr"] if it["dist_atr"] is not None else 0.0)
    )
    return {"zone": [zl, zh], "atr1h": atr, "zone_cover": round(cover, 3), "counterpart": bool(good),
            "badge": badge, "names": names, "by_type": by_type, "items": items,
            "his_touches": touches(p, zl, zh, d, t - HIS_TOUCH_DAYS * DAY, t)}  # fmt: skip


# --------------------------------------------------------------------------- plans (after t)


def plan_outcome(c: dict[str, Any], p: Any, t: int, atr: float, trades: list[dict[str, Any]],
                 cfg: AppConfig) -> dict[str, Any]:  # fmt: skip
    """After the plan time (outcome, not a feature): reach within 48 h, MFE / MAE from the near
    edge in ATR(1h), far edge broken (1m close beyond it), variants that traded there."""
    from flowlevels.paper.calls import matches

    d = 1 if c["side"] == "long" else -1
    zl, zh = float(c["zone_low"]), float(c["zone_high"])
    near, far = (zl, zh) if d < 0 else (zh, zl)
    end = t + PLAN_H * HOUR
    tch = _touch(p, zl, zh, t, end)
    out: dict[str, Any] = {"horizon_h": PLAN_H, "reached": tch is not None, "reach_ts": _utc(tch),
                           "hours_to_reach": None if tch is None else round((tch - t) / HOUR, 2),
                           "mfe_atr": None, "mae_atr": None, "far_broken": None,
                           "data_end": _utc(int(p.ts[-1]) + MIN) if len(p.ts) else None}  # fmt: skip
    if tch is not None:
        i0, i1 = (int(v) for v in np.searchsorted(p.ts, [tch, end]))
        fav = p.low[i0:i1].min() if d < 0 else p.high[i0:i1].max()
        adv = p.high[i0:i1].max() if d < 0 else p.low[i0:i1].min()
        out["mfe_atr"] = round(max(0.0, d * (fav - near)) / atr, 2) if atr > 0 else None
        out["mae_atr"] = round(max(0.0, -d * (adv - near)) / atr, 2) if atr > 0 else None
        cl = p.close[i0:i1]
        br = np.nonzero(cl > far if d < 0 else cl < far)[0]
        out["far_broken"] = _utc(int(p.ts[i0 + int(br[0])])) if len(br) else None
    hits: dict[str, list[dict[str, Any]]] = {}
    pc = {**c, "kind": "plan"}
    for tr in trades:
        if matches(pc, tr, cfg):
            hits.setdefault(str(tr["variant"]), []).append(
                {"id": tr["id"], "entry_ts": _utc(int(tr["entry_ts"])), "entry": tr["entry"],
                 "status": tr.get("status"), "net_r": tr.get("net_r")})  # fmt: skip
    out["variants"] = hits
    return out


# --------------------------------------------------------------------------- 5m chart


def chart_5m(c: dict[str, Any], m: pl.DataFrame, ov: dict[str, Any], t: int, path: Path) -> None:
    """5m chart of a "brak odpowiednika" case: his zone vs our zones / levels near it at t
    (18 h before to 6 h after t; the part after t is shaded)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from flowlevels import chartstyle as cs

    step = 5 * MIN
    a, b = t - 18 * HOUR, t + 6 * HOUR
    bb = m4.make_bars(m.filter((pl.col("minute_ts") >= a) & (pl.col("minute_ts") < b)), step)
    fig, ax = plt.subplots(figsize=(12, 6), dpi=110)
    cs.dark_axes(fig, ax)
    if not len(bb.ts):
        fig.savefig(path)
        plt.close(fig)
        return
    x = (bb.ts - bb.ts[0]) / step
    cs.draw_candles(ax, x, bb.o, bb.h, bb.l, bb.c, width=0.7, wick_lw=0.6, border_lw=0.4)
    xt = (t - int(bb.ts[0])) / step
    ax.axvspan(xt, float(x[-1]) + 1, color=cs.MUTED, alpha=0.08, zorder=0)
    ax.axvline(xt, color=cs.MUTED, lw=0.8, ls=":")
    zl, zh = ov["zone"]
    ax.axhspan(zl, zh, color=cs.color("amber"), alpha=0.25, zorder=1)
    ax.text(0.5, zh, f"  jego strefa {zl:,.0f}–{zh:,.0f} ({c['side']})", color=cs.TEXT, fontsize=8,
            va="bottom")  # fmt: skip
    col = cs.RED if c["side"] == "short" else cs.GREEN
    for it in ov["items"][:12]:
        if "low" in it:
            ax.axhspan(it["low"], it["high"], color=col, alpha=0.10, zorder=1)
            ax.text(float(x[-1]), it["high"], f"{it['name']} {it['overlap']:.0%} ", color=cs.TEXT2,
                    fontsize=7, ha="right", va="bottom")  # fmt: skip
        else:
            ax.axhline(it["price"], color=cs.MUTED, lw=0.8, ls="--")
            ax.text(float(x[-1]), it["price"], f"{it['name']} ", color=cs.TEXT2, fontsize=7,
                    ha="right", va="bottom")  # fmt: skip
    lo = min(float(bb.l.min()), zl)
    hi = max(float(bb.h.max()), zh)
    pad = 0.05 * (hi - lo)
    ax.set_ylim(lo - pad, hi + pad)
    ticks = [i for i, s in enumerate(bb.ts) if int(s) % (3 * HOUR) == 0]
    ax.set_xticks([float(x[i]) for i in ticks])
    ax.set_xticklabels([_utc(int(bb.ts[i]))[5:] for i in ticks], fontsize=7)  # type: ignore[index]
    ax.set_title(f"#{c['id']} {c['symbol']} {c.get('kind', 'entry')} {_utc(t)} UTC — brak odpowiednika "
                 f"(5m; po prawej od linii: po callu)", fontsize=9)  # fmt: skip
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
