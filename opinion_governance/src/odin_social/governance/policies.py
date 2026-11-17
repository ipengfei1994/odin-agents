"""M10 治理策略插件：统一接口、``no_op`` 与两种可执行策略。

对照矩阵（``设计/sptin4--.md`` §8.6）：

| 策略 | 直接改变 | 不应直接改变 |
|---|---|---|
| ``no_op`` | 不改变 | 意见、网络、Feed |
| ``exposure_diversification`` | Feed 候选 / 曝光分布（全体广播） | 意见值、网络边、Persona |
| ``bridge_contact`` | 跨群体 follow 边 | Feed 参数（不在同一策略里改） |
| ``counter_speech`` | 目标 Agent 的 Feed 候选（定向注入反方内容） | 意见值、网络边、Persona、全体 Feed 分布 |

所有策略返回 ``GovernancePlan``，由执行器在声明的生效轮次应用到环境。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Mapping

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import (
    EdgeType,
    GovernanceActionType,
    NetworkEdge,
    WarningEvent,
)
from odin_social.inputs import GovernanceConfigFile
from odin_social.inputs.manifest import canonical_json, sha256_text
from odin_social.warning import WarningResult

from .environment import EnvironmentPatch, GovernanceEnvironment
from .models import GovernancePlan


class PolicyConfigError(ValueError):
    """策略配置与插件契约不一致。"""


class UnknownPolicyError(ValueError):
    """注册表里没有该策略插件。"""


class GovernanceObservation(BaseModel):
    """治理决策时刻可获得的观测（不得包含未来轮次信息）。"""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=0)
    run_id: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)
    warning: WarningResult | None = None
    warning_event: WarningEvent | None = None
    agent_ids: list[str] = Field(default_factory=list)
    group_labels: dict[str, str] = Field(default_factory=dict)
    cross_group_content_ids: list[str] = Field(default_factory=list)
    # content_id -> author_id，供 counter_speech 只挑「目标群体之外」的内容
    content_authors: dict[str, str] = Field(default_factory=dict)
    active_action_ids: list[str] = Field(default_factory=list)
    environment_hash: str | None = None


class PlanValidation(BaseModel):
    """计划校验结果；``rejected`` 分支必须保留原因。"""

    model_config = ConfigDict(extra="forbid")

    ok: bool = True
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def fail(self, message: str) -> "PlanValidation":
        self.ok = False
        self.errors.append(message)
        return self

    def warn(self, message: str) -> "PlanValidation":
        self.warnings.append(message)
        return self


@dataclass
class PolicyPlanPayload:
    """子类给基类 ``plan()`` 的参数包。"""

    parameters: dict[str, Any] = field(default_factory=dict)
    dose: float | None = None
    target_agent_ids: list[str] = field(default_factory=list)
    target_group_ids: list[str] = field(default_factory=list)
    target_content_ids: list[str] = field(default_factory=list)


class GovernancePolicy:
    """统一策略接口（实施文档 §12.2 + Sprint 5 专文 §8.1）。"""

    default_policy_id: str = ""
    default_surface: str = "none"
    expected_action_type: GovernanceActionType = GovernanceActionType.NO_OP

    def __init__(
        self, config: GovernanceConfigFile, *, policy_id: str | None = None
    ) -> None:
        self.config = config
        self.policy_id = policy_id or config.policy_id or config.strategy_id
        self.policy_version = config.strategy_version
        self.strategy_id = config.strategy_id
        self.action_type = config.action_type
        self.intervention_surface = config.intervention_surface or self.default_surface
        if self.action_type != self.expected_action_type:
            raise PolicyConfigError(
                f"策略 {self.policy_id} 需要 action_type={self.expected_action_type.value}，"
                f"配置中为 {self.action_type.value}"
            )

    def trigger(
        self, observation: GovernanceObservation, warning_event: WarningEvent | None = None
    ) -> bool:
        """是否在本轮生成治理计划；阈值与触发条件全部来自策略配置。"""
        if self.config.trigger_on == "always":
            return True
        if self.config.trigger_on == "round":
            return observation.round >= self.config.start_round
        return warning_event is not None

    def _target_agents(self, observation: GovernanceObservation) -> list[str]:
        scope = self.config.target_scope
        if scope.scope_type == "all":
            return sorted(observation.agent_ids)
        if scope.scope_type == "agent_list":
            known = set(observation.agent_ids)
            return sorted(agent for agent in scope.agent_ids if agent in known)
        if scope.scope_type == "community":
            groups = set(scope.community_ids)
            return sorted(
                agent
                for agent in observation.agent_ids
                if observation.group_labels.get(agent) in groups
            )
        raise PolicyConfigError(f"不支持的 target_scope: {scope.scope_type}")

    def build_parameters(
        self, observation: GovernanceObservation
    ) -> PolicyPlanPayload:  # pragma: no cover - 基类默认空动作
        return PolicyPlanPayload()

    def plan(
        self,
        observation: GovernanceObservation,
        warning_event: WarningEvent | None = None,
        *,
        effective_offset: int = 1,
        decision_round: int | None = None,
    ) -> GovernancePlan:
        """生成计划；``planned_at_step`` 为决策轮，生效轮由统一口径决定。"""
        planned = observation.round if decision_round is None else decision_round
        if effective_offset < 0:
            raise ValueError("effective_offset 不能为负")
        effective = planned + effective_offset
        duration = self.config.duration_rounds
        warning_id = (
            warning_event.warning_id
            if warning_event is not None
            else (observation.warning.warning_id if observation.warning else None)
        )
        payload = self.build_parameters(observation)
        identity = {
            "run_id": observation.run_id,
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "planned_at_step": planned,
            "effective_from_step": effective,
            "warning_id": warning_id,
            "environment_hash": observation.environment_hash,
        }
        digest = sha256_text(canonical_json(identity))
        return GovernancePlan(
            action_id=f"act_{digest[:16]}",
            decision_id=f"dec_{digest[16:32]}",
            policy_id=self.policy_id,
            policy_version=self.policy_version,
            strategy_id=self.strategy_id,
            strategy_version=self.config.strategy_version,
            action_type=self.action_type,
            intervention_surface=self.intervention_surface,
            target_scope=self.config.target_scope.model_copy(deep=True),
            target_agent_ids=payload.target_agent_ids,
            target_group_ids=payload.target_group_ids,
            target_content_ids=payload.target_content_ids,
            parameters=payload.parameters,
            dose=payload.dose,
            planned_at_step=planned,
            effective_from_step=effective,
            duration_steps=duration,
            ended_at_step=effective + duration - 1,
            execution_constraints={
                "effective_from_step": effective,
                "max_active_actions": 1,
                "no_persona_write": True,
                "no_opinion_write": True,
            },
            trigger_warning_id=warning_id,
            trigger_rules=(
                list(warning_event.triggered_rules) if warning_event else []
            ),
        )

    def validate(
        self, plan: GovernancePlan, environment: GovernanceEnvironment
    ) -> PlanValidation:
        result = PlanValidation()
        if plan.effective_from_step < plan.planned_at_step:
            result.fail("生效轮次不能早于决策轮次")
        if plan.ended_at_step < plan.effective_from_step:
            result.fail("结束轮次不能早于生效轮次")
        if plan.action_type not in set(GovernanceActionType):
            result.fail("治理动作不得使用普通社交行动类型")
        if plan.action_type != self.expected_action_type:
            result.fail("计划动作类型与策略插件不一致")
        return result

    def apply(
        self, plan: GovernancePlan, environment: GovernanceEnvironment, effective_step: int
    ) -> EnvironmentPatch:
        if effective_step != plan.effective_from_step:
            raise ValueError(
                f"动作 {plan.action_id} 只能在第 {plan.effective_from_step} 轮生效，"
                f"当前为第 {effective_step} 轮"
            )
        return EnvironmentPatch(
            action_id=plan.action_id,
            notes=[f"{self.policy_id}: 不改变任何环境变量"],
        )

    def report(
        self,
        plan: GovernancePlan,
        before_state: Mapping[str, Any],
        after_state: Mapping[str, Any],
    ) -> dict[str, Any]:
        changed = sorted(
            f"{section}.{name}"
            for section in ("feed", "network")
            for name, value in before_state.get(section, {}).items()
            if after_state.get(section, {}).get(name) != value
        )
        return {
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "action_id": plan.action_id,
            "changed_fields": changed,
            "changed": bool(changed),
        }


class NoOpPolicy(GovernancePolicy):
    """空操作对照：不修改任何环境变量，但完整走一遍决策与执行日志。"""

    default_policy_id = "no_op"
    default_surface = "none"
    expected_action_type = GovernanceActionType.NO_OP

    def validate(
        self, plan: GovernancePlan, environment: GovernanceEnvironment
    ) -> PlanValidation:
        result = super().validate(plan, environment)
        if plan.parameters:
            result.fail("no_op 不得携带干预参数")
        return result


class ExposureDiversificationPolicy(GovernancePolicy):
    """Feed 多样性：调整跨群体曝光混合强度与干预候选内容。"""

    default_policy_id = "exposure_diversification"
    default_surface = "feed"
    expected_action_type = GovernanceActionType.EXPOSURE_ADJUSTMENT

    def build_parameters(self, observation: GovernanceObservation) -> PolicyPlanPayload:
        params = self.config.parameters
        mix = float(params.get("exposure_mix", 0.0))
        max_extra = int(params.get("max_extra_contents", 1))
        candidates = sorted(observation.cross_group_content_ids)
        # 简化实现：rho 决定注入的跨群候选数量，而不是还原真实平台推荐分布；
        # 完整 p^new = (1-rho)p_base + rho p_cross 的采样留给后续实验。
        quota = min(max_extra, max(1, math.ceil(len(candidates) * mix))) if candidates else 0
        extra_ids = candidates[:quota]
        payload_parameters: dict[str, Any] = {
            "exposure_mix": mix,
            "max_extra_contents": max_extra,
            "extra_content_ids": list(extra_ids),
            "cross_group_candidate_count": len(candidates),
        }
        if params.get("top_k") is not None:
            payload_parameters["top_k"] = int(params["top_k"])
        return PolicyPlanPayload(
            parameters=payload_parameters,
            dose=min(1.0, max(0.0, mix)),
            target_agent_ids=self._target_agents(observation),
            target_group_ids=sorted(set(observation.group_labels.values())),
            target_content_ids=list(extra_ids),
        )

    def validate(
        self, plan: GovernancePlan, environment: GovernanceEnvironment
    ) -> PlanValidation:
        result = super().validate(plan, environment)
        if plan.intervention_surface != "feed":
            result.fail("Feed 多样性策略的作用点必须是 feed")
        mix = plan.parameters.get("exposure_mix")
        if not isinstance(mix, (int, float)) or not 0.0 <= float(mix) <= 1.0:
            result.fail("exposure_mix 必须在 [0, 1] 内")
        if not plan.target_agent_ids:
            result.fail("目标 Agent 集合为空，无法评估覆盖率")
        if any(key.startswith("network.") for key in plan.parameters):
            result.fail("Feed 策略不得同时修改网络边")
        return result

    def apply(
        self, plan: GovernancePlan, environment: GovernanceEnvironment, effective_step: int
    ) -> EnvironmentPatch:
        super().apply(plan, environment, effective_step)
        feed: dict[str, Any] = {
            "intervention_enabled": True,
            "intervention_id": plan.action_id,
            "exposure_mix": float(plan.parameters["exposure_mix"]),
            "extra_content_ids": list(plan.parameters.get("extra_content_ids", [])),
        }
        if "top_k" in plan.parameters:
            feed["top_k"] = int(plan.parameters["top_k"])
        return EnvironmentPatch(
            action_id=plan.action_id,
            changed_fields=[f"feed.{name}" for name in feed],
            feed=feed,
            notes=["只改变 Feed/曝光环境变量；意见值与网络边未改动"],
        )

    def report(
        self, plan: GovernancePlan, before_state: Mapping[str, Any],
        after_state: Mapping[str, Any],
    ) -> dict[str, Any]:
        report = super().report(plan, before_state, after_state)
        report["effect_surface"] = "feed"
        report["exposure_mix"] = plan.parameters.get("exposure_mix")
        report["extra_content_count"] = len(plan.parameters.get("extra_content_ids", []))
        return report


class BridgeContactPolicy(GovernancePolicy):
    """跨群体桥接：按实验分组标签确定性地添加少量跨群 follow 边。"""

    default_policy_id = "bridge_contact"
    default_surface = "network"
    expected_action_type = GovernanceActionType.NETWORK_INTERVENTION

    def _bridge_edges(self, observation: GovernanceObservation) -> list[NetworkEdge]:
        params = self.config.parameters
        count = max(0, int(params.get("bridges_per_group_pair", 1)))
        weight = float(params.get("edge_weight", 1.0))
        groups = sorted({group for group in observation.group_labels.values() if group})
        members = {
            group: sorted(
                agent
                for agent in observation.agent_ids
                if observation.group_labels.get(agent) == group
            )
            for group in groups
        }
        edges: list[NetworkEdge] = []
        for left_index, left in enumerate(groups):
            for right in groups[left_index + 1 :]:
                if not members[left] or not members[right]:
                    continue
                for offset in range(count):
                    source_group, target_group = (
                        (left, right) if offset % 2 == 0 else (right, left)
                    )
                    source = members[source_group][offset % len(members[source_group])]
                    target = members[target_group][offset % len(members[target_group])]
                    if source == target:
                        continue
                    edges.append(
                        NetworkEdge(
                            source_id=source,
                            target_id=target,
                            edge_type=EdgeType.FOLLOW,
                            weight=weight,
                        )
                    )
        return edges

    def build_parameters(self, observation: GovernanceObservation) -> PolicyPlanPayload:
        edges = self._bridge_edges(observation)
        return PolicyPlanPayload(
            parameters={
                "bridges_per_group_pair": int(
                    self.config.parameters.get("bridges_per_group_pair", 1)
                ),
                "edge_weight": float(self.config.parameters.get("edge_weight", 1.0)),
                "bridge_edges": [edge.model_dump(mode="json") for edge in edges],
            },
            dose=float(self.config.parameters.get("edge_weight", 1.0)),
            target_agent_ids=self._target_agents(observation),
            target_group_ids=sorted(set(observation.group_labels.values())),
        )

    def validate(
        self, plan: GovernancePlan, environment: GovernanceEnvironment
    ) -> PlanValidation:
        result = super().validate(plan, environment)
        if plan.intervention_surface != "network":
            result.fail("桥接策略的作用点必须是 network")
        edges = plan.parameters.get("bridge_edges", [])
        if not edges:
            result.fail("没有可用的跨群体桥接候选（需要至少两个有成员的群体）")
        if any(key.startswith("feed.") for key in plan.parameters):
            result.fail("桥接策略不得同时修改 Feed 参数")
        for raw in edges:
            try:
                edge = NetworkEdge.model_validate(raw)
            except ValueError as exc:
                result.fail(f"非法桥接边: {exc}")
                continue
            if edge.source_id == edge.target_id:
                result.fail("桥接边不允许自环")
        return result

    def apply(
        self, plan: GovernancePlan, environment: GovernanceEnvironment, effective_step: int
    ) -> EnvironmentPatch:
        super().apply(plan, environment, effective_step)
        existing = [
            edge.model_dump(mode="json") for edge in environment.network.bridge_edges
        ]
        known_pairs = {(edge.source_id, edge.target_id) for edge in environment.network.bridge_edges}
        added: list[dict[str, Any]] = []
        for raw in plan.parameters.get("bridge_edges", []):
            edge = (
                raw if isinstance(raw, NetworkEdge) else NetworkEdge.model_validate(raw)
            )
            if (edge.source_id, edge.target_id) in known_pairs:
                continue
            known_pairs.add((edge.source_id, edge.target_id))
            added.append(edge.model_dump(mode="json"))
        return EnvironmentPatch(
            action_id=plan.action_id,
            changed_fields=["network.bridge_edges"] if added else [],
            network={"bridge_edges": existing + added} if added else {},
            notes=["只改变网络边；Feed 参数不由本策略直接改动"],
        )

    def report(
        self, plan: GovernancePlan, before_state: Mapping[str, Any],
        after_state: Mapping[str, Any],
    ) -> dict[str, Any]:
        report = super().report(plan, before_state, after_state)
        report["effect_surface"] = "network"
        report["bridge_edge_count"] = len(plan.parameters.get("bridge_edges", []))
        return report


class CounterSpeechPolicy(GovernancePolicy):
    """定向反方内容：只给目标群体 Agent 的 Feed 注入对方群体的内容。

    作用点仍是 ``feed.*``（不写意见、不写网络边）：与
    ``exposure_diversification`` 的区别在于**定向**——只有
    ``target_scope`` 命中的 Agent 会拿到额外候选，且候选按作者群体过滤，
    优先取「目标群体之外」的内容；其余 Agent 的信息流不受影响。
    """

    default_policy_id = "counter_speech"
    default_surface = "feed"
    expected_action_type = GovernanceActionType.COUNTER_SPEECH

    def _counter_content_ids(self, observation: GovernanceObservation) -> list[str]:
        params = self.config.parameters
        quota = max(0, int(params.get("max_extra_contents", 2)))
        target_agents = set(self._target_agents(observation))
        target_groups = {
            observation.group_labels[agent_id]
            for agent_id in target_agents
            if observation.group_labels.get(agent_id)
        }
        candidates = sorted(set(observation.cross_group_content_ids))
        counter = [
            content_id
            for content_id in candidates
            if observation.group_labels.get(
                observation.content_authors.get(content_id, "")
            )
            not in target_groups
        ]
        # 作者群体未知的候选不能当成「反方」，只在完全没有可用作者信息时兜底；
        # 若全部候选都来自目标群体本身，则返回空集并由 validate 明确拒绝。
        unknown_authors = [
            content_id
            for content_id in candidates
            if observation.group_labels.get(
                observation.content_authors.get(content_id, "")
            )
            is None
        ]
        pool = counter or unknown_authors
        return pool[:quota]

    def build_parameters(self, observation: GovernanceObservation) -> PolicyPlanPayload:
        params = self.config.parameters
        message = str(params.get("message", "")).strip()
        target_agents = self._target_agents(observation)
        extra_ids = self._counter_content_ids(observation)
        target_groups = sorted(
            {
                observation.group_labels[agent_id]
                for agent_id in target_agents
                if observation.group_labels.get(agent_id)
            }
        )
        return PolicyPlanPayload(
            parameters={
                "message": message,
                "counter_content_ids": list(extra_ids),
                "extra_content_ids": list(extra_ids),
                "target_agent_ids": list(target_agents),
                "target_group_ids": target_groups,
                "exposure_rounds": int(
                    params.get("exposure_rounds", self.config.duration_rounds)
                ),
            },
            dose=1.0 if extra_ids else 0.0,
            target_agent_ids=list(target_agents),
            target_group_ids=target_groups,
            target_content_ids=list(extra_ids),
        )

    def validate(
        self, plan: GovernancePlan, environment: GovernanceEnvironment
    ) -> PlanValidation:
        result = super().validate(plan, environment)
        if plan.intervention_surface != "feed":
            result.fail("counter_speech 的作用点必须是 feed")
        targets = list(plan.parameters.get("target_agent_ids") or [])
        if not targets:
            result.fail("counter_speech 的目标 Agent 集合为空（target_scope 未命中任何人）")
        if not str(plan.parameters.get("message", "")).strip():
            result.fail("counter_speech 必须提供非空 message")
        if not plan.parameters.get("extra_content_ids"):
            result.fail("没有可用的反方候选内容，无法执行 counter_speech")
        if "exposure_mix" in plan.parameters or "top_k" in plan.parameters:
            result.fail("counter_speech 不得修改 exposure_mix / top_k（属于 exposure_diversification）")
        if any(key.startswith("network.") for key in plan.parameters):
            result.fail("counter_speech 不得同时修改网络边")
        return result

    def apply(
        self, plan: GovernancePlan, environment: GovernanceEnvironment, effective_step: int
    ) -> EnvironmentPatch:
        super().apply(plan, environment, effective_step)
        feed: dict[str, Any] = {
            "intervention_enabled": True,
            "intervention_id": plan.action_id,
            "extra_content_ids": list(plan.parameters.get("extra_content_ids", [])),
            "target_agent_ids": list(plan.parameters.get("target_agent_ids", [])),
        }
        return EnvironmentPatch(
            action_id=plan.action_id,
            changed_fields=[f"feed.{name}" for name in feed],
            feed=feed,
            notes=[
                "只向目标 Agent 的 Feed 注入反方内容；意见值、网络边与 Persona 未改动"
            ],
        )

    def report(
        self, plan: GovernancePlan, before_state: Mapping[str, Any],
        after_state: Mapping[str, Any],
    ) -> dict[str, Any]:
        report = super().report(plan, before_state, after_state)
        report["effect_surface"] = "feed"
        report["counter_speech_target_count"] = len(
            plan.parameters.get("target_agent_ids", [])
        )
        report["counter_content_count"] = len(
            plan.parameters.get("extra_content_ids", [])
        )
        report["message"] = plan.parameters.get("message")
        return report


POLICY_CLASSES: dict[str, type[GovernancePolicy]] = {
    NoOpPolicy.default_policy_id: NoOpPolicy,
    ExposureDiversificationPolicy.default_policy_id: ExposureDiversificationPolicy,
    BridgeContactPolicy.default_policy_id: BridgeContactPolicy,
    CounterSpeechPolicy.default_policy_id: CounterSpeechPolicy,
}


def create_policy(
    config: GovernanceConfigFile, *, policy_id: str | None = None
) -> GovernancePolicy:
    """按 ``policy_id`` 装配插件；未注册的策略显式拒绝。"""
    key = policy_id or config.policy_id or config.strategy_id
    if key not in POLICY_CLASSES:
        raise UnknownPolicyError(
            f"未注册的治理策略 {key}；可用: {sorted(POLICY_CLASSES)}"
        )
    return POLICY_CLASSES[key](config, policy_id=key)


def build_policies(
    configs: Mapping[str, GovernanceConfigFile]
) -> dict[str, GovernancePolicy]:
    return {
        policy_id: create_policy(config, policy_id=policy_id)
        for policy_id, config in configs.items()
    }


__all__ = [
    "PolicyConfigError",
    "UnknownPolicyError",
    "GovernanceObservation",
    "PlanValidation",
    "PolicyPlanPayload",
    "GovernancePolicy",
    "NoOpPolicy",
    "ExposureDiversificationPolicy",
    "BridgeContactPolicy",
    "CounterSpeechPolicy",
    "POLICY_CLASSES",
    "create_policy",
    "build_policies",
]
