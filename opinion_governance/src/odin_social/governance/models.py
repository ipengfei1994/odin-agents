"""M10 治理计划、动作生命周期与执行结果日志。

动作生命周期（``设计/sptin4--.md`` §9）::

    proposed → validated → scheduled → applied → measured → expired
                        ↘ rejected

``no_op`` 也走完同一套状态并留下记录，作为策略净效应的对照。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import GovernanceActionType, InterventionPlan, TargetScope

ACTION_STATUSES = (
    "proposed", "validated", "scheduled", "applied", "measured", "rejected", "expired",
)


class GovernancePlan(BaseModel):
    """统一治理动作计划（实施文档 §12.4 + Sprint 5 专文 §8.1）。"""

    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1)
    decision_id: str = Field(min_length=1)
    policy_id: str = Field(min_length=1)
    policy_version: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    strategy_version: str = Field(min_length=1)
    action_type: GovernanceActionType
    intervention_surface: str = Field(min_length=1)
    target_scope: TargetScope
    target_agent_ids: list[str] = Field(default_factory=list)
    target_group_ids: list[str] = Field(default_factory=list)
    target_content_ids: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    dose: float | None = Field(default=None, ge=0.0, le=1.0)
    planned_at_step: int = Field(ge=0)
    effective_from_step: int = Field(ge=0)
    duration_steps: int = Field(ge=1)
    ended_at_step: int = Field(ge=0)
    execution_constraints: dict[str, Any] = Field(default_factory=dict)
    trigger_warning_id: str | None = None
    trigger_rules: list[str] = Field(default_factory=list)

    def to_contract(self) -> InterventionPlan:
        """投影到 M00 ``InterventionPlan``，不改变 M00 契约字段。"""
        return InterventionPlan(
            plan_id=self.action_id,
            strategy_id=self.strategy_id,
            action_type=self.action_type,
            target_scope=self.target_scope,
            parameters=dict(self.parameters),
            start_round=self.effective_from_step,
            end_round=self.ended_at_step,
        )


class StatusTransition(BaseModel):
    """一次状态迁移（append-only 历史，不覆盖旧事件）。"""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=0)
    status: str
    note: str = ""


class ActionExecutionRecord(BaseModel):
    """一条治理动作的完整执行结果（Sprint 5 专文 §9）。"""

    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1)
    decision_id: str = Field(min_length=1)
    run_id: str | None = None
    policy_id: str = Field(min_length=1)
    policy_version: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    status: str
    planned_at_step: int = Field(ge=0)
    effective_from_step: int = Field(ge=0)
    duration_steps: int = Field(ge=1)
    ended_at_step: int = Field(ge=0)
    applied_at_step: int | None = None
    expired_at_step: int | None = None
    before_environment_hash: str | None = None
    after_environment_hash: str | None = None
    changed_fields: list[str] = Field(default_factory=list)
    parameters: dict[str, Any] = Field(default_factory=dict)
    result_summary: dict[str, Any] = Field(default_factory=dict)
    feedback: dict[str, float | None] = Field(default_factory=dict)
    warning_id: str | None = None
    plan: GovernancePlan | None = None
    status_history: list[StatusTransition] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    def transition(self, status: str, *, round: int, note: str = "") -> None:
        if status not in ACTION_STATUSES:
            raise ValueError(f"未知动作状态: {status}")
        self.status = status
        self.status_history.append(
            StatusTransition(round=round, status=status, note=note)
        )

    @property
    def applied(self) -> bool:
        return self.applied_at_step is not None


class GovernanceActionLog(BaseModel):
    """append-only 动作日志：状态以追加迁移记录的方式演进。"""

    model_config = ConfigDict(extra="forbid")

    records: list[ActionExecutionRecord] = Field(default_factory=list)

    def append(self, record: ActionExecutionRecord) -> None:
        if any(item.action_id == record.action_id for item in self.records):
            raise ValueError(f"action_id 重复: {record.action_id}")
        self.records.append(record)

    def get(self, action_id: str) -> ActionExecutionRecord:
        for record in self.records:
            if record.action_id == action_id:
                return record
        raise KeyError(f"没有治理动作 {action_id}")

    def applied_ids(self) -> set[str]:
        return {record.action_id for record in self.records if record.applied}

    def scheduled_at(self, round: int) -> list[ActionExecutionRecord]:
        return [
            record
            for record in self.records
            if record.status == "scheduled" and record.effective_from_step == round
        ]

    def active_at(self, round: int) -> list[ActionExecutionRecord]:
        return [
            record
            for record in self.records
            if record.applied
            and record.expired_at_step is None
            and record.effective_from_step <= round <= record.ended_at_step
        ]

    def expirable_at(self, round: int) -> list[ActionExecutionRecord]:
        return [
            record
            for record in self.records
            if record.applied
            and record.expired_at_step is None
            and record.ended_at_step < round
        ]

    def by_round(self, round: int) -> list[ActionExecutionRecord]:
        return [
            record
            for record in self.records
            if record.planned_at_step == round or record.applied_at_step == round
        ]

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "GovernanceActionLog":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


__all__ = [
    "ACTION_STATUSES",
    "GovernancePlan",
    "StatusTransition",
    "ActionExecutionRecord",
    "GovernanceActionLog",
]
