"""Replace a month's partial kline file with the monthly archive once Binance publishes it.

For each symbol: nothing to do when the month file exists and no partial is left; wait while
the monthly archive is not published; otherwise fill the month from the archive (atomic write,
`klines.fill_month`) after checking that every minute of every partial file of that month is
in the archive with the same values. A mismatch aborts that symbol and keeps the partial.
The older partial is deleted only after the month file is in place.

Run daily from cron (`deploy/cron/klines-finalize.sh`); once every symbol is done it is a no-op.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path

import polars as pl

from flowlevels.data import klines
from flowlevels.venues.base import VenueAdapter

log = logging.getLogger(__name__)
REL_TOL = 1e-9


class PartialMismatchError(RuntimeError):
    pass


def check_against_partials(partials: list[Path], cols: list[str]) -> Callable[[pl.DataFrame], None]:
    """A `fill_month` check: every partial minute present in the new frame, values equal."""

    def check(new: pl.DataFrame) -> None:
        for p in partials:
            old = pl.read_parquet(p, columns=cols)
            j = old.join(new.select(cols), on="minute_ts", how="left", suffix="_new")
            missing = j.filter(pl.col(f"{cols[1]}_new").is_null()).height
            bad = 0
            for c in cols[1:]:
                a, b = pl.col(c), pl.col(f"{c}_new")
                bad += j.filter(
                    b.is_not_null() & ((a - b).abs() > REL_TOL * a.abs().clip(1.0, None))
                ).height
            log.info("%s: %d minutes, %d missing in archive, %d value mismatches",
                     p.name, old.height, missing, bad)  # fmt: skip
            if missing or bad:
                raise PartialMismatchError(f"{p.name}: {missing} minutes missing, {bad} mismatches")

    return check


async def finalize_month(
    adapter: VenueAdapter,
    root: Path,
    symbols: list[str],
    year: int,
    month: int,
    published: Callable[[str], Awaitable[bool]],
    cols: list[str] = klines.TAKER_COLS,
) -> dict[str, str]:
    """Per symbol: "done" (already complete), "pending" (archive not published yet),
    "filled" (archive stored, partials removed), "mismatch" or "error" (partial kept)."""
    last = dt.date(year + (month == 12), month % 12 + 1, 1) - dt.timedelta(days=1)
    full_name = f"{year:04d}-{month:02d}.parquet"
    out: dict[str, str] = {}
    for s in symbols:
        partials = klines.partial_files(root, s, year, month)
        if (root / s / full_name).exists():
            for p in partials:  # leftover from an interrupted run: the month file is in place
                p.unlink(missing_ok=True)
            out[s] = "done"
            continue
        if not await published(s):
            out[s] = "pending"
            continue
        try:
            check = check_against_partials(partials, cols)
            path = await klines.fill_month(adapter, root, s, year, month, last, cols, check)
        except PartialMismatchError as exc:
            log.error("%s %04d-%02d: archive differs from the partial, partial kept: %s",
                      s, year, month, exc)  # fmt: skip
            out[s] = "mismatch"
            continue
        if path is None or path.name != full_name:
            out[s] = "error"
            continue
        n = pl.scan_parquet(path).select(pl.len()).collect().item()
        log.info("%s %04d-%02d: month file stored (%d minutes of %d)", s, year, month, n,
                 last.day * 1440)  # fmt: skip
        out[s] = "filled"
    return out
