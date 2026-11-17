"""M11：统一轮次调度器（实施文档 §16 / Sprint 4 专文 §4.7）。

每一轮严格按以下顺序推进，且预警与治理决策只能看到 ``P_0..P_t``：

    t 轮开始：还原到期动作 → 应用 effective_from_step == t 的计划
      → 用当前网络/环境重新计算 P_t 与 W_t（M08 / M09）
      → M10 依据 O_t 决策 A_t（计划在第 t+1 轮生效）
      → M06 用当前环境构建 Feed_t / 曝光_t
      → M02 Mock Runtime 看到实际 Feed 后产生普通社交动作 → M05 执行
      → M07 用 X_t + 网络 G_t + 曝光/互动引用计算 X_(t+1)
      → M12 追加本轮状态、指标、事件、决策、动作与反馈记录

``P_0`` 在任何治理动作之前计算一次；第 ``T`` 轮只记录终态，不再决策或更新。
治理仍只改变明确的 ``feed.*`` / ``network.*`` 环境变量，不直接改写意见值；
桥接边会进入 M07 可接触集合与 M08 网络指标，这是 M11 新接入的作用点。
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from odin_social.analysis import (
    PolarizationTimeSeries,
    build_default_registry,
    build_timeseries,
    compute_snapshot,
)
from odin_social.analysis.models import MetricContext
from odin_social.contracts import EdgeType, NetworkEdge
from odin_social.feed import (
    build_round_feeds,
    collect_exposures,
    verify_feed_exposure_alignment,
)
from odin_social.governance.executor import GovernanceExecutor
from odin_social.governance.feedback import (
    FeedbackObservation,
    FeedbackRecord,
    compute_feedback,
    cross_group_exposure_rate,
)
from odin_social.governance.loop import build_demo_contents
from odin_social.governance.models import GovernanceActionLog
from odin_social.governance.policies import GovernanceObservation
from odin_social.inputs.manifest import canonical_json, sha256_text
from odin_social.opinion import (
    MathematicalOpinionEngine,
    OpinionBounds,
    OpinionMatrix,
    OpinionValidationError,
    OpinionValidator,
    bounds_from_config,
    create_model,
    hash_matrix,
    hash_payload,
)
from odin_social.platform import (
    PlatformActionExecutor,
    PlatformEventStore,
    PlatformState,
)
from odin_social.platform.action_models import EventStatus
from odin_social.population import (
    AgentAdapter,
    AgentRuntimeConfig,
    build_agent_adapter,
    build_llm_adapter,
)
from odin_social.population.runtime_adapter import MockAgentAdapter
from odin_social.storage import RunStore, common_fields, finite_or_none
from odin_social.warning import RuleBasedWarningModel, WarningResult

from .arm_factory import Arm
from .config import ExperimentDesign


def _active_edges(
    base_edges: Sequence[NetworkEdge], bridge_edges: Sequence[NetworkEdge]
) -> list[NetworkEdge]:
    """本轮可接触 follow 边 = 基线网络 + 当前生效的桥接边（只加不覆盖）。"""
    result = [edge.model_copy(deep=True) for edge in base_edges]
    pairs = {(edge.source_id, edge.target_id) for edge in result}
    for edge in bridge_edges:
        pair = (edge.source_id, edge.target_id)
        if pair not in pairs:
            result.append(edge.model_copy(deep=True))
            pairs.add(pair)
    return result


def _edge_payload(edges: Sequence[NetworkEdge]) -> list[list[Any]]:
    return [
        [edge.source_id, edge.target_id, float(edge.weight), edge.edge_type.value, edge.active]
        for edge in edges
    ]


def _network_version(edges: Sequence[NetworkEdge], snapshot_id: str) -> str:
    return "net_" + sha256_text(
        canonical_json({"snapshot": snapshot_id, "edges": _edge_payload(edges)})
    )[:16]


def _event_id(run_id: str, round_index: int, event_type: str, ordinal: int) -> str:
    return "evt_" + hash_payload([run_id, round_index, event_type, ordinal])[:16]


def _run_scoped_db(
    db_path: str, run_id: str, shard: int | None = None, nonce: str | None = None
) -> str:
    """每个执行实例 / 实验组 / 并发分片使用独立 Runtime 记忆库。

    ``run_id`` 是确定性哈希，同一配置重复运行会得到相同 run_id；``nonce``
    （启动时间戳）保证每次真正执行都有空记忆库，不会被上一次执行污染。
    """
    path = Path(db_path)
    suffix = path.suffix or ".db"
    shard_tag = "" if shard is None else f".s{shard}"
    nonce_tag = "" if not nonce else f".{nonce}"
    return str(path.with_name(f"{path.stem}.{run_id}{nonce_tag}{shard_tag}{suffix}"))


def _action_prompt(
    issue_title: str | None,
    issue_description: str | None,
    issue_id: str,
    round_index: int,
    feed_ids: Sequence[str],
    texts_by_id: dict[str, str],
) -> str:
    """把本轮议题与信息流写进普通 Agent 的上下文提示词。"""
    lines = [
        f"Issue ({issue_id}): {issue_title or issue_id}",
    ]
    if issue_description:
        lines.append(f"Issue detail: {issue_description}")
    lines.append(f"Round: {round_index}")
    lines.append("Your feed this round:")
    if feed_ids:
        for content_id in feed_ids:
            text = texts_by_id.get(content_id, "").strip() or "(no text)"
            lines.append(f"- [{content_id}] {text}")
    else:
        lines.append("- (empty feed)")
    lines.append(
        "Write the exact text of ONE post you would publish on this issue in your own "
        "voice, at most 40 words. Reply with the post text only — no JSON, no field "
        "labels, no quotes."
    )
    return "\n".join(lines)


def _clean_action_text(text: str) -> str:
    """模型偶尔仍输出 JSON / 代码块包裹，这里只保留真正的帖子正文。"""
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = "\n".join(
            line for line in raw.splitlines() if not line.strip().startswith("```")
        ).strip()
    if raw.startswith("{"):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict):
            for key in ("content", "text", "post"):
                value = obj.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
    return raw


def _call_agent_action(
    adapter: AgentAdapter,
    agent_id: str,
    context: dict[str, Any],
    *,
    retries: int = 3,
    backoff_seconds: float = 2.0,
):
    """调用一次 Agent 动作；真实模型偶发失败时重试，最终仍失败则抛出。"""
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return adapter.act(agent_id, context)
        except Exception as error:  # noqa: BLE001 - LLM / HTTP 层异常统一重试
            last_error = error
            if attempt < retries:
                time.sleep(backoff_seconds * attempt)
    raise RuntimeError(f"agent {agent_id} 动作生成失败（重试 {retries} 次）") from last_error


def _build_adapter_pool(
    runtime_config: AgentRuntimeConfig | None,
    agent_refs: list[Any],
    project_root: str | Path,
    library_path: str,
    run_id: str,
    workers: int,
    nonce: str | None = None,
) -> list[AgentAdapter]:
    """构造 Agent 适配器池：mock 单实例；上游 LLM 按 worker 数分片。"""
    if runtime_config is None or runtime_config.agent_adapter != "upstream":
        return [
            MockAgentAdapter(
                [ref.model_copy(deep=True) for ref in agent_refs],
                action_space=("create_post",),
            )
        ]
    count = max(1, int(workers))
    adapters: list[AgentAdapter] = []
    for shard in range(count):
        scoped = runtime_config.model_copy(
            update={
                "db_path": _run_scoped_db(runtime_config.db_path, run_id, shard, nonce)
            }
        )
        adapters.append(
            build_agent_adapter(
                [ref.model_copy(deep=True) for ref in agent_refs],
                scoped,
                project_root,
                library_path,
                llm=build_llm_adapter(scoped.llm),
            )
        )
    return adapters


def _collect_actions(
    adapters: Sequence[AgentAdapter],
    actors: Sequence[str],
    context_for: Any,
) -> list[tuple[str, Any]]:
    """按 agent 稳定切片并发生成动作，返回顺序与 ``actors`` 一致。

    每个分片只由一个线程使用自己的 Runtime 记忆库，因此不存在 SQLite 连接竞争；
    分片内按 agent 顺序串行，保证同一 agent 的记忆连续性。
    """
    if len(adapters) == 1:
        adapter = adapters[0]
        return [(agent_id, _call_agent_action(adapter, agent_id, context_for(agent_id)))
                for agent_id in actors]

    from concurrent.futures import ThreadPoolExecutor

    shard_count = len(adapters)

    def run_shard(shard: int) -> list[tuple[int, str, Any]]:
        adapter = adapters[shard]
        rows: list[tuple[int, str, Any]] = []
        for index in range(shard, len(actors), shard_count):
            agent_id = actors[index]
            rows.append(
                (index, agent_id, _call_agent_action(adapter, agent_id, context_for(agent_id)))
            )
        return rows

    with ThreadPoolExecutor(max_workers=shard_count) as pool:
        batches = list(pool.map(run_shard, range(shard_count)))
    merged = sorted(
        (row for batch in batches for row in batch), key=lambda item: item[0]
    )
    return [(agent_id, action) for _, agent_id, action in merged]


@dataclass
class ArmRunResult:
    """单个实验组一次运行的产物摘要（完整明细在 M12 数据集中）。"""

    run_id: str
    arm_id: str
    group_id: str
    policy_id: str
    role: str
    seed: int
    repeat_index: int
    rounds: int
    experiment_id: str
    design_id: str
    initial_state_hash: str
    timeseries: PolarizationTimeSeries
    warnings: list[WarningResult] = field(default_factory=list)
    actions: GovernanceActionLog = field(default_factory=GovernanceActionLog)
    feedback: list[FeedbackRecord] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    decision_count: int = 0
    applied_action_count: int = 0
    completion_flag: bool = False


def run_arm(
    arm: Arm,
    *,
    design: ExperimentDesign,
    store: RunStore,
    rounds: int,
    config_snapshot: dict[str, Any],
    started_at: datetime,
    code_commit: str | None,
    dependency_versions: dict[str, str],
    policy_versions: dict[str, str],
    effective_offset: int = 1,
    runtime_config: AgentRuntimeConfig | None = None,
    agent_act_mode: str = "single",
) -> ArmRunResult:
    """运行一个实验组并把全链路记录追加写入 M12 数据集。

    ``agent_act_mode="all"`` 时每轮每个 Agent 都走 Agent 适配器产生社交动作
    （``runtime_config.agent_adapter="upstream"`` 即由 LLM 生成），
    ``"single"`` 保留 Sprint 6 的单行动者口径。
    """
    if agent_act_mode not in ("single", "all"):
        raise ValueError("agent_act_mode 只能是 single / all")
    if rounds < 1:
        raise ValueError("rounds 必须 >= 1")
    state = arm.state
    loaded = state.loaded
    bundle = state.bundle
    env = state.environment
    seed_plan = state.seed_plan
    group_labels = dict(state.group_labels)
    experiment_id = loaded.experiment_config.experiment_id
    design_id = design.design_id
    run_id = arm.run_id
    issue_id = loaded.issue_spec.issue_id

    def fields(step: int) -> dict[str, Any]:
        return common_fields(
            experiment_id=experiment_id,
            design_id=design_id,
            run_id=run_id,
            arm_id=arm.arm_id,
            seed=arm.seed,
            repeat_index=arm.repeat_index,
            step=step,
        )

    schema = loaded.dimension_schema
    model = create_model(loaded.opinion_config)
    bounds: OpinionBounds = bounds_from_config(loaded.opinion_config, schema)
    registry = build_default_registry(metric_config=loaded.metric_config)
    metric_ids = list(loaded.metric_config.metrics)
    context_parameters = {
        key: value
        for key, value in loaded.metric_config.parameters.items()
        if key != "group_labels"
    }

    initial_state = OpinionMatrix.from_opinion_states(
        bundle.opinions, schema.dimension_names
    )
    initial_state.round = 0
    agent_ids = list(initial_state.agent_ids)
    validator = OpinionValidator(
        bounds, agent_ids=agent_ids, dimension_names=list(bounds.dimension_names)
    )
    validator.validate_state(initial_state).raise_for_errors()
    _, initial_validation = validator.validate(
        initial_state.values, policy="strict", model_name="S0_initialization"
    )
    initial_validation.raise_for_errors()

    engine = MathematicalOpinionEngine(
        model,
        schema=schema,
        bounds=bounds,
        agent_ids=agent_ids,
        issue_id=issue_id,
        network=None,
    )
    engine.initialize(
        bundle.initial_agents, loaded.issue_spec, loaded.initial_opinion
    ).raise_for_errors()

    timeseries = build_timeseries(
        registry,
        experiment_id=experiment_id,
        run_id=run_id,
        model_name=model.model_name,
        model_version=model.model_version,
        metric_ids=metric_ids,
        created_at=started_at,
    )

    def metric_context(matrix: OpinionMatrix, round_index: int, edges: list[NetworkEdge]):
        return MetricContext.from_matrix(
            matrix,
            round=round_index,
            group_labels=dict(group_labels),
            edges=[
                (edge.source_id, edge.target_id, float(edge.weight)) for edge in edges
            ],
            parameters=dict(context_parameters),
            missing_value_policy=loaded.metric_config.missing_value_policy,
            computed_at=started_at,
        )

    base_edges = [
        edge.model_copy(deep=True)
        for edge in bundle.network_snapshot.edges
        if edge.edge_type == EdgeType.FOLLOW and edge.active
    ]
    executor = GovernanceExecutor(
        run_id=run_id,
        policy=arm.policy,
        fallback_policy=arm.fallback_policy,
        effective_offset=effective_offset,
        environment=env,
    )
    warning_model = RuleBasedWarningModel(loaded.warning_config)
    platform_state = PlatformState()
    platform_events = PlatformEventStore()
    platform_executor = PlatformActionExecutor(
        loaded.platform_config,
        experiment_id=experiment_id,
        run_id=run_id,
        arm_id=arm.arm_id,
        state=platform_state,
        event_store=platform_events,
        known_agent_ids=agent_ids,
        follow_edges=base_edges,
    )
    agent_refs = [ref.model_copy(deep=True) for ref in bundle.runtime_manifest.agents]
    workers = int(os.environ.get("ODIN_LLM_WORKERS", "4"))
    agent_adapters = _build_adapter_pool(
        runtime_config,
        agent_refs,
        state.project_root,
        bundle.runtime_manifest.persona_library_path,
        run_id,
        workers,
        nonce=started_at.strftime("%Y%m%dT%H%M%S"),
    )
    agent_adapter = agent_adapters[0]
    # 真实模型行动时不在 Feed 里注入演示占位内容：第 0 轮为空流，
    # 之后只由 Agent 自己发的帖子构成，避免占位文本进入 LLM 上下文。
    llm_actions = (
        runtime_config is not None
        and runtime_config.agent_adapter == "upstream"
        and agent_act_mode == "all"
    )
    contents: list[Any] = (
        [] if llm_actions else list(build_demo_contents(agent_ids, issue_id))
    )
    feed_config = loaded.feed_config
    feed_seed = seed_plan.seed("feed_sampling")
    opinion_seed = seed_plan.seed("opinion_update")
    state_matrix = initial_state.copy()
    previous_feedback: FeedbackObservation | None = None
    previous_exposure_summary: dict[str, Any] = {}
    previous_exposure_counts: dict[str, int] = {}

    warnings: list[WarningResult] = []
    feedback_records: list[FeedbackRecord] = []
    pending_decisions: list[dict[str, Any]] = []
    decision_count = 0
    exposure_total = 0
    intervention_exposure_total = 0
    event_ordinal = 0

    def add_event(round_index: int, event_type: str, payload: dict[str, Any],
                  *, action_id: str | None = None, state_id: str | None = None,
                  ref_id: str | None = None) -> None:
        nonlocal event_ordinal
        event_ordinal += 1
        store.append(
            "event_log",
            [
                {
                    **fields(round_index),
                    "event_id": _event_id(run_id, round_index, event_type, event_ordinal),
                    "event_type": event_type,
                    "payload": payload,
                    "action_id": action_id,
                    "state_id": state_id,
                    "ref_id": ref_id,
                }
            ],
        )

    store.append(
        "agent_static_ref",
        [
            {
                **fields(0),
                "agent_id": ref.agent_id,
                "persona_hash": ref.persona_hash,
                "persona_schema_version": ref.persona_schema_version,
                "group_label": group_labels.get(ref.agent_id),
                "source": "persona_library (read-only)",
            }
            for ref in bundle.runtime_manifest.agents
        ],
    )

    for round_index in range(rounds + 1):
        env.round = round_index
        expired = executor.expire(round_index)
        applied = executor.apply_due(round_index)
        applied_ids = [record.action_id for record in applied]
        edges_t = _active_edges(base_edges, env.network.bridge_edges)
        network_version = _network_version(edges_t, bundle.network_snapshot.snapshot_id)
        feed_version = "feed_" + sha256_text(canonical_json(env.feed.model_dump(mode="json")))[:16]

        snapshot = compute_snapshot(
            registry, metric_context(state_matrix, round_index, edges_t), metric_ids
        )
        timeseries.append(snapshot)
        features = warning_model.extractor.extract_round(
            timeseries, up_to_round=round_index
        )
        warning = warning_model.evaluate(
            features, round=round_index, run_id=run_id
        )
        warnings.append(warning)

        opinion_hash = hash_matrix(state_matrix.values)
        state_hash = hash_payload(
            {
                "run_id": run_id,
                "round": round_index,
                "opinion_hash": opinion_hash,
                "network_version": network_version,
                "environment_hash": env.environment_hash(),
                "seed": opinion_seed,
            }
        )
        state_id = f"state_{hash_payload([run_id, round_index, state_hash])[:16]}"
        observation_id = f"obs_{hash_payload([run_id, round_index, 'observation'])[:16]}"
        snapshot_ref = store.write_snapshot(
            run_id,
            round_index,
            {
                "run_id": run_id,
                "round": round_index,
                "state_id": state_id,
                "state_hash": state_hash,
                "opinions": state_matrix.to_dict(),
                "network_edges": [edge.model_dump(mode="json") for edge in edges_t],
                "environment": env.fingerprint(),
                "group_labels": dict(group_labels),
                "seed_plan": seed_plan.model_dump(mode="json"),
            },
        )

        dimension_means = {
            name: finite_or_none(float(value))
            for name, value in zip(
                state_matrix.dimension_names, state_matrix.values.mean(axis=0).tolist()
            )
        }
        dimension_stds = {
            name: finite_or_none(float(value))
            for name, value in zip(
                state_matrix.dimension_names, state_matrix.values.std(axis=0).tolist()
            )
        }
        group_sizes: dict[str, int] = {}
        for label in group_labels.values():
            group_sizes[label] = group_sizes.get(label, 0) + 1
        degree_in = {agent_id: 0 for agent_id in agent_ids}
        degree_out = {agent_id: 0 for agent_id in agent_ids}
        for edge in edges_t:
            degree_out[edge.source_id] = degree_out.get(edge.source_id, 0) + 1
            degree_in[edge.target_id] = degree_in.get(edge.target_id, 0) + 1

        observation: dict[str, Any] = {
            "observation_id": observation_id,
            "state_id": state_id,
            "round": round_index,
            "issue_context_version": f"{schema.schema_id}@{schema.schema_version}",
            "population_summary": {
                "agent_count": len(agent_ids),
                "group_sizes": group_sizes,
            },
            "network_summary": {
                "edge_count": len(edges_t),
                "bridge_edge_count": len(env.network.bridge_edges),
                "network_version": network_version,
            },
            "exposure_summary": dict(previous_exposure_summary),
            "opinion_summary": {
                "dimension_means": dimension_means,
                "dimension_stds": dimension_stds,
                "opinion_hash": opinion_hash,
            },
            "polarization_metrics": dict(snapshot.values),
            "warning_features": dict(warning.feature_values),
            "warning_score": float(warning.risk_score),
            "warning_level": str(warning.risk_level.value),
            "warning_status": warning.status,
            "warning_id": warning.warning_id,
            "previous_interventions": sorted(executor.action_log.applied_ids()),
            "available_strategy_ids": sorted(set(policy_versions)),
            "action_mask": {name: 1 for name in sorted(set(policy_versions))},
            "environment_hash": env.environment_hash(),
            "active_action_ids": list(env.active_action_ids),
        }

        add_event(
            round_index,
            "round_start",
            {
                "applied_action_ids": applied_ids,
                "expired_action_ids": [record.action_id for record in expired],
                "environment_hash": env.environment_hash(),
                "network_version": network_version,
            },
            state_id=state_id,
        )
        add_event(
            round_index,
            "warning_evaluated",
            {
                "warning_id": warning.warning_id,
                "status": warning.status,
                "triggered_rules": list(warning.triggered_rules),
                "risk_level": str(warning.risk_level.value),
            },
            state_id=state_id,
            ref_id=warning.warning_id,
        )

        store.append(
            "polarization_metrics",
            [
                {
                    **fields(round_index),
                    "metric_id": key.split(".", 1)[0],
                    "key": key,
                    "value": finite_or_none(value),
                    "version": snapshot.metric_versions.get(key.split(".", 1)[0]),
                    "formula_ref": snapshot.formula_refs.get(key.split(".", 1)[0]),
                    "state_id": state_id,
                }
                for key, value in snapshot.values.items()
            ],
        )
        store.append(
            "warning_log",
            [
                {
                    **fields(round_index),
                    "warning_id": warning.warning_id,
                    "status": warning.status,
                    "risk_score": float(warning.risk_score),
                    "risk_level": str(warning.risk_level.value),
                    "triggered_rules": list(warning.triggered_rules),
                    "feature_values": dict(warning.feature_values),
                    "reasons": list(warning.reasons),
                    "warning_model_version": warning.warning_model_version,
                    "threshold_config_version": warning.threshold_config_version,
                    "evidence_sufficiency": float(warning.evidence_sufficiency),
                    "state_id": state_id,
                }
            ],
        )
        store.append(
            "network_edges",
            [
                {
                    **fields(round_index),
                    "network_version": network_version,
                    "source_id": edge.source_id,
                    "target_id": edge.target_id,
                    "edge_type": str(edge.edge_type.value),
                    "weight": float(edge.weight),
                    "active": bool(edge.active),
                    "is_bridge": any(
                        bridge.source_id == edge.source_id
                        and bridge.target_id == edge.target_id
                        for bridge in env.network.bridge_edges
                    ),
                    "state_id": state_id,
                }
                for edge in edges_t
            ],
        )
        store.append(
            "agent_state",
            [
                {
                    **fields(round_index),
                    "agent_id": agent_id,
                    "group_label": group_labels.get(agent_id),
                    "opinion_vector": [finite_or_none(item) for item in row],
                    "opinion_hash": opinion_hash,
                    "network_degree_in": degree_in.get(agent_id, 0),
                    "network_degree_out": degree_out.get(agent_id, 0),
                    "exposure_count": previous_exposure_counts.get(agent_id, 0),
                    "state_id": state_id,
                }
                for agent_id, row in zip(agent_ids, state_matrix.values.tolist())
            ],
        )

        if round_index == rounds:
            add_event(
                round_index,
                "run_completed",
                {"final_state_hash": state_hash, "rounds": rounds},
                state_id=state_id,
            )
            store.append(
                "step_state",
                [
                    {
                        **fields(round_index),
                        "state_id": state_id,
                        "state_hash": state_hash,
                        "snapshot_ref": snapshot_ref,
                        "opinion_hash": opinion_hash,
                        "network_version": network_version,
                        "feed_version": feed_version,
                        "model_name": model.model_name,
                        "model_version": f"{model.model_name}@{model.model_version}",
                        "metric_versions": dict(snapshot.metric_versions),
                        "formula_refs": dict(snapshot.formula_refs),
                        "warning_state": warning.status,
                        "warning_score": float(warning.risk_score),
                        "warning_level": str(warning.risk_level.value),
                        "warning_id": warning.warning_id,
                        "action_id": None,
                        "decision_id": None,
                        "effective_from_step": None,
                        "environment_hash": env.environment_hash(),
                        "active_action_ids": list(env.active_action_ids),
                        "observation": observation,
                        "observation_id": observation_id,
                        "opinion_summary": observation["opinion_summary"],
                        "network_summary": observation["network_summary"],
                        "exposure_summary": observation["exposure_summary"],
                        "is_terminal": True,
                    }
                ],
            )
            break

        cross_candidates = sorted(
            {
                item.content_id
                for item in contents
                if group_labels.get(item.author_id) is not None
                and any(
                    label != group_labels[item.author_id]
                    for label in set(group_labels.values())
                )
            }
        )
        governance_observation = GovernanceObservation(
            round=round_index,
            run_id=run_id,
            metrics=dict(snapshot.values),
            warning=warning,
            warning_event=warning.to_contract(),
            agent_ids=list(agent_ids),
            group_labels=dict(group_labels),
            cross_group_content_ids=cross_candidates,
            content_authors={
                item.content_id: item.author_id for item in contents
            },
            active_action_ids=list(env.active_action_ids),
            environment_hash=env.environment_hash(),
        )
        plan, decision_record = executor.decide(governance_observation)
        decision_count += 1
        add_event(
            round_index,
            "governance_decision",
            {
                "decision_id": plan.decision_id,
                "action_id": plan.action_id,
                "policy_id": plan.policy_id,
                "triggered": bool(decision_record.result_summary.get("triggered")),
                "effective_from_step": plan.effective_from_step,
            },
            action_id=plan.action_id,
            state_id=state_id,
            ref_id=plan.decision_id,
        )
        for record in applied:
            add_event(
                round_index,
                "governance_action_applied",
                {
                    "changed_fields": list(record.changed_fields),
                    "before_environment_hash": record.before_environment_hash,
                    "after_environment_hash": record.after_environment_hash,
                },
                action_id=record.action_id,
                state_id=state_id,
            )
        pending_decisions.append(
            {
                **fields(round_index),
                "decision_id": plan.decision_id,
                "action_id": plan.action_id,
                "policy_id": plan.policy_id,
                "policy_version": plan.policy_version,
                "strategy_id": plan.strategy_id,
                "strategy_version": plan.strategy_version,
                "action_type": str(plan.action_type.value),
                "action_source": "rule_policy",
                "execution_status": decision_record.status,
                "planned_at_step": plan.planned_at_step,
                "effective_from_step": plan.effective_from_step,
                "duration_steps": plan.duration_steps,
                "ended_at_step": plan.ended_at_step,
                "parameters": dict(plan.parameters),
                "target_agent_ids": list(plan.target_agent_ids),
                "target_group_ids": list(plan.target_group_ids),
                "target_content_ids": list(plan.target_content_ids),
                "observation": observation,
                "observation_id": observation_id,
                "state_id": state_id,
                "next_state_id": None,
                "next_observation_id": None,
                "next_round": round_index + 1,
                "warning_id": plan.trigger_warning_id,
                "trigger_rules": list(plan.trigger_rules),
                "triggered": bool(decision_record.result_summary.get("triggered")),
                "is_no_op": plan.policy_id == "no_op",
                "changed_fields": [],
                "before_environment_hash": None,
                "after_environment_hash": None,
                "applied_at_step": None,
                "suppressed_reason": decision_record.result_summary.get("suppressed_reason"),
            }
        )

        active_config = feed_config
        if env.feed.top_k is not None:
            active_config = feed_config.model_copy(update={"feed_size": env.feed.top_k})
        feeds = build_round_feeds(
            agent_ids,
            contents=contents,
            follow_edges=edges_t,
            config=active_config,
            seed=feed_seed,
            round=round_index,
            extra_content_ids=(
                env.feed.extra_content_ids if env.feed.intervention_enabled else []
            ),
            # 定向注入（counter_speech）：只有 target_agent_ids 中的 viewer 拿到干预候选，
            # 其余 viewer 保持纯关注流；广播策略（exposure_diversification）走上一行。
            extra_content_ids_by_viewer=(
                {
                    agent_id: list(env.feed.extra_content_ids)
                    for agent_id in env.feed.target_agent_ids
                }
                if env.feed.intervention_enabled and env.feed.target_agent_ids
                else None
            ),
            intervention_enabled=env.feed.intervention_enabled,
            intervention_id=env.feed.intervention_id,
        )
        exposures = collect_exposures(
            feeds,
            experiment_id=experiment_id,
            run_id=run_id,
            arm_id=arm.arm_id,
        )
        alignment = verify_feed_exposure_alignment(
            list(feeds.values()), exposures, round=round_index
        )
        if not alignment.is_consistent:
            raise ValueError(
                f"第 {round_index} 轮 Feed 与曝光未逐条对齐: {alignment.mismatches[:3]}"
            )
        rate, unlabeled = cross_group_exposure_rate(exposures, group_labels)
        intervention_count = sum(
            1 for record in exposures if record.intervention_id is not None
        )
        exposure_total += len(exposures)
        intervention_exposure_total += intervention_count
        viewer_counts: dict[str, int] = {}
        for record in exposures:
            viewer_counts[record.viewer_id] = viewer_counts.get(record.viewer_id, 0) + 1
        exposure_summary = {
            "round": round_index,
            "feed_count": len(feeds),
            "exposure_count": len(exposures),
            "unique_viewers": len(viewer_counts),
            "intervention_exposure_count": intervention_count,
            "cross_group_exposure_rate": rate,
            "unlabeled_exposure_count": unlabeled,
            "bridge_edge_count": len(env.network.bridge_edges),
            "environment_hash": env.environment_hash(),
        }
        add_event(
            round_index,
            "feed_built",
            {
                "feed_count": len(feeds),
                "exposure_count": len(exposures),
                "intervention_exposure_count": intervention_count,
            },
            state_id=state_id,
        )

        store.append(
            "exposure_log",
            [
                {
                    **fields(round_index),
                    "exposure_id": record.exposure_id,
                    "viewer_id": record.viewer_id,
                    "content_id": record.content_id,
                    "author_id": record.author_id,
                    "source_type": str(record.source_type.value),
                    "rank_in_feed": record.rank_in_feed,
                    "intervention_id": record.intervention_id,
                    "ranking_policy_version": record.ranking_policy_version,
                    "was_opened": record.was_opened,
                    "was_interacted": bool(record.was_interacted),
                    "cross_group": (
                        group_labels.get(record.viewer_id) is not None
                        and group_labels.get(record.author_id) is not None
                        and group_labels[record.viewer_id] != group_labels[record.author_id]
                    ),
                    "feed_environment_hash": env.environment_hash(),
                }
                for record in exposures
            ],
        )
        store.append(
            "social_state",
            [
                {
                    **fields(round_index),
                    "state_id": state_id,
                    "environment_hash": env.environment_hash(),
                    "feed_count": len(feeds),
                    "exposure_count": len(exposures),
                    "unique_viewers": len(viewer_counts),
                    "intervention_exposure_count": intervention_count,
                    "cross_group_exposure_rate": rate,
                    "unlabeled_exposure_count": unlabeled,
                    "bridge_edge_count": len(env.network.bridge_edges),
                    "active_action_ids": list(env.active_action_ids),
                    "applied_action_ids": applied_ids,
                    "snapshot_ref": snapshot_ref,
                }
            ],
        )

        # M02 Runtime 看到本轮实际 Feed 后产生普通社交动作，M05 校验并执行。
        # agent_act_mode="all"：本轮全员行动；"single"：保留单行动者口径。
        if agent_act_mode == "all":
            actors = list(agent_ids)
        else:
            actors = [agent_ids[round_index % len(agent_ids)]]
        texts_by_id = {item.content_id: item.text for item in contents}

        def context_for(actor_id: str) -> dict[str, Any]:
            batch = feeds.get(actor_id)
            feed_ids = [item.content_id for item in batch.items] if batch else []
            return {
                "scenario_id": f"odin-feed-r{round_index}",
                "round": round_index,
                "topic": loaded.issue_spec.title or issue_id,
                "prompt": _action_prompt(
                    loaded.issue_spec.title,
                    loaded.issue_spec.description,
                    issue_id,
                    round_index,
                    feed_ids,
                    texts_by_id,
                ),
                "feed": feed_ids,
            }

        results = _collect_actions(agent_adapters, actors, context_for)
        action_count = 0
        skipped_count = 0
        for actor_id, normalized in results:
            if normalized.action_type is None:
                skipped_count += 1
                add_event(
                    round_index,
                    "agent_action_skipped",
                    {
                        "agent_id": actor_id,
                        "raw_action_type": normalized.raw_action_type,
                        "model_id": normalized.model_id,
                    },
                    state_id=state_id,
                )
                continue
            platform_action = normalized.to_platform_action().model_copy(
                update={"content": _clean_action_text(normalized.content)}
            )
            if not (platform_action.content or "").strip():
                platform_action = platform_action.model_copy(
                    update={"content": f"演示内容 round={round_index} by {actor_id}"}
                )
            execution = platform_executor.execute(
                platform_action, round=round_index, issue_id=issue_id
            )
            action_count += 1
            store.append(
                "platform_actions",
                [
                    {
                        **fields(round_index),
                        "event_id": execution.event.event_id,
                        "source_action_id": execution.event.source_action_id,
                        "actor_id": execution.event.actor_id,
                        "action_type": str(execution.event.action_type.value),
                        "status": str(execution.event.status.value),
                        "target_id": execution.event.target_id,
                        "content_id": execution.event.content_id,
                        "created_content_id": execution.event.created_content_id,
                        "reason": execution.event.reason,
                    }
                ],
            )
            if execution.content is not None:
                stored = execution.content
                contents.append(stored)
                store.append(
                    "platform_posts",
                    [
                        {
                            **fields(round_index),
                            "content_id": stored.content_id,
                            "author_id": stored.author_id,
                            "content_type": str(stored.content_type.value),
                            "text": stored.text,
                            "sequence": stored.sequence,
                            "issue_id": stored.issue_id,
                            "parent_id": stored.parent_id,
                        }
                    ],
                )
            add_event(
                round_index,
                "platform_action_executed",
                {
                    "event_id": execution.event.event_id,
                    "status": str(execution.event.status.value),
                    "agent_id": actor_id,
                    "model_id": normalized.model_id,
                },
                state_id=state_id,
                ref_id=execution.event.event_id,
            )
        add_event(
            round_index,
            "agent_action_round",
            {
                "mode": agent_act_mode,
                "actor_count": len(actors),
                "action_count": action_count,
                "skipped_count": skipped_count,
                "agent_adapter": agent_adapter.backend_name,
                "model_id": agent_adapter.model_id,
            },
            state_id=state_id,
        )

        executed_events = [
            event
            for event in platform_events.by_round(round_index)
            if event.status == EventStatus.EXECUTED
        ]
        rng = np.random.default_rng(
            np.random.SeedSequence([opinion_seed, round_index])
        )
        update = engine.update(
            state_matrix,
            exposures=exposures,
            interactions=executed_events,
            issue_context={
                "round": round_index,
                "seed": opinion_seed,
                "network": edges_t,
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
        _, post_validation = validator.validate(
            update.state.values, policy="strict", model_name=update.model_name
        )
        post_validation.raise_for_errors()
        state_matrix = update.state.copy()
        store.append(
            "opinion_trajectory",
            [
                {
                    **fields(round_index),
                    "state_id": state_id,
                    "input_hash": update.input_hash,
                    "output_hash": update.output_hash,
                    "model_name": update.model_name,
                    "model_version": f"{update.model_name}@{update.model_version}",
                    "parameters_hash": update.parameters_hash,
                    "exposure_refs": list(update.exposure_refs),
                    "interaction_refs": list(update.interaction_refs),
                    "diagnostics": dict(update.diagnostics),
                    "projections": list(update.projections),
                    "status": update.status,
                    "errors": list(update.errors),
                }
            ],
        )
        add_event(
            round_index,
            "opinion_updated",
            {
                "input_hash": update.input_hash,
                "output_hash": update.output_hash,
                "exposure_ref_count": len(update.exposure_refs),
                "interaction_ref_count": len(update.interaction_refs),
            },
            state_id=state_id,
        )

        feedback_observation = FeedbackObservation(
            round=round_index,
            metrics=dict(snapshot.values),
            cross_group_exposure_rate=rate,
            exposure_count=len(exposures),
            unique_viewers=len(viewer_counts),
            agent_count=len(agent_ids),
            intervention_exposure_count=intervention_count,
            bridge_edge_count=len(env.network.bridge_edges),
            changed_fields_count=sum(len(record.changed_fields) for record in applied),
        )
        for record in applied:
            feedback = compute_feedback(
                previous_feedback or feedback_observation,
                feedback_observation,
                action_id=record.action_id,
            )
            feedback.notes.append(
                "M10 反馈只记录动作前后观测差；P_t 变化不得单独归因于治理"
            )
            feedback.notes.append(
                "本表为单轮分项；跨窗口反馈聚合与 feedback_valid 由 M13 完成"
            )
            feedback_records.append(feedback)
            executor.measure(
                round=round_index,
                feedback=feedback.components,
                action_ids=[record.action_id],
            )
            store.append(
                "feedback",
                [
                    {
                        **fields(round_index),
                        "action_id": record.action_id,
                        "feedback_id": f"fb_{hash_payload([run_id, record.action_id, round_index])[:16]}",
                        "feedback_window_start": round_index,
                        "feedback_window_end": round_index,
                        "components": dict(feedback.components),
                        "feedback_valid": True,
                        "notes": list(feedback.notes),
                    }
                ],
            )
            add_event(
                round_index,
                "feedback_measured",
                {"components": dict(feedback.components)},
                action_id=record.action_id,
                state_id=state_id,
            )
        previous_feedback = feedback_observation
        previous_exposure_summary = exposure_summary
        previous_exposure_counts = viewer_counts

        store.append(
            "step_state",
            [
                {
                    **fields(round_index),
                    "state_id": state_id,
                    "state_hash": state_hash,
                    "snapshot_ref": snapshot_ref,
                    "opinion_hash": opinion_hash,
                    "network_version": network_version,
                    "feed_version": feed_version,
                    "model_name": model.model_name,
                    "model_version": f"{model.model_name}@{model.model_version}",
                    "metric_versions": dict(snapshot.metric_versions),
                    "formula_refs": dict(snapshot.formula_refs),
                    "warning_state": warning.status,
                    "warning_score": float(warning.risk_score),
                    "warning_level": str(warning.risk_level.value),
                    "warning_id": warning.warning_id,
                    "action_id": plan.action_id,
                    "decision_id": plan.decision_id,
                    "effective_from_step": plan.effective_from_step,
                    "environment_hash": env.environment_hash(),
                    "active_action_ids": list(env.active_action_ids),
                    "observation": observation,
                    "observation_id": observation_id,
                    "opinion_summary": observation["opinion_summary"],
                    "network_summary": observation["network_summary"],
                    "exposure_summary": observation["exposure_summary"],
                    "is_terminal": False,
                }
            ],
        )

    # 动作日志与决策表在 run 结束后补齐执行结果（生效轮次、before/after hash）。
    action_rows: list[dict[str, Any]] = []
    for record in executor.action_log.records:
        action_rows.append(
            {
                **fields(record.planned_at_step),
                "action_id": record.action_id,
                "decision_id": record.decision_id,
                "policy_id": record.policy_id,
                "status": record.status,
                "planned_at_step": record.planned_at_step,
                "effective_from_step": record.effective_from_step,
                "duration_steps": record.duration_steps,
                "ended_at_step": record.ended_at_step,
                "applied_at_step": record.applied_at_step,
                "expired_at_step": record.expired_at_step,
                "changed_fields": list(record.changed_fields),
                "before_environment_hash": record.before_environment_hash,
                "after_environment_hash": record.after_environment_hash,
                "status_history": [item.model_dump(mode="json") for item in record.status_history],
                "result_summary": dict(record.result_summary),
                "notes": list(record.notes),
            }
        )
        for pending in pending_decisions:
            if pending["action_id"] != record.action_id:
                continue
            pending["changed_fields"] = list(record.changed_fields)
            pending["before_environment_hash"] = record.before_environment_hash
            pending["after_environment_hash"] = record.after_environment_hash
            pending["applied_at_step"] = record.applied_at_step
            pending["execution_status"] = (
                "applied" if record.applied_at_step is not None else record.status
            )
    store.append("intervention_log", action_rows)
    store.append("governance_decisions", pending_decisions)

    ended_at = datetime.now()
    store.append(
        "experiment_manifest",
        [
            {
                **fields(0),
                "config_hash": state.config_hash,
                "design_hash": state.design_hash,
                "root_config_path": str(config_snapshot.get("root_config_path")),
                "config_snapshot": config_snapshot,
                "persona_library_sha256": (
                    bundle.initialization_manifest.persona_library_sha256
                ),
                "dimension_schema_id": schema.schema_id,
                "issue_id": issue_id,
                "network_seed": seed_plan.seed("network"),
                "opinion_init_seed": seed_plan.seed("opinion_init"),
                "feed_sampling_seed": seed_plan.seed("feed_sampling"),
                "governance_seed": seed_plan.seed("governance"),
                "opinion_update_seed": seed_plan.seed("opinion_update"),
                "seed_derivation": seed_plan.derivation,
                "model_name": model.model_name,
                "model_version": f"{model.model_name}@{model.model_version}",
                "metric_versions": dict(timeseries.snapshots[0].metric_versions),
                "warning_model_version": loaded.warning_config.warning_model_version,
                "threshold_config_version": loaded.warning_config.threshold_config_version,
                "policy_versions": dict(policy_versions),
                "python_version": dependency_versions.get("python"),
                "dependency_versions": dict(dependency_versions),
                "code_commit": code_commit,
                "started_at": started_at.isoformat(),
                "ended_at": ended_at.isoformat(),
                "failures": [],
                "group_label_source": state.group_label_source,
                "random_stream_rule": (
                    "np.random.SeedSequence([opinion_update_seed, round_index]); "
                    "Feed: sha256([feed_sampling_seed, round, viewer_id])"
                ),
                "run_count": 1,
                "rounds": rounds,
            }
        ],
    )

    statuses = [record.status for record in executor.action_log.records]
    metadata: dict[str, Any] = {
        "run_id": run_id,
        "experiment_id": experiment_id,
        "design_id": design_id,
        "arm_id": arm.arm_id,
        "group_id": arm.arm_id,
        "policy_id": arm.policy_id,
        "policy_version": arm.policy.policy_version,
        "role": arm.role,
        "seed": arm.seed,
        "repeat_index": arm.repeat_index,
        "initial_state_hash": arm.initial_state_hash,
        "rounds": rounds,
        "round_semantics": (
            "P_t 在应用 effective_from_step==t 的动作后计算；A_t 决策在 t，"
            "第 t+1 轮生效；第 T 轮只记录终态"
        ),
        "effective_from": "next_round",
        "effective_offset": effective_offset,
        "model_name": model.model_name,
        "model_version": model.model_version,
        "model_parameters_hash": model.parameters_hash,
        "network_snapshot_id": bundle.network_snapshot.snapshot_id,
        "opinion_seed": opinion_seed,
        "feed_sampling_seed": feed_seed,
        "governance_seed": seed_plan.seed("governance"),
        "seed_derivation": seed_plan.derivation,
        "metric_versions": dict(timeseries.snapshots[0].metric_versions),
        "warning_model_version": loaded.warning_config.warning_model_version,
        "threshold_config_version": loaded.warning_config.threshold_config_version,
        "group_label_source": state.group_label_source,
        "agent_act_mode": agent_act_mode,
        "agent_adapter": agent_adapter.backend_name,
        "llm_backend": agent_adapter.llm_backend,
        "llm_model_id": agent_adapter.model_id,
        "agent_count": len(agent_ids),
        "expected_actions_per_round": (
            len(agent_ids) if agent_act_mode == "all" else 1
        ),
        "feed_coupling": (
            "M10 环境变量 → M06 build_round_feeds(extra_content_ids / "
            "intervention_enabled / intervention_id / follow_edges) → ExposureRecord"
        ),
        "opinion_coupling": (
            "M07 使用本轮 NetworkEdge 列表（含生效桥接边）；曝光/互动只以 ID "
            "引用进入更新日志，内容立场尚未映射为意见影响"
        ),
        "action_status_counts": {
            status: statuses.count(status) for status in sorted(set(statuses))
        },
        "decision_count": decision_count,
        "applied_action_count": len(executor.action_log.applied_ids()),
        "changed_fields_total": sum(
            len(record.changed_fields) for record in executor.action_log.records
        ),
        "exposure_total": exposure_total,
        "intervention_exposure_total": intervention_exposure_total,
        "warning_triggered_rounds": [
            item.round for item in warnings if item.triggered
        ],
        "config_hash": state.config_hash,
        "design_hash": state.design_hash,
        "started_at": started_at.isoformat(),
        "ended_at": ended_at.isoformat(),
        "code_commit": code_commit,
    }
    return ArmRunResult(
        run_id=run_id,
        arm_id=arm.arm_id,
        group_id=arm.arm_id,
        policy_id=arm.policy_id,
        role=arm.role,
        seed=arm.seed,
        repeat_index=arm.repeat_index,
        rounds=rounds,
        experiment_id=experiment_id,
        design_id=design_id,
        initial_state_hash=arm.initial_state_hash,
        timeseries=timeseries,
        warnings=warnings,
        actions=executor.action_log,
        feedback=feedback_records,
        metadata=metadata,
        decision_count=decision_count,
        applied_action_count=len(executor.action_log.applied_ids()),
        completion_flag=(
            len(timeseries.snapshots) == rounds + 1 and decision_count == rounds
        ),
    )


__all__ = ["ArmRunResult", "run_arm", "_active_edges"]
