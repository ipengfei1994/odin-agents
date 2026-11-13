"""事件与快照记录：曝光、互动、状态快照。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .base import VersionedRecord, as_record_list, as_string_tuple
from .entities import OpinionState

__all__ = ["ExposureEvent", "InteractionEvent", "Snapshot"]


@dataclass
class ExposureEvent(VersionedRecord):
    """一次实际曝光（不是「可能被看到」）。"""

    event_id: str
    agent_id: str
    content_id: str
    step: int = 0
    rank: int | None = None
    score: float | None = None
    channel: str | None = None
    timestamp: str | int | float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class InteractionEvent(VersionedRecord):
    """点赞、评论、转发、沉默等互动；``action`` 语义由使用方定义。"""

    event_id: str
    agent_id: str
    step: int
    action: str
    content_id: str | None = None
    target_agent_id: str | None = None
    weight: float | None = None
    timestamp: str | int | float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Snapshot(VersionedRecord):
    """某时刻的完整状态快照，用于回放与配对实验。"""

    snapshot_id: str
    step: int
    space_id: str
    states: tuple[OpinionState, ...] = ()
    timestamp: str | int | float | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    action_ids: tuple[str, ...] = ()

    FIELD_DECODERS = {
        "states": as_record_list(OpinionState),
        "action_ids": as_string_tuple,
    }
