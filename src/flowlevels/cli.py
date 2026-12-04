"""flowlevels command-line entry point."""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import logging
import sys
from collections.abc import Callable, Coroutine
from typing import Any

from flowlevels import __version__
from flowlevels.config import AppConfig, config_hash, git_commit, load_config
from flowlevels.settings import Settings, load_settings


def _setup() -> tuple[Settings, AppConfig]:
    settings = load_settings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    return settings, load_config(settings.config_path)


def _adapter(settings: Settings) -> Any:
    from flowlevels.venues.binance import BinanceUSDM

    return BinanceUSDM(
        rest_url=settings.binance_rest_url,
        ws_url=settings.binance_ws_url,
        vision_url=settings.binance_vision_url,
        weight_budget_1m=settings.binance_rest_weight_budget_1m,
    )


def _run(coro: Coroutine[Any, Any, int]) -> int:
    return asyncio.run(coro)


def _cmd_info(_: argparse.Namespace) -> int:
    settings, cfg = _setup()
    print(f"flowlevels {__version__}")
    print(f"commit      {git_commit()}")
    print(f"config      {settings.config_path} (v{cfg.version}, hash {config_hash(cfg)})")
    print(f"data_dir    {settings.data_dir}")
    print(f"symbols     {', '.join(cfg.symbols)}")
    return 0


def _cmd_verify_api(args: argparse.Namespace) -> int:
    from flowlevels.venues.verify import verify_api

    settings, _ = _setup()

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            checks = await verify_api(adapter, args.symbols, settings.data_dir / "tmp_verify")
        finally:
            await adapter.aclose()
        out = settings.data_dir / "reports" / f"verify-api-{dt.date.today()}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps([c.__dict__ for c in checks], indent=2, default=str))
        for c in checks:
            print(f"{'PASS' if c.ok else 'FAIL'}  {c.name}")
            print("      " + json.dumps(c.detail, default=str)[:600])
        print(f"\nFull details: {out}")
        return 0 if all(c.ok for c in checks) else 1

    return _run(go())


def _cmd_bootstrap(args: argparse.Namespace) -> int:
    from flowlevels.data.bootstrap import render_bootstrap_md, run_days, write_report
    from flowlevels.data.pipeline import last_complete_days
    from flowlevels.data.storage import ParquetStore

    settings, cfg = _setup()

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            rep = await run_days(
                adapter,
                ParquetStore(settings.data_dir),
                cfg,
                args.symbols,
                last_complete_days(args.days),
                settings.data_dir / "tmp_raw",
                keep_raw=args.keep_raw,
                force=args.force,
            )
        finally:
            await adapter.aclose()
        md = render_bootstrap_md(rep)
        p = write_report(rep, md, settings.data_dir / "reports", f"bootstrap-{dt.date.today()}")
        print(md)
        print(f"Report: {p}")
        bad = [r for r in rep["days_report"] if r["status"] == "error"]
        return 1 if bad else 0

    return _run(go())


def holdout_days_in(cfg: AppConfig, days: list[dt.date]) -> list[dt.date]:
    """Days of `days` inside the hold-out window (must be empty for any aggTrade run)."""
    return [d for d in days if cfg.plan.holdout_start <= d <= cfg.plan.holdout_end]


def _cmd_bootstrap_range(args: argparse.Namespace) -> int:
    """ITERATION-4: aggTrades -> 1m footprint for an explicit date range, month by month,
    streamed in batches (bounded memory), raw deleted per day. Refuses hold-out days."""
    from flowlevels.data.bootstrap import render_bootstrap_md, run_days, write_report
    from flowlevels.data.storage import ParquetStore

    settings, cfg = _setup()
    start, end = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)
    days = [start + dt.timedelta(days=i) for i in range((end - start).days + 1)]
    bad = holdout_days_in(cfg, days)
    if bad:
        print(f"REFUSED: {len(bad)} day(s) inside the hold-out ({bad[0]} .. {bad[-1]})")
        return 2
    i4 = cfg.iteration4

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            rep = await run_days(
                adapter,
                ParquetStore(settings.data_dir),
                cfg,
                args.symbols,
                days,
                settings.data_dir / "tmp_raw",
                chunk_rows=args.chunk_rows or i4.chunk_rows,
                max_disk_pct=i4.max_disk_pct,
                by_month=True,
            )
        finally:
            await adapter.aclose()
        md = render_bootstrap_md(rep)
        md += f"\nPeak RSS {rep['peak_rss_gb']} GB; stopped: {rep['stopped'] or 'no'}.\n"
        p = write_report(rep, md, settings.data_dir / "reports", f"bootstrap-range-{start}-{end}")
        print(md[-3000:])
        print(f"Report: {p}")
        errs = [r for r in rep["days_report"] if r["status"] in ("error", "missing")]
        return 1 if errs or rep["stopped"] else 0

    return _run(go())


def _cmd_validate_klines(args: argparse.Namespace) -> int:
    from flowlevels.data.bootstrap import render_klines_md, validate_klines, write_report
    from flowlevels.data.pipeline import last_complete_days
    from flowlevels.data.storage import ParquetStore

    settings, _ = _setup()

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            rep = await validate_klines(
                adapter,
                ParquetStore(settings.data_dir),
                args.symbols,
                last_complete_days(args.days),
                settings.data_dir / "tmp_raw",
            )
        finally:
            await adapter.aclose()
        md = render_klines_md(rep)
        p = write_report(rep, md, settings.data_dir / "reports", f"klines-{dt.date.today()}")
        print(md)
        print(f"Report: {p}")
        return 0

    return _run(go())


def _cmd_live(args: argparse.Namespace) -> int:
    from flowlevels.data.bootstrap import write_report
    from flowlevels.data.storage import ParquetStore
    from flowlevels.live.collector import run_collector

    settings, cfg = _setup()

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            rep = await run_collector(
                adapter,
                cfg,
                ParquetStore(settings.data_dir),
                args.symbols,
                duration_s=args.duration or None,
                resume=not args.no_resume,
            )
        finally:
            await adapter.aclose()
        md = "# Live smoke\n\n```json\n" + json.dumps(rep, indent=2, default=str) + "\n```\n"
        p = write_report(
            rep, md, settings.data_dir / "reports", f"live-{dt.datetime.now(dt.UTC):%Y%m%dT%H%M}"
        )
        print(md)
        print(f"Report: {p}")
        return 0

    return _run(go())


def _cmd_levels(args: argparse.Namespace) -> int:
    from flowlevels.data.storage import ParquetStore
    from flowlevels.levels.report import levels_at, parse_ts, render_levels

    settings, cfg = _setup()
    print(
        render_levels(
            levels_at(ParquetStore(settings.data_dir), cfg, args.symbol, parse_ts(args.ts))
        )
    )
    return 0


def _cmd_footprint(args: argparse.Namespace) -> int:
    from flowlevels.data.storage import ParquetStore
    from flowlevels.levels.report import parse_ts, render_footprint

    settings, cfg = _setup()
    print(
        render_footprint(
            ParquetStore(settings.data_dir), cfg, args.symbol, parse_ts(args.ts), args.res
        )
    )
    return 0


def _cmd_sanity_plots(args: argparse.Namespace) -> int:
    from pathlib import Path

    from flowlevels.data.quality import Exclusions
    from flowlevels.data.storage import ParquetStore
    from flowlevels.levels.report import pick_days, sanity_plot

    settings, cfg = _setup()
    store = ParquetStore(settings.data_dir)
    excl = Exclusions(holes=[])
    extra = [dt.date.fromisoformat(d) for d in args.day]
    for sym in args.symbols:
        days = pick_days(store, sym, args.n_days, args.seed, cfg.levels, excl)
        for day in sorted(set(days) | set(extra)):
            print(sanity_plot(store, cfg, sym, day, Path(args.out)))
    print(excl.summary())
    return 0


def _cmd_levels_stats(args: argparse.Namespace) -> int:
    from pathlib import Path

    from flowlevels.data.storage import ParquetStore
    from flowlevels.levels.stats import collect, render

    settings, cfg = _setup()
    stats, excl = collect(ParquetStore(settings.data_dir), cfg, args.symbols)
    text = render(stats, excl, cfg, args.title)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text)
        print(f"Report: {args.out}")
    print(text)
    return 0


def _cmd_backtest(args: argparse.Namespace) -> int:
    from pathlib import Path

    import yaml

    from flowlevels.data.quality import load_repairs
    from flowlevels.data.storage import ParquetStore
    from flowlevels.research import backtest, report

    settings, cfg = _setup()
    store = ParquetStore(settings.data_dir)
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    trades, meta = backtest.run(store, cfg, args.symbols)
    meta |= {
        "run_id": run_id,
        "kind": "tuning",
        "commit": git_commit(),
        "config_hash": config_hash(cfg),
        "created_utc": report.created(),
        "symbols": args.symbols,
        "repairs": [
            f"{r['symbol']} {r['day']} ({r['check']['fills']} fills, "  # type: ignore[index]
            f"{r['check']['interior_minutes']} minutes kline-exact)"  # type: ignore[index]
            for s in args.symbols
            for r in load_repairs(store, s)
        ],
    }
    md, summary = report.render(trades, meta, cfg)
    trades.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    (out / "meta.json").write_text(json.dumps(meta | {"summary": summary}, indent=2, default=str))
    (out / "REPORT.md").write_text(md)
    if args.copy_to:
        Path(args.copy_to).mkdir(parents=True, exist_ok=True)
        (Path(args.copy_to) / f"REPORT-{run_id}.md").write_text(md)
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_iteration1(args: argparse.Namespace) -> int:
    from pathlib import Path

    import yaml

    from flowlevels.data.quality import Exclusions
    from flowlevels.data.storage import ParquetStore
    from flowlevels.research import iteration1, iteration1_report
    from flowlevels.research.backtest import load_symbol, tuning_days

    settings, cfg = _setup()
    store = ParquetStore(settings.data_dir)
    if args.median_only:
        # Zones only (no outcomes): the frozen setup-filter threshold (ITERATION-1).
        days = tuning_days(store, args.symbols, cfg.research.tuning_days)
        ex = Exclusions(holes=[])
        ss = [load_symbol(store, cfg, s, days, ex).sessions for s in args.symbols]
        n = sum(len(sz.zones) for x in ss for sz in x.values())
        print(f"static zones: {n}, median score: {iteration1.zone_score_median(ss):g}")
        return 0
    if cfg.iteration1.min_zone_score is None:
        print("iteration1.min_zone_score must be frozen in the config first (--median-only)")
        return 2
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-it1-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    trades, meta = iteration1.run(store, cfg, args.symbols)
    meta |= {
        "run_id": run_id,
        "kind": "iteration1",
        "commit": git_commit(),
        "config_hash": config_hash(cfg),
        "created_utc": iteration1.created(),
        "symbols": args.symbols,
    }
    md, summary = iteration1_report.render(trades, meta, cfg)
    trades.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    (out / "meta.json").write_text(json.dumps(meta | {"summary": summary}, indent=2, default=str))
    (out / "REPORT.md").write_text(md)
    if args.copy_to:
        Path(args.copy_to).mkdir(parents=True, exist_ok=True)
        (Path(args.copy_to) / f"REPORT-{run_id}.md").write_text(md)
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_klines_fill(args: argparse.Namespace) -> int:
    from flowlevels.data import klines

    settings, _ = _setup()
    start, end = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            for s in args.symbols:
                if args.taker:  # aggressor volume store (ITERATION-8, D-054)
                    root = settings.data_dir / "klines_taker"
                    paths = await klines.fill_range(adapter, root, s, start, end, klines.TAKER_COLS)
                else:
                    root = settings.data_dir / "klines"
                    paths = await klines.fill_range(adapter, root, s, start, end)
                print(f"{s}: {len(paths)} month files")
        finally:
            await adapter.aclose()
        return 0

    return _run(go())


def _cmd_klines_finalize(args: argparse.Namespace) -> int:
    """Swap a month's partial taker-kline file for the monthly archive once it is published
    (daily cron, no-op when done). Exit 1 on a mismatch or error."""
    import httpx

    from flowlevels.data import finalize, klines
    from flowlevels.venues.binance import klines_1m_monthly_path

    settings, _ = _setup()
    year, month = (int(x) for x in args.month.split("-"))
    root = settings.data_dir / ("klines_taker" if args.taker else "klines")
    cols = klines.TAKER_COLS if args.taker else klines.COLS
    base = settings.binance_vision_url.rstrip("/")

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            async with httpx.AsyncClient(timeout=30) as http:

                async def published(sym: str) -> bool:
                    r = await http.head(f"{base}/{klines_1m_monthly_path(sym, year, month)}")
                    return r.status_code == 200

                res = await finalize.finalize_month(
                    adapter, root, args.symbols, year, month, published, cols
                )
        finally:
            await adapter.aclose()
        state = "no-op (complete)" if set(res.values()) == {"done"} else "ran"
        print(f"klines-finalize {args.month} {root.name}: {state} "
              + " ".join(f"{k}={v}" for k, v in res.items()))  # fmt: skip
        return 1 if {"mismatch", "error"} & set(res.values()) else 0

    return _run(go())


def _cmd_sz_fidelity(args: argparse.Namespace) -> int:
    """Replay every logged Supply Zone scan with the port (candles only)."""
    from pathlib import Path

    import numpy as np
    import polars as pl

    from flowlevels.strategies import sz_fidelity as fid

    settings, cfg = _setup()
    out = settings.data_dir / "research/fidelity"
    out.mkdir(parents=True, exist_ok=True)
    rows = fid.read_log(Path(args.log))
    df = fid.replay(rows, settings.data_dir / "klines", cfg.supply_zone)
    df.write_parquet(out / "replay.parquet")
    m = fid.metrics(df)
    (out / "metrics.json").write_text(json.dumps(m, indent=2, default=str))
    print(json.dumps(m, indent=2, default=str))
    if args.dump_sample:
        # reference sample: every scan where log or port reached the core signal + random others
        d = df.filter(pl.col("p_reason") != "no_klines")
        interesting = d.filter(
            (~pl.col("p_reason").is_in(list(fid.NON_CORE_PORT)))
            | (~pl.col("reason").is_in(["no_strategy_signal", "consolidation_regime"]))
        )
        rest = d.join(interesting.select("symbol", "ts"), on=["symbol", "ts"], how="anti")
        rng = np.random.default_rng(cfg.research.seed)
        pick = rng.choice(rest.height, size=min(args.dump_sample, rest.height), replace=False)
        sample = pl.concat([interesting, rest[np.sort(pick)]]).select("symbol", "ts").unique()
        fid.dump_frames(
            list(sample.iter_rows()), settings.data_dir / "klines", cfg.supply_zone,
            out / "ref_frames.npz",
        )  # fmt: skip
        print(f"reference frames: {sample.height} scans -> {out / 'ref_frames.npz'}")
    return 0


def _cmd_sz_refcheck(args: argparse.Namespace) -> int:
    from pathlib import Path

    from flowlevels.strategies import sz_fidelity as fid

    _, cfg = _setup()
    r = fid.refcheck(Path(args.frames), Path(args.ref), cfg.supply_zone)
    Path(args.out).write_text(json.dumps(r, indent=2, default=str))
    print(json.dumps({k: v for k, v in r.items() if k != "diffs"}, indent=2))
    for x in r["diffs"][:15]:
        print(x)
    return 0


def _cmd_plan_run(args: argparse.Namespace) -> int:
    """MASTER-PLAN phase A (Supply Zone) or B (Dalton) on windows A and B (candles only)."""
    from pathlib import Path

    import yaml

    from flowlevels.research import plan

    settings, cfg = _setup()
    root = settings.data_dir / "klines"
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-plan{args.phase}-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    if args.phase == "a":
        tr, meta = plan.sz_trades(cfg, root)
        md, summary = plan.phase_a_report(tr, meta, cfg)
    else:
        tr, meta = plan.dalton_trades(cfg, root)
        md, summary = plan.phase_b_report(tr, meta, cfg)
    head = (
        f"# MASTER-PLAN phase {args.phase.upper()} — run `{run_id}`\n\nCommit `{git_commit()}`, "
        f"config `{config_hash(cfg)}`. Windows A {cfg.plan.a_start} … {cfg.plan.a_end}, B "
        f"{cfg.plan.b_start} … {cfg.plan.b_end}; hold-out {cfg.plan.holdout_start} … "
        f"{cfg.plan.holdout_end} not used. Costs `{cfg.costs.fee_profile}` + "
        f"`{cfg.costs.slippage}`."
        "\n\n"
    )
    md = head + md
    if tr.height:
        tr.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    (out / "meta.json").write_text(
        json.dumps(meta | {"summary": summary, "commit": git_commit()}, indent=2, default=str)
    )
    (out / "REPORT.md").write_text(md)
    Path(args.copy_to).mkdir(parents=True, exist_ok=True)
    (Path(args.copy_to) / f"PLAN-{args.phase.upper()}-{run_id}.md").write_text(md)
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_iter4_run(args: argparse.Namespace) -> int:
    """ITERATION-4 (FINAL) on windows A and B: grid, kill rule, report, example charts."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.data.storage import ParquetStore
    from flowlevels.research import iter4

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-iter4-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    kroot = settings.data_dir / "klines"
    tr, meta = iter4.iter4_trades(cfg, kroot, ParquetStore(settings.data_dir))
    md, summary, sel = iter4.report(tr, meta, cfg)
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    head = (
        f"# ITERATION-4 (FINAL) — run `{run_id}`\n\nCommit `{git_commit()}`, config "
        f"`{config_hash(cfg)}`. Pre-registration: `docs/research/ITERATION-4-PREREG.md`. "
        f"Windows A {cfg.plan.a_start} … {cfg.plan.a_end}, B {cfg.plan.b_start} … "
        f"{cfg.plan.b_end}; hold-out {cfg.plan.holdout_start} … {cfg.plan.holdout_end} not "
        f"used (0 runs). Costs `{cfg.costs.fee_profile}` + `{cfg.costs.slippage}`. "
        f"Run time {secs:.0f} s, peak RSS {rss:.2f} GB.\n\n"
    )
    md = head + md
    if tr.height:
        tr.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    meta_out = {k: {kk: vv for kk, vv in v.items() if kk != "c2_keys"} for k, v in meta.items()}
    (out / "meta.json").write_text(
        json.dumps(meta_out | {"summary": summary, "commit": git_commit()}, indent=2, default=str)
    )
    (out / "REPORT.md").write_text(md)
    dest = Path(args.copy_to)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"ITER4-{run_id}.md").write_text(md)
    if sel is not None and tr.height:
        ex = iter4.example_trades(tr, sel, cfg, kroot, dest / "iter4")
        sel_note = (
            f"selected configuration `{sel}`"
            if summary.get("selected")
            else f"configuration `{sel}` (most trades; none reached the minimum)"
        )
        (dest / "TRADES-ITER4.md").write_text(
            f"# ITERATION-4 example trades — run `{run_id}`\n\n"
            f"10 trades of the {sel_note}: the 3 best, the 3 worst and 4 around the median net R "
            "(default costs). Verdict: "
            f"**{summary['verdict']}** ({summary['reason']}).\n\n"
            "Legend: 15m candles (light = up, black = down); yellow bands = the sweep bar and the "
            "close-back (confirmation) bar; orange dashed line / band = the POI(s) (level / zone); "
            "sky-blue dotted = the 15m swing that had to be swept; white / red / green = entry / "
            "stop / target from the entry bar on; X = exit. Bias: b1 shows the 4H EMA50 (violet) as known at each "
            "4H close; b2 marks the 4H fractal swings (▼ high, ▲ low) at their confirmation time "
            "(2 bars after the swing bar).\n\n" + ex
        )
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_paper_ref_run(args: argparse.Namespace) -> int:
    """Paper-test reference backtest: the four paper variants on A and B (variant c is new).
    Never touches the hold-out (window loader guards)."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.research import iter5, paper_ref

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-paperref-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    kroot = settings.data_dir / "klines"
    tr, meta = paper_ref.ref_trades(cfg, kroot)
    check, ok = paper_ref.consistency(tr, Path(args.iter5_trades) if args.iter5_trades else None)
    md, summary = paper_ref.report(tr, meta, cfg, check)
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    head = (
        f"# Paper-test reference backtest — run `{run_id}`\n\nCommit `{git_commit()}`, config "
        f"`{config_hash(cfg)}`. Plan: DECISIONS `PAPER-PLAN`. Windows A {cfg.plan.a_start} … "
        f"{cfg.plan.a_end}, B {cfg.plan.b_start} … {cfg.plan.b_end}; hold-out "
        f"{cfg.plan.holdout_start} … {cfg.plan.holdout_end} not scored (0 runs; B's warm-up uses "
        f"hold-out-span candles as indicator input only). Costs `{cfg.costs.fee_profile}` + "
        f"`{cfg.costs.slippage}`. Run time {secs:.0f} s, peak RSS {rss:.2f} GB. This is a "
        "reference run for the paper test; it changes no verdict (FINAL-KILL stands).\n\n"
    )
    md = head + md
    tr.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    (out / "meta.json").write_text(
        json.dumps(
            {"skips": meta, "summary": summary, "consistent": ok, "commit": git_commit()},
            indent=2,
            default=str,
        )
    )
    (out / "REPORT.md").write_text(md)
    dest = Path(args.copy_to)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"PAPER-REF-{run_id}.md").write_text(md)
    ex = iter5.example_trades(tr, "T2|wick|trail", cfg, kroot, dest / "paperref")
    (dest / "TRADES-PAPER-REF.md").write_text(
        f"# Paper variant c `T2|wick|trail` example trades — run `{run_id}`\n\n"
        "10 trades (3 best, 3 worst, 4 around the median net R, default costs) to check the wick "
        "stop visually. Same chart legend as `TRADES-ITER5.md`.\n\n" + ex
    )
    print(md)
    print(f"Run dir: {out}; consistent: {ok}")
    return 0 if ok is not False else 1


def _cmd_iter6_run(args: argparse.Namespace) -> int:
    """ITERATION-6 (DECISIONS ITERATION-6): imbalance state tags + pre-registered F1/F2 filter
    test on the stored trades. Research only; never touches the hold-out or the paper engine."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.research import iter6
    from flowlevels.research.report import apply_costs

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-iter6-{config_hash(cfg)[:8]}"
    runs = settings.data_dir / "research/runs"
    out = runs / run_id
    out.mkdir(parents=True, exist_ok=True)
    kroot = settings.data_dir / "klines"
    raw = iter6.load_inputs(cfg, runs)
    tagged, chk = iter6.tag_all(raw, cfg, kroot)
    if chk.get("level_mismatch", 0):
        print(f"STOP: {chk['level_mismatch']} level POIs differ from the tagged value area")
        return 1
    tr = apply_costs(tagged, cfg, only=("default",))
    md, summary = iter6.report(tr, chk, cfg)
    dest = Path(args.copy_to)
    ex = iter6.example_charts(tr, cfg, kroot, dest / "iter6")
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    i6 = cfg.iteration6
    head = (
        f"# ITERATION-6 — Market Profile imbalance as a context filter — run `{run_id}`\n\n"
        f"Commit `{git_commit()}`, config `{config_hash(cfg)}`. Pre-registration: DECISIONS "
        f"`ITERATION-6` (563757c), committed before any ITERATION-6 code or run. Inputs: stored "
        f"trades of runs `{i6.iter5_run}` (8 ITERATION-5 configurations) and `{i6.paperref_run}` "
        f"(`T2|wick|trail`); windows A {cfg.plan.a_start} … {cfg.plan.a_end}, B {cfg.plan.b_start} "
        f"… {cfg.plan.b_end}; the hold-out {cfg.plan.holdout_start} … {cfg.plan.holdout_end} is "
        f"not run (0 runs). Costs `{cfg.costs.fee_profile}` + `{cfg.costs.slippage}` (default). "
        f"Run time {secs:.0f} s, peak RSS {rss:.2f} GB. Research only: the paper engine, its "
        "rules, ledgers and rule versions are unchanged.\n\n"
        f"Checks: {chk['level_pois']} prior-day / prior-week level POIs compared with the tagged "
        f"value area, {chk['level_mismatch']} mismatches; decision prices not taken from the "
        f"minute just before the decision: {chk['price_not_prev_minute']}.\n\n"
    )
    md = head + md
    md += (
        f"\n**Cumulative configurations tried in the in-sample windows: {i6.prior_configs} + "
        f"{len(i6.filter_configs) * len(i6.filters)} = {summary['cumulative_configs']}.** "
        "Hold-out runs: 0.\n"
    )
    cols = [c for c in tr.columns if c in (
        "window", "symbol", "config", "direction", "decision_ts", "entry_ts", "session", "pois",
        "state_px", "d_vah", "d_poc", "d_val", "w_vah", "w_val", "d_state", "w_state", "d_rel",
        "w_rel", "F1", "F2", "net_r_default", "bps_default",
    )]  # fmt: skip
    tr.select(cols).write_parquet(out / "tags.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    meta = {"summary": summary, "commit": git_commit(), "rss_gb": rss, "secs": secs}
    (out / "meta.json").write_text(json.dumps(meta, indent=2, default=str))
    (out / "REPORT.md").write_text(md + "\n## Example charts\n\n" + ex)
    print(md)
    print(f"Run dir: {out}")
    (out / "EXAMPLES.md").write_text(ex)
    return 0


def _cmd_iter7_run(args: argparse.Namespace) -> int:
    """ITERATION-7 (DECISIONS ITERATION-7): Initial Balance tags + pre-registered G1/G2 filter
    test on the stored trades. Research only; never touches the hold-out or the paper engine."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.research import iter6, iter7
    from flowlevels.research.report import apply_costs

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-iter7-{config_hash(cfg)[:8]}"
    runs = settings.data_dir / "research/runs"
    out = runs / run_id
    out.mkdir(parents=True, exist_ok=True)
    kroot = settings.data_dir / "klines"
    raw = iter6.load_inputs(cfg, runs)
    tagged, chk = iter7.tag_all(raw, cfg, kroot)
    if chk.get("cut_mismatch", 0):
        print(f"STOP: {chk['cut_mismatch']} IB states differ when the candles are cut at t")
        return 1
    tr = apply_costs(tagged, cfg, only=("default",))
    md, summary = iter7.report(tr, chk, cfg)
    dest = Path(args.copy_to)
    ex = iter7.example_charts(tr, cfg, kroot, dest / "iter7")
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    i6, i7 = cfg.iteration6, cfg.iteration7
    n_new = len(i7.filter_configs) * len(i7.filters)
    head = (
        f"# ITERATION-7 — Initial Balance as a direction filter — run `{run_id}`\n\n"
        f"Commit `{git_commit()}`, config `{config_hash(cfg)}`. Pre-registration: DECISIONS "
        f"`ITERATION-7` (49e96ac), committed before any ITERATION-7 code or run. Inputs: stored "
        f"trades of runs `{i6.iter5_run}` (8 ITERATION-5 configurations) and `{i6.paperref_run}` "
        f"(`T2|wick|trail`); windows A {cfg.plan.a_start} … {cfg.plan.a_end}, B {cfg.plan.b_start} "
        f"… {cfg.plan.b_end}; the hold-out {cfg.plan.holdout_start} … {cfg.plan.holdout_end} is "
        f"not run (0 runs). Costs `{cfg.costs.fee_profile}` + `{cfg.costs.slippage}` (default). "
        f"Run time {secs:.0f} s, peak RSS {rss:.2f} GB. Research only: the paper engine, its "
        "rules, ledgers and rule versions are unchanged.\n\n"
        f"Self-check: the IB state of all {chk['trades']} trades × {len(i7.sessions)} sessions was "
        f"recomputed on candles cut at the decision time: {chk['cut_mismatch']} differences.\n\n"
    )
    md = (
        head
        + md
        + f"\n**Cumulative configurations tried in the in-sample windows: {i7.prior_configs} + "
        f"{n_new} = {summary['cumulative_configs']}.** Hold-out runs: 0.\n"
    )
    keep = ["window", "symbol", "config", "direction", "decision_ts", "entry_ts", "session",
            "pois", "net_r_default", "bps_default", "G1", "G2"]  # fmt: skip
    cols = keep + [c for c in tr.columns if c.split("_")[0] in i7.sessions]
    tr.select(cols).write_parquet(out / "tags.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    meta = {"summary": summary, "commit": git_commit(), "rss_gb": rss, "secs": secs}
    (out / "meta.json").write_text(json.dumps(meta, indent=2, default=str))
    (out / "REPORT.md").write_text(md + "\n## Example charts\n\n" + ex)
    (out / "EXAMPLES.md").write_text(ex)
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_iter8_run(args: argparse.Namespace) -> int:
    """ITERATION-8 "El Profesor replica" (DECISIONS D-054, D-055): data check, the primary rule
    set + 2 diagnostics on A and B, report and example charts. Never touches the hold-out."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.research import iter8
    from flowlevels.research.report import apply_costs

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-iter8-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    data_md, data_out = iter8.data_check(cfg, settings.data_dir)
    tr_raw, meta = iter8.iter8_trades(cfg, settings.data_dir)
    md, summary = iter8.report(tr_raw, meta, cfg)
    tr = apply_costs(tr_raw, cfg, only=("default",)) if tr_raw.height else tr_raw
    shots = Path(args.screens)
    ex = iter8.example_charts(tr, cfg, settings.data_dir, shots) if tr.height else ""
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    head = (
        f'# ITERATION-8 — "El Profesor replica" — run `{run_id}`\n\n'
        f"Commit `{git_commit()}`, config `{config_hash(cfg)}`. Pre-registration: DECISIONS D-054 "
        "(orderflow data) and D-055 (rules, statistics, verdict), committed before any "
        f"ITERATION-8 strategy code ran. Windows A {cfg.plan.a_start} … {cfg.plan.a_end}, B "
        f"{cfg.plan.b_start} … {cfg.plan.b_end}; the hold-out {cfg.plan.holdout_start} … "
        f"{cfg.plan.holdout_end} is not run (0 runs). Six symbols. Costs `{cfg.costs.fee_profile}` "
        f"(maker 0.02 %, taker 0.05 %, UNCONFIRMED) + `{cfg.costs.slippage}` slippage per side; "
        f"taker entry. Run time {secs:.0f} s, peak RSS {rss:.2f} GB (`nice -n 10`). Research "
        "only: paper variants a–d, their rules, ledgers and rule versions are unchanged.\n\n"
        "## Data (D-054)\n\nOrderflow = 1m delta from the Binance kline taker-buy volume "
        "(delta = 2 × taker_buy − volume) for all six symbols; aggTrade footprint exists only for "
        "BTC / ETH and serves as the fidelity reference. No offline high-impact news calendar "
        "exists, so the news filter is skipped (limitation).\n\n"
    )
    md = head + data_md + "\n" + md
    if tr_raw.height:
        tr_raw.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    info = {"summary": summary, "data": data_out, "meta": meta, "commit": git_commit(),
            "rss_gb": rss, "secs": secs}  # fmt: skip
    (out / "meta.json").write_text(json.dumps(info, indent=2, default=str))
    full = md + "\n## Example trades (`P8|primary`, 5 best and 5 worst by net R)\n\n" + ex
    (out / "REPORT.md").write_text(full)
    dest = Path(args.copy_to)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "ITER8-PROFESOR.md").write_text(full)
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_iter8v2_run(args: argparse.Namespace) -> int:
    """P8|v2 = paper variant f "Profesor v2" (DECISIONS D-062): informational backtest on A
    and B in the ITER-8 report format + top-3 dependence. Never touches the hold-out."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.research import iter8
    from flowlevels.research.report import apply_costs

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-iter8{'v3' if args.v3 else 'v2'}-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    v3 = bool(args.v3)
    key = "P8|v3" if v3 else "P8|v2"
    tr_raw, meta = iter8.v2_trades(cfg, settings.data_dir, v3)
    md, summary = iter8.report_v2(tr_raw, meta, cfg, v3)
    tr = apply_costs(tr_raw, cfg, only=("default",)) if tr_raw.height else tr_raw
    shots = Path(args.screens or f"docs/screens/iter8{'v3' if v3 else 'v2'}")
    ex = (
        iter8.example_charts(tr, cfg, settings.data_dir, shots, key, shots.name)
        if tr.height
        else ""
    )
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    head = (
        f'# P8|v3 — "Profesor v3" (research, D-064) — run `{run_id}`\n\n'
        f"Commit `{git_commit()}`, config `{config_hash(cfg)}`. Pre-registration: DECISIONS D-064, "
        "committed before any v3 code ran (rules = P8|v2 / D-062 with two changes: the setup is "
        "the second sweep of a London high / low or VAH / VAL swept before — second sweep from "
        "10:00 UTC, at least 2 × 15m bars after the first, no close beyond in between — and the "
        "TS level is the nearest internal 15m swing between the two sweeps). Windows A "
        f"{cfg.plan.a_start} … {cfg.plan.a_end}, B {cfg.plan.b_start} … {cfg.plan.b_end}; the "
        f"hold-out {cfg.plan.holdout_start} … {cfg.plan.holdout_end} is not run (0 runs). Six "
        f"symbols. Costs `{cfg.costs.fee_profile}` + `{cfg.costs.slippage}` slippage per side; "
        f"taker entry. Run time {secs:.0f} s, peak RSS {rss:.2f} GB (`nice -n 10`). Research "
        "only; variants a–f unchanged. The decision below is the pre-registered one.\n\n"
        if v3
        else f'# P8|v2 — paper variant f "Profesor v2" — informational backtest — run `{run_id}`\n\n'
        f"Commit `{git_commit()}`, config `{config_hash(cfg)}`. Pre-registration: DECISIONS D-062, "
        "committed before any f code ran (rules = D-055 with changes a–e: daily-only bias, "
        "liquidity levels as POIs / SFP references, perp-delta orderflow alternative, 15m MSS "
        "within 90 min, liquidity levels and HTF zones among the targets). Windows A "
        f"{cfg.plan.a_start} … {cfg.plan.a_end}, B {cfg.plan.b_start} … {cfg.plan.b_end}; the "
        f"hold-out {cfg.plan.holdout_start} … {cfg.plan.holdout_end} is not run (0 runs). Six "
        f"symbols. Costs `{cfg.costs.fee_profile}` + `{cfg.costs.slippage}` slippage per side; "
        f"taker entry. Run time {secs:.0f} s, peak RSS {rss:.2f} GB (`nice -n 10`). "
        "**Informational only: no tuning, no verdict that changes anything; variant f runs in "
        "paper regardless (owner decision); variants a–e unchanged.** Orderflow = 1m delta "
        "from the Binance kline taker-buy volume (D-054).\n\n"
    )
    md = head + md
    if tr_raw.height:
        tr_raw.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    info = {"summary": summary, "meta": meta, "commit": git_commit(), "rss_gb": rss, "secs": secs}
    (out / "meta.json").write_text(json.dumps(info, indent=2, default=str))
    full = md + f"\n## Example trades (`{key}`, 5 best and 5 worst by net R)\n\n" + ex
    (out / "REPORT.md").write_text(full)
    dest = Path(args.copy_to)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / ("ITER8-V3.md" if v3 else "ITER8-V2.md")).write_text(full)
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_p8_explain(args: argparse.Namespace) -> int:
    """Rule-by-rule result of an ITERATION-8 paper variant (e or f) on the stored candles the
    engine would have seen (research store + live paper store), per 15m bar in [--from, --to).
    Diagnostics only (D-062 step 3): nothing here changes a rule."""
    import polars as pl

    from flowlevels.data import klines
    from flowlevels.paper.calls import norm_symbol, parse_ts
    from flowlevels.paper.feed import conform, load_store
    from flowlevels.paper.variants import key_of
    from flowlevels.strategies import method8 as m8

    settings, cfg = _setup()
    if args.variant == "v3":  # research configuration, not a paper variant (D-064)
        sp, vid = m8.SPEC_V3, "v3"
    else:
        v = next(x for x in cfg.paper.variants if x.id == args.variant)
        sp, vid = m8.SPEC_BY_KEY[key_of(v)], v.id
    sym = norm_symbol(args.symbol)
    t0, t1 = parse_ts(args.start), parse_ts(args.to)
    day = 86_400_000
    start = t0 // day * day
    anchor = start - cfg.iteration5.warmup_days * day
    res = klines.load(settings.data_dir / "klines", sym, anchor, 2**62)
    live = load_store(settings.data_dir / "paper" / "klines", sym, anchor)
    m = pl.concat([conform(res), live]).unique("minute_ts", keep="first").sort("minute_ts")
    end = int(m["minute_ts"].max()) + 60_000  # type: ignore[arg-type]
    ctx = m8.prepare(m, start, end, cfg, sym)
    d = -1 if args.side == "short" else 1
    rows = m8.explain(ctx, cfg, sp, d, t0, t1)
    print(f"{vid} {sp.key} {sym} {args.side}: candles to "
          f"{dt.datetime.fromtimestamp(end / 1000, dt.UTC):%Y-%m-%d %H:%M} UTC")  # fmt: skip
    for r in rows:
        r["bar"] = f"{dt.datetime.fromtimestamp(r['bar'] / 1000, dt.UTC):%m-%d %H:%M}"
        for k in ("abs_ts", "mss_ts", "invalid_ts", "first_sweep"):
            if r.get(k) is not None:
                r[k] = f"{dt.datetime.fromtimestamp(r[k] / 1000, dt.UTC):%H:%M}"
        print(json.dumps(r, default=str))
    return 0


def _cmd_iter9_run(args: argparse.Namespace) -> int:
    """P9|g = paper variant g "Profesor 1m" (DECISIONS D-068): informational backtest on A and B
    (BTCUSDT only) in the ITER-8 report format + limit fill rate + cost in R. Never touches the
    hold-out; does not gate paper."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.research import iter9
    from flowlevels.research.report import apply_costs

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-iter9-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    tr_raw, meta = iter9.g_trades(cfg, settings.data_dir)
    md, summary = iter9.report(tr_raw, meta, cfg)
    tr = apply_costs(tr_raw, cfg, only=("default",)) if tr_raw.height else tr_raw
    ex = iter9.example_charts(tr, cfg, settings.data_dir, Path(args.screens)) if tr.height else ""
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    i9 = cfg.iteration9
    head = (
        f'# P9|g — paper variant g "Profesor 1m" — informational backtest — run `{run_id}`\n\n'
        f"Commit `{git_commit()}`, config `{config_hash(cfg)}`. Pre-registration: DECISIONS D-068, "
        "committed before any g code (rules R1–R11: daily bias → 1h / 30m / 4H / D zone at the "
        "session volume-profile VAH / VAL (profile from 13:30 UTC of the previous day, b / P "
        "shape) → price inside the zone → 1m sweep of a 1m swing, 1m CVD divergence, 1m "
        "structure shift → limit retest entry, stop beyond the sweep, TP1 ≥ 3 R then BE). Windows "
        f"A {cfg.plan.a_start} … {cfg.plan.a_end}, B {cfg.plan.b_start} … {cfg.plan.b_end}; the "
        f"hold-out {cfg.plan.holdout_start} … {cfg.plan.holdout_end} is not run (0 runs). "
        f"{', '.join(i9.symbols)} only. Costs `{cfg.costs.fee_profile}` + `{cfg.costs.slippage}` "
        "slippage: maker limit entry (no slippage), maker TP legs, taker + slippage on stop / BE "
        f"/ time exits. Cumulative in-sample configurations {i9.prior_configs} → "
        f"{i9.prior_configs + 1}. Run time {secs:.0f} s, peak RSS {rss:.2f} GB (`nice -n 10`). "
        "**Informational only: it does not gate paper (g runs regardless, owner decision); no "
        "tuning; variants a–f unchanged.** Orderflow = 1m delta from the Binance kline taker-buy "
        "volume (D-054).\n\n"
    )
    md = head + md
    if tr_raw.height:
        tr_raw.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    info = {"summary": summary, "meta": meta, "commit": git_commit(), "rss_gb": rss, "secs": secs}
    (out / "meta.json").write_text(json.dumps(info, indent=2, default=str))
    full = md + "\n## Example trades (5 best and 5 worst by net R)\n\n" + ex
    (out / "REPORT.md").write_text(full)
    dest = Path(args.copy_to)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "ITER9-G.md").write_text(full)
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_p9_explain(args: argparse.Namespace) -> int:
    """Rule-by-rule result of variant g (P9|g, D-068) for every 1m sweep with the sweep minute
    in [--from, --to) on the stored candles (research + live store + taker store), plus the
    15-minute top-down state. Diagnostics only: nothing here changes a rule."""
    from pathlib import Path

    from flowlevels.paper.calls import _candles, norm_symbol, parse_ts
    from flowlevels.strategies import method9 as m9

    settings, cfg = _setup()
    sym = norm_symbol(args.symbol)
    t0, t1 = parse_ts(args.start), parse_ts(args.to)
    day = 86_400_000
    start = t0 // day * day
    anchor = start - cfg.iteration5.warmup_days * day
    m = m9.with_taker(_candles(settings.data_dir, sym, anchor, 2**62), Path(settings.data_dir), sym)
    end = int(m["minute_ts"].max()) + 60_000  # type: ignore[arg-type]
    ctx = m9.prepare(m, start, end, cfg, sym)
    d = -1 if args.side == "short" else 1
    out = m9.explain(ctx, cfg, d, t0, t1)
    print(json.dumps(out if args.state else out["sweeps"], default=str, indent=1))
    return 0


def _cmd_calls(args: argparse.Namespace) -> int:
    """Manual call journal of the replicated trader (ITERATION-8 step 4, D-057). Writes only
    the profesor_calls table of the paper database (WAL: safe next to the running engine)."""
    from pathlib import Path

    from flowlevels.paper import calls as pc
    from flowlevels.paper.store import Store

    settings, cfg = _setup()
    db = Path(args.db) if args.db else settings.data_dir / "paper" / "paper.sqlite"
    store = Store(db, readonly=args.action in ("list", "annotate") and db.exists())
    if args.action == "add":
        zone = pc.parse_zone(args.zone)
        cid = pc.add_call(store, args.ts, args.symbol, args.side, zone, args.entry, args.sl,
                          args.tp, args.note, args.source, args.kind)  # fmt: skip
        print(f"{args.kind} #{cid} added")
        return 0
    if args.action == "import":
        print(f"{pc.import_csv(store, Path(args.file))} calls imported")
        return 0
    if args.action == "annotate":  # research tooling (Part A of the 2026-12-02 request)
        import json as _json

        from flowlevels.research import annotate as an

        todo = [c for c in pc.calls(store) if args.all or int(c["id"]) == args.id]
        if not todo:
            print("no matching call")
            return 1
        from flowlevels.research import cvdsrc
        from flowlevels.research import overlap as ov
        from flowlevels.shadow import spot

        out = Path(args.out)
        trades = store.rows("SELECT id, variant, symbol, direction, entry_ts, entry, extreme, "
                            "atr1h, status, net_r FROM trades ORDER BY entry_ts")  # fmt: skip
        # 1s spot klines for the TV-style CVD: cached per hour, fetched at <= 240 weight / min
        rest = None if args.no_fetch else spot.SpotRest(cfg.shadow.spot_rest_url, cvdsrc.S1_BUDGET)
        # Binance perp 1s bars from aggTrades: daily archive first, REST (weight 20, one request
        # per 2 s at most, budget guard) only for a day not yet archived (D-071)
        from flowlevels.research import hisview, perp1s

        prest = None if args.no_fetch else spot.SpotRest(perp1s.FAPI, perp1s.REST_BUDGET)
        drawn = hisview.load_drawn(out / "drawn.json")
        for c in todo:
            m = an.load(settings.data_dir, str(c["symbol"]), int(c["ts_utc"]), cfg)
            cd = an.card(c, m, cfg, settings.data_dir, trades, rest, perp_rest=prest, drawn=drawn,
                         out_dir=out)  # fmt: skip
            if not cd["overlap"]["counterpart"]:  # "brak odpowiednika": 5m chart, his vs ours
                rel = f"charts/call-{cd['id']}-5m.png"
                ov.chart_5m(c, m, cd["overlap"], int(c["ts_utc"]) // 60_000 * 60_000, out / rel)
                cd["overlap"]["chart"] = rel
            an.write([cd], out)
            print(
                f"{cd['kind']} #{c['id']}: {out / f'call-{c["id"]}.md'} · {cd['overlap']['badge']}"
            )
        cards = [_json.loads(f.read_text()) for f in sorted(out.glob("call-*.json"),
                 key=lambda f: int(f.stem.split("-")[1]))]  # fmt: skip
        (out / "SUMMARY.md").write_text(an.summary_md(cards))
        print(f"summary: {out / 'SUMMARY.md'} ({len(cards)} calls)")
        return 0
    cmp = pc.compare(store, cfg, settings.data_dir)
    vs = sorted(cmp.rates)
    print("id  kind  time (UTC)        symbol    side   zone                      " + " ".join(vs))
    for c in cmp.calls:
        t = dt.datetime.fromtimestamp(int(c["ts_utc"]) / 1000, dt.UTC).strftime("%Y-%m-%d %H:%M")
        z = f"{c['zone_low']:g}-{c['zone_high']:g}"
        ms = " ".join("x" if c["match"].get(v) else "." for v in vs)
        his = c.get("his") or {}
        print(f"{c['id']:<3} {c['kind']:<5} {t}  {c['symbol']:<9} {c['side']:<6} {z:<25} {ms}  "
              f"{his.get('status', '')} {c['note'] or ''}")  # fmt: skip
    for v in vs:
        r = cmp.rates[v]
        rate = f"{100 * r['rate']:.0f}%" if r["rate"] is not None else "–"
        print(f"variant {v}: {r['matched']}/{r['total']} calls matched ({rate}); "
              f"{len(cmp.unmatched.get(v, []))} of our signals without a call")  # fmt: skip
    return 0


def _cmd_paper_run(args: argparse.Namespace) -> int:
    """Live paper engine (DECISIONS PAPER-PLAN). Runs until SIGTERM/SIGINT."""
    import signal
    from pathlib import Path

    from flowlevels.paper import notify
    from flowlevels.paper.engine import Engine
    from flowlevels.paper.store import Store

    settings, cfg = _setup()
    notify.quiet_http_logs()
    db = Path(args.db) if args.db else settings.data_dir / "paper" / "paper.sqlite"
    store = Store(db)
    tok = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    tg = notify.Telegram(tok, settings.telegram_chat_id)

    async def main() -> None:
        adapter = _adapter(settings)
        eng = Engine(cfg, store, adapter.fetch_klines_1m, tg, settings.data_dir,
                     settings.dashboard_url)  # fmt: skip
        loop = asyncio.get_running_loop()
        stop = asyncio.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, stop.set)
        try:
            await eng.start()
            runner = asyncio.create_task(eng.run_forever(args.max_loops))
            waiter = asyncio.create_task(stop.wait())
            done, _ = await asyncio.wait({runner, waiter}, return_when=asyncio.FIRST_COMPLETED)
            for t in (runner, waiter):
                if t not in done:
                    t.cancel()
            if runner in done and runner.exception() is not None:
                raise runner.exception()  # type: ignore[misc]
        finally:
            await eng.shutdown()
            await adapter.aclose()
            await tg.aclose()

    asyncio.run(main())
    store.close()
    return 0


def _cmd_web(args: argparse.Namespace) -> int:
    """Paper dashboard (read-only). Binds to FLOWLEVELS_API_HOST (127.0.0.1 by default)."""
    from pathlib import Path

    import uvicorn

    from flowlevels.paper import notify
    from flowlevels.web.app import create_app

    settings, cfg = _setup()
    notify.quiet_http_logs()
    if settings.api_host not in ("127.0.0.1", "localhost", "::1"):
        print("Refusing to bind the dashboard to a non-loopback address (use tailscale serve).")
        return 2
    db = Path(args.db) if args.db else settings.data_dir / "paper" / "paper.sqlite"
    tok = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    tg = None if args.demo else notify.Telegram(tok, settings.telegram_chat_id)
    app = create_app(cfg, db, settings.data_dir, demo=args.demo, tg=tg,
                     rest_url=settings.binance_rest_url)  # fmt: skip
    port = args.port or settings.api_port
    uvicorn.run(app, host=settings.api_host, port=port, log_level="warning", access_log=False)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    """Independent cross-check of the paper engine's chart values (read-only).

    Recomputes bars, 4H/daily EMA50, TPO levels and the bias with a separate implementation
    and compares them with the engine's chart cache. It also compares the stored 1m candles
    with Binance REST. Exit codes: 0 = pass, 1 = a mismatch, 2 = nothing to compare yet."""
    import json
    from pathlib import Path

    from flowlevels.paper import notify, verify
    from flowlevels.paper.store import Store

    settings, cfg = _setup()
    notify.quiet_http_logs()
    db = Path(args.db) if args.db else settings.data_dir / "paper" / "paper.sqlite"
    if not db.exists():
        print(f"No paper database at {db}")
        return 2
    store = Store(db, readonly=True)
    fetch = None if args.no_rest else verify.rest_fetcher(settings.binance_rest_url)
    candles = verify.Candles(settings.data_dir, fetch)
    syms = args.symbols or list(cfg.iteration5.symbols)
    res = verify.run(cfg, store, candles, syms, rest=fetch is not None,
                     history_days=args.history_days)  # fmt: skip
    if args.json:
        print(json.dumps(res, indent=1, default=str))
    else:
        names = [c["name"] for x in res["symbols"] for c in x["checks"]]
        cols = list(dict.fromkeys(names))
        mark = {True: "ok", False: "FAIL", None: "-"}
        print(f"{'symbol':<9}" + "".join(f"{c:>17}" for c in cols))
        for x in res["symbols"]:
            by = {c["name"]: c for c in x["checks"]}
            cells = [f"{mark[by[c]['ok']]} n={by[c]['n']}" if c in by else "-" for c in cols]
            print(f"{x['symbol']:<9}" + "".join(f"{v:>17}" for v in cells))
        for x in res["symbols"]:
            if x.get("note"):
                print(f"{x['symbol']}: {x['note']}")
            for c in x["checks"]:
                if c["ok"] is False:
                    print(f"{x['symbol']} {c['name']}: {c['detail']}")
        mx = max((c["max_rel"] for x in res["symbols"] for c in x["checks"]), default=0.0)
        verdict = {True: "PASS", False: "FAIL", None: "NOTHING TO COMPARE"}[res["ok"]]
        print(f"{verdict} - max relative difference {mx:.2e} (tolerance {res['rel_tol']:.0e}), "
              f"REST {'on' if res['rest'] else 'off'}, {res['duration_s']} s")  # fmt: skip
    store.close()
    return {True: 0, False: 1, None: 2}[res["ok"]]


def _cmd_zones(args: argparse.Namespace) -> int:
    """Zone audit (read-only): every H1/M30 demand/supply zone created in the last N days, as
    of the engine's last computation, with its life cycle. Computed by the rule code and
    compared with the independent reference (`verify.ref_zones`). Exit 1 on a mismatch."""
    import datetime as dt
    import json
    from pathlib import Path

    from flowlevels.paper import notify, verify
    from flowlevels.paper.store import Store
    from flowlevels.web import readout

    settings, cfg = _setup()
    notify.quiet_http_logs()
    db = Path(args.db) if args.db else settings.data_dir / "paper" / "paper.sqlite"
    if not db.exists():
        print(f"No paper database at {db}")
        return 2
    store = Store(db, readonly=True)
    anchor = verify.anchor_of(store)
    if anchor is None:
        print("No active ledger yet")
        return 2
    fetch = None if args.no_rest else verify.rest_fetcher(settings.binance_rest_url)
    candles = verify.Candles(settings.data_dir, fetch)
    days = args.days or cfg.paper.zone_history_days
    i5 = cfg.iteration5
    tfs = {tf: verify.TF_MS[tf] for tf in i5.zone_timeframes}

    def u(ms: int | None) -> str:
        if ms is None:
            return "-"
        return dt.datetime.fromtimestamp(ms / 1000, dt.UTC).strftime("%m-%d %H:%M")

    why = {"broken": "30m close beyond the far edge", "expired": "168 h life over",
           "first_test": "first touch of the near edge", "": ""}  # fmt: skip
    bad = 0
    dump = {}
    for s in args.symbols or list(i5.symbols):
        ov = verify.load_payloads(store, s).get("overlay")
        if ov is None:
            print(f"{s}: no chart payload yet")
            continue
        end = int(ov["end"]) * 1000
        df, _ = candles.get(s, anchor, fresh=True)
        rule = readout.rule_zones(cfg, s, df, end, days)
        up = df.filter(df["minute_ts"] < end)
        ts, o, h, lo, c = (up[k].to_numpy() for k in ("minute_ts", "open", "high", "low", "close"))
        life = i5.zone_max_age_h * verify.HOUR
        ref = verify.ref_zones(ts, o, h, lo, c, end, tfs, life, end - days * verify.DAY)
        chk = verify._zones_history(rule, ref, cfg.paper.verify_rel_tol)
        bad += chk["ok"] is False
        dump[s] = {"end": end, "zones": rule, "check": chk}
        if args.json:
            continue
        last = float(ov["last_close"])
        n = {k: sum(z["status"] == k for z in rule) for k in ("fresh", "tested", "invalidated")}
        print(f"\n{s}: zones created {u(end - days * verify.DAY)} .. {u(end)} UTC, last close "
              f"{last:g}: {len(rule)} zones ({n['fresh']} fresh, {n['tested']} tested, "
              f"{n['invalidated']} invalidated)")  # fmt: skip
        print(f"{'tf':<4}{'side':<7}{'created':>12}{'near':>12}{'far':>12}  {'status':<12}"
              f"{'changed':>12}  reason (first test / break)")  # fmt: skip
        for z in rule:
            extra = f"touch {u(z['touch'])}" if z["touch"] and z["reason"] == "broken" else ""
            print(f"{z['tf']:<4}{'demand' if z['dir'] > 0 else 'supply':<7}{u(z['created']):>12}"
                  f"{z['near']:>12g}{z['far']:>12g}  {z['status']:<12}{u(z['changed']):>12}  "
                  f"{why[z['reason']]}{'; ' + extra if extra else ''}")  # fmt: skip
        ok = {True: "PASS", False: "FAIL", None: "-"}[chk["ok"]]
        detail = f": {chk['detail']}" if chk["detail"] else ""
        print(f"independent reference: {ok} ({chk['n']} zones){detail}")
    if args.json:
        print(json.dumps(dump, indent=1, default=str))
    store.close()
    return 1 if bad else 0


def _cmd_telegram_test(args: argparse.Namespace) -> int:
    """Send one test message with the .env Telegram settings (token never printed)."""
    import asyncio

    from flowlevels.paper import notify

    settings, _ = _setup()
    notify.quiet_http_logs()
    tok = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    tg = notify.Telegram(tok, settings.telegram_chat_id)
    if not tg.enabled:
        print("Telegram is not configured: set FLOWLEVELS_TELEGRAM_BOT_TOKEN and "
              "FLOWLEVELS_TELEGRAM_CHAT_ID in .env")  # fmt: skip
        return 1
    url = settings.dashboard_url or "(FLOWLEVELS_DASHBOARD_URL not set)"
    ok, err = asyncio.run(tg.send(f"<b>flowlevels</b>: test Telegrama OK. Panel: {url}"))
    print("sent" if ok else f"failed: {err}")
    return 0 if ok else 1


def _cmd_telegram_preview(args: argparse.Namespace) -> int:
    """Render one sample entry, exit and weekly Telegram message from the newest paper trade
    in the ledger and send them (or only write them with --dry-run). Read-only on the ledger;
    the samples are marked PODGLĄD (preview) and the exit is hypothetical while open."""
    import asyncio
    from pathlib import Path

    from flowlevels.paper import notify, preview, verify
    from flowlevels.paper.store import Store

    settings, cfg = _setup()
    notify.quiet_http_logs()
    db = Path(args.db) if args.db else settings.data_dir / "paper" / "paper.sqlite"
    if not db.exists():
        print(f"No paper database at {db}")
        return 2
    tok = settings.telegram_bot_token.get_secret_value() if settings.telegram_bot_token else None
    tg = notify.Telegram(tok, settings.telegram_chat_id)
    if not args.dry_run and not tg.enabled:
        print("Telegram is not configured: set FLOWLEVELS_TELEGRAM_BOT_TOKEN and "
              "FLOWLEVELS_TELEGRAM_CHAT_ID in .env (or use --dry-run)")  # fmt: skip
        return 1
    out = Path(args.out) if args.out else settings.data_dir / "paper" / "charts" / "preview"
    store = Store(db, readonly=True)
    try:
        msgs = preview.build(cfg, store, settings.data_dir, out, settings.dashboard_url,
                             args.symbol, verify.rest_fetcher(settings.binance_rest_url))  # fmt: skip
    finally:
        store.close()
    msgs = [m for m in msgs if not args.only or m[0] in args.only]
    for kind, text, photo in msgs:
        print(f"--- {kind}: {photo}\n{text}\n")
    if args.dry_run:
        return 0

    async def send_all() -> int:  # one event loop for the shared HTTP client
        rc = 0
        try:
            for kind, text, photo in msgs:
                ok, err = await tg.send(text, photo)
                print(f"{kind}: " + ("sent" if ok else f"failed: {err}"))
                rc = rc or (0 if ok else 1)
                await asyncio.sleep(1.1)
        finally:
            await tg.aclose()
        return rc

    return asyncio.run(send_all())


def _cmd_paper_demo_db(args: argparse.Namespace) -> int:
    """Build the DEMO database (window B replayed through the engine) for screenshots."""
    from pathlib import Path

    from flowlevels.paper import demo

    settings, cfg = _setup()
    db = demo.build(cfg, settings.data_dir, Path(args.out), Path(args.ref_trades))
    print(f"Demo database: {db}")
    return 0


def _cmd_iter5_run(args: argparse.Namespace) -> int:
    """ITERATION-5 (FINAL) on windows A and B: grid, gate, report, example charts.
    Never touches the hold-out (window loader guards); the hold-out run is a separate step."""
    import resource
    import time
    from pathlib import Path

    import yaml

    from flowlevels.research import iter5

    settings, cfg = _setup()
    t0 = time.perf_counter()
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-iter5-{config_hash(cfg)[:8]}"
    out = settings.data_dir / "research/runs" / run_id
    out.mkdir(parents=True, exist_ok=True)
    kroot = settings.data_dir / "klines"
    tr, meta = iter5.iter5_trades(cfg, kroot)
    md, summary, sel = iter5.report(tr, meta, cfg)
    secs = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    head = (
        f"# ITERATION-5 (FINAL, binding hold-out) — run `{run_id}`\n\nCommit `{git_commit()}`, "
        f"config `{config_hash(cfg)}`. Pre-registration: `docs/research/ITERATION-5-PREREG.md`. "
        f"Windows A {cfg.plan.a_start} … {cfg.plan.a_end}, B {cfg.plan.b_start} … "
        f"{cfg.plan.b_end}; hold-out {cfg.plan.holdout_start} … {cfg.plan.holdout_end} not "
        f"scored (0 runs; B's warm-up uses hold-out-span candles as indicator input only). "
        f"Symbols {', '.join(cfg.iteration5.symbols)}. Costs `{cfg.costs.fee_profile}` + "
        f"`{cfg.costs.slippage}`. Run time {secs:.0f} s, peak RSS {rss:.2f} GB.\n\n"
    )
    md = head + md
    if tr.height:
        tr.write_parquet(out / "trades.parquet", compression="zstd")
    (out / "config.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json"), sort_keys=False))
    (out / "meta.json").write_text(
        json.dumps(meta | {"summary": summary, "commit": git_commit()}, indent=2, default=str)
    )
    (out / "REPORT.md").write_text(md)
    dest = Path(args.copy_to)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / f"ITER5-{run_id}.md").write_text(md)
    if sel is not None and tr.height:
        ex = iter5.example_trades(tr, sel, cfg, kroot, dest / "iter5")
        sel_note = (
            f"selected configuration `{sel}`"
            if summary.get("selected")
            else f"configuration `{sel}` (most trades; none reached the minimum)"
        )
        (dest / "TRADES-ITER5.md").write_text(
            f"# ITERATION-5 example trades — run `{run_id}`\n\n"
            f"10 trades of the {sel_note}: the 3 best, the 3 worst and 4 around the median net R "
            f"(default costs). Verdict: **{summary['verdict']}** ({summary['reason']}).\n\n"
            "Legend: candles = 15m (T1) or 30m (T2), light = up, black = down; yellow bands = the sweep "
            "and close-back bars (T1) or the touch … confirmation bars (T2); orange dashed line / "
            "band = the POI(s) (level / zone), the caption names them and the far edge that "
            "anchors the stop; sky-blue dotted = the 15m swing that had to be swept (T1); white / "
            "red / green = entry / stop / TP1 (dashed green = TP2 for `lvl`) from the entry on; "
            "X = the two half exits. Bias: violet = 4H EMA50 and grey dashed = daily EMA50, each as "
            "known at its bar close; the subtitle gives the values at the entry.\n\n" + ex
        )
    print(md)
    print(f"Run dir: {out}")
    return 0


def _cmd_shadow(args: argparse.Namespace) -> int:
    """Spot kline feed + HTF / spot-vs-perp research shadow log (D-058). Display and research
    only: never reads or writes the paper ledger."""
    from flowlevels.paper import notify
    from flowlevels.shadow import service

    settings, cfg = _setup()
    notify.quiet_http_logs()
    try:
        return service.run(cfg, settings.data_dir, _adapter(settings), once=args.once)
    except BlockingIOError:
        print("Another spot store writer is running (flowlevels shadow service?).")
        return 2


def _cmd_oi_fetch(args: argparse.Namespace) -> int:
    """Binance perp 5m open interest of the shadow symbols into data/oi (D-072; the shadow
    service polls it every cycle, this fills it once)."""
    from flowlevels.shadow import service, spot

    settings, cfg = _setup()
    sc = cfg.shadow
    rest = spot.SpotRest(sc.fapi_rest_url, sc.fapi_weight_budget_1m)
    print(service.poll_oi(cfg, settings.data_dir, rest))
    return 0


def _cmd_bigtrades_backfill(args: argparse.Namespace) -> int:
    """Big-trade prints of the last N whole UTC days from the daily aggTrades archive (D-072).
    One zip at a time, deleted after use."""
    from flowlevels.shadow import bigtrades

    settings, cfg = _setup()
    sc = cfg.shadow
    today = dt.datetime.now(dt.UTC).date()
    days = [today - dt.timedelta(days=k) for k in range(args.days, 0, -1)]
    for s in args.symbols or sc.symbols:
        thr = float(sc.big_trades_usd.get(s, 0) or 0)
        if thr <= 0:
            continue
        for d in days:
            if d < sc.log_start or bigtrades.have_day(settings.data_dir, s, d):
                continue
            n = bigtrades.backfill_day(settings.data_dir, s, d, thr)
            print(f"{s} {d}: {'not published' if n is None else f'{n} prints'}", flush=True)
    return 0


def _cmd_bubbles(args: argparse.Namespace) -> int:
    """Volume bubbles (D-075): archive backfill of the cells of the last N whole UTC days (both
    venues; one file at a time, deleted after use) and / or the big_bubbles shadow log."""
    from flowlevels.shadow import bubbles

    settings, cfg = _setup()
    syms = args.symbols or list(cfg.shadow.symbols)
    if args.action == "backfill":
        today = dt.datetime.now(dt.UTC).date()
        days = [today - dt.timedelta(days=k) for k in range(args.days, 0, -1)]
        print(bubbles.backfill(cfg, settings.data_dir, syms, days), flush=True)
        return 0
    from flowlevels.paper.verify import Candles
    from flowlevels.shadow.log import ShadowDb, now_ms

    db = ShadowDb(settings.data_dir / "shadow" / "shadow.sqlite")
    candles = Candles(settings.data_dir, None)
    end = now_ms() // 60_000 * 60_000
    for s in syms:
        m = candles.disk(s, end - 40 * 86_400_000)
        rows = bubbles.log_rows(cfg, settings.data_dir, s, m, end, now_ms())
        db.upsert("big_bubbles", bubbles.LOG_KEY, rows)
        print(f"{s}: {len(rows)} bubbles logged", flush=True)
    return 0


def _r6(y: float | None) -> str:
    return "     –" if y is None else f"{y:+6.2f}"


def _cmd_exits(args: argparse.Namespace) -> int:
    """Shadow exit comparison (D-076, research only): E0-E7 of every paper trade into the
    shadow table exit_shadow, then the per-variant table (N = closed)."""
    from flowlevels.paper.verify import Candles
    from flowlevels.shadow import exits
    from flowlevels.shadow.log import ShadowDb, now_ms

    settings, cfg = _setup()
    db = ShadowDb(settings.data_dir / "shadow" / "shadow.sqlite")
    rows = exits.compute(cfg, settings.data_dir / "paper" / "paper.sqlite",
                         Candles(settings.data_dir, None), now_ms())  # fmt: skip
    db.upsert("exit_shadow", exits.KEY, rows)
    print(f"{len(rows)} rows ({len({r['trade_id'] for r in rows})} trades)", flush=True)
    for v, ms in exits.stats(rows).items():
        print(f"\nvariant {v}\n{'':3}{'N':>3} {'open':>4} {'win':>5} {'mean':>6} {'median':>6} "
              f"{'total':>6} {'maxDD':>6}")  # fmt: skip
        for k, x in ms.items():
            wr = "    –" if x["win_rate"] is None else f"{100 * x['win_rate']:4.0f}%"
            print(f"{k:<3}{x['n']:>3} {x['open']:>4} {wr} {_r6(x['mean_r'])} {_r6(x['median_r'])} "
                  f"{_r6(x['total_r'])} {_r6(-x['max_dd_r'] if x['max_dd_r'] else 0.0)}")  # fmt: skip
    return 0


def _cmd_divergences(args: argparse.Namespace) -> int:
    """Divergence shadow log (D-072): recompute every event since shadow.log_start into
    divergence_events (the shadow service does this every cycle) and/or write the report."""
    from flowlevels.paper.verify import Candles
    from flowlevels.shadow import divergence as dv
    from flowlevels.shadow import service
    from flowlevels.shadow.log import ShadowDb, day_ms, now_ms

    settings, cfg = _setup()
    sc = cfg.shadow
    db = ShadowDb(service.shadow_db_path(settings.data_dir))
    if not args.report_only:
        candles = Candles(settings.data_dir, None)
        end = now_ms() // 60_000 * 60_000
        anchor = (
            (day_ms(sc.log_start) - (sc.lookback_days + 3) * 86_400_000) // 86_400_000 * 86_400_000
        )
        for s in args.symbols or sc.symbols:
            rows = dv.compute(cfg, settings.data_dir, s, candles.disk(s, anchor), end, now_ms())
            db.upsert("divergence_events", dv.KEY, rows)
            print(f"{s}: {len(rows)} events", flush=True)
    if args.report:
        rows = db.rows("SELECT * FROM divergence_events ORDER BY confirmed_ts")
        gen = dt.datetime.now(dt.UTC).strftime("%Y-%m-%d %H:%M UTC")
        from pathlib import Path

        out = Path(args.report)
        out.write_text(dv.report(rows, gen))
        print(f"report: {out} ({len(rows)} events)")
    return 0


def _cmd_spot_fill(args: argparse.Namespace) -> int:
    """Spot 1m klines (with taker-buy volume) from data.binance.vision into data/spot_klines."""
    from flowlevels.shadow import service, spot

    settings, cfg = _setup()
    start, end = dt.date.fromisoformat(args.start), dt.date.fromisoformat(args.end)
    if start < cfg.shadow.log_start:
        print(f"--start before shadow.log_start {cfg.shadow.log_start} (hold-out): refused")
        return 2
    root = service.spot_root(settings.data_dir)

    async def go() -> int:
        adapter = _adapter(settings)
        try:
            for s in args.symbols or cfg.shadow.symbols:
                n = await spot.fill_history(adapter, root, s, start, end,
                                            settings.data_dir / "tmp_raw" / "spot")  # fmt: skip
                print(f"{s}: {n} minutes written")
        finally:
            await adapter.aclose()
        return 0

    try:
        with spot.writer_lock(root):
            return _run(go())
    except BlockingIOError:
        print("Another spot store writer is running (stop the flowlevels-shadow service first).")
        return 2


def _cmd_spot_validate(args: argparse.Namespace) -> int:
    """Spot kline delta vs spot aggTrades over the last N minutes (D-058 step 5)."""
    from pathlib import Path

    from flowlevels.shadow import spot, validate

    _, cfg = _setup()
    rest = spot.SpotRest(cfg.shadow.spot_rest_url, cfg.shadow.spot_weight_budget_1m)
    out = {"commit": git_commit(), "config_hash": config_hash(cfg), "results": []}
    for s in args.symbols:
        r = validate.run(rest, s, args.minutes)
        out["results"].append(r)  # type: ignore[attr-defined]
        print(json.dumps(r))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=1))
    return 0


def _cmd_cvd_check(args: argparse.Namespace) -> int:
    """Plotted CVD (day mode) vs spot / perp aggTrades over a window containing midnight."""
    import datetime as dt
    import tempfile
    from pathlib import Path

    from flowlevels.shadow import cvd, spot, validate
    from flowlevels.shadow.view import cvd_payload

    settings, cfg = _setup()
    utc = dt.UTC
    t0 = int(dt.datetime.fromisoformat(args.start).replace(tzinfo=utc).timestamp() * 1000)
    t1 = int(dt.datetime.fromisoformat(args.end).replace(tzinfo=utc).timestamp() * 1000)
    step = 15 * 60_000
    times = [t // 1000 for t in range(t0 - 2 * step, t1 + step, step)]
    rest = spot.SpotRest(cfg.shadow.spot_rest_url, cfg.shadow.spot_weight_budget_1m)
    out: dict[str, Any] = {"commit": git_commit(), "config_hash": config_hash(cfg),
                           "from_ms": t0, "to_ms": t1, "tf": "15m", "mode": "day", "results": []}  # fmt: skip

    async def go() -> None:
        adapter = _adapter(settings)
        try:
            for s in args.symbols:
                payload = cvd_payload(cfg, settings.data_dir, s, step, times, "day", None)
                with tempfile.TemporaryDirectory(dir=settings.data_dir) as tmp:
                    pm, meta = await validate.perp_minutes(adapter, s, t0, t1, Path(tmp))
                sm = validate.spot_minutes(rest, s, t0, t1)
                store_p = cvd.load_perp(settings.data_dir, s, t0, t1)
                store_s = cvd.load_spot(settings.data_dir / "spot_klines", s, t0, t1)
                r = {"symbol": s, "perp_source": meta,
                     "spot": validate.compare_cvd(store_s, sm, payload, "spot", t0, t1),
                     "perp": validate.compare_cvd(store_p, pm, payload, "perp", t0, t1)}  # fmt: skip
                out["results"].append(r)
                brief = {k: {x: v for x, v in r[k].items() if x != "points"}
                         for k in ("spot", "perp")}  # fmt: skip
                print(json.dumps({"symbol": s, **brief, "perp_source": meta}))
        finally:
            await adapter.aclose()

    asyncio.run(go())
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=1))
    return 0


def _cmd_xflow(args: argparse.Namespace) -> int:
    """Live multi-exchange BTC taker flow + archive backfill (D-061)."""
    from flowlevels.xflow import service

    settings, cfg = _setup()
    asyncio.run(service.run(cfg, settings.data_dir, backfill_on=not args.no_backfill))
    return 0


def _cmd_xflow_backfill(args: argparse.Namespace) -> int:
    """Bybit / OKX archive minutes and Bitfinex margin history (stop `flowlevels-xflow` first)."""
    import datetime as dt

    import httpx

    from flowlevels.shadow.spot import writer_lock
    from flowlevels.xflow import backfill, store

    settings, cfg = _setup()
    xc = cfg.shadow.xflow
    root = settings.data_dir / "xflow"
    start = dt.date.fromisoformat(args.start) if args.start else xc.backfill_start
    end = dt.date.fromisoformat(args.end) if args.end else dt.datetime.now(dt.UTC).date()
    tmp = root / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    with writer_lock(root), httpx.Client(timeout=httpx.Timeout(120, connect=20),
                                         follow_redirects=True) as http:  # fmt: skip
        if "bybit" in args.sources:
            print("bybit minutes:", backfill.backfill_bybit(xc, root, start, end, tmp, http))
        if "okx" in args.sources:
            print("okx minutes:", backfill.backfill_okx(xc, root, start, end, tmp, http))
        if "margin" in args.sources:
            t0 = int(dt.datetime.combine(start, dt.time(), dt.UTC).timestamp() * 1000)
            t1 = int(dt.datetime.combine(end, dt.time(), dt.UTC).timestamp() * 1000) + 86_400_000
            df = backfill.margin_hist(xc, http, t0, t1)
            store.write_margin(root, df)
            print("margin samples:", df.height)
    return 0


def _cmd_xflow_validate(args: argparse.Namespace) -> int:
    """xflow minutes vs each exchange's 1m candles (D-061 step 7)."""
    import datetime as dt
    from pathlib import Path

    from flowlevels.xflow import validate

    settings, cfg = _setup()
    utc = dt.UTC
    t0 = int(dt.datetime.fromisoformat(args.start).replace(tzinfo=utc).timestamp() * 1000)
    t1 = int(dt.datetime.fromisoformat(args.end).replace(tzinfo=utc).timestamp() * 1000)
    res = validate.run(cfg.shadow.xflow, settings.data_dir / "xflow", t0, t1)
    out = {"commit": git_commit(), "config_hash": config_hash(cfg), "from_ms": t0, "to_ms": t1,
           "results": res}  # fmt: skip
    print(json.dumps(res, indent=1))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=1))
    return 0


Handler = Callable[[argparse.Namespace], int]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flowlevels")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def add(name: str, fn: Handler, help_: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=help_)
        p.set_defaults(func=fn)
        return p

    add("info", _cmd_info, "Print version, commit and config hash")
    p = add("verify-api", _cmd_verify_api, "Check Binance endpoint assumptions (network)")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT"])
    p = add("bootstrap", _cmd_bootstrap, "Download + process the last N days (network)")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--keep-raw", action="store_true")
    p.add_argument("--force", action="store_true", help="Reprocess completed days")
    p = add("bootstrap-range", _cmd_bootstrap_range, "aggTrades -> footprint for a date range")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--chunk-rows", type=int, default=0)
    p = add("validate-klines", _cmd_validate_klines, "Compare rebuilt 1m OHLCV with klines")
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p = add("klines-fill", _cmd_klines_fill, "Store 1m klines (candles only) for a date range")
    p.add_argument("--symbols", nargs="+", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--taker", action="store_true",
                   help="store volume + taker-buy volume in data/klines_taker (D-054)")  # fmt: skip
    p = add("klines-finalize", _cmd_klines_finalize,
            "Replace a month's partial file with the published monthly archive (cron)")  # fmt: skip
    p.add_argument("--symbols", nargs="+", required=True)
    p.add_argument("--month", required=True, help="YYYY-MM")
    p.add_argument("--taker", action="store_true", help="the data/klines_taker store")
    p = add("sz-fidelity", _cmd_sz_fidelity, "Replay the Supply Zone live log (candles only)")
    p.add_argument("--log", required=True)
    p.add_argument("--dump-sample", type=int, default=0)
    p = add("sz-refcheck", _cmd_sz_refcheck, "Port vs original pandas code on identical frames")
    p.add_argument("--frames", required=True)
    p.add_argument("--ref", required=True)
    p.add_argument("--out", required=True)
    p = add("iter4-run", _cmd_iter4_run, "ITERATION-4 (FINAL) grid, report and example charts")
    p.add_argument("--copy-to", default="docs/research")
    p = add("iter8-run", _cmd_iter8_run, "ITERATION-8 Profesor replica: data check, run, report")
    p.add_argument("--copy-to", default="docs/research")
    p.add_argument("--screens", default="docs/screens/iter8")
    p = add("iter8v2-run", _cmd_iter8v2_run, "P8|v2 (variant f): informational backtest A/B")
    p.add_argument("--copy-to", default="docs/research")
    p.add_argument("--screens", default=None, help="default docs/screens/iter8v2 (v3: iter8v3)")
    p.add_argument("--v3", action="store_true", help="P8|v3 research configuration (D-064)")
    p = add("p8-explain", _cmd_p8_explain, "ITERATION-8 variant e/f: per-bar rule results")
    p.add_argument("--variant", default="f", choices=["e", "f", "v3"])
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--side", default="short", choices=["short", "long"])
    p.add_argument("--from", dest="start", required=True, help="UTC, e.g. 2026-12-01T10:00")
    p.add_argument("--to", required=True, help="UTC, exclusive")
    p = add("iter9-run", _cmd_iter9_run, "P9|g (variant g): informational backtest A/B, BTC")
    p.add_argument("--copy-to", default="docs/research")
    p.add_argument("--screens", default="docs/screens/iter9")
    p = add("p9-explain", _cmd_p9_explain, "variant g (P9|g): per-sweep rule results")
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--side", default="short", choices=["short", "long"])
    p.add_argument("--from", dest="start", required=True, help="UTC, e.g. 2026-12-02T11:00")
    p.add_argument("--to", required=True, help="UTC, exclusive")
    p.add_argument("--state", action="store_true", help="also the 15-minute top-down state")
    p = add("calls", _cmd_calls, "Profesor call journal: add / list / import (D-057)")
    p.add_argument("--db", default=None, help="SQLite path (default data/paper/paper.sqlite)")
    cs = p.add_subparsers(dest="action", required=True)
    ca = cs.add_parser("add", help="add one call")
    ca.add_argument("--ts", required=True, help="call time UTC, e.g. 2026-11-27T15:07")
    ca.add_argument("--symbol", required=True)
    ca.add_argument("--side", required=True, choices=["long", "short"])
    ca.add_argument("--zone", required=True, help="LOW-HIGH")
    ca.add_argument("--entry", type=float, default=None)
    ca.add_argument("--sl", type=float, default=None)
    ca.add_argument("--tp", type=float, default=None)
    ca.add_argument("--note", default="")
    ca.add_argument("--source", default="", help='e.g. "discord 2026-11-27 15:07"')
    ca.add_argument("--kind", default="entry", choices=["entry", "plan"],
                    help="entry = his trade (default); plan = zone announced before price is "
                         "there (entry / SL / TP optional)")  # fmt: skip
    cs.add_parser("list", help="list calls with their matches per variant")
    cn = cs.add_parser("annotate", help="feature card per call (no lookahead) + SUMMARY.md")
    g = cn.add_mutually_exclusive_group(required=True)
    g.add_argument("--id", type=int, help="one call")
    g.add_argument("--all", action="store_true", help="every logged call")
    cn.add_argument("--out", default="docs/research/calls")
    cn.add_argument("--no-fetch", action="store_true",
                    help="no REST: spot / perp 1s bars from the cache or the daily archive only")  # fmt: skip
    ci = cs.add_parser(
        "import", help="import a CSV (ts_utc,symbol,side,zone,entry,sl,tp,note,source)"
    )
    ci.add_argument("file")
    p = add("shadow", _cmd_shadow, "Spot feed + HTF / spot-vs-perp shadow log (D-058)")
    p.add_argument("--once", action="store_true", help="one fill + log cycle, then exit")
    p = add("oi-fetch", _cmd_oi_fetch, "Binance perp 5m open interest into data/oi (D-072)")
    p = add(
        "bigtrades-backfill",
        _cmd_bigtrades_backfill,
        "Big-trade prints from aggTrades archives (D-072)",
    )
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--symbols", nargs="+", default=None)
    p = add("bubbles", _cmd_bubbles, "Volume bubbles: archive backfill / shadow log (D-075)")
    p.add_argument("action", choices=["backfill", "log"])
    p.add_argument("--days", type=int, default=9)
    p.add_argument("--symbols", nargs="+", default=None)
    add("exits", _cmd_exits, "Shadow exit comparison E0-E7 of every paper trade (D-076)")
    p = add("divergences", _cmd_divergences, "Divergence shadow log + report (D-072)")
    p.add_argument("--symbols", nargs="+", default=None)
    p.add_argument(
        "--report", default=None, help="write the report here (docs/research/DIVERGENCES.md)"
    )
    p.add_argument("--report-only", action="store_true", help="no recompute, report from the table")
    p = add("spot-fill", _cmd_spot_fill, "Spot 1m klines + taker-buy volume (data.binance.vision)")
    p.add_argument("--start", required=True)
    p.add_argument("--end", required=True)
    p.add_argument("--symbols", nargs="+", default=None)
    p = add("spot-validate", _cmd_spot_validate, "Spot kline delta vs spot aggTrades (D-058)")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--minutes", type=int, default=60)
    p.add_argument("--out", default=None, help="write the JSON result here")
    p = add("xflow", _cmd_xflow, "Live multi-exchange BTC taker flow (D-061)")
    p.add_argument("--no-backfill", action="store_true")
    p = add("xflow-backfill", _cmd_xflow_backfill, "Bybit / OKX archives, Bitfinex margin (D-061)")
    p.add_argument("--start", default=None)
    p.add_argument("--end", default=None)
    p.add_argument("--sources", nargs="+", default=["bybit", "okx", "margin"],
                   choices=["bybit", "okx", "margin"])  # fmt: skip
    p = add("xflow-validate", _cmd_xflow_validate, "xflow minutes vs exchange 1m candles (D-061)")
    p.add_argument("--start", required=True, help="UTC, e.g. 2026-12-01T14:00")
    p.add_argument("--end", required=True)
    p.add_argument("--out", default=None)
    p = add("cvd-check", _cmd_cvd_check, "Plotted CVD vs spot / perp aggTrades (D-059)")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--start", required=True, help="UTC, e.g. 2026-11-30T23:00")
    p.add_argument("--end", required=True, help="UTC, after one midnight")
    p.add_argument("--out", default=None, help="write the JSON result here")
    p = add("paper-run", _cmd_paper_run, "Live paper engine (no orders): klines -> rules -> ledger")
    p.add_argument("--db", default=None, help="SQLite path (default data/paper/paper.sqlite)")
    p.add_argument("--max-loops", type=int, default=None, help="stop after N minutes (tests)")
    p = add("web", _cmd_web, "Paper dashboard (read-only, 127.0.0.1 only)")
    p.add_argument("--db", default=None)
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--demo", action="store_true", help="label as DEMO data (demo database)")
    add("telegram-test", _cmd_telegram_test, "Send one Telegram test message (.env settings)")
    p = add("telegram-preview", _cmd_telegram_preview,
            "Render and send sample entry / exit / weekly Telegram messages")  # fmt: skip
    p.add_argument("--db", default=None)
    p.add_argument("--symbol", default=None, help="newest setup of this symbol (default: any)")
    p.add_argument(
        "--out", default=None, help="where the PNGs go (default data/paper/charts/preview)"
    )
    p.add_argument("--dry-run", action="store_true", help="render and print only, do not send")
    p.add_argument("--only", nargs="+", choices=["entry", "exit", "weekly"], default=None)
    p = add("verify", _cmd_verify, "Independent cross-check of the engine's chart values")
    p.add_argument("--db", default=None)
    p.add_argument("--symbols", nargs="+", default=None)
    p.add_argument("--no-rest", action="store_true", help="skip the Binance REST candle check")
    p.add_argument("--history-days", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p = add("zones", _cmd_zones, "Zone audit: H1/M30 zones of the last days with their state")
    p.add_argument("--db", default=None)
    p.add_argument("--symbols", nargs="+", default=None)
    p.add_argument("--days", type=int, default=None, help="default paper.zone_history_days")
    p.add_argument("--no-rest", action="store_true", help="no REST tail (stored candles only)")
    p.add_argument("--json", action="store_true")
    p = add("paper-demo-db", _cmd_paper_demo_db, "DEMO dashboard database from window B")
    p.add_argument("--out", default="data/paper/demo")
    p.add_argument(
        "--ref-trades",
        default="data/research/runs/20261127T211931Z-paperref-a086f3e1/trades.parquet",
    )
    p = add("paper-ref-run", _cmd_paper_ref_run, "Paper variants reference backtest on A and B")
    p.add_argument("--copy-to", default="docs/research")
    p.add_argument(
        "--iter5-trades",
        default="data/research/runs/20261127T194620Z-iter5-da431f34/trades.parquet",
    )
    p = add("iter6-run", _cmd_iter6_run, "ITERATION-6 imbalance tags + F1/F2 filter test")
    p.add_argument("--copy-to", default="docs/research")
    p = add("iter7-run", _cmd_iter7_run, "ITERATION-7 Initial Balance tags + G1/G2 filter test")
    p.add_argument("--copy-to", default="docs/research")
    p = add("iter5-run", _cmd_iter5_run, "ITERATION-5 (FINAL) in-sample grid, gate, report, charts")
    p.add_argument("--copy-to", default="docs/research")
    p = add("plan-run", _cmd_plan_run, "MASTER-PLAN phase a (Supply Zone) or b (Dalton)")
    p.add_argument("--phase", choices=["a", "b"], required=True)
    p.add_argument("--copy-to", default="docs/research")
    p = add("live", _cmd_live, "Run the live collector (network)")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--duration", type=float, default=0, help="Seconds; 0 = forever")
    p.add_argument("--no-resume", action="store_true")
    p = add("levels", _cmd_levels, "Print levels and zones as of a timestamp (UTC)")
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--ts", required=True, help="ISO time, e.g. 2026-11-20T14:00")
    p = add("footprint", _cmd_footprint, "Print the footprint of the bar containing --ts")
    p.add_argument("--symbol", default="BTCUSDT")
    p.add_argument("--ts", required=True)
    p.add_argument("--res", default="5m", choices=["1m", "3m", "5m", "15m", "1h"])
    p = add("sanity-plots", _cmd_sanity_plots, "PNG of random days with levels + VWAP bands")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--n-days", type=int, default=3)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", default="docs/sanity")
    p.add_argument("--day", action="append", default=[], help="Also plot this day (repeat)")
    p = add("levels-stats", _cmd_levels_stats, "Levels/zones per day and zone widths (report)")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--out", default="")
    p.add_argument("--title", default="Level statistics")
    p = add("backtest", _cmd_backtest, "Phase 3 tuning-window run (in-sample report)")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--copy-to", default="docs/research", help="Also copy REPORT.md here")
    p = add("iteration1", _cmd_iteration1, "ITERATION-1 in-sample run (pre-registered)")
    p.add_argument("--symbols", nargs="+", default=["BTCUSDT", "ETHUSDT"])
    p.add_argument("--copy-to", default="docs/research")
    p.add_argument("--median-only", action="store_true", help="Print the zone-score median")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    rc: int = args.func(args)
    return rc


if __name__ == "__main__":
    sys.exit(main())
