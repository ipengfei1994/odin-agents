"""M11：实验对照入口（Sprint 6 完成标志）。

一套小型仿真实验从输入 → 同一 S0 的多组副本 → 多 seed 重复 → 全链路记录
（M12）→ 治理转移数据集（M13，JSONL + Parquet）→ 一致性校验与组间比较。
"""

from __future__ import annotations

import platform
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import yaml

from odin_social.dataset import (
    Transition,
    build_dataset,
    validate_transitions,
)
from odin_social.governance.config import load_governance_setup
from odin_social.governance.environment import GovernanceEnvironment
from odin_social.initialization import build_s0
from odin_social.inputs import load_experiment
from odin_social.inputs.manifest import canonical_json, sha256_text
from odin_social.population import AgentRuntimeConfig, load_agent_runtime_config
from odin_social.storage import RunStore, validate_dataset
from odin_social.storage.validation import ValidationReport

from .arm_comparator import compare_arms
from .arm_factory import arm_manifest, build_arms
from .config import load_experiment_design
from .scheduler import ArmRunResult, run_arm
from .seed_manager import SeedManager
from .state_forker import ExperimentState

DEFAULT_DESIGN = "configs/experiments/sprint6_design.yaml"


@dataclass
class ExperimentResult:
    """一次完整对照实验的产物摘要。"""

    experiment_id: str
    design_id: str
    output_dir: str
    runs: list[ArmRunResult] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    comparison: dict[str, Any] = field(default_factory=dict)
    dataset_info: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)
    transition_validation: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def completion_flag(self) -> bool:
        """完成标志：所有 run 跑满、转移样本合法、数据集校验通过。"""
        return (
            bool(self.runs)
            and all(run.completion_flag for run in self.runs)
            and bool(self.transitions)
            and bool(self.transition_validation.get("ok"))
            and bool(self.validation.get("ok"))
        )

    def summary(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "experiment_id": self.experiment_id,
            "design_id": self.design_id,
            "completion_flag": self.completion_flag,
            "run_count": len(self.runs),
            "transition_count": len(self.transitions),
            "runs": [run.metadata for run in self.runs],
            "comparison": self.comparison,
            "dataset": self.dataset_info,
            "validation": self.validation,
            "transition_validation": self.transition_validation,
            "metadata": self.metadata,
        }


def resolve_code_commit(project_root: Path) -> str | None:
    """尽力记录仿真代码 commit；非 git 环境明确写 None，不伪造。"""
    try:
        completed = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = completed.stdout.strip()
    return value if completed.returncode == 0 and value else None


def dependency_versions() -> dict[str, str]:
    versions: dict[str, str] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "PyYAML": yaml.__version__,
    }
    for name in ("pydantic", "pandas", "pyarrow", "networkx", "pytest"):
        try:
            module = __import__(name)
            versions[name] = str(getattr(module, "__version__", "unknown"))
        except ImportError:
            versions[name] = "not_installed"
    versions.pop("pytest", None)
    return versions


def _resolve(project_root: Path, path: str | Path) -> Path:
    candidate = Path(path).expanduser()
    return candidate.resolve() if candidate.is_absolute() else (project_root / candidate).resolve()


def _override_seeds(loaded: Any, plan: Any) -> None:
    """把派生的独立子流写进本次 repeat 的配置副本（S_t 的 R_t）。"""
    bundle = plan.as_bundle()
    seeds = loaded.experiment_config.seed_bundle.model_copy(deep=True)
    seeds.network = int(bundle["network"])
    seeds.opinion_init = int(bundle["opinion_init"])
    seeds.feed_sampling = int(bundle["feed_sampling"])
    seeds.governance = int(bundle["governance"])
    seeds.extra = {"opinion_update": int(bundle["extra"]["opinion_update"])}
    loaded.experiment_config = loaded.experiment_config.model_copy(
        update={"seed_bundle": seeds}
    )


def run_experiment(
    root_config_path: str | Path,
    project_root: str | Path | None = None,
    *,
    design_path: str | Path = DEFAULT_DESIGN,
    runtime_config_path: str | Path | None = None,
    rounds: int | None = None,
    seeds: Sequence[int] | None = None,
    output_dir: str | Path | None = None,
    code_commit: str | None = None,
    overwrite: bool = True,
    policy_id: str | None = None,
) -> ExperimentResult:
    """运行完整 Sprint 6 实验并返回结果摘要与数据集路径。

    ``policy_id`` 用于在登记了多个治理策略的设计里选定**本次唯一执行**的
    处理组；未指定且设计包含多个处理组时直接报错，避免一次实验混跑多种策略。
    """
    root_input = Path(root_config_path).expanduser()
    if project_root is not None:
        resolved_root = Path(project_root).resolve()
        root = (
            root_input.resolve()
            if root_input.is_absolute()
            else (resolved_root / root_input).resolve()
        )
    else:
        root = root_input.resolve()
        resolved_root = root.parents[2]
    resolved = load_experiment(root, resolved_root)
    design = load_experiment_design(design_path, resolved_root)
    if rounds is not None:
        design = design.model_copy(update={"rounds": int(rounds)})
    if seeds is not None:
        design = design.model_copy(update={"seeds": [int(seed) for seed in seeds]})
    registered_arms = list(design.arm_ids)
    design = design.select_arms(policy_id)
    selected_policy_id = next(
        arm.policy_id for arm in design.arms if arm.role == "treatment"
    ) if any(arm.role == "treatment" for arm in design.arms) else None
    total_rounds = int(design.rounds or resolved.loaded_experiment.experiment_config.rounds)
    if total_rounds < 1:
        raise ValueError("实验轮数必须 >= 1")

    loop_path = _resolve(resolved_root, design.loop_config)
    setup = load_governance_setup(loop_path, project_root=resolved_root)
    runtime_path = runtime_config_path or design.runtime_config
    runtime_config = (
        load_agent_runtime_config(str(_resolve(resolved_root, runtime_path)), str(resolved_root))
        if runtime_path is not None
        else AgentRuntimeConfig()
    )

    configured_repeat = max(
        int(design.repeat_count),
        int(resolved.loaded_experiment.experiment_config.repeat_count),
    )
    manager = SeedManager(
        design.seeds or None,
        repeat_count=configured_repeat,
        master_seed=design.master_seed,
    )
    plans = manager.plans()

    target_dir = _resolve(resolved_root, output_dir or design.output_dir)
    store = RunStore(target_dir)
    if overwrite:
        store.reset()
    active_commit = code_commit if code_commit is not None else resolve_code_commit(resolved_root)
    versions = dependency_versions()
    combined_config_hash = sha256_text(
        canonical_json(
            {
                "input": resolved.manifest.config_hash,
                "design": design.design_hash,
                "governance": setup.config_hash,
            }
        )
    )
    config_snapshot: dict[str, Any] = {
        "root_config_path": str(root),
        "config_hash": combined_config_hash,
        "input_manifest": resolved.manifest.to_dict(),
        # 单次实验只执行一种治理策略：记录本次选中的策略与设计文件登记的全部组
        "selected_policy_id": selected_policy_id,
        "design_registered_arms": registered_arms,
        "design": design.to_manifest(),
        "governance_loop": setup.loop.model_dump(mode="json"),
        "policy_configs": {
            name: config.model_dump(mode="json")
            for name, config in setup.policy_configs.items()
        },
        "seed_plans": [plan.model_dump(mode="json") for plan in plans],
    }
    started_at = datetime.now()
    runs: list[ArmRunResult] = []
    repeat_manifests: list[dict[str, Any]] = []
    policy_versions = {
        name: f"{config.strategy_id}@{config.strategy_version}"
        for name, config in setup.policy_configs.items()
    }

    for plan in plans:
        loaded = resolved.loaded_experiment.model_copy(deep=True)
        _override_seeds(loaded, plan)
        s0 = build_s0(
            loaded,
            resolved_root,
            runtime_config,
            output_path=None,
            input_manifest=resolved.manifest,
        )
        group_labels = dict(loaded.metric_config.parameters.get("group_labels", {}))
        agent_ids = sorted(agent.agent_id for agent in s0.bundle.initial_agents)
        missing = [agent_id for agent_id in agent_ids if agent_id not in group_labels]
        if missing:
            raise ValueError(
                "指标配置的群体标签没有覆盖实验人口（不得按当前意见事后划组）: "
                f"{missing[:3]}"
            )
        baseline = ExperimentState(
            bundle=s0.bundle,
            loaded=loaded,
            environment=GovernanceEnvironment(),
            seed_plan=plan,
            group_labels=group_labels,
            project_root=resolved_root,
            config_hash=combined_config_hash,
            design_hash=str(design.design_hash),
            group_label_source=str(
                loaded.metric_config.parameters.get(
                    "group_label_source", "metric_config.parameters.group_labels"
                )
            ),
        )
        arms = build_arms(
            baseline,
            design,
            setup,
            repeat_index=plan.repeat_index,
            master_seed=plan.master_seed,
            config_hash=combined_config_hash,
        )
        repeat_manifests.append(
            {
                "repeat_index": plan.repeat_index,
                "master_seed": plan.master_seed,
                "seed_plan": plan.model_dump(mode="json"),
                "baseline_state_hash": baseline.baseline_hash(),
                "arms": arm_manifest(arms),
            }
        )
        for arm in arms:
            runs.append(
                run_arm(
                    arm,
                    design=design,
                    store=store,
                    rounds=total_rounds,
                    config_snapshot=config_snapshot,
                    started_at=started_at,
                    code_commit=active_commit,
                    dependency_versions=versions,
                    policy_versions=policy_versions,
                    effective_offset=setup.loop.effective_offset,
                    runtime_config=runtime_config,
                    agent_act_mode=design.agent_act_mode,
                )
            )

    comparison = compare_arms(runs, design)
    transitions, dataset_info = build_dataset(
        store,
        primary_metric=design.primary_metric,
        feedback_window_steps=design.feedback_window_steps,
        reward_weights=design.reward_weights,
        rule_version=resolved.loaded_experiment.warning_config.warning_model_version,
    )
    transition_validation = validate_transitions(transitions)
    parquet_files = store.export_parquet()
    report: ValidationReport = validate_dataset(store)
    dataset_manifest = store.dataset_manifest()
    ended_at = datetime.now()

    metadata: dict[str, Any] = {
        "experiment_id": resolved.loaded_experiment.experiment_config.experiment_id,
        "design_id": design.design_id,
        "output_dir": str(target_dir),
        "rounds": total_rounds,
        "repeat_count": len(plans),
        "arms": design.arm_ids,
        "config_hash": combined_config_hash,
        "design_hash": design.design_hash,
        "governance_config_hash": setup.config_hash,
        "code_commit": active_commit,
        "dependency_versions": versions,
        "effective_from": setup.loop.effective_from,
        "effective_offset": setup.loop.effective_offset,
        "primary_metric": design.primary_metric,
        "reward_weights": design.reward_weights,
        "started_at": started_at.isoformat(),
        "ended_at": ended_at.isoformat(),
        "repeat_manifests": repeat_manifests,
        "parquet_files": parquet_files,
        "dataset_manifest": dataset_manifest,
    }
    result = ExperimentResult(
        experiment_id=resolved.loaded_experiment.experiment_config.experiment_id,
        design_id=design.design_id,
        output_dir=str(target_dir),
        runs=runs,
        transitions=transitions,
        comparison=comparison,
        dataset_info=dataset_info,
        validation=report.to_dict(),
        transition_validation=transition_validation,
        metadata=metadata,
    )
    store.write_summary(result.summary())
    return result


def run_experiment_from_workspace(
    root_config_path: str | Path = "configs/experiments/exp_sprint6.yaml",
    **kwargs: Any,
) -> ExperimentResult:
    """便捷入口：默认使用 Sprint 6 的小型演示实验配置。"""
    return run_experiment(root_config_path, **kwargs)


__all__ = [
    "DEFAULT_DESIGN",
    "ExperimentResult",
    "run_experiment",
    "run_experiment_from_workspace",
    "resolve_code_commit",
    "dependency_versions",
]
