"""Manual call journal of the replicated trader ("Profesor") and the comparison with the paper
variants (ITERATION-8 step 4, DECISIONS D-057).

Calls are typed in by the owner (CLI `flowlevels calls ...`); nothing is scraped. A call MATCHES
a variant's signal when: same symbol and side, the signal (= the variant's trade entry) is
within +/- `iteration8.match_window_h` hours of the call time, and the entry price or the sweep /
setup extreme lies inside the call's zone +/- `match_zone_tol_k_atr` x ATR(1h) (the ATR stored
with our trade, i.e. at our entry). If several signals match, the nearest in time is taken.

The call's own outcome (only with entry, stop and target) is replayed on the stored 1m candles:
filled at the first minute from the call time whose range contains the entry, then stop before
target within a minute; gross R (the call has no cost model), unresolved after 7 days = open.

Kinds (D-070): an "entry" is a trade he takes (the default; every call logged before D-070); a
"plan" is a zone he announces before price gets there (zone, side, time; entry / SL / TP usually
empty). A plan matches a variant's signal whose entry is within PLAN_HORIZON_H hours AFTER the
plan time (same zone rule); plans are shown with their matches but are not counted in the match
rate, which stays "our signals vs his entries".
"""

from __future__ import annotations

import csv
import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from flowlevels.config import AppConfig
from flowlevels.paper.store import Store

MIN, HOUR, DAY = 60_000, 3_600_000, 86_400_000
FIELDS = ("ts_utc", "symbol", "side", "zone_low", "zone_high", "entry", "sl", "tp", "note",
          "source")  # fmt: skip
OUTCOME_DAYS = 7
KINDS = ("entry", "plan")
PLAN_HORIZON_H = 48


def parse_ts(s: str) -> int:
    """'2026-11-27 15:07', '2026-11-27T15:07[:ss][Z|+00:00]' (UTC) -> epoch ms."""
    x = s.strip().replace("Z", "+00:00")
    d = dt.datetime.fromisoformat(x)
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.UTC)
    return int(d.astimezone(dt.UTC).timestamp() * 1000)


def norm_symbol(s: str) -> str:
    x = s.strip().upper().replace("/", "").replace("-", "")
    return x if x.endswith("USDT") else x + "USDT"


def parse_zone(z: str) -> tuple[float, float]:
    """'LOW-HIGH' (either order) -> (low, high)."""
    parts = [p for p in z.replace(" ", "").split("-") if p]
    if len(parts) != 2:
        raise ValueError(f"zone must be LOW-HIGH, got {z!r}")
    a, b = float(parts[0]), float(parts[1])
    return min(a, b), max(a, b)


def _opt(x: Any) -> float | None:
    if x is None or (isinstance(x, str) and not x.strip()):
        return None
    return float(x)


def add_call(
    store: Store,
    ts: str | int,
    symbol: str,
    side: str,
    zone: tuple[float, float],
    entry: float | None = None,
    sl: float | None = None,
    tp: float | None = None,
    note: str = "",
    source: str = "",
    kind: str = "entry",
) -> int:
    sd = side.strip().lower()
    if sd not in ("long", "short"):
        raise ValueError(f"side must be long or short, got {side!r}")
    kd = (kind or "entry").strip().lower()
    if kd not in KINDS:
        raise ValueError(f"kind must be entry or plan, got {kind!r}")
    t = ts if isinstance(ts, int) else parse_ts(ts)
    lo, hi = min(zone), max(zone)
    with store.tx() as db:
        cur = db.execute(
            "INSERT INTO profesor_calls (ts_utc, symbol, side, zone_low, zone_high, entry, sl, "
            "tp, note, source, created_ts, kind) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (t, norm_symbol(symbol), sd, lo, hi, entry, sl, tp, note, source,
             int(dt.datetime.now(dt.UTC).timestamp() * 1000), kd),
        )  # fmt: skip
        return int(cur.lastrowid or 0)


def import_csv(store: Store, path: Path) -> int:
    """CSV with a header: ts_utc, symbol, side, zone (LOW-HIGH) or zone_low + zone_high, and
    optional entry, sl, tp, note, source, kind (entry | plan). Returns the number of rows added."""
    n = 0
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            r = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            if r.get("zone"):
                zone = parse_zone(r["zone"])
            else:
                zone = (float(r["zone_low"]), float(r["zone_high"]))
            add_call(store, r["ts_utc"], r["symbol"], r["side"], zone, _opt(r.get("entry")),
                     _opt(r.get("sl")), _opt(r.get("tp")), r.get("note", ""),
                     r.get("source", ""), r.get("kind") or "entry")  # fmt: skip
            n += 1
    return n


def calls(store: Store) -> list[dict[str, Any]]:
    try:
        rows = store.rows("SELECT * FROM profesor_calls ORDER BY ts_utc, id")
    except Exception:  # table not created yet (engine not restarted since D-057)
        return []
    for r in rows:  # a read-only reader of a database not migrated yet: every call = entry
        r["kind"] = r.get("kind") or "entry"
    return rows


def is_plan(c: dict[str, Any]) -> bool:
    return c.get("kind") == "plan"


# --------------------------------------------------------------------------- matching


def matches(c: dict[str, Any], t: dict[str, Any], cfg: AppConfig) -> bool:
    i8 = cfg.iteration8
    if str(t["symbol"]) != str(c["symbol"]):
        return False
    if (1 if c["side"] == "long" else -1) != int(t["direction"]):
        return False
    dt_ = int(t["entry_ts"]) - int(c["ts_utc"])
    if is_plan(c):  # a plan: our entry in the PLAN_HORIZON_H hours after it
        if not 0 <= dt_ <= PLAN_HORIZON_H * HOUR:
            return False
    elif abs(dt_) > i8.match_window_h * HOUR:
        return False
    tol = i8.match_zone_tol_k_atr * float(t.get("atr1h") or 0.0)
    lo, hi = float(c["zone_low"]) - tol, float(c["zone_high"]) + tol
    px = [float(t["entry"])] + ([float(t["extreme"])] if t.get("extreme") is not None else [])
    return any(lo <= p <= hi for p in px)


@dataclass
class Comparison:
    calls: list[dict[str, Any]]  # each with "match": {variant: trade summary | None}
    unmatched: dict[str, list[dict[str, Any]]]  # our signals without a call, per variant
    rates: dict[str, dict[str, Any]]  # variant -> matched, total, rate


SUMMARY = ("id", "variant", "symbol", "direction", "entry_ts", "entry", "stop", "tp1",
           "extreme", "status", "exit_kind", "net_r")  # fmt: skip


def _summary(t: dict[str, Any]) -> dict[str, Any]:
    return {k: t.get(k) for k in SUMMARY}


def compare(store: Store, cfg: AppConfig, data_dir: Path | None = None) -> Comparison:
    """Match every call against the trades of every active variant ledger."""
    cs = calls(store)
    variants = [v["variant"] for v in store.versions()]
    trades: dict[str, list[dict[str, Any]]] = {}
    for v in store.versions():
        trades.setdefault(v["variant"], []).extend(
            store.rows(
                "SELECT id, variant, symbol, direction, entry_ts, entry, stop, tp1, extreme, "
                "atr1h, status, exit_kind, net_r FROM trades WHERE variant=? AND version=? "
                "ORDER BY entry_ts",
                (v["variant"], v["version"]),
            )
        )
    used: dict[str, set[int]] = {v: set() for v in variants}
    out = []
    for c in cs:
        m: dict[str, Any] = {}
        for v in variants:
            hits = [t for t in trades.get(v, []) if matches(c, t, cfg)]
            if hits:
                best = min(hits, key=lambda t: abs(int(t["entry_ts"]) - int(c["ts_utc"])))
                used[v].add(int(best["id"]))
                m[v] = _summary(best)
            else:
                m[v] = None
        his = call_outcome(c, data_dir) if data_dir is not None else None
        out.append({**c, "match": m, "his": his})
    ent = [c for c in out if not is_plan(c)]  # the match rate counts his entries only
    rates = {
        v: {
            "matched": sum(1 for c in ent if c["match"].get(v)),
            "total": len(ent),
            "rate": (sum(1 for c in ent if c["match"].get(v)) / len(ent)) if ent else None,
        }
        for v in variants
    }
    unmatched = {
        v: [_summary(t) for t in trades.get(v, []) if int(t["id"]) not in used[v]] for v in variants
    }
    return Comparison(out, unmatched, rates)


# --------------------------------------------------------------------------- his outcome


def _candles(data_dir: Path, symbol: str, start: int, end: int) -> pl.DataFrame:
    from flowlevels.data import klines
    from flowlevels.paper.feed import conform, load_store

    res = conform(klines.load(data_dir / "klines", symbol, start, end))
    live = load_store(data_dir / "paper" / "klines", symbol, start).filter(
        pl.col("minute_ts") < end
    )
    return pl.concat([res, live]).unique("minute_ts", keep="first").sort("minute_ts")


def replay(c: dict[str, Any], m: pl.DataFrame) -> dict[str, Any] | None:
    """Gross R of a call with entry, sl and tp on 1m candles m (from the call time)."""
    e, sl, tp = c.get("entry"), c.get("sl"), c.get("tp")
    if e is None or sl is None or tp is None:
        return None
    d = 1 if c["side"] == "long" else -1
    r = d * (float(e) - float(sl))
    if r <= 0 or d * (float(tp) - float(e)) <= 0:
        return {"status": "invalid", "r": None}
    filled = False
    for row in m.iter_rows(named=True):
        lo, hi = float(row["low"]), float(row["high"])
        if not filled:
            if lo <= float(e) <= hi:
                filled = True
            else:
                continue
        stop_hit = lo <= float(sl) if d > 0 else hi >= float(sl)
        tgt_hit = hi >= float(tp) if d > 0 else lo <= float(tp)
        if stop_hit:
            return {"status": "stop", "r": -1.0, "ts": int(row["minute_ts"])}
        if tgt_hit:
            return {"status": "target", "r": d * (float(tp) - float(e)) / r,
                    "ts": int(row["minute_ts"])}  # fmt: skip
    return {"status": "open" if filled else "not filled", "r": None}


def call_outcome(c: dict[str, Any], data_dir: Path) -> dict[str, Any] | None:
    if c.get("entry") is None or c.get("sl") is None or c.get("tp") is None:
        return None
    t0 = int(c["ts_utc"]) // MIN * MIN
    try:
        m = _candles(data_dir, str(c["symbol"]), t0, t0 + OUTCOME_DAYS * DAY)
    except Exception:
        return None
    return replay(c, m)


def match_rate_line(store: Store, cfg: AppConfig, variant: str = "e") -> str:
    """One Polish line for the weekly Telegram summary."""
    cmp = compare(store, cfg)
    r = cmp.rates.get(variant)
    if not cmp.calls:
        return f"Zgodność wariantu {variant} z callami Profesora: brak zapisanych calli"
    if r is None:
        return f"Zgodność wariantu {variant} z callami Profesora: wariant nieaktywny"
    return (
        f"Zgodność wariantu {variant} z callami Profesora: {r['matched']}/{r['total']} "
        f"({100 * r['rate']:.0f}%)"
    )


# --------------------------------------------------------------------------- e / f / g table

TABLE_VARIANTS = ("e", "f", "g")
PLACED_EXCLUDE = ("no_target", "order_live")  # variant g signal outcomes with no order placed


def variant_table(store: Store, cfg: AppConfig, cmp: Comparison | None = None,
                  variants: tuple[str, ...] = TABLE_VARIANTS) -> list[dict[str, Any]]:  # fmt: skip
    """Side-by-side figures of the Profesor variants (active ledgers): match rate vs the calls,
    trades, win rate and BE share of closed trades, mean net R and mean cost in R per closed
    trade, and the limit fill rate (variant g: filled orders / placed orders)."""
    cmp = cmp or compare(store, cfg)
    vers = {v["variant"]: v for v in store.versions()}
    out = []
    for vid in variants:
        v = vers.get(vid)
        if v is None:
            if any(x.id == vid for x in cfg.paper.variants):  # configured, ledger not started
                out.append({"id": vid, "inactive": True, "match": None, "trades": 0, "closed": 0,
                            "win": None, "be": None, "mean_r": None, "cost_r": None,
                            "fill": None})  # fmt: skip
            continue
        ts = store.rows("SELECT status, net_r, cost_r, exit_kind FROM trades WHERE variant=? "
                        "AND version=?", (vid, v["version"]))  # fmt: skip
        cl = [t for t in ts if t["status"] == "closed" and t["net_r"] is not None]
        fill = None
        if vid == "g":
            sig = store.rows("SELECT outcome FROM signals WHERE variant=? AND version=?",
                             (vid, v["version"]))  # fmt: skip
            placed = [x for x in sig if x["outcome"] not in PLACED_EXCLUDE]
            if placed:
                filled = sum(1 for x in placed if x["outcome"] != "not_filled")
                fill = {"filled": filled, "placed": len(placed), "rate": filled / len(placed)}
        r = cmp.rates.get(vid) or {"matched": 0, "total": len(cmp.calls), "rate": None}
        out.append({
            "id": vid, "key": v["key"], "match": r, "trades": len(ts), "closed": len(cl),
            "win": sum(1 for t in cl if t["net_r"] > 0) / len(cl) if cl else None,
            "be": sum(1 for t in cl if t["exit_kind"] == "tp1+be") / len(cl) if cl else None,
            "mean_r": sum(t["net_r"] for t in cl) / len(cl) if cl else None,
            "cost_r": (sum(t["cost_r"] for t in cl if t["cost_r"] is not None) / len(cl)
                       if cl else None),
            "fill": fill,
        })  # fmt: skip
    return out


def table_lines(rows: list[dict[str, Any]]) -> list[str]:
    """One Polish line per variant for the weekly Telegram summary."""
    from flowlevels.paper.variants import label_of

    def pct(x: float | None) -> str:
        return "–" if x is None else f"{100 * x:.0f}%"

    out = []
    for r in rows:
        if r.get("inactive"):
            out.append(f"{label_of(r['id'])}: jeszcze nie działa (silnik nie uruchomiony ponownie)")
            continue
        m = r["match"]
        line = (f"{label_of(r['id'])}: zgodność z callami {m['matched']}/{m['total']} "
                f"({pct(m['rate'])}) · transakcje {r['trades']} (zamknięte {r['closed']}) · "
                f"trafność {pct(r['win'])} · BE {pct(r['be'])} · śr. "
                + ("–" if r["mean_r"] is None else f"{r['mean_r']:+.2f}R")
                + " netto · koszt "
                + ("–" if r["cost_r"] is None else f"{r['cost_r']:.2f}R")
                + "/transakcję")  # fmt: skip
        if r["id"] == "g":
            f = r["fill"]
            line += " · wypełnienie limitów " + (
                "–" if f is None else f"{f['filled']}/{f['placed']} ({pct(f['rate'])})"
            )
        out.append(line)
    return out
