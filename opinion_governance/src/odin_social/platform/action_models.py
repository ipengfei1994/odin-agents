"""M05：平台执行结果模型。

Agent 原始动作（:class:`PlatformAction`）与平台实际执行结果
（:class:`PlatformEvent`）是两个独立对象：事件通过 ``source_action_id``
引用原始动作，原始动作由事件日志单独保存。
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import ActionType, ODINBaseModel, PlatformAction
from odin_social.network import NetworkEvent

from .content_models import ContentRecord


class EventStatus(str, Enum):
    """平台动作执行状态。"""

    EXECUTED = "executed"
    REJECTED = "rejected"


class PlatformEvent(ODINBaseModel):
    """平台对一次普通社交动作的实际执行结果。"""

    event_id: str = Field(min_length=1)
    source_action_id: str = Field(min_length=1)
    actor_id: str = Field(min_length=1)
    action_type: ActionType
    status: EventStatus
    target_id: str | None = None
    content_id: str | None = None
    created_content_id: str | None = None
    follow_event: NetworkEvent | None = None
    reason: str | None = None


class ActionExecution(BaseModel):
    """一次动作的执行回执：原始动作 + 平台事件 + 新增内容（如有）。"""

    model_config = ConfigDict(extra="forbid")

    action: PlatformAction
    event: PlatformEvent
    content: ContentRecord | None = None


__all__ = ["EventStatus", "PlatformEvent", "ActionExecution"]
