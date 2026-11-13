"""审计链：追加式事件记录 + 哈希链完整性校验。

治理动作、预警触发、数据变换都需要可审计记录。哈希链保证「事后插入/删除」会
被 :meth:`AuditTrail.verify` 发现，但不会阻止正常追加。
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..schemas.base import ValueObject, encode_value
from ..utilities.hashing import canonical_json, sha256_text
from ..utilities.time import utc_now_iso
from .models import Provenance, TransformRecord

__all__ = ["AuditEvent", "AuditTrail", "record_action", "record_transform"]


@dataclass(frozen=True)
class AuditEvent(ValueObject):
    seq: int
    event: str
    actor: str = ""
    step: int | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: str = ""
    prev_hash: str = ""
    hash: str = ""


_GENESIS = "0" * 64


def _event_hash(seq: int, event: str, actor: str, step: int | None,
                payload: Mapping[str, Any], timestamp: str, prev_hash: str) -> str:
    return sha256_text(canonical_json({
        "seq": seq,
        "event": event,
        "actor": actor,
        "step": step,
        "payload": encode_value(dict(payload)),
        "timestamp": timestamp,
        "prev_hash": prev_hash,
    }))


class AuditTrail:
    """一次运行/一条数据管道的动作审计链。"""

    def __init__(self, trail_id: str, *, events: Iterable[AuditEvent] = ()) -> None:
        self.trail_id = trail_id
        self._events: list[AuditEvent] = list(events)

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return tuple(self._events)

    def __len__(self) -> int:
        return len(self._events)

    def append(
        self,
        event: str,
        *,
        actor: str = "",
        step: int | None = None,
        payload: Mapping[str, Any] | None = None,
        timestamp: str | None = None,
    ) -> AuditEvent:
        if not event:
            raise ValueError("审计事件名不能为空")
        body = dict(payload or {})
        prev_hash = self._events[-1].hash if self._events else _GENESIS
        seq = len(self._events)
        stamp = timestamp or utc_now_iso()
        entry = AuditEvent(
            seq=seq,
            event=event,
            actor=actor,
            step=step,
            payload=body,
            timestamp=stamp,
            prev_hash=prev_hash,
            hash=_event_hash(seq, event, actor, step, body, stamp, prev_hash),
        )
        self._events.append(entry)
        return entry

    def verify(self) -> bool:
        """校验链头、序号、prev_hash 与每条记录的哈希。"""
        expected_prev = _GENESIS
        for index, entry in enumerate(self._events):
            if entry.seq != index or entry.prev_hash != expected_prev:
                return False
            recomputed = _event_hash(
                entry.seq, entry.event, entry.actor, entry.step,
                entry.payload, entry.timestamp, entry.prev_hash,
            )
            if recomputed != entry.hash:
                return False
            expected_prev = entry.hash
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "trail_id": self.trail_id,
            "events": [entry.to_dict() for entry in self._events],
        }

    def to_jsonl(self) -> str:
        return "".join(canonical_json(entry.to_dict()) + "\n" for entry in self._events)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AuditTrail:
        events = [AuditEvent.from_dict(item) for item in data.get("events", [])]
        trail = cls(str(data.get("trail_id", "")), events=events)
        if not trail.verify():
            raise ValueError("载入的审计链未通过完整性校验")
        return trail


def record_transform(
    trail: AuditTrail,
    provenance: Provenance,
    record: TransformRecord,
    *,
    actor: str = "pipeline",
) -> Provenance:
    """记录一次变换并返回附带新 lineage 的 Provenance。"""
    trail.append("transform", actor=actor, payload={
        "name": record.name,
        "version": record.version,
        "inputs": list(record.inputs),
        "outputs": list(record.outputs),
        "params_hash": record.params_hash,
    })
    return provenance.with_transform(record)


def record_action(
    trail: AuditTrail,
    *,
    step: int,
    actor: str,
    action: str,
    target: str,
    cost: float,
    extra: Mapping[str, Any] | None = None,
) -> AuditEvent:
    """记录一条治理/策略动作；动作只能通过模型应用，审计链不写状态。"""
    payload: dict[str, Any] = {"action": action, "target": target, "cost": float(cost)}
    payload.update(dict(extra or {}))
    return trail.append("action", actor=actor, step=step, payload=payload)


def action_summary(events: Sequence[AuditEvent]) -> dict[str, Any]:
    """把动作事件汇总成扁平计数，便于放进 RunOutput.cost / meta。"""
    actions = [event for event in events if event.event == "action"]
    by_kind: dict[str, int] = {}
    total_cost = 0.0
    for event in actions:
        kind = str(event.payload.get("action", "unknown"))
        by_kind[kind] = by_kind.get(kind, 0) + 1
        total_cost += float(event.payload.get("cost", 0.0))
    return {
        "n_actions": len(actions),
        "actions_by_kind": by_kind,
        "total_cost": total_cost,
    }
