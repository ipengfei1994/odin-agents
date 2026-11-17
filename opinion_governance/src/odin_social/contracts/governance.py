"""治理策略与训练样本契约。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .base import ODINBaseModel
from .enums import GovernanceActionType


class TargetScope(BaseModel):
    """治理动作的作用范围。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    scope_type: str = Field(min_length=1, description="all / community / agent_list 等")
    agent_ids: list[str] = Field(default_factory=list)
    community_ids: list[str] = Field(default_factory=list)


class InterventionPlan(ODINBaseModel):
    """治理动作计划。

    与普通社交行动（PlatformAction）使用不同的对象与动作枚举，
    保证治理动作不传给普通 Agent Runtime。
    """

    plan_id: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    action_type: GovernanceActionType
    target_scope: TargetScope
    parameters: dict[str, Any] = Field(default_factory=dict)
    start_round: int = Field(ge=0)
    end_round: int | None = None

    @model_validator(mode="after")
    def check_rounds(self) -> "InterventionPlan":
        if self.end_round is not None and self.end_round < self.start_round:
            raise ValueError("end_round 不能小于 start_round")
        return self


class GovernanceTransition(ODINBaseModel):
    """治理训练样本：Observation-Action-NextObservation-Feedback。

    四个部分都必须存在且非空；反馈不得伪造（实施文档 0.2 节）。
    """

    decision_id: str = Field(min_length=1)
    observation: dict[str, Any] = Field(min_length=1)
    action: dict[str, Any] = Field(min_length=1)
    next_observation: dict[str, Any] = Field(min_length=1)
    feedback: dict[str, Any] = Field(min_length=1)

    @model_validator(mode="after")
    def check_feedback(self) -> "GovernanceTransition":
        if not any(value is not None for value in self.feedback.values()):
            raise ValueError("feedback 不得为空或全为 None；不得伪造缺失反馈")
        return self
