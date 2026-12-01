"""Paper variants: their strategy grid and their frozen rule version."""

from __future__ import annotations

import hashlib
import json

from flowlevels.config import AppConfig, PaperVariant
from flowlevels.strategies import method5 as m5

LABELS = {"e": "e — Profesor (replika)", "f": "f — Profesor v2"}  # user-facing, Polish
P8_KEYS = {"SFP": "P8|primary", "SFP2": "P8|v2"}  # trigger -> ITERATION-8 config key


def is_m8(v: PaperVariant) -> bool:
    """Variants e (`P8|primary`, D-055) and f (`P8|v2`, D-062): ITERATION-8 rule sets, not a
    method5 grid."""
    return v.trigger in P8_KEYS


def label_of(variant_id: str) -> str:
    return LABELS.get(variant_id, variant_id)


def grid_of(v: PaperVariant) -> m5.Grid:
    if is_m8(v):
        raise ValueError(f"variant {v.id} is an ITERATION-8 variant, not a method5 grid")
    return m5.Grid(v.trigger, v.k, v.exit2, v.stop)


def key_of(v: PaperVariant) -> str:
    return P8_KEYS[v.trigger] if is_m8(v) else grid_of(v).key


def rule_inputs(cfg: AppConfig, v: PaperVariant) -> dict[str, object]:
    """Everything that can change a variant's trades (and nothing operational). Variants a-d
    keep exactly their original inputs (their versions must not change)."""
    syms = cfg.iteration5.symbols
    out: dict[str, object] = {
        "variant": v.model_dump(mode="json", exclude={"id"}),
        "iteration5": cfg.iteration5.model_dump(mode="json"),
        "levels": cfg.levels.model_dump(mode="json"),
        "symbols": {s: cfg.symbol(s).model_dump(mode="json") for s in syms},
        "costs": cfg.costs.model_dump(mode="json"),
    }
    if is_m8(v):
        fc = cfg.footprint
        out["iteration8"] = cfg.iteration8.model_dump(
            mode="json", exclude={"bootstrap_reps", "min_trades_a", "kill_ci_lower_r",
                                  "prior_configs", "match_window_h", "match_zone_tol_k_atr",
                                  "configs"}
        )  # fmt: skip
        out["absorption"] = cfg.signals.absorption.model_dump(mode="json")
        out["baseline"] = {"days": fc.baseline_days, "slot": fc.baseline_slot_minutes,
                           "min_samples": fc.baseline_min_samples}  # fmt: skip
    if v.trigger == "SFP2":  # f only: e's inputs (and version) stay exactly as before
        out["iteration8v2"] = cfg.iteration8v2.model_dump(mode="json", exclude={"prior_configs"})
    return out


def rules_hash(cfg: AppConfig, v: PaperVariant) -> str:
    canon = json.dumps(rule_inputs(cfg, v), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode()).hexdigest()[:12]


def variant_grids(cfg: AppConfig) -> list[m5.Grid]:
    return [grid_of(v) for v in cfg.paper.variants if not is_m8(v)]
