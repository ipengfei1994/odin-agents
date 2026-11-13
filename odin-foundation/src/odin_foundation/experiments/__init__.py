"""运行元信息：配置哈希、Run ID、配对种子、重复计划、Manifest。"""
from .config import (
    canonical_config,
    config_diff,
    config_hash,
    freeze_config,
    merge_configs,
)
from .run import (
    RunPlan,
    build_manifest,
    make_run_id,
    paired_plans,
    paired_seed_pairs,
    repeat_plan,
)

__all__ = [
    "RunPlan",
    "build_manifest",
    "canonical_config",
    "config_diff",
    "config_hash",
    "freeze_config",
    "make_run_id",
    "merge_configs",
    "paired_plans",
    "paired_seed_pairs",
    "repeat_plan",
]
