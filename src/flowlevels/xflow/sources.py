"""Public trade-stream parsers: one message -> taker trades in BTC (D-061).

Side mapping and units (official docs + live tick test 2026-12-01, docs/DATA_SOURCES.md):
- Coinbase Exchange "matches": `side` is the MAKER order side, so the taker is the opposite
  (`side = "sell"` => taker BUY). Size in BTC. Time ISO-8601 (exchange).
- Bybit v5 linear publicTrade: `S` = side of the taker (Buy / Sell), `v` = BTC, `T` = fill ms.
- OKX v5 "trades": `side` = taker side, `sz` = contracts (x ctVal BTC), `ts` = fill ms; one push
  per taker order and price, `count` matches aggregated, `tradeId` = last id of the aggregation.
- Bitfinex v2 trades: `[ID, MTS, AMOUNT, PRICE]`, AMOUNT > 0 = taker buy; each trade arrives as
  "te" and again as "tu" (same ID): counted once.

`Parsed.gap` marks a detected loss (an id jump, a restart notice): the aggregator then drops
the minute in progress and starts a new session (never a silently incomplete minute).
"""

from __future__ import annotations

import datetime as dt
import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Trade:
    ts: int  # exchange fill time, ms
    buy: bool  # taker side
    qty: float  # BTC


@dataclass
class Parsed:
    trades: list[Trade] = field(default_factory=list)
    seen_ts: int | None = None  # newest exchange timestamp in the message (trade or heartbeat)
    gap: bool = False


def iso_ms(s: str) -> int:
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


class Coinbase:
    name = "coinbase_spot"

    def __init__(self, product: str) -> None:
        self.product = product
        self.last_id: int | None = None

    def subscribe(self) -> str:
        return json.dumps(
            {
                "type": "subscribe",
                "product_ids": [self.product],
                "channels": ["matches", "heartbeat"],
            }
        )

    def parse(self, raw: str | bytes) -> Parsed:
        m: dict[str, Any] = json.loads(raw)
        t, out = m.get("type"), Parsed()
        if t == "error":
            raise RuntimeError(f"coinbase error: {str(m)[:200]}")
        if t in ("match", "last_match"):
            tid = int(m["trade_id"])
            out.seen_ts = iso_ms(m["time"])
            if t == "match":
                if self.last_id is not None and tid != self.last_id + 1:
                    out.gap = tid > self.last_id + 1  # missed trades
                if self.last_id is None or tid > self.last_id:
                    out.trades.append(Trade(out.seen_ts, m["side"] == "sell", float(m["size"])))
            self.last_id = max(tid, self.last_id or tid)
        elif t == "heartbeat":
            out.seen_ts = iso_ms(m["time"])
            last = int(m["last_trade_id"])
            if self.last_id is not None and last > self.last_id:
                out.gap = True  # the heartbeat knows a trade we never received
                self.last_id = last
        return out


class Bybit:
    name = "bybit_perp"

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol

    def subscribe(self) -> str:
        return json.dumps({"op": "subscribe", "args": [f"publicTrade.{self.symbol}"]})

    @staticmethod
    def ping() -> str:
        return json.dumps({"op": "ping"})

    def parse(self, raw: str | bytes) -> Parsed:
        m: dict[str, Any] = json.loads(raw)
        out = Parsed()
        if m.get("op") == "subscribe" and not m.get("success", True):
            raise RuntimeError(f"bybit subscribe failed: {str(m)[:200]}")
        if str(m.get("topic", "")).startswith("publicTrade."):
            out.trades = [Trade(int(d["T"]), d["S"] == "Buy", float(d["v"])) for d in m["data"]]
            out.seen_ts = int(m.get("ts") or max(x.ts for x in out.trades))
        return out


class Okx:
    name = "okx_perp"

    def __init__(self, inst: str, ct_val: float) -> None:
        self.inst, self.ct_val = inst, ct_val
        self.last_id: int | None = None

    def subscribe(self) -> str:
        return json.dumps({"op": "subscribe", "args": [{"channel": "trades", "instId": self.inst}]})

    def parse(self, raw: str | bytes) -> Parsed:
        out = Parsed()
        if raw == "pong":
            return out
        m: dict[str, Any] = json.loads(raw)
        if m.get("event") == "error":
            raise RuntimeError(f"okx error: {str(m)[:200]}")
        if m.get("arg", {}).get("channel") != "trades" or "data" not in m:
            return out
        for d in m["data"]:
            tid, n = int(d["tradeId"]), int(d.get("count") or 1)
            if self.last_id is not None:
                if tid <= self.last_id:
                    continue  # already counted
                if tid - n != self.last_id:
                    out.gap = True  # ids skipped: matches were missed
            self.last_id = tid
            out.trades.append(Trade(int(d["ts"]), d["side"] == "buy", float(d["sz"]) * self.ct_val))
        if out.trades:
            out.seen_ts = max(x.ts for x in out.trades)
        return out


class Bitfinex:
    name = "bitfinex_spot"

    def __init__(self, symbol: str, remember: int = 5000) -> None:
        self.symbol = symbol
        self.chan: int | None = None
        self.seen: deque[int] = deque(maxlen=remember)
        self.seen_set: set[int] = set()

    def subscribe(self) -> str:
        return json.dumps({"event": "subscribe", "channel": "trades", "symbol": self.symbol})

    def _new(self, tid: int) -> bool:
        if tid in self.seen_set:
            return False
        if len(self.seen) == self.seen.maxlen:
            self.seen_set.discard(self.seen[0])
        self.seen.append(tid)
        self.seen_set.add(tid)
        return True

    def parse(self, raw: str | bytes) -> Parsed:
        m = json.loads(raw)
        out = Parsed()
        if isinstance(m, dict):
            ev = m.get("event")
            if ev == "subscribed" and m.get("channel") == "trades":
                self.chan = int(m["chanId"])
            elif ev == "error":
                raise RuntimeError(f"bitfinex error: {str(m)[:200]}")
            elif ev == "info" and m.get("code") in (20051, 20060):
                out.gap = True  # server restart / maintenance: reconnect
            return out
        if not isinstance(m, list) or len(m) < 2 or m[0] != self.chan:
            return out
        if m[1] in ("te", "tu") and len(m) >= 3:
            tid, mts, amount, _ = m[2][:4]
            out.seen_ts = int(mts)
            if self._new(int(tid)):
                out.trades.append(Trade(int(mts), float(amount) > 0, abs(float(amount))))
        elif isinstance(m[1], list):  # snapshot: trades before we connected, ids only
            for tr in m[1]:
                self._new(int(tr[0]))
        return out
