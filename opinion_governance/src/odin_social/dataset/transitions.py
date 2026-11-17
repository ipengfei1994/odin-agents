"""M13：``(s_t, a_t, r_t, s_{t+1}, done)`` Transition Builder。

输入**只来自 M12 落盘的 JSONL 轨迹**（``RunTrace``），不直接读取运行期内存
对象，以保证 IT-14「M12 → M13」是可复现的文件级衔接。

关键约束：

* ``observation`` 是策略在决策时刻可见的观测，不得含 ``next_*`` 或未来轮次信息；
* ``next_observation`` 取动作生效并完成下一步演化后的第 ``t+1`` 轮记录；
* ``full_state`` 只保留在 ``full_state_ref`` 里，绝不塞进 observation；
* 只有实际执行（``applied_at_step`` 非空）的动作才形成完整转移；``no_op``
  是合法动作，同样生成样本，但显式标记 ``is_no_op``，不冒充治理成效；
* 反馈窗口可能晚于生效轮次；窗口未满足或分量缺失时写 ``null`` /
  ``feedback_valid=false``，不伪造 0。
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import GovernanceTransition
from odin_social.inputs.manifest import canonical_json, sha256_text
from odin_social.storage.run_store import finite_or_none
from odin_social.storage.schema import DATA_VERSION
from odin_social.storage.trace import RunTrace

DEFAULT_PRIMARY_METRIC = "polarization_score.score"
DEFAULT_RULE_VERSION = "rule_based@1.0.0"


class Transition(BaseModel):
    """一行治理训练转移样本（对应 Sprint 6 专文 §12.5 的 JSONL 样例）。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    experiment_id: str
    design_id: str
    run_id: str
    arm_id: str
    group_id: str
    seed: int
    repeat_index: int
    step: int = Field(ge=0)

    transition_id: str = Field(min_length=1)
    decision_id: str = Field(min_length=1)
    action_id: str = Field(min_length=1)
    policy_id: str
    strategy_id: str
    action_type: str
    is_no_op: bool = False

    observation: dict[str, Any] = Field(min_length=1)
    action: dict[str, Any] = Field(min_length=1)
    next_observation: dict[str, Any] = Field(min_length=1)
    reward_components: dict[str, Any] = Field(default_factory=dict)
    reward: float | None = None
    done: bool = False

    action_effective_step: int = Field(ge=0)
    action_applied_at_step: int | None = None
    feedback_window_start: int = Field(ge=0)
    feedback_window_end: int = Field(ge=0)
    feedback_valid: bool = False
    feedback: dict[str, Any] = Field(min_length=1)

    full_state_ref: str | None = None
    next_full_state_ref: str | None = None
    metric_version: str | None = None
    model_version: str | None = None
    rule_version: str = DEFAULT_RULE_VERSION
    data_version: str = DATA_VERSION
    source: str = "odin_simulation"

    observation_id: str | None = None
    next_observation_id: str | None = None
    state_id: str | None = None
    next_state_id: str | None = None

    def to_contract(self) -> GovernanceTransition:
        """投影到 M00 契约；feedback 不得全为 None（契约会校验）。"""
        return GovernanceTransition(
            decision_id=self.decision_id,
            observation=dict(self.observation),
            action=dict(self.action),
            next_observation=dict(self.next_observation),
            feedback=dict(self.feedback),
        )

    def to_row(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def filter_transitions(
    transitions: Sequence[Transition],
    *,
    policy_id: str | None = None,
    arm_id: str | None = None,
    experiment_id: str | None = None,
    seed: int | None = None,
    step: int | None = None,
) -> list[Transition]:
    """按策略 / 实验组 / 议题实验 / 随机种子 / 轮次筛选（实施文档 §15.8）。"""
    result = list(transitions)
    for attribute, expected in (
        ("policy_id", policy_id),
        ("arm_id", arm_id),
        ("experiment_id", experiment_id),
        ("seed", seed),
        ("step", step),
    ):
        if expected is not None:
            result = [item for item in result if getattr(item, attribute) == expected]
    return result


def _metric(observation: Mapping[str, Any] | None, key: str) -> float | None:
    values = (observation or {}).get("polarization_metrics")
    if not isinstance(values, Mapping):
        return None
    return finite_or_none(values.get(key))


def _delta(before: Mapping[str, Any] | None, after: Mapping[str, Any] | None, key: str) -> float | None:
    left, right = _metric(before, key), _metric(after, key)
    if left is None or right is None:
        return None
    return right - left


class TransitionBuilder:
    """从 M12 轨迹构造训练转移样本。"""

    def __init__(
        self,
        trace: RunTrace,
        *,
        primary_metric: str = DEFAULT_PRIMARY_METRIC,
        feedback_window_steps: int = 0,
        reward_weights: Mapping[str, float] | None = None,
        rule_version: str = DEFAULT_RULE_VERSION,
    ) -> None:
        self.trace = trace
        self.primary_metric = primary_metric
        self.feedback_window_steps = max(0, int(feedback_window_steps))
        self.reward_weights = dict(reward_weights or {})
        self.rule_version = rule_version

    def build(self, **filters: Any) -> list[Transition]:
        """构造全部（或按 ``filter_transitions`` 口径筛选后的）转移样本。"""
        transitions: list[Transition] = []
        for run_id in self.trace.run_ids():
            decisions = sorted(
                self.trace.rows("governance_decisions", run_id=run_id),
                key=lambda row: int(row["step"]),
            )
            if not decisions:
                continue
            steps = {
                int(row["step"]): row
                for row in self.trace.rows("step_state", run_id=run_id)
            }
            social = {
                int(row["step"]): row
                for row in self.trace.rows("social_state", run_id=run_id)
            }
            max_step = max(steps, default=-1)
            feedback_rows = self.trace.rows("feedback", run_id=run_id)
            for decision in decisions:
                built = self._build_one(
                    decision,
                    run_id=run_id,
                    steps=steps,
                    social=social,
                    max_step=max_step,
                    feedback_rows=feedback_rows,
                )
                if built is not None:
                    transitions.append(built)
        return filter_transitions(transitions, **filters)

    def _build_one(
        self,
        decision: dict[str, Any],
        *,
        run_id: str,
        steps: dict[int, dict[str, Any]],
        social: dict[int, dict[str, Any]],
        max_step: int,
        feedback_rows: list[dict[str, Any]],
    ) -> Transition | None:
        step = int(decision["step"])
        next_round = step + 1
        current_state = steps.get(step)
        next_state = steps.get(next_round)
        if current_state is None or next_state is None:
            return None
        action_id = str(decision.get("action_id"))
        execution = self.trace.one(
            "intervention_log", run_id=run_id, action_id=action_id
        )
        if execution is None or execution.get("applied_at_step") is None:
            return None  # 只有实际执行过的动作才能形成完整转移

        observation = dict(decision.get("observation") or {})
        next_observation = dict(next_state.get("observation") or {})
        if not observation or not next_observation:
            return None
        next_observation["next_round"] = next_round
        next_observation["next_observation_id"] = next_state.get("observation_id")
        next_observation["next_state_id"] = next_state.get("state_id")

        effective = int(decision.get("effective_from_step") or step + 1)
        duration = max(1, int(decision.get("duration_steps") or 1))
        window_start = effective
        # 窗口末端按动作持续期 / 设计窗口计算，不为了凑数据而截断；
        # 窗口超出已记录轮次时仍导出样本，但反馈分量写 null、valid=false。
        window_end = max(
            effective, effective + max(duration - 1, self.feedback_window_steps)
        )
        window_state = steps.get(window_end)
        window_observation = dict((window_state or {}).get("observation") or {})
        feedback_valid = (
            window_state is not None
            and bool(window_observation)
            and window_end >= window_start
            and window_end <= max_step
        )

        # 决策前基线取 observation 里记录的上一轮曝光摘要（不含本轮决策之后的 Feed）；
        # 窗口末端取 M12 的 social_state；缺失时保持 None，不补 0。
        before_social = dict(observation.get("exposure_summary") or {})
        end_social = (social.get(window_end) or {}) if feedback_valid else {}
        changed_fields = list(decision.get("changed_fields") or [])
        feedback_components: dict[str, Any] = {
            "polarization_delta": _delta(observation, window_observation, self.primary_metric)
            if feedback_valid else None,
            "opinion_diversity_delta": _delta(
                observation, window_observation, "opinion_std.std_weighted"
            ) if feedback_valid else None,
            "between_group_gap_delta": _delta(
                observation, window_observation, "group_between_variance.between_weighted"
            ) if feedback_valid else None,
            "cross_group_exposure_delta": (
                finite_or_none(end_social.get("cross_group_exposure_rate"))
                - finite_or_none(before_social.get("cross_group_exposure_rate"))
                if feedback_valid
                and bool(end_social)
                and finite_or_none(end_social.get("cross_group_exposure_rate")) is not None
                and finite_or_none(before_social.get("cross_group_exposure_rate")) is not None
                else None
            ),
            "participation_delta": (
                float(int(end_social.get("exposure_count") or 0))
                - float(int(before_social.get("exposure_count") or 0))
                if feedback_valid and bool(end_social) else None
            ),
            "backlash_proxy_delta": None,
            "execution_cost": float(len(changed_fields)),
        }
        runtime_feedback = [
            row
            for row in feedback_rows
            if row.get("action_id") == action_id
        ]
        if runtime_feedback:
            latest = max(runtime_feedback, key=lambda row: int(row.get("step") or 0))
            feedback_components["runtime_components"] = dict(latest.get("components") or {})

        reward_components: dict[str, Any] = {
            "polarization_cost": _metric(next_observation, self.primary_metric),
            "interaction_cost": finite_or_none(
                feedback_components.get("participation_delta")
            ),
            "intervention_cost": float(len(changed_fields)),
            "backlash_cost": None,
            **{
                f"window.{key}": value
                for key, value in feedback_components.items()
                if key != "runtime_components"
            },
        }
        reward = self._reward(reward_components) if feedback_valid else None

        feedback_payload: dict[str, Any] = {
            "feedback_id": decision.get("feedback_id")
            or f"fb_{sha256_text(canonical_json([run_id, action_id, window_start, window_end]))[:16]}",
            "feedback_window_start": window_start,
            "feedback_window_end": window_end,
            "feedback_valid": bool(feedback_valid),
            **feedback_components,
        }

        action_payload = {
            "action_id": action_id,
            "decision_id": decision.get("decision_id"),
            "strategy_id": decision.get("strategy_id"),
            "strategy_version": decision.get("strategy_version"),
            "policy_id": decision.get("policy_id"),
            "action_type": decision.get("action_type"),
            "action_source": decision.get("action_source") or "rule_policy",
            "execution_status": decision.get("execution_status"),
            "target_agent_ids": list(decision.get("target_agent_ids") or []),
            "target_group_ids": list(decision.get("target_group_ids") or []),
            "target_content_ids": list(decision.get("target_content_ids") or []),
            "parameters": dict(decision.get("parameters") or {}),
            "start_round": effective,
            "duration_rounds": duration,
            "changed_fields": changed_fields,
            "is_no_op": bool(decision.get("is_no_op")),
        }

        transition_id = "tr_" + sha256_text(
            canonical_json([run_id, step, action_id, next_round])
        )[:16]
        return Transition(
            schema_version=str(decision.get("schema_version") or "1.0"),
            experiment_id=str(decision.get("experiment_id")),
            design_id=str(decision.get("design_id")),
            run_id=run_id,
            arm_id=str(decision.get("arm_id")),
            group_id=str(decision.get("arm_id")),
            seed=int(decision.get("seed") or 0),
            repeat_index=int(decision.get("repeat_index") or 0),
            step=step,
            transition_id=transition_id,
            decision_id=str(decision.get("decision_id")),
            action_id=action_id,
            policy_id=str(decision.get("policy_id")),
            strategy_id=str(decision.get("strategy_id") or ""),
            action_type=str(decision.get("action_type") or ""),
            is_no_op=bool(decision.get("is_no_op")),
            observation=observation,
            action=action_payload,
            next_observation=next_observation,
            reward_components=reward_components,
            reward=reward,
            done=bool(next_round == max_step),
            action_effective_step=effective,
            action_applied_at_step=(
                int(execution["applied_at_step"])
                if execution.get("applied_at_step") is not None
                else None
            ),
            feedback_window_start=window_start,
            feedback_window_end=window_end,
            feedback_valid=bool(feedback_valid),
            feedback=feedback_payload,
            full_state_ref=current_state.get("snapshot_ref"),
            next_full_state_ref=next_state.get("snapshot_ref"),
            metric_version=(
                canonical_json(next_state.get("metric_versions"))
                if isinstance(next_state.get("metric_versions"), Mapping)
                else (str(next_state["metric_versions"]) if next_state.get("metric_versions") else None)
            ),
            model_version=next_state.get("model_version"),
            rule_version=self.rule_version,
            source="odin_simulation",
            observation_id=current_state.get("observation_id"),
            next_observation_id=next_state.get("observation_id"),
            state_id=current_state.get("state_id"),
            next_state_id=next_state.get("state_id"),
        )

    def _reward(self, components: Mapping[str, Any]) -> float | None:
        """权重未预注册时返回 None：只导出分项，不合成唯一奖励。"""
        if not self.reward_weights:
            return None
        total = 0.0
        for name, weight in self.reward_weights.items():
            value = finite_or_none(components.get(name))
            if value is None or not math.isfinite(float(weight)):
                return None
            total += float(weight) * value
        return -total


__all__ = [
    "DEFAULT_PRIMARY_METRIC",
    "DEFAULT_RULE_VERSION",
    "Transition",
    "TransitionBuilder",
    "filter_transitions",
]
