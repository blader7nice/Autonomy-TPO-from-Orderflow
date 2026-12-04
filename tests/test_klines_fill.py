"""Atomic month-file writes and the monthly-archive finalize step (fake adapter, no network)."""

from __future__ import annotations

import asyncio
import datetime as dt
import os
from pathlib import Path

import polars as pl
import pytest

from flowlevels.data import finalize, klines

MIN = 60_000
COLS = klines.TAKER_COLS
NOV = int(dt.datetime(2026, 11, 1, tzinfo=dt.UTC).timestamp() * 1000)


def _rows(t0: int, n: int, bump: float = 0.0) -> pl.DataFrame:
    i = pl.int_range(0, n, eager=True)
    return pl.DataFrame({"open_time": t0 + i * MIN, "volume": 10.0 + i % 7 + bump,
                         "taker_buy_volume": 4.0 + i % 3})  # fmt: skip


class Fake:
    """Serves day / month frames; `on_download` runs inside every download (mid-fill hook)."""

    def __init__(self, month: pl.DataFrame | None = None) -> None:
        self.month = month
        self.on_download = lambda: None

    async def download_klines_1m_day(self, symbol: str, day: dt.date, dest: Path) -> Path:
        self.on_download()
        t0 = int(dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC).timestamp() * 1000)
        p = dest / f"{day}.parquet"
        _rows(t0, 1440).write_parquet(p)
        return p

    async def download_klines_1m_month(self, symbol: str, y: int, m: int, dest: Path) -> Path:
        self.on_download()
        if self.month is None:
            raise RuntimeError("404")
        p = dest / "month.parquet"
        self.month.write_parquet(p)
        return p

    def read_klines_file(self, p: Path) -> pl.DataFrame:
        return pl.read_parquet(p)


def _fill(fake: Fake, root: Path, last: dt.date, **kw: object) -> Path | None:
    return asyncio.run(klines.fill_month(fake, root, "BTCUSDT", 2026, 11, last, COLS, **kw))  # type: ignore[arg-type]


def test_partial_fill_keeps_old_file_until_new_one_is_in_place(tmp_path: Path) -> None:
    fake = Fake()
    assert _fill(fake, tmp_path, dt.date(2026, 11, 3)).name == "2026-11.partial-03.parquet"  # type: ignore[union-attr]
    seen: list[int] = []
    # a reader during the next fill always sees the old minutes (the mid-fill race, D-058)
    fake.on_download = lambda: seen.append(
        klines.load(tmp_path, "BTCUSDT", NOV, NOV + 40 * 1440 * MIN, COLS).height
    )
    out = _fill(fake, tmp_path, dt.date(2026, 11, 5))
    assert seen and min(seen) == 3 * 1440
    files = sorted(p.name for p in (tmp_path / "BTCUSDT").iterdir())
    assert files == ["2026-11.partial-05.parquet"] and out is not None  # old partial gone, no tmp
    assert klines.load(tmp_path, "BTCUSDT", NOV, NOV + 40 * 1440 * MIN, COLS).height == 5 * 1440


def test_failed_write_leaves_existing_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = Fake()
    _fill(fake, tmp_path, dt.date(2026, 11, 2))

    def boom(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        _fill(fake, tmp_path, dt.date(2026, 11, 4))
    files = sorted(p.name for p in (tmp_path / "BTCUSDT").iterdir())
    assert files == ["2026-11.partial-02.parquet"]  # untouched, temp file removed


def test_finalize_swaps_partial_for_verified_monthly_archive(tmp_path: Path) -> None:
    fake = Fake()
    _fill(fake, tmp_path, dt.date(2026, 11, 29))
    sym = tmp_path / "BTCUSDT"

    async def no(_: str) -> bool:
        return False

    async def yes(_: str) -> bool:
        return True

    def run(published: object) -> dict[str, str]:
        return asyncio.run(finalize.finalize_month(fake, tmp_path, ["BTCUSDT"], 2026, 11,  # type: ignore[arg-type]
                                                   published, COLS))  # type: ignore[arg-type]  # fmt: skip

    assert run(no) == {"BTCUSDT": "pending"}
    # archive that disagrees with the partial: nothing written, the partial stays
    days = [_rows(NOV + d * 1440 * MIN, 1440) for d in range(30)]
    days[4] = _rows(NOV + 4 * 1440 * MIN, 1440, bump=0.5)
    fake.month = pl.concat(days)
    assert run(yes) == {"BTCUSDT": "mismatch"}
    assert [p.name for p in sym.iterdir()] == ["2026-11.partial-29.parquet"]
    # matching archive: the month file replaces the partial; Nov 30 is now covered
    days[4] = _rows(NOV + 4 * 1440 * MIN, 1440)
    fake.month = pl.concat(days)
    assert run(yes) == {"BTCUSDT": "filled"}
    assert [p.name for p in sym.iterdir()] == ["2026-11.parquet"]
    assert klines.load(tmp_path, "BTCUSDT", NOV, NOV + 31 * 1440 * MIN, COLS).height == 30 * 1440
    fake.on_download = lambda: pytest.fail("no download once done")
    assert run(yes) == {"BTCUSDT": "done"}  # later runs are a no-op
