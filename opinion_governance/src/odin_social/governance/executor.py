"""M10 治理决策与动作执行器：生命周期、生效轮次、幂等与日志。

时序（实施文档 §12.5 / Sprint 5 专文 §9）：

    O_t → 决策（planned_at_step=t）→ scheduled → 第 t+1 轮 applied → measured
    动作持续 duration_steps 轮，结束后的下一轮按应用前的值还原并记 expired。
"""

from __future__ import annotations

from typing import Any, Iterable

from odin_social.contracts import WarningEvent

from .environment import (
    GovernanceEnvironment,
    apply_patch,
    restore_patch,
)
from .models import ActionExecutionRecord, GovernanceActionLog, GovernancePlan
from .policies import GovernanceObservation, GovernancePolicy


class GovernanceExecutor:
    """把预警观测转成计划，并在指定轮次把计划应用到环境。"""

    def __init__(
        self,
        *,
        run_id: str | None,
        policy: GovernancePolicy,
        fallback_policy: GovernancePolicy,
        effective_offset: int = 1,
        environment: GovernanceEnvironment | None = None,
        action_log: GovernanceActionLog | None = None,
    ) -> None:
        if effective_offset < 0:
            raise ValueError("effective_offset 不能为负")
        self.run_id = run_id
        self.policy = policy
        self.fallback_policy = fallback_policy
        self.effective_offset = effective_offset
        self.environment = environment or GovernanceEnvironment()
        self.action_log = action_log or GovernanceActionLog()
        self._policies = {
            policy.policy_id: policy,
            fallback_policy.policy_id: fallback_policy,
        }

    def _policy_for(self, policy_id: str) -> GovernancePolicy:
        if policy_id not in self._policies:
            raise ValueError(f"执行器没有装配策略 {policy_id}")
        return self._policies[policy_id]

    def decide(
        self, observation: GovernanceObservation
    ) -> tuple[GovernancePlan, ActionExecutionRecord]:
        """按预警 / 配置决定是否触发；未触发时用 ``no_op`` 生成对照记录。"""
        warning_event: WarningEvent | None = observation.warning_event
        triggered = self.policy.trigger(observation, warning_event)
        max_active = int(
            self.policy.config.parameters.get("max_active_actions", 1)
        )
        active_count = len(self.environment.active_action_ids)
        suppressed_reason: str | None = None
        if triggered and active_count >= max_active:
            triggered = False
            suppressed_reason = (
                f"已有 {active_count} 个活跃治理动作，"
                f"max_active_actions={max_active}，本轮不重复触发（避免环境叠加回滚歧义）"
            )
        active = self.policy if triggered else self.fallback_policy
        plan = active.plan(
            observation,
            warning_event if triggered else None,
            effective_offset=self.effective_offset,
        )
        record = ActionExecutionRecord(
            action_id=plan.action_id,
            decision_id=plan.decision_id,
            run_id=self.run_id,
            policy_id=plan.policy_id,
            policy_version=plan.policy_version,
            strategy_id=plan.strategy_id,
            status="proposed",
            planned_at_step=plan.planned_at_step,
            effective_from_step=plan.effective_from_step,
            duration_steps=plan.duration_steps,
            ended_at_step=plan.ended_at_step,
            warning_id=plan.trigger_warning_id,
            plan=plan,
            parameters=dict(plan.parameters),
        )
        self.action_log.append(record)
        record.transition(
            "proposed",
            round=observation.round,
            note=(
                f"预警触发，选择 {active.policy_id}"
                if triggered
                else (
                    suppressed_reason
                    or f"未触发治理策略，回退到对照 {active.policy_id}"
                )
            ),
        )
        validation = active.validate(plan, self.environment)
        record.result_summary["validation"] = validation.model_dump(mode="json")
        record.result_summary["triggered"] = triggered
        record.result_summary["selected_policy_id"] = active.policy_id
        if suppressed_reason:
            record.result_summary["suppressed_reason"] = suppressed_reason
            record.notes.append(suppressed_reason)
        record.result_summary["round_semantics"] = (
            f"planned_at_step={plan.planned_at_step}, "
            f"effective_from_step={plan.effective_from_step}"
        )
        if validation.ok:
            record.transition(
                "validated", round=observation.round, note="参数与生效轮次校验通过"
            )
            record.transition(
                "scheduled",
                round=observation.round,
                note=f"计划在第 {plan.effective_from_step} 轮生效",
            )
        else:
            record.transition(
                "rejected",
                round=observation.round,
                note="；".join(validation.errors),
            )
            record.notes.extend(validation.errors)
        return plan, record

    def apply_due(self, round: int) -> list[ActionExecutionRecord]:
        """只应用 ``effective_from_step == round`` 的计划；重复调用不会重复生效。"""
        applied: list[ActionExecutionRecord] = []
        already = self.action_log.applied_ids()
        for record in self.action_log.scheduled_at(round):
            if record.action_id in already:
                record.notes.append("幂等保护：同一 action_id 已应用，跳过重复生效")
                continue
            plan = record.plan
            if plan is None:  # pragma: no cover - 防御性分支
                raise ValueError(f"动作 {record.action_id} 缺少计划对象")
            policy = self._policy_for(record.policy_id)
            patch = policy.apply(plan, self.environment, round)
            before_state = self.environment.fingerprint()
            before_hash, after_hash, restore = apply_patch(self.environment, patch)
            after_state = self.environment.fingerprint()

            record.before_environment_hash = before_hash
            record.after_environment_hash = after_hash
            record.changed_fields = list(patch.changed_fields)
            record.applied_at_step = round
            record.result_summary["restore"] = restore
            record.result_summary["report"] = policy.report(
                plan, before_state, after_state
            )
            record.result_summary["patch_notes"] = list(patch.notes)
            record.transition(
                "applied",
                round=round,
                note=f"changed_fields={patch.changed_fields}",
            )
            if patch.changed_fields:
                self.environment.active_action_ids.append(record.action_id)
            applied.append(record)
        self.environment.round = round
        return applied

    def expire(self, round: int) -> list[ActionExecutionRecord]:
        """结束已超过持续时长的动作，按应用前的值还原环境。"""
        expired: list[ActionExecutionRecord] = []
        for record in self.action_log.expirable_at(round):
            restore: dict[str, Any] = record.result_summary.get("restore", {})
            if restore:
                before_hash, after_hash = restore_patch(self.environment, restore)
                record.result_summary["restore_hash"] = {
                    "before": before_hash,
                    "after": after_hash,
                }
            record.expired_at_step = round
            record.transition(
                "expired",
                round=round,
                note=f"ended_at_step={record.ended_at_step}，持续 {record.duration_steps} 轮后结束",
            )
            if record.action_id in self.environment.active_action_ids:
                self.environment.active_action_ids.remove(record.action_id)
            expired.append(record)
        return expired

    def measure(
        self,
        *,
        round: int,
        feedback: dict[str, float | None],
        action_ids: Iterable[str] | None = None,
    ) -> list[ActionExecutionRecord]:
        """写入反馈分项（不合成为单一奖励），并把状态推进到 measured。"""
        targets = (
            [self.action_log.get(action_id) for action_id in action_ids]
            if action_ids is not None
            else self.action_log.active_at(round)
        )
        measured: list[ActionExecutionRecord] = []
        for record in targets:
            if record.status not in {"applied", "measured"}:
                continue
            record.feedback = dict(feedback)
            record.result_summary.setdefault("feedback_history", []).append(
                {"round": round, "feedback": dict(feedback)}
            )
            record.transition(
                "measured", round=round, note="记录动作前后环境与指标分项"
            )
            measured.append(record)
        return measured


__all__ = ["GovernanceExecutor"]
