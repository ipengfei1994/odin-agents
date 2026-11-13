"""Run ID、配对种子、重复运行计划与 Manifest 构造。

关键约束：``run_id`` 只由「规范配置 + seed + 组件版本 + salt」决定，与输出目录、
执行次数、当前时间无关。干预/对照配对时两者共享同一个 seed，因此能从同一初始
状态分叉（前提是模型只用 seed 生成初始状态，不把干预参数混进初始化随机流）。
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..random.seeds import derive_seed
from ..utilities.hashing import content_hash
from .config import canonical_config, config_hash, merge_configs

__all__ = [
    "RunPlan",
    "build_manifest",
    "make_run_id",
    "paired_plans",
    "paired_seed_pairs",
    "repeat_plan",
]


def make_run_id(
    config: Mapping[str, Any],
    *,
    seed: int | None = None,
    components: Mapping[str, str] | None = None,
    salt: str = "",
) -> str:
    payload = {
        "config": canonical_config(config),
        "seed": seed,
        "components": dict(sorted((components or {}).items())),
        "salt": salt,
    }
    return f"run-{content_hash(payload)}"


@dataclass(frozen=True)
class RunPlan:
    """一条可复现的运行计划。"""

    run_id: str
    seed: int
    config: dict[str, Any] = field(default_factory=dict)
    config_hash: str = ""
    group: str = "main"
    pair_id: str | None = None
    condition: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "seed": self.seed,
            "config": dict(self.config),
            "config_hash": self.config_hash,
            "group": self.group,
            "pair_id": self.pair_id,
            "condition": self.condition,
        }


def repeat_plan(
    config: Mapping[str, Any],
    seeds: Sequence[int],
    *,
    components: Mapping[str, str] | None = None,
    group: str = "main",
    salt: str = "",
) -> list[RunPlan]:
    """同一配置在多个 seed 上的重复运行计划；顺序与 seeds 一致。"""
    plans: list[RunPlan] = []
    seen: set[str] = set()
    normalized = canonical_config(config)
    for seed in seeds:
        run_id = make_run_id(normalized, seed=int(seed), components=components, salt=salt)
        if run_id in seen:
            raise ValueError(f"重复的运行计划（run_id={run_id}）；请检查 seeds 是否有重复")
        seen.add(run_id)
        plans.append(RunPlan(
            run_id=run_id,
            seed=int(seed),
            config=normalized,
            config_hash=config_hash(normalized, salt=salt),
            group=group,
        ))
    return plans


def paired_seed_pairs(
    master_seed: int | str, n_pairs: int, *, salt: str = ""
) -> list[tuple[int, int]]:
    """生成 n 对独立配对种子；每对内两个 seed 不同但共享 ``pair_id`` 语义。

    注意：多数实验的「配对」应使用**相同 seed**（见 :func:`paired_plans`）。
    本函数用于「不同种子但需成对归档」的场景。
    """
    if n_pairs <= 0:
        raise ValueError("n_pairs 必须为正")
    return [
        (
            derive_seed(master_seed, salt, "pair", i, "a"),
            derive_seed(master_seed, salt, "pair", i, "b"),
        )
        for i in range(n_pairs)
    ]


def paired_plans(
    base_config: Mapping[str, Any],
    variants: Mapping[str, Mapping[str, Any]],
    n_pairs: int,
    *,
    master_seed: int | str = 0,
    components: Mapping[str, str] | None = None,
    salt: str = "",
) -> list[RunPlan]:
    """对照组与干预组同 seed 配对：同一对内的两个计划从相同初始状态分叉。

    ``variants`` 形如 ``{"control": {"dose": 0.0}, "treated": {"dose": 0.5}}``，
    键名完全由调用方定义。
    """
    if not variants:
        raise ValueError("variants 不能为空")
    if n_pairs <= 0:
        raise ValueError("n_pairs 必须为正")
    plans: list[RunPlan] = []
    for index in range(n_pairs):
        seed = derive_seed(master_seed, salt, "paired", index)
        pair_id = f"pair-{content_hash({'master': str(master_seed), 'i': index, 'salt': salt})[:12]}"
        for condition, overrides in variants.items():
            config = merge_configs(base_config, overrides)
            normalized = canonical_config(config)
            plans.append(RunPlan(
                run_id=make_run_id(normalized, seed=seed, components=components, salt=salt),
                seed=seed,
                config=normalized,
                config_hash=config_hash(normalized, salt=salt),
                group=condition,
                pair_id=pair_id,
                condition=condition,
            ))
    return plans


def build_manifest(
    plan: RunPlan,
    *,
    components: Mapping[str, str] | None = None,
    data_versions: Mapping[str, str] | None = None,
):
    """由运行计划构造 Foundation 的 :class:`RunManifest`。"""
    from ..schemas.run import RunManifest  # 局部导入避免包循环

    return RunManifest(
        run_id=plan.run_id,
        config_hash=plan.config_hash,
        seed=plan.seed,
        components=dict(components or {}),
        data_versions=dict(data_versions or {}),
        schema_versions={"odin_foundation": "1.0.0"},
        params=dict(plan.config),
        group=plan.group,
        pair_id=plan.pair_id,
    )
