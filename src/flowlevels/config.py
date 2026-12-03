"""Versioned YAML config. Every detector/level/research threshold lives here, not in code.

`config_hash()` is a stable hash of the *parsed* config (key order and formatting do not
matter) and must be recorded in every result/report together with the git commit.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SymbolConfig(_Strict):
    exchange_tick: float = Field(gt=0, description="Exchange price tick (price filter)")
    bucket: float = Field(gt=0, description="Footprint price bucket size")
    tpo_tick: float = Field(gt=0, description="TPO / volume-profile row size")

    @model_validator(mode="after")
    def _bucket_multiple(self) -> SymbolConfig:
        for name in ("bucket", "tpo_tick"):
            ratio = getattr(self, name) / self.exchange_tick
            if abs(ratio - round(ratio)) > 1e-9:
                raise ValueError(f"{name} must be a multiple of exchange_tick")
        r = self.tpo_tick / self.bucket
        if r < 1 - 1e-9 or abs(r - round(r)) > 1e-9:
            raise ValueError("tpo_tick must be a multiple of bucket (volume profile rows)")
        return self


class RetentionConfig(_Strict):
    raw_live_ticks_days: int = Field(default=7, ge=1)
    footprint_1m_days: int = Field(default=30, ge=1)


class FootprintConfig(_Strict):
    imb_ratio: float = Field(default=3.0, gt=1)
    imb_min_volume: float = Field(default=0.0, ge=0, description="Min volume (base units)")
    stack_n: int = Field(default=3, ge=2)
    baseline_days: int = Field(default=20, ge=1)
    baseline_slot_minutes: int = Field(default=30, ge=1)
    baseline_min_samples: int = Field(default=5, ge=1)


class LevelsConfig(_Strict):
    tpo_period_minutes: int = Field(default=30, ge=1)
    value_area_pct: float = Field(default=0.70, gt=0, lt=1)
    naked_poc_lookback_days: int = Field(default=10, ge=1)
    hvn_smoothing_rows: int = Field(default=5, ge=1, description="Odd moving-average window")
    hvn_min_prominence: float = Field(
        default=0.05,
        ge=0,
        description="Minimum peak/valley prominence as a fraction of the smoothed profile max",
    )
    hvn_min_distance_k_atr: float = Field(
        default=0.5, ge=0, description="Minimum distance between nodes of one kind, x ATR(1h)"
    )
    hvn_top_n: int = Field(default=3, ge=0, description="Max HVNs per profile, by prominence")
    lvn_top_n: int = Field(default=3, ge=0, description="Max LVNs per profile, by prominence")
    atr_period_1h: int = Field(default=14, ge=1)
    confluence_k_atr: float = Field(
        default=0.25, gt=0, description="Max distance of a member from the zone anchor, x ATR"
    )
    zone_tolerance_k_atr: float = Field(default=0.10, ge=0)
    zone_max_width_k_atr: float = Field(
        default=0.5, gt=0, description="Hard cap on zone width (high - low incl. tolerance), x ATR"
    )
    weights: dict[str, float] = Field(default_factory=dict, description="Level-type weights")

    @model_validator(mode="after")
    def _zone_width(self) -> LevelsConfig:
        if self.zone_max_width_k_atr <= 2 * self.zone_tolerance_k_atr:
            raise ValueError("zone_max_width_k_atr must exceed 2 x zone_tolerance_k_atr")
        return self

    def weight(self, level_type: str) -> float:
        return self.weights.get(level_type, 1.0)


class FeeProfile(_Strict):
    venue: str = Field(min_length=1, description="Execution venue the fees apply to")
    taker_fee: float = Field(ge=0, description="Fraction of notional per side")
    maker_fee: float = Field(description="Fraction of notional per side (negative = rebate)")
    tier: str = Field(min_length=1)
    as_of: str = Field(min_length=1, description="Date the rates were checked (YYYY-MM-DD)")
    source: str = Field(min_length=1, description="Where the rates come from")


class SlippageScenario(_Strict):
    """Adverse slippage per side: `amount` x unit, where unit is the Binance footprint bucket
    of the signal symbol or the tick of the OKX execution instrument."""

    unit: Literal["bucket", "exec_tick"]
    amount: float = Field(ge=0)


class ExecutionInstrument(_Strict):
    venue: str = Field(min_length=1)
    inst_id: str = Field(min_length=1)
    contract_type: str = Field(min_length=1, description="linear | inverse")
    contract_value: float = Field(gt=0)
    contract_value_ccy: str = Field(min_length=1)
    settle_ccy: str = Field(min_length=1)
    tick: float = Field(gt=0)
    min_size_contracts: float = Field(gt=0)
    status: str = Field(min_length=1)
    as_of: str = Field(min_length=1)
    source: str = Field(min_length=1)


class CostsConfig(_Strict):
    """Execution costs. Signals come from Binance USD-M; fees are those of the execution venue.

    `fee_profile` selects one of `fee_profiles` and `slippage` one of `slippage_scenarios`;
    results record both names. The other entries are alternatives/sensitivities.
    """

    fee_profile: str
    fee_profiles: dict[str, FeeProfile]
    slippage: str = "bucket1"
    slippage_scenarios: dict[str, SlippageScenario] = Field(
        default_factory=lambda: {"bucket1": SlippageScenario(unit="bucket", amount=1.0)}
    )
    execution_instruments: dict[str, ExecutionInstrument] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _known_profile(self) -> CostsConfig:
        if self.fee_profile not in self.fee_profiles:
            raise ValueError(
                f"costs.fee_profile {self.fee_profile!r} not in {sorted(self.fee_profiles)}"
            )
        if self.slippage not in self.slippage_scenarios:
            raise ValueError(
                f"costs.slippage {self.slippage!r} not in {sorted(self.slippage_scenarios)}"
            )
        return self

    @property
    def fees(self) -> FeeProfile:
        return self.fee_profiles[self.fee_profile]

    @property
    def taker_fee(self) -> float:
        return self.fees.taker_fee

    @property
    def maker_fee(self) -> float:
        return self.fees.maker_fee


class DataQualityConfig(_Strict):
    max_trade_silence_s: float = Field(
        default=60.0,
        gt=0,
        description="A stretch without any trade longer than this is recorded as a data hole",
    )
    repair_holes_from_trades: bool = Field(
        default=True,
        description="Fill holes from the raw trades archive, kline-verified (D-032)",
    )


class AbsorptionConfig(_Strict):
    vol_z_min: float = Field(default=1.5, description="Robust z of bar volume")
    delta_frac_min: float = Field(
        default=0.15, ge=0, le=1, description="Against-direction delta / volume"
    )
    close_pos_min: float = Field(
        default=0.5, ge=0, le=1, description="Close position in the bar range, reversal side"
    )


class ExhaustionConfig(_Strict):
    extreme_frac_max: float = Field(
        default=0.10, gt=0, description="Volume at the extreme bucket / bar POC volume"
    )
    min_buckets: int = Field(default=3, ge=2, description="Minimum ladder length")
    close_pos_min: float = Field(default=0.5, ge=0, le=1)
    lookback_bars: int = Field(default=3, ge=1, description="New extreme vs the last N bars")


class DivergenceConfig(_Strict):
    lookback_bars: int = Field(default=3, ge=1, description="New extreme vs the last N bars")


class TrappedConfig(_Strict):
    delta_z_min: float = Field(default=1.5, description="Robust z of the prior bar's delta")
    close_pos_max: float = Field(
        default=0.33, ge=0, le=1, description="Prior bar closes in this part of its range"
    )


class SignalsConfig(_Strict):
    """Detectors and the confirmation score (SPEC 8). Defaults fixed before any results."""

    resolutions: list[str] = Field(default_factory=lambda: ["1m", "3m", "5m", "15m"])
    primary_resolution: str = "5m"
    window_bars: int = Field(default=4, ge=1, description="W: bars from the touch bar")
    score_threshold: float = Field(default=1.0, gt=0)
    weights: dict[str, float] = Field(
        default_factory=lambda: {
            "absorption": 1.0,
            "exhaustion": 1.0,
            "delta_divergence": 1.0,
            "stacked_imbalance": 1.0,
            "trapped": 1.0,
        }
    )
    absorption: AbsorptionConfig = AbsorptionConfig()
    exhaustion: ExhaustionConfig = ExhaustionConfig()
    delta_divergence: DivergenceConfig = DivergenceConfig()
    trapped: TrappedConfig = TrappedConfig()
    dynamic_min_minutes: int = Field(
        default=30, ge=0, description="A dynamic level needs this many closed anchor minutes"
    )


class ContextConfig(_Strict):
    """1h regime label (2 parameters): up/down if the 1h close moved more than
    trend_k_atr x ATR(1h) over lookback_h hours, else range."""

    lookback_h: int = Field(default=24, ge=1)
    trend_k_atr: float = Field(default=2.0, gt=0)


class TradeModelConfig(_Strict):
    stop_buffer_ticks: float = Field(default=2, ge=0, description="Execution-instrument ticks")
    min_stop_k_atr: float = Field(default=0.1, ge=0, description="Minimum stop distance x ATR")
    targets_r: list[float] = Field(default_factory=lambda: [1.0, 2.0, 3.0])
    max_hold_minutes: int = Field(default=240, ge=1, description="Time stop for every exit")
    primary_exit: str = "2R"


class ResearchConfig(_Strict):
    tuning_days: int = Field(default=60, ge=1)
    holdout_days: int = Field(default=274, ge=1, description="About 9 months")
    grid_window_bars: list[int] = Field(default_factory=lambda: [2, 4, 6])
    grid_score_threshold: list[float] = Field(default_factory=lambda: [1.0, 2.0, 3.0])
    min_n_per_group: int = Field(default=30, ge=1)
    bootstrap_reps: int = Field(default=2000, ge=100)
    ci_level: float = Field(default=0.90, gt=0, lt=1)
    power: float = Field(default=0.80, gt=0, lt=1)
    seed: int = 42
    gate_uplift_r: float = 0.15

    @model_validator(mode="after")
    def _grid_size(self) -> ResearchConfig:
        for name in ("grid_window_bars", "grid_score_threshold"):
            if not 1 <= len(getattr(self, name)) <= 3:
                raise ValueError(f"research.{name}: 1-3 values (SPEC 10)")
        return self


class Iteration1Config(_Strict):
    """ITERATION-1 (DECISIONS): confirmation as entry timing for level-to-level trades."""

    resolution: str = "5m"
    grid_score_threshold: list[float] = Field(default_factory=lambda: [2.0, 3.0])
    grid_window_bars: list[int] = Field(default_factory=lambda: [2, 3])
    grid_min_stop_k_atr: list[float] = Field(default_factory=lambda: [0.5, 0.75, 1.0])
    min_stop_cost_mult: float = Field(default=3.0, ge=0, description="x round-trip cost")
    min_target_r: float = Field(default=1.5, gt=0, description="Target distance / stop")
    time_stop_bars: int = Field(default=48, ge=1)
    first_touch_only: bool = True
    min_zone_score: float | None = Field(
        default=None, description="Frozen in-sample median of static zone scores"
    )
    min_treatment_trades: int = Field(default=100, ge=1)
    secondary_exits: list[str] = Field(default_factory=lambda: ["2R", "3R"])


class SupplyZoneConfig(_Strict):
    """Owner's Supply Zone bot (docs/strategies/SUPPLY_ZONE_SPEC.md); values = live code."""

    # bot frames and scan
    n_1h: int = 300
    n_4h: int = 150
    min_1h: int = 100
    min_4h: int = 50
    scan_delay_s: int = 180
    # regime (4h)
    regime_ema_fast: int = 20
    regime_ema_slow: int = 50
    regime_slope_bars: int = 10
    regime_slope_threshold: float = 0.05
    regime_thresholds: dict[str, float] = Field(default_factory=dict)  # by base asset
    regime_threshold_default: float = 0.1
    # core strategy
    recalc_interval: int = 50
    zone_lookback: int = 50
    zone_body_atr: float = 1.2
    zone_tolerance_pct: float = 0.5
    vp_lookback_bars: int = 100
    vp_bins: int = 50
    vp_poc_tolerance_pct: float = 1.5
    fvg_min_gap_pct: float = 0.1
    fvg_max_age_bars: int = 50
    fvg_fill_threshold_pct: float = 80.0
    rsi_period: int = 14
    rsi_short_min: float = 55.0
    rsi_long_max: float = 45.0
    atr_period: int = 14
    min_rr: float = 1.5
    atr_sl_mult: float = 1.5
    atr_tp_mult: float = 3.0
    long_tp_factor: float = 2.0
    # entry filters
    volume_spike_lookback: int = 20
    volume_spike_multiplier: float = 1.5
    local_extreme_lookback: int = 20
    local_extreme_max_age: int = 3
    multiday_extreme_lookback: int = 100
    ema_distance_period: int = 20
    ema_distance_atr_multiplier: float = 3.0
    # engine SL/TP
    sl_atr_period: int = 14
    swing_lookback: int = 20
    sl_zone_buffer_atr: float = 0.3
    sl_swing_buffer_atr: float = 0.2
    tp2_atr_mult: float = 1.5
    partial_tp_min_rr: float = 1.5
    min_rr_required: float = 3.0
    tp1_size: float = 0.33
    # management
    chandelier_lookback: int = 10
    chandelier_atr_mult: float = 2.5
    cooldown_hours: int = 48

    def threshold(self, base: str) -> float:
        return self.regime_thresholds.get(base, self.regime_threshold_default)


class Iteration2Config(_Strict):
    """ITERATION-2 (DECISIONS): Supply Zone trades + orderflow confirmation near entry."""

    resolution: str = "5m"
    grid_score_threshold: list[float] = Field(default_factory=lambda: [1.0, 2.0, 3.0])
    grid_window_bars: list[int] = Field(default_factory=lambda: [2, 3])
    min_confirmed_trades: int = 30
    min_total_trades: int = 30
    gate_expectancy_r: float = 0.0
    gate_uplift_r: float = 0.15


class PlanConfig(_Strict):
    """MASTER-PLAN windows (DECISIONS). Dates inclusive, UTC days."""

    a_start: dt.date = dt.date(2024, 12, 28)
    a_end: dt.date = dt.date(2025, 12, 27)
    holdout_start: dt.date = dt.date(2025, 12, 28)
    holdout_end: dt.date = dt.date(2026, 9, 27)
    b_start: dt.date = dt.date(2026, 9, 28)
    b_end: dt.date = dt.date(2026, 11, 26)
    warmup_days: int = 40
    min_trades: int = 60
    sensitivities: list[str] = Field(
        default_factory=lambda: ["default", "maker_entry", "slip_okx_2tick", "slip_okx_4tick"]
    )


class Iteration4Config(_Strict):
    """ITERATION-4 (FINAL), docs/research/ITERATION-4-PREREG.md. Pre-registered 2026-11-27."""

    bias: list[str] = Field(default_factory=lambda: ["b1", "b2"])
    confirmation: list[str] = Field(default_factory=lambda: ["c1", "c2"])
    min_rr: list[float] = Field(default_factory=lambda: [2.0, 3.0])
    ema_period: int = 50
    ema_slope_bars: int = 3
    fractal_n: int = 2
    zone_timeframes: list[str] = Field(default_factory=lambda: ["1h", "30m"])
    zone_max_age_h: int = 168
    sweep_ticks: int = 1
    top_third: float = 0.6666666666666666
    orderflow_res: str = "30m"
    orderflow_detectors: list[str] = Field(default_factory=lambda: ["absorption", "exhaustion"])
    min_stop_k_atr: float = 0.25
    min_stop_cost_mult: float = 3.0
    time_stop_minutes: int = 1440
    footprint_warmup_days: int = 20
    chunk_rows: int = 1_000_000
    max_disk_pct: float = 70.0


class Iteration5Config(_Strict):
    """ITERATION-5 (FINAL, binding hold-out), docs/research/ITERATION-5-PREREG.md.
    Pre-registered 2026-11-27."""

    symbols: list[str] = Field(
        default_factory=lambda: ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
    )
    trigger: list[str] = Field(default_factory=lambda: ["T1", "T2"])
    stop_k_atr: list[float] = Field(default_factory=lambda: [0.25, 0.5])
    second_exit: list[str] = Field(default_factory=lambda: ["lvl", "trail"])
    warmup_days: int = 150
    ema_period: int = 50
    ema_slope_bars: int = 3
    fractal_n: int = 2
    zone_timeframes: list[str] = Field(default_factory=lambda: ["1h", "30m"])
    zone_max_age_h: int = 168
    sweep_ticks: int = 1
    top_third: float = 0.6666666666666666
    sweep_range_k_atr15: float = 1.5
    atr15_period: int = 14
    t2_confirm_bars: int = 3
    pin_wick_body: float = 2.0
    pin_close_third: float = 0.6666666666666666
    min_stop_k_atr: float = 0.5
    min_stop_cost_mult: float = 3.0
    tp1_min_r: float = 1.0
    tp1_fraction: float = 0.5
    trail_k_atr: float = 1.5
    time_stop_minutes: int = 2880
    min_trades: int = 100
    min_positive_symbols: int = 4


class Iteration6Config(_Strict):
    """ITERATION-6: Market Profile imbalance as a context filter (DECISIONS ITERATION-6).
    Research only; pre-registered 2026-11-29. Re-uses stored trades (no re-simulation)."""

    iter5_run: str = "20261127T194620Z-iter5-da431f34"
    paperref_run: str = "20261127T211931Z-paperref-a086f3e1"
    filter_configs: list[str] = Field(default_factory=lambda: ["T2|k0.5|trail", "T2|wick|trail"])
    filters: list[str] = Field(default_factory=lambda: ["F1", "F2"])
    min_trades: int = 100
    bootstrap_reps: int = Field(default=10_000, ge=100)
    prior_configs: int = 78


class Iteration7Config(_Strict):
    """ITERATION-7: Initial Balance as a direction filter (DECISIONS ITERATION-7). Research
    only; pre-registered 2026-11-29. Inputs = the stored trades named in `iteration6`."""

    sessions: dict[str, int] = Field(
        default_factory=lambda: {"utc": 0, "london": 480, "ny": 810}
    )  # session open, minutes after 00:00 UTC; the first is the primary (step 2) session
    ib_minutes: int = 60
    break_tf_minutes: int = 30
    narrow_lookback: int = 20
    filter_configs: list[str] = Field(default_factory=lambda: ["T2|k0.5|trail", "T2|wick|trail"])
    filters: list[str] = Field(default_factory=lambda: ["G1", "G2"])
    min_trades: int = 100
    bootstrap_reps: int = Field(default=10_000, ge=100)
    prior_configs: int = 82


class Iteration8Config(_Strict):
    """ITERATION-8 "El Profesor replica" (DECISIONS D-054, D-055). Pre-registered 2026-11-30.
    One fixed rule set (`primary`) + two diagnostics that can never be promoted. Bias, POIs,
    costs and the 150-day warm-up come from `iteration5`; the absorption thresholds from
    `signals.absorption`; the volume baseline from `footprint.baseline_*`."""

    symbols: list[str] = Field(
        default_factory=lambda: ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
    )
    configs: list[str] = Field(default_factory=lambda: ["primary", "diag1", "diag2"])
    # rule 2: dealing range = last confirmed 1H fractal high / low (n bars each side)
    range_fractal_n: int = 3
    premium_split: float = 0.5
    # rule 3: POI proximity at the sweep
    poi_tol_k_atr: float = 0.1
    # rule 4: SFP on 15m against a prior 15m fractal swing
    sfp_fractal_n: int = 2
    sfp_lookback_bars: int = 48
    # rule 5: confirmation window after the SFP candle close
    confirm_minutes: int = 60
    cvd_res_minutes: list[int] = Field(default_factory=lambda: [1, 5])
    absorption_res_minutes: list[int] = Field(default_factory=lambda: [1, 5])
    absorption_bucket_tol: int = 1
    mss_fractal_n: int = 2
    # rule 6: stop
    stop_k_atr: float = 0.1
    min_stop_cost_mult: float = 3.0
    # rule 7: management
    tp1_min_r: float = 1.0
    tp1_fraction: float = 0.5
    swing_target_fractal_n: int = 2
    time_stop_minutes: int = 1440
    # rule 8: filters
    session_start_min: int = 420  # 07:00 UTC, inclusive
    session_end_min: int = 1200  # 20:00 UTC, exclusive
    weekend_block_from_min: int = 6840  # minutes after Monday 00:00 UTC = Fri 18:00; blocked
    # from then through Sun 23:59 UTC
    range_edge_k_atr: float = 0.5
    max_trades_per_day: int = 1
    # statistics and verdict (window A, pooled, primary only)
    bootstrap_reps: int = Field(default=10_000, ge=100)
    min_trades_a: int = 30
    kill_ci_lower_r: float = -0.1
    prior_configs: int = 86
    # call journal matching (step 4)
    match_window_h: float = 6.0
    match_zone_tol_k_atr: float = 0.25


class Iteration8V2Config(_Strict):
    """Paper variant f "Profesor v2" = `P8|v2` (DECISIONS D-062, pre-registered 2026-12-01):
    the ITERATION-8 primary rule set (`iteration8`) with a daily-only bias, liquidity levels
    (session highs / lows, prior-day and developing VAH / VAL) as POIs and SFP references, a
    perp-delta orderflow alternative, a 15m MSS and HTF zones among the targets. Only the
    parameters that differ live here; everything else is read from `iteration8`."""

    # (b) sessions, [start, end) minutes after 00:00 UTC, of the prior and the current UTC day
    sessions: dict[str, list[int]] = Field(
        default_factory=lambda: {"asia": [0, 420], "london": [420, 720], "ny": [810, 1200]}
    )
    # (d) 15m MSS within this many minutes after the SFP close (also the orderflow window)
    confirm_minutes: int = 90
    mss_fractal_n: int = 2
    # (e) HTF zone near edges among the targets (D-058 definition)
    htf_target_timeframes: list[str] = Field(default_factory=lambda: ["4h", "1d"])
    # statistics of the informational backtest (not rules)
    prior_configs: int = 89


class Iteration8V3Config(_Strict):
    """Research configuration `P8|v3` "Profesor v3" (DECISIONS D-064, pre-registered
    2026-12-01): P8|v2 with a double sweep of the London high / low or a VAH / VAL as the setup
    and the internal 15m swing between the two sweeps as the TS level. Research only."""

    levels: list[str] = Field(
        default_factory=lambda: ["london_hi", "london_lo", "pd_vah", "pd_val", "dev_vah", "dev_val"]
    )
    second_sweep_from_min: int = 600  # the second sweep bar opens at/after 10:00 UTC
    min_bars_between: int = 2  # i >= a + 2
    # pre-registered paper decision (window A pooled)
    min_trades_a: int = 30
    min_ci_lower_r: float = -0.1
    prior_configs: int = 90


class Iteration9Config(_Strict):
    """Paper variant g "Profesor 1m" = `P9|g` (DECISIONS D-068, pre-registered 2026-12-02):
    daily bias -> 1h / 30m / 4H / D zone overlapping the session volume-profile VAH / VAL ->
    1m sweep of a 1m swing, 1m CVD divergence, 1m structure shift -> limit entry at the broken
    swing low (retest). Only g's rule hash reads this section."""

    symbols: list[str] = Field(default_factory=lambda: ["BTCUSDT"])
    session_start_min: int = 420  # R1: fills 07:00 <= t < 20:00 UTC
    session_end_min: int = 1200
    weekend_block_from_min: int = 6840  # Fri 18:00 UTC (minutes after Monday 00:00) -> Sun end
    max_trades_per_day: int = 1
    profile_anchor_min: int = 810  # R4: 13:30 UTC of the previous UTC day
    profile_row: float = 10.0  # R4: volume-profile row (BTC bucket, USD)
    zone_timeframes: list[str] = Field(default_factory=lambda: ["1h", "30m", "4h", "1d"])  # R5
    zone_max_age_days: int = 7
    zone_vah_tol_k_atr: float = 0.25  # R5: zone overlaps VAH / VAL +/- 0.25 x ATR(1h)
    swing_fractal_n: int = 3  # R7a: 1m fractal 3/3
    swing_max_age_min: int = 60  # R7a: swing high formed within the last 60 min
    shift_minutes: int = 15  # R7c: structure shift within 15 min after the sweep
    limit_valid_minutes: int = 15  # R8: limit order valid 15 min after the shift
    fill_through_ticks: int = 1  # R8: filled only if price trades through by >= 1 tick
    stop_ticks: int = 2  # R9: stop = X + max(2 ticks, 0.05 x ATR(1h))
    stop_k_atr: float = 0.05
    stop_floor_cost_mult: float = 2.0  # R9: floor = 2 x (maker + taker cost)
    tp1_min_r: float = 3.0  # R10
    tp1_fraction: float = 0.5
    target_fractal_n: int = 3  # R10: 1m and 5m fractal 3/3 lows / highs
    htf_runner_days: int = 150  # R10: runner HTF zones created in the last 150 days
    time_stop_utc_min: int = 1200  # R10: time stop at 20:00 UTC ...
    time_stop_minutes: int = 480  # ... or 8 h after the fill, whichever first
    # informational backtest (does not gate paper, D-068)
    prior_configs: int = 91


class PaperVariant(_Strict):
    """One paper-test variant (docs/PAPER_TEST.md). stop 'far' = POI far edge - k x ATR(1h);
    'wick' = the 30m confirmation candle's wick extreme - k x ATR(1h) (T2 only).
    trigger 'SFP' (variant e, D-055/D-057) = the ITERATION-8 primary rule set (`iteration8`):
    stop 'sweep' (sweep extreme + k x ATR(1h)), exit2 'be' (TP1, break-even, runner); trigger
    'SFP2' (variant f, D-062) = `P8|v2` (`iteration8` + `iteration8v2`), same stop and exits;
    trigger 'P1M' (variant g, D-068) = `P9|g` (`iteration9`), 1m trigger, same stop / exit kinds."""

    id: str
    trigger: Literal["T1", "T2", "SFP", "SFP2", "P1M"]
    stop: Literal["far", "wick", "sweep"]
    k: float = Field(ge=0)
    exit2: Literal["lvl", "trail", "be"]

    @model_validator(mode="after")
    def _wick_needs_t2(self) -> PaperVariant:
        if self.stop == "wick" and self.trigger != "T2":
            raise ValueError("the wick stop is defined for T2 only")
        sfp = (self.trigger in ("SFP", "SFP2", "P1M"), self.stop == "sweep", self.exit2 == "be")
        if any(sfp) and not all(sfp):
            raise ValueError("triggers SFP / SFP2 / P1M go with stop 'sweep' and exit2 'be' only")
        return self


class PaperBacktestRef(_Strict):
    """A variant's in-sample reference (A+B, default costs), shown next to its paper results."""

    n: int
    exp_r: float
    exp_bps: float
    win_rate: float
    source: str


class PaperConfig(_Strict):
    """Live paper forward test (DECISIONS PAPER-PLAN). Rules come from `iteration5`; only the
    variants' stop/exit choice is set here. Operational fields do not enter a version hash."""

    variants: list[PaperVariant] = Field(
        default_factory=lambda: [
            PaperVariant(id="a", trigger="T2", stop="far", k=0.5, exit2="trail"),
            PaperVariant(id="b", trigger="T2", stop="far", k=0.5, exit2="lvl"),
            PaperVariant(id="c", trigger="T2", stop="wick", k=0.1, exit2="trail"),
            PaperVariant(id="d", trigger="T1", stop="far", k=0.5, exit2="lvl"),
        ]
    )
    backtest: dict[str, PaperBacktestRef] = Field(default_factory=dict)
    poll_offset_s: float = Field(default=3.0, ge=0, lt=50)
    poll_limit: int = Field(default=5, ge=2, le=99)  # REST weight 1 below 100
    poll_retries: int = Field(default=3, ge=0, le=10)
    poll_retry_s: float = Field(default=2.0, gt=0, le=15)
    backfill_page: int = Field(default=1000, ge=100, le=1000)  # weight 5
    backfill_pace_s: float = Field(default=1.0, ge=0.2)
    flush_minutes: int = Field(default=15, ge=1)
    chart_bars: int = Field(default=400, ge=50, le=2000)
    stall_alert_minutes: int = Field(default=5, ge=2)
    heartbeat_stale_minutes: int = Field(default=3, ge=1)
    disk_alert_pct: float = Field(default=70.0, gt=0, le=100)
    verify_minutes: int = Field(default=15, ge=1, le=1440)
    verify_rel_tol: float = Field(default=1e-9, gt=0, le=1e-3)
    verify_history_days: int = Field(default=14, ge=0, le=120)
    zone_history_days: int = Field(default=7, ge=1, le=30)  # zone audit / "used zones" view
    summary_timezone: str = "Europe/Warsaw"
    display_timezone: str = "Europe/Warsaw"  # times in Telegram texts / charts (DB stays UTC)
    summary_weekday: int = Field(default=6, ge=0, le=6)  # Monday = 0, Sunday = 6
    summary_time: str = Field(default="20:00", pattern=r"^\d{2}:\d{2}$")
    ci_min_trades: int = 10
    freeze_trades: int = 30
    decision_trades: int = 50
    ci_lower_min_r: float = -0.1


class XflowConfig(_Strict):
    """Multi-exchange BTC taker flow (D-061): public trade streams aggregated to 1-minute taker
    buy / sell volume (BTC), Bybit / OKX archive backfill, Bitfinex margin position sizes.
    Display and shadow logging only. Protocol facts are verified in docs/DATA_SOURCES.md."""

    symbol: str = "BTCUSDT"  # the dashboard / shadow-log symbol these sources belong to
    coinbase_ws_url: str = "wss://ws-feed.exchange.coinbase.com"
    coinbase_product: str = "BTC-USD"
    bybit_ws_url: str = "wss://stream.bybit.com/v5/public/linear"
    bybit_symbol: str = "BTCUSDT"
    bybit_ping_s: float = Field(default=20.0, ge=5.0, le=25.0)
    bybit_archive_url: str = "https://public.bybit.com/trading"
    okx_ws_url: str = "wss://ws.okx.com/ws/v5/public"
    okx_rest_url: str = "https://www.okx.com"
    okx_inst: str = "BTC-USDT-SWAP"
    okx_ct_val: float = Field(default=0.01, gt=0)  # BTC per contract; checked at startup
    okx_ping_s: float = Field(default=20.0, ge=5.0, le=29.0)
    bitfinex_ws_url: str = "wss://api-pub.bitfinex.com/ws/2"
    bitfinex_rest_url: str = "https://api-pub.bitfinex.com"
    bitfinex_symbol: str = "tBTCUSD"
    grace_s: float = Field(default=2.0, ge=0.0, le=30.0)  # a minute is final this long after it
    flush_s: float = Field(default=60.0, ge=10.0, le=600.0)
    reconnect_max_s: float = Field(default=60.0, ge=5.0, le=600.0)
    margin_every_min: int = Field(default=5, ge=1, le=60)  # Bitfinex pos.size sample grid
    rest_pace_s: float = Field(default=5.0, ge=1.0)  # Bitfinex stats: 15 req/min limit
    backfill_start: dt.date = dt.date(2026, 9, 28)  # = shadow.log_start
    backfill_every_h: float = Field(default=6.0, ge=1.0, le=48.0)


class BubblesConfig(_Strict):
    """Volume bubbles (D-075; display + shadow logging only, outside every rule hash): taker
    (aggressor) volume of Binance USD-M perp + Bybit linear perp per 1-minute bar and price
    bucket (`data/bubbles`); a chart bar x bucket is a bubble when its volume is in the top
    `1 - quantile` of the same bar size's bar x bucket volumes over the `window_days` UTC days
    before the bar's day (no lookahead). Sizes in base units (BTC for BTCUSDT)."""

    enabled: bool = True
    bybit_ws_url: str = "wss://stream.bybit.com/v5/public/linear"
    bybit_archive_url: str = "https://public.bybit.com/trading"
    bybit_ping_s: float = Field(default=20.0, ge=5.0, le=25.0)
    # price bucket per symbol (price units, a multiple of the tick; ~5 bp at 2026-12 prices)
    bucket: dict[str, float] = Field(
        default_factory=lambda: {"BTCUSDT": 25.0, "ETHUSDT": 1.0, "SOLUSDT": 0.04,
                                 "BNBUSDT": 0.25, "XRPUSDT": 0.0005, "DOGEUSDT": 0.00003}
    )  # fmt: skip
    quantile: float = Field(default=0.995, gt=0.5, lt=1.0)
    window_days: int = Field(default=7, ge=1, le=30)
    min_window_days: int = Field(default=2, ge=1, le=30)  # days with cells needed for a threshold
    max_view: int = Field(default=30, ge=1, le=200)  # bubbles per visible range (desktop)
    max_view_mobile: int = Field(default=12, ge=1, le=200)
    grace_s: float = Field(default=2.0, ge=0.0, le=30.0)  # a live minute is final this long after
    backfill_days: int = Field(default=9, ge=1, le=60)  # archive days kept complete (xflow child)
    log_timeframe: Literal["1m", "5m", "15m"] = "1m"  # bar size of the big_bubbles shadow log


class ShadowConfig(_Strict):
    """HTF (4H/1D) zones + spot-vs-perp CVD: display overlays and a research shadow log
    (DECISIONS D-058). Display and logging only: no rule, ledger or alert reads it, and it is
    outside every paper rule-version hash."""

    symbols: list[str] = Field(
        default_factory=lambda: ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT"]
    )
    # HTF zones: the H1/M30 zone pattern (method4.zones) on these UTC-aligned bars, active until
    # the first touch of the near edge (no age limit)
    htf_timeframes: list[Literal["4h", "1d"]] = ["4h", "1d"]
    lookback_days: int = Field(default=150, ge=120, le=400)  # zones created in the last N days
    # shadow log: only touches / swing events at or after this day (= plan.b_start; earlier
    # days are the hold-out or before it and are never logged)
    log_start: dt.date = dt.date(2026, 9, 28)
    horizons_h: list[Literal[4, 12, 24]] = [4, 12, 24]
    delta_window_min: int = Field(default=60, ge=5, le=240)
    swing_fractal_n: int = Field(default=2, ge=1, le=5)  # 4H swings: strict n-bar fractals
    # spot store (data/spot_klines) and its live REST feed (spot API weight 2 per request)
    spot_rest_url: str = "https://api.binance.com"
    spot_poll_offset_s: float = Field(default=5.0, ge=1.0, le=30.0)
    spot_pace_s: float = Field(default=1.0, ge=0.2, le=10.0)
    spot_flush_minutes: int = Field(default=2, ge=1, le=60)
    spot_weight_budget_1m: int = Field(default=300, ge=20, le=3000)
    loop_minutes: int = Field(default=5, ge=1, le=60)  # shadow log recompute cadence
    # dashboard CVD badge over the last N minutes (net imbalance = delta / volume)
    badge_window_min: int = Field(default=60, ge=5, le=240)
    badge_min_imbalance: float = Field(default=0.05, gt=0, lt=1)
    badge_lead_factor: float = Field(default=2.0, ge=1.0)
    cvd_min_coverage: float = Field(default=0.98, gt=0, le=1)  # chart: min share of minutes
    xflow: XflowConfig = Field(default_factory=XflowConfig)
    # D-072 (display + shadow logging only): Binance perp open interest (5m history, REST, the
    # shadow service), big trades (perp aggressor prints >= notional, a WS feed in the xflow
    # service) and the divergence shadow log (`divergence_events`)
    fapi_rest_url: str = "https://fapi.binance.com"
    fapi_weight_budget_1m: int = Field(default=300, ge=20, le=2000)
    oi_enabled: bool = True
    big_trades_ws_url: str = "wss://fstream.binance.com/market"  # routed (D-021)
    big_trades_usd: dict[str, float] = Field(
        default_factory=lambda: {"BTCUSDT": 1e6, "ETHUSDT": 5e5, "SOLUSDT": 2.5e5,
                                 "BNBUSDT": 1e5, "XRPUSDT": 2.5e5, "DOGEUSDT": 1e5}
    )  # fmt: skip
    big_trades_enabled: bool = True
    divergence_log: bool = True
    bubbles: BubblesConfig = Field(default_factory=BubblesConfig)  # D-075

    @model_validator(mode="after")
    def _routed_ws(self) -> ShadowConfig:
        # the unrouted fstream root carries no aggTrade (silent socket, D-021): fail fast
        from urllib.parse import urlsplit

        u = urlsplit(self.big_trades_ws_url)
        if u.hostname == "fstream.binance.com" and u.path.rstrip("/") != "/market":
            raise ValueError("shadow.big_trades_ws_url must be wss://fstream.binance.com/market")
        return self


class AppConfig(_Strict):
    version: int = Field(ge=1)
    symbols: dict[str, SymbolConfig]
    retention: RetentionConfig = RetentionConfig()
    footprint: FootprintConfig = FootprintConfig()
    levels: LevelsConfig = LevelsConfig()
    costs: CostsConfig
    data_quality: DataQualityConfig = DataQualityConfig()
    signals: SignalsConfig = SignalsConfig()
    context: ContextConfig = ContextConfig()
    trade_model: TradeModelConfig = TradeModelConfig()
    research: ResearchConfig = ResearchConfig()
    iteration1: Iteration1Config = Iteration1Config()
    supply_zone: SupplyZoneConfig = SupplyZoneConfig()
    iteration2: Iteration2Config = Iteration2Config()
    plan: PlanConfig = PlanConfig()
    iteration4: Iteration4Config = Iteration4Config()
    iteration5: Iteration5Config = Iteration5Config()
    iteration6: Iteration6Config = Iteration6Config()
    iteration7: Iteration7Config = Iteration7Config()
    iteration8: Iteration8Config = Iteration8Config()
    iteration8v2: Iteration8V2Config = Iteration8V2Config()
    iteration8v3: Iteration8V3Config = Iteration8V3Config()
    iteration9: Iteration9Config = Iteration9Config()
    paper: PaperConfig = PaperConfig()
    shadow: ShadowConfig = ShadowConfig()

    def symbol(self, name: str) -> SymbolConfig:
        try:
            return self.symbols[name]
        except KeyError as exc:
            raise KeyError(f"Symbol {name!r} not in config ({sorted(self.symbols)})") from exc


def load_config(path: Path | str) -> AppConfig:
    raw: Any = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Config {path} must be a mapping")
    return AppConfig.model_validate(raw)


def config_hash(cfg: AppConfig) -> str:
    canonical = json.dumps(cfg.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


def git_commit(cwd: Path | None = None) -> str:
    """Current git commit (short) with '-dirty' suffix; 'unknown' outside a repo."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=cwd,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return f"{sha}-dirty" if dirty else sha
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
