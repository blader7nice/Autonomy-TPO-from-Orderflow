"""Trades -> closed 1-minute rows (taker buy / sell volume, BTC), per connection session.

A minute is emitted only when it was observed in full: a session starts at the first minute
boundary after its first message with a timestamp (the minute in progress at connect is
partial and dropped), and minute m is final once a message with an exchange timestamp
>= m + 60 s + grace arrives. Minutes without trades inside a session are emitted as zeros.
A disconnect or a detected gap drops the minute in progress; the minutes until the next
session starts are missing (a coverage gap, never a guessed value). Exchange time only.
"""

from __future__ import annotations

from flowlevels.xflow.sources import Parsed

MIN = 60_000
Row = tuple[int, float, float, int]  # minute_ts, buy, sell, trades


class MinuteAgg:
    def __init__(self, grace_ms: int) -> None:
        self.grace = grace_ms
        self.cur: dict[int, list[float]] = {}
        self.start: int | None = None  # first full minute of the session
        self.next: int | None = None  # first minute not emitted yet
        self.last_emitted: int | None = None
        self.out: list[Row] = []
        self.late = 0  # trades for an already emitted minute (dropped, counted)

    def break_session(self) -> None:
        self.cur.clear()
        self.start = self.next = None

    def feed(self, p: Parsed) -> None:
        if p.gap:
            self.break_session()
        if p.seen_ts is None:
            return
        if self.start is None:
            s = (p.seen_ts // MIN + 1) * MIN
            if self.last_emitted is not None:
                s = max(s, self.last_emitted + MIN)
            self.start = self.next = s
        for t in p.trades:
            m = t.ts // MIN * MIN
            if m < self.start:
                continue  # partial minute before the session start
            if self.next is not None and m < self.next:
                self.late += 1
                continue
            c = self.cur.setdefault(m, [0.0, 0.0, 0])
            c[0 if t.buy else 1] += t.qty
            c[2] += 1
        self.finalize(p.seen_ts)

    def finalize(self, now_ts: int) -> None:
        if self.next is None:
            return
        boundary = (now_ts - self.grace) // MIN * MIN  # minutes < boundary are complete
        m = self.next
        while m < boundary:
            b, s, n = self.cur.pop(m, [0.0, 0.0, 0])
            self.out.append((m, float(b), float(s), int(n)))
            self.last_emitted = m
            m += MIN
        self.next = m

    def take(self) -> list[Row]:
        out, self.out = self.out, []
        return out
