"""跨程序交换协议的信封对象：Action Envelope / Event Envelope。

信封不携带仿真引擎私有 API，也不假设消费者是 ODIN-Sim。任何外部策略、采集器、
分析器都可以按同一形状提交动作或事件。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..provenance.models import Provenance
from ..schemas.base import VersionedRecord, as_record
from ..utilities.hashing import content_hash
from ..utilities.time import utc_now_iso

__all__ = ["ActionEnvelope", "EventEnvelope", "envelope_id"]


def envelope_id(prefix: str, **parts: Any) -> str:
    """由信封内容生成稳定 ID（相同内容 -> 相同 ID，便于去重与回放）。"""
    return f"{prefix}-{content_hash(parts)}"


@dataclass
class ActionEnvelope(VersionedRecord):
    """外部策略提交的候选动作。

    **动作只是候选**：是否生效、如何生效由模型/运行器决定，信封本身绝不回写状态。
    """

    action_id: str
    run_id: str
    step: int
    actor: str
    kind: str
    target_id: str = ""
    payload: dict[str, Any] = field(default_factory=dict)
    budget_cost: float = 0.0
    issued_at: str = field(default_factory=utc_now_iso)
    correlation_id: str | None = None
    provenance: Provenance | None = None

    FIELD_DECODERS = {"provenance": as_record(Provenance)}

    def __post_init__(self) -> None:
        if float(self.budget_cost) < 0:
            raise ValueError("ActionEnvelope.budget_cost 不能为负")
        if not self.kind:
            raise ValueError("ActionEnvelope.kind 不能为空")

    def within_budget(self, remaining: float) -> bool:
        return float(self.budget_cost) <= float(remaining) + 1e-12

    def payload_hash(self) -> str:
        return content_hash({"kind": self.kind, "target_id": self.target_id,
                             "payload": self.payload})


@dataclass
class EventEnvelope(VersionedRecord):
    """通用事件信封：把不同来源的事件统一成可排序、可关联的记录。"""

    event_id: str
    event_type: str
    step: int = 0
    source: str = ""
    correlation_id: str | None = None
    timestamp: str | int | float | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def wrap(cls, event_type: str, payload: Mapping[str, Any], **kwargs: Any) -> EventEnvelope:
        event_id = kwargs.pop("event_id", None) or envelope_id(
            "evt", event_type=event_type, payload=dict(payload),
            step=kwargs.get("step", 0), source=kwargs.get("source", ""),
        )
        return cls(event_id=event_id, event_type=event_type,
                   payload=dict(payload), **kwargs)
