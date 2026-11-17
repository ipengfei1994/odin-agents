"""M08 → M09 → M10 → M06 最小闭环驱动（Sprint 5 完成标志）。

每轮顺序：:

    t 轮开始：还原到期动作 → 应用 effective_from_step == t 的计划
      → 用当前环境构建 Feed_t / 曝光_t（M06）
      → 读取 P_t（只含 <= t 的历史）→ M09 特征与预警
      → 对生效动作记录反馈分项
      → M10 决策，计划声明在 t+offset 轮生效
      → 记录本轮环境快照（决策不改变本轮环境）

重要边界：治理改变的是 **后续 Feed / 曝光 / 网络边** 等明确环境变量。
Sprint 4 的数学意见引擎不消费 Feed，因此 ``P_t`` 的变化不能归因于治理；
把 Feed 接入意见更新属于 M11 装配范围，不在本 Sprint 内。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from odin_social.analysis import PolarizationTimeSeries
from odin_social.contracts import ContentItem, EdgeType, NetworkEdge
from odin_social.feed import (
    ExposureRecord,
    build_round_feeds,
    collect_exposures,
)
from odin_social.initialization import build_s0_from_experiment
from odin_social.inputs import FeedConfig, WarningConfig, load_experiment
from odin_social.inputs.manifest import canonical_json, sha256_text
from odin_social.platform import Post
from odin_social.simulation import run_simulation
from odin_social.warning import RuleBasedWarningModel, WarningResult

from .config import DEFAULT_LOOP_CONFIG, GovernanceSetup, load_governance_setup
from .environment import GovernanceEnvironment
from .executor import GovernanceExecutor
from .feedback import (
    FeedbackObservation,
    FeedbackRecord,
    compute_feedback,
    cross_group_exposure_rate,
)
from .models import GovernanceActionLog
from .policies import GovernanceObservation, GovernancePolicy


@dataclass
class FeedInputs:
    """闭环驱动所需的 M05/M06 输入（演示内容由工程构造，不用于研究结论）。"""

    contents: list[ContentItem]
    follow_edges: list[NetworkEdge]
    group_labels: dict[str, str]
    feed_config: FeedConfig
    seed: int
    agent_ids: list[str]
    experiment_id: str | None = None
    run_id: str | None = None
    arm_id: str | None = None

    def cross_group_content_ids(self) -> list[str]:
        """按实验分组标签找出「与某个观看者不同群体」的内容候选。"""
        candidates: set[str] = set()
        viewer_groups = {
            self.group_labels.get(agent_id) for agent_id in self.agent_ids
        }
        for content in self.contents:
            author_group = self.group_labels.get(content.author_id)
            if author_group is None:
                continue
            if any(group is not None and group != author_group for group in viewer_groups):
                candidates.add(content.content_id)
        return sorted(candidates)


class FeedRoundSummary(BaseModel):
    """一轮 Feed / 曝光的可核对汇总。"""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=0)
    environment_hash: str
    feed_count: int = Field(ge=0)
    exposure_count: int = Field(ge=0)
    unique_viewers: int = Field(ge=0)
    intervention_exposure_count: int = Field(ge=0)
    cross_group_exposure_rate: float | None = None
    unlabeled_exposure_count: int = Field(default=0, ge=0)
    bridge_edge_count: int = Field(default=0, ge=0)
    active_action_ids: list[str] = Field(default_factory=list)
    applied_action_ids: list[str] = Field(default_factory=list)


class EnvironmentSnapshot(BaseModel):
    """一轮结束时（决策之后、下一轮生效之前）的环境状态。"""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=0)
    environment_hash: str
    feed: dict[str, Any]
    network_bridge_edge_count: int = Field(ge=0)
    active_action_ids: list[str] = Field(default_factory=list)


@dataclass
class GovernanceRunResult:
    """一次预警—治理闭环的全部产物。"""

    warnings: list[WarningResult] = field(default_factory=list)
    actions: GovernanceActionLog = field(default_factory=GovernanceActionLog)
    environment_history: list[EnvironmentSnapshot] = field(default_factory=list)
    feed_history: list[FeedRoundSummary] = field(default_factory=list)
    feedback: list[FeedbackRecord] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def completion_flag(self) -> bool:
        """完成标志：环境确实变化，且后续 Feed/曝光出现相应作用点变化。"""
        changed = [
            record
            for record in self.actions.records
            if record.applied and record.changed_fields
        ]
        if not changed:
            return False
        return any(
            (
                summary.intervention_exposure_count > 0
                or summary.bridge_edge_count > 0
            )
            and any(
                record.applied_at_step is not None
                and record.applied_at_step <= summary.round
                for record in changed
            )
            for summary in self.feed_history
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "run_metadata": dict(self.metadata),
            "warnings": [item.model_dump(mode="json") for item in self.warnings],
            "governance_actions": self.actions.model_dump(mode="json"),
            "environment_history": [
                item.model_dump(mode="json") for item in self.environment_history
            ],
            "feed_history": [item.model_dump(mode="json") for item in self.feed_history],
            "feedback": [item.model_dump(mode="json") for item in self.feedback],
        }

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )


def _build_feed_round(
    round_index: int,
    environment: GovernanceEnvironment,
    feed_inputs: FeedInputs,
    metrics: dict[str, float],
    applied_action_ids: Sequence[str],
) -> tuple[list[ExposureRecord], FeedRoundSummary, FeedbackObservation]:
    """按当前环境构建一轮 Feed 与曝光（M06），并汇总可观测反馈。"""
    pairs = {
        (edge.source_id, edge.target_id) for edge in feed_inputs.follow_edges
    }
    follow_edges = list(feed_inputs.follow_edges)
    for edge in environment.network.bridge_edges:
        pair = (edge.source_id, edge.target_id)
        if pair not in pairs:
            follow_edges.append(edge)
            pairs.add(pair)

    active_config = feed_inputs.feed_config
    if environment.feed.top_k is not None:
        active_config = active_config.model_copy(
            update={"feed_size": environment.feed.top_k}
        )
    extra_ids = (
        environment.feed.extra_content_ids
        if environment.feed.intervention_enabled
        else []
    )
    feeds = build_round_feeds(
        feed_inputs.agent_ids,
        contents=feed_inputs.contents,
        follow_edges=follow_edges,
        config=active_config,
        seed=feed_inputs.seed,
        round=round_index,
        extra_content_ids=extra_ids,
        # 定向注入（counter_speech）：只有 target_agent_ids 中的 viewer 拿到干预候选
        extra_content_ids_by_viewer=(
            {
                agent_id: list(extra_ids)
                for agent_id in environment.feed.target_agent_ids
            }
            if environment.feed.intervention_enabled
            and environment.feed.target_agent_ids
            else None
        ),
        intervention_enabled=environment.feed.intervention_enabled,
        intervention_id=environment.feed.intervention_id,
    )
    exposures = collect_exposures(
        feeds,
        experiment_id=feed_inputs.experiment_id,
        run_id=feed_inputs.run_id,
        arm_id=feed_inputs.arm_id,
    )
    rate, unlabeled = cross_group_exposure_rate(exposures, feed_inputs.group_labels)
    intervention_count = sum(
        1 for record in exposures if record.intervention_id is not None
    )
    summary = FeedRoundSummary(
        round=round_index,
        environment_hash=environment.environment_hash(),
        feed_count=len(feeds),
        exposure_count=len(exposures),
        unique_viewers=len({record.viewer_id for record in exposures}),
        intervention_exposure_count=intervention_count,
        cross_group_exposure_rate=rate,
        unlabeled_exposure_count=unlabeled,
        bridge_edge_count=len(environment.network.bridge_edges),
        active_action_ids=list(environment.active_action_ids),
        applied_action_ids=list(applied_action_ids),
    )
    observation = FeedbackObservation(
        round=round_index,
        metrics=dict(metrics),
        cross_group_exposure_rate=rate,
        exposure_count=len(exposures),
        unique_viewers=summary.unique_viewers,
        agent_count=len(feed_inputs.agent_ids),
        intervention_exposure_count=intervention_count,
        bridge_edge_count=summary.bridge_edge_count,
        changed_fields_count=len(applied_action_ids),
    )
    return exposures, summary, observation


def run_governance_loop(
    timeseries: PolarizationTimeSeries,
    *,
    warning_config: WarningConfig,
    policy: GovernancePolicy,
    fallback_policy: GovernancePolicy,
    effective_offset: int = 1,
    feed_inputs: FeedInputs,
    environment: GovernanceEnvironment | None = None,
    rounds: int | None = None,
    run_id: str | None = None,
    governance_seed: int | None = None,
    config_hash: str | None = None,
    effective_from_label: str = "next_round",
) -> GovernanceRunResult:
    """逐轮驱动预警与治理闭环，返回预警、动作日志、环境与曝光汇总。"""
    if not timeseries.snapshots or timeseries.snapshot_rounds[0] != 0:
        raise ValueError("指标时间序列必须从 P0 开始")
    if effective_offset != 1:
        raise ValueError(
            "Sprint 5 闭环驱动只实现 next_round；same_round 需要 M11 调整 Feed 与决策顺序"
        )
    last_round = min(
        rounds if rounds is not None else timeseries.snapshot_rounds[-1],
        timeseries.snapshot_rounds[-1],
    )
    env = environment or GovernanceEnvironment()
    executor = GovernanceExecutor(
        run_id=run_id,
        policy=policy,
        fallback_policy=fallback_policy,
        effective_offset=effective_offset,
        environment=env,
    )
    warning_model = RuleBasedWarningModel(warning_config)
    result = GovernanceRunResult(actions=executor.action_log)
    previous_observation: FeedbackObservation | None = None
    content_candidates = feed_inputs.cross_group_content_ids()

    for round_index in range(last_round + 1):
        env.round = round_index
        executor.expire(round_index)
        applied = executor.apply_due(round_index)
        applied_ids = [record.action_id for record in applied]

        snapshot = timeseries.get(round_index)
        _exposures, feed_summary, feedback_observation = _build_feed_round(
            round_index,
            env,
            feed_inputs,
            snapshot.values,
            applied_ids,
        )

        features = warning_model.extractor.extract_round(
            timeseries, up_to_round=round_index
        )
        warning = warning_model.evaluate(
            features, round=round_index, run_id=run_id
        )
        observation = GovernanceObservation(
            round=round_index,
            run_id=run_id,
            metrics=dict(snapshot.values),
            warning=warning,
            warning_event=warning.to_contract(),
            agent_ids=list(feed_inputs.agent_ids),
            group_labels=dict(feed_inputs.group_labels),
            cross_group_content_ids=list(content_candidates),
            active_action_ids=list(env.active_action_ids),
            environment_hash=env.environment_hash(),
        )

        for record in applied:
            feedback = compute_feedback(
                previous_observation or feedback_observation,
                feedback_observation,
                action_id=record.action_id,
            )
            feedback.notes.append(
                "动作在指定轮次生效；M07 数学引擎不消费 Feed，P_t 变化不得归因于治理"
            )
            result.feedback.append(feedback)
            executor.measure(
                round=round_index,
                feedback=feedback.components,
                action_ids=[record.action_id],
            )

        executor.decide(observation)

        fingerprint = env.fingerprint()
        result.environment_history.append(
            EnvironmentSnapshot(
                round=round_index,
                environment_hash=env.environment_hash(),
                feed=dict(fingerprint["feed"]),
                network_bridge_edge_count=len(env.network.bridge_edges),
                active_action_ids=list(env.active_action_ids),
            )
        )
        result.feed_history.append(feed_summary)
        result.warnings.append(warning)
        previous_observation = feedback_observation

    statuses = [record.status for record in result.actions.records]
    result.metadata = {
        "run_id": run_id or timeseries.run_id,
        "experiment_id": timeseries.experiment_id,
        "rounds": last_round,
        "round_semantics": (
            "第 t 轮：到期还原 → 应用 effective_from_step==t 的计划 → 构建 Feed_t/曝光_t "
            "→ 只用 P_0..P_t 预警 → 记录反馈 → 决策（计划在第 t+offset 轮生效）"
        ),
        "effective_from": effective_from_label,
        "effective_offset": effective_offset,
        "policy_id": policy.policy_id,
        "policy_version": policy.policy_version,
        "fallback_policy_id": fallback_policy.policy_id,
        "warning_model_version": warning_config.warning_model_version,
        "threshold_config_version": warning_config.threshold_config_version,
        "window_size": warning_config.window_size,
        "variance_ddof": warning_config.variance_ddof,
        "governance_seed": governance_seed,
        "governance_seed_usage": "当前规则策略确定性，不消耗随机数；种子仅登记以备扩展",
        "config_hash": config_hash,
        "feed_coupling": (
            "M10 环境变量 → M06 build_round_feeds(extra_content_ids / "
            "extra_content_ids_by_viewer / intervention_enabled "
            "/ intervention_id / follow_edges) → ExposureRecord"
        ),
        "opinion_coupling": "none（Sprint 4 数学引擎不消费 Feed；M11 负责接入）",
        "action_status_counts": {
            status: statuses.count(status) for status in sorted(set(statuses))
        },
        "applied_action_count": len(result.actions.applied_ids()),
        "changed_fields_total": sum(
            len(record.changed_fields) for record in result.actions.records
        ),
        "warning_triggered_rounds": [
            item.round for item in result.warnings if item.triggered
        ],
        "completion_flag": result.completion_flag,
    }
    return result


def build_demo_contents(
    agent_ids: Sequence[str], issue_id: str | None = None
) -> list[Post]:
    """工程联调用的确定性演示内容；不是实验语料，也不写入 Persona。"""
    return [
        Post(
            content_id=f"demo_post_{index:03d}",
            author_id=agent_id,
            text=f"演示内容 {index}（仅用于 Sprint 5 链路联调）",
            sequence=index,
            issue_id=issue_id,
        )
        for index, agent_id in enumerate(agent_ids)
    ]


def run_governance_from_experiment(
    root_config_path: str | Path,
    project_root: str | Path | None = None,
    *,
    runtime_config_path: str | Path | None = None,
    loop_config_path: str | Path = DEFAULT_LOOP_CONFIG,
    policy_id: str | None = None,
    rounds: int | None = None,
    seed: int | None = None,
    output_path: str | Path | None = None,
) -> GovernanceRunResult:
    """从 M01 根配置运行 S0 → M07/M08 → M09/M10 → M06 的最小闭环。"""
    root = Path(root_config_path).resolve()
    resolved_root = (
        Path(project_root).resolve() if project_root else root.parents[2]
    )
    resolved = load_experiment(root, resolved_root)
    loaded = resolved.loaded_experiment
    loop_path = Path(loop_config_path)
    if not loop_path.is_absolute():
        loop_path = resolved_root / loop_path
    setup: GovernanceSetup = load_governance_setup(
        loop_path, project_root=resolved_root
    )
    s0 = build_s0_from_experiment(
        root, resolved_root, runtime_config_path=runtime_config_path
    ).bundle
    simulation = run_simulation(
        s0,
        loaded,
        rounds=rounds,
        seed=seed,
        input_manifest=resolved.manifest,
    )
    if simulation.timeseries is None:  # pragma: no cover - 防御性分支
        raise ValueError("仿真没有生成指标时间序列")

    agent_ids = sorted(agent.agent_id for agent in s0.initial_agents)
    group_labels = dict(loaded.metric_config.parameters.get("group_labels", {}))
    follow_edges = [
        edge
        for edge in s0.network_snapshot.edges
        if edge.edge_type == EdgeType.FOLLOW and edge.active
    ]
    feed_inputs = FeedInputs(
        contents=build_demo_contents(agent_ids, loaded.issue_spec.issue_id),
        follow_edges=follow_edges,
        group_labels=group_labels,
        feed_config=loaded.feed_config,
        seed=int(loaded.experiment_config.seed_bundle.feed_sampling),
        agent_ids=agent_ids,
        experiment_id=loaded.experiment_config.experiment_id,
        run_id=simulation.run_id,
        arm_id=policy_id or setup.loop.default_policy_id,
    )
    policy = setup.policy(policy_id or setup.loop.default_policy_id)
    fallback = setup.policy(setup.loop.fallback_policy_id)
    config_hash = sha256_text(
        canonical_json(
            {
                "experiment": resolved.manifest.config_hash,
                "governance": setup.config_hash,
                "policy_id": policy.policy_id,
            }
        )
    )
    result = run_governance_loop(
        simulation.timeseries,
        warning_config=loaded.warning_config,
        policy=policy,
        fallback_policy=fallback,
        effective_offset=setup.loop.effective_offset,
        feed_inputs=feed_inputs,
        rounds=rounds,
        run_id=simulation.run_id,
        governance_seed=int(loaded.experiment_config.seed_bundle.governance),
        config_hash=config_hash,
        effective_from_label=setup.loop.effective_from,
    )
    result.metadata["opinion_run_id"] = simulation.run_id
    result.metadata["opinion_run_metadata"] = simulation.metadata
    if output_path is not None:
        candidate = Path(output_path).expanduser()
        target = (
            candidate.resolve()
            if candidate.is_absolute()
            else (resolved_root / candidate).resolve()
        )
        result.metadata["output"] = str(target)
        result.save_json(target)
    return result


__all__ = [
    "FeedInputs",
    "FeedRoundSummary",
    "EnvironmentSnapshot",
    "GovernanceRunResult",
    "build_demo_contents",
    "run_governance_loop",
    "run_governance_from_experiment",
]
