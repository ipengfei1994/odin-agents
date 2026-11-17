"""Sprint 4 最小多轮仿真驱动：S0 -> 逐轮 M07 更新 -> P0 / 逐轮 P_t。

时序严格遵循 ``设计/sptin4--.md`` §4.7：

    t=0：初始化 X0 → 校验 → 计算 P0
    第 t 轮：读取 Xt 与（可选的）Feed_t → 计算 Xt+1 → 校验 → 计算 P(t+1)

本驱动只装配 M07/M08；M09 预警、M10 治理、M11 实验组与 M12 全链路
记录属于后续 Sprint，不在此处隐式实现。治理动作在 Sprint 4 中恒为空，
因此不存在「本轮生效」与「下一轮生效」混用的问题。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Sequence

import numpy as np

from odin_social.analysis import (
    MetricRegistry,
    PolarizationTimeSeries,
    build_default_registry,
    build_timeseries,
    compute_snapshot,
    edges_from_snapshot,
)
from odin_social.analysis.models import MetricContext
from odin_social.initialization import S0Bundle, build_s0_from_experiment
from odin_social.inputs import LoadedExperiment, load_experiment
from odin_social.inputs.manifest import InputManifest
from odin_social.opinion import (
    MathematicalOpinionEngine,
    OpinionBounds,
    OpinionMatrix,
    OpinionUpdateLogStore,
    OpinionUpdateModel,
    OpinionValidationError,
    OpinionValidator,
    bounds_from_config,
    build_update_log_from_update,
    create_model,
    hash_matrix,
    hash_payload,
)

ExposureProvider = Callable[[int], Sequence[Any]]


@dataclass
class SimulationResult:
    """一次多轮运行的产物：状态、指标时间序列、更新日志与可复现元数据。"""

    run_id: str
    experiment_id: str
    rounds: int
    initial_state: OpinionMatrix
    states: list[OpinionMatrix] = field(default_factory=list)
    timeseries: PolarizationTimeSeries | None = None
    update_logs: OpinionUpdateLogStore = field(default_factory=OpinionUpdateLogStore)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "run_metadata": dict(self.metadata),
            "initial_state": self.initial_state.to_dict(),
            "opinion_history": [state.to_dict() for state in self.states],
            "metric_timeseries": (
                self.timeseries.model_dump(mode="json") if self.timeseries else None
            ),
            "update_logs": self.update_logs.model_dump(mode="json"),
        }

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def save_timeseries(self, path: str | Path) -> None:
        if self.timeseries is None:  # pragma: no cover - 防御性分支
            raise ValueError("本次运行没有指标时间序列")
        self.timeseries.save_json(path)


def _resolve_seed(loaded: LoadedExperiment, override: int | None) -> tuple[int, str]:
    seeds = loaded.experiment_config.seed_bundle
    if override is not None:
        return int(override), "run_simulation.seed"
    if "opinion_update" in seeds.extra:
        return int(seeds.extra["opinion_update"]), "seed_bundle.extra.opinion_update"
    if "seed" in loaded.opinion_config.parameters:
        return int(loaded.opinion_config.parameters["seed"]), "opinion_config.parameters.seed"
    return int(seeds.opinion_init), "seed_bundle.opinion_init (fallback)"


def run_simulation(
    s0: S0Bundle | str | Path,
    loaded: LoadedExperiment,
    *,
    rounds: int | None = None,
    model: OpinionUpdateModel | None = None,
    registry: MetricRegistry | None = None,
    seed: int | None = None,
    output_path: str | Path | None = None,
    input_manifest: InputManifest | None = None,
    exposure_provider: ExposureProvider | None = None,
    interaction_provider: ExposureProvider | None = None,
) -> SimulationResult:
    """从 S0 运行 ``rounds`` 轮意见演化，生成 P0 与逐轮 P_t。"""
    bundle = S0Bundle.load_json(s0) if isinstance(s0, (str, Path)) else s0
    total_rounds = int(rounds if rounds is not None else loaded.experiment_config.rounds)
    if total_rounds <= 0:
        raise ValueError("rounds 必须大于 0")

    schema = loaded.dimension_schema
    active_model = model or create_model(loaded.opinion_config)
    bounds: OpinionBounds = bounds_from_config(loaded.opinion_config, schema)
    active_registry = registry or build_default_registry(
        metric_config=loaded.metric_config
    )
    metric_ids = list(loaded.metric_config.metrics)

    initial_state = OpinionMatrix.from_opinion_states(
        bundle.opinions, schema.dimension_names
    )
    agent_ids = list(initial_state.agent_ids)
    validator = OpinionValidator(
        bounds, agent_ids=agent_ids, dimension_names=list(bounds.dimension_names)
    )
    validator.validate_state(initial_state).raise_for_errors()
    _, initial_validation = validator.validate(
        initial_state.values, policy="strict", model_name="S0_initialization"
    )
    initial_validation.raise_for_errors()

    group_labels = loaded.metric_config.parameters.get("group_labels")
    if group_labels is not None:
        missing = [agent_id for agent_id in agent_ids if agent_id not in group_labels]
        if missing:
            raise OpinionValidationError(
                f"指标配置的群体标签缺少 Agent: {missing[:3]}"
            )
    context_parameters = {
        key: value
        for key, value in loaded.metric_config.parameters.items()
        if key != "group_labels"
    }
    edges = edges_from_snapshot(bundle.network_snapshot)

    base_seed, seed_source = _resolve_seed(loaded, seed)
    run_id = f"run_{hash_payload({'experiment_id': loaded.experiment_config.experiment_id, 'model': active_model.model_name, 'model_version': active_model.model_version, 'parameters_hash': active_model.parameters_hash, 'seed': base_seed, 'rounds': total_rounds, 'network': bundle.network_snapshot.snapshot_id})[:16]}"
    started_at = datetime.now()

    engine = MathematicalOpinionEngine(
        active_model,
        schema=schema,
        bounds=bounds,
        agent_ids=agent_ids,
        issue_id=loaded.issue_spec.issue_id,
        network=bundle.network_snapshot,
    )
    initialization = engine.initialize(
        bundle.initial_agents, loaded.issue_spec, loaded.initial_opinion
    )
    initialization.raise_for_errors()

    timeseries = build_timeseries(
        active_registry,
        experiment_id=loaded.experiment_config.experiment_id,
        run_id=run_id,
        model_name=active_model.model_name,
        model_version=active_model.model_version,
        metric_ids=metric_ids,
        created_at=started_at,
    )

    def metric_context(state: OpinionMatrix) -> MetricContext:
        return MetricContext.from_matrix(
            state,
            group_labels=group_labels,
            edges=edges,
            parameters=dict(context_parameters),
            missing_value_policy=loaded.metric_config.missing_value_policy,
            computed_at=started_at,
        )

    timeseries.append(compute_snapshot(active_registry, metric_context(initial_state), metric_ids))
    states: list[OpinionMatrix] = [initial_state.copy()]
    logs = OpinionUpdateLogStore()
    state = initial_state.copy()

    for round_index in range(total_rounds):
        rng = np.random.default_rng(np.random.SeedSequence([base_seed, round_index]))
        exposures = exposure_provider(round_index) if exposure_provider else None
        interactions = interaction_provider(round_index) if interaction_provider else None
        update = engine.update(
            state,
            exposures=exposures,
            interactions=interactions,
            issue_context={
                "round": round_index,
                "seed": base_seed,
                "agent_params": dict(
                    loaded.opinion_config.parameters.get("agent_params", {})
                ),
                "step_round": round_index,
            },
            rng=rng,
        )
        if update.status != "ok" or update.state is None:
            raise OpinionValidationError(
                f"第 {round_index} 轮意见更新失败: {'；'.join(update.errors)}"
            )
        logs.append(
            build_update_log_from_update(
                update, network_snapshot_id=bundle.network_snapshot.snapshot_id
            )
        )
        _, post_validation = validator.validate(
            update.state.values, policy="strict", model_name=update.model_name
        )
        post_validation.raise_for_errors()
        state = update.state.copy()
        states.append(state.copy())
        timeseries.append(
            compute_snapshot(active_registry, metric_context(state), metric_ids)
        )

    metadata: dict[str, Any] = {
        "run_id": run_id,
        "experiment_id": loaded.experiment_config.experiment_id,
        "simulation_mode": str(loaded.experiment_config.simulation_mode),
        "rounds": total_rounds,
        "round_semantics": "P0 = 初始化 X0；P(t+1) = 完成第 t 轮意见更新并校验后计算",
        "model_name": active_model.model_name,
        "model_version": active_model.model_version,
        "model_parameters_hash": active_model.parameters_hash,
        "opinion_seed": base_seed,
        "opinion_seed_source": seed_source,
        "random_stream": "np.random.SeedSequence([opinion_seed, round_index])",
        "opinion_bounds": bounds.to_dict(),
        "influence_source": "follow_network (M04 NetworkSnapshot)",
        "network_snapshot_id": bundle.network_snapshot.snapshot_id,
        "agent_adapter": bundle.runtime_manifest.agent_adapter,
        "llm_backend": bundle.runtime_manifest.llm_backend,
        "llm_model_id": bundle.runtime_manifest.model_id,
        "prompt_template_id": bundle.initialization_manifest.parameters.get(
            "prompt_template_id"
        ),
        "feed_coupling": (
            "exposure_provider" if exposure_provider else "none (Sprint 4 数学引擎只使用网络可接触集合)"
        ),
        "governance_actions": "none (M10 属于 Sprint 5；无需选择生效轮次)",
        "metric_ids": metric_ids,
        "metric_versions": {
            metric_id: active_registry.get(metric_id).definition.version
            for metric_id in metric_ids
        },
        "formula_refs": {
            metric_id: active_registry.get(metric_id).definition.formula_ref
            for metric_id in metric_ids
        },
        "formula_version_count": len(timeseries.formula_versions),
        "group_label_source": context_parameters.get(
            "group_label_source", "not_provided"
        ),
        "initial_state_hash": hash_matrix(initial_state.values),
        "final_state_hash": hash_matrix(state.values),
        "config_hash": input_manifest.config_hash if input_manifest else None,
        "started_at": started_at.isoformat(),
    }

    result = SimulationResult(
        run_id=run_id,
        experiment_id=loaded.experiment_config.experiment_id,
        rounds=total_rounds,
        initial_state=initial_state.copy(),
        states=states,
        timeseries=timeseries,
        update_logs=logs,
        metadata=metadata,
    )
    if output_path is not None:
        result.save_json(output_path)
    return result


def run_simulation_from_experiment(
    root_config_path: str | Path,
    project_root: str | Path | None = None,
    *,
    runtime_config_path: str | Path | None = None,
    output_path: str | Path | None = None,
    rounds: int | None = None,
    seed: int | None = None,
) -> SimulationResult:
    """从 M01 根配置构建 S0，然后运行多轮意见演化与极化测量。"""
    root = Path(root_config_path).resolve()
    resolved_root = Path(project_root).resolve() if project_root else root.parents[2]
    resolved = load_experiment(root, resolved_root)
    s0_result = build_s0_from_experiment(
        root,
        resolved_root,
        runtime_config_path=runtime_config_path,
        output_path=None,
    )
    return run_simulation(
        s0_result.bundle,
        resolved.loaded_experiment,
        rounds=rounds,
        seed=seed,
        output_path=(
            _resolve_output(resolved_root, output_path) if output_path else None
        ),
        input_manifest=resolved.manifest,
    )


def _resolve_output(project_root: Path, path: str | Path) -> Path:
    candidate = Path(path).expanduser()
    return candidate.resolve() if candidate.is_absolute() else (project_root / candidate).resolve()


__all__ = ["SimulationResult", "run_simulation", "run_simulation_from_experiment"]
