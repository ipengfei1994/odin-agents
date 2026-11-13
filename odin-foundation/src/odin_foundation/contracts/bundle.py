"""Canonical Bundle：跨数据源、跨引擎的统一数据交换单元。

虚拟生成数据、真实平台数据、外部工具导出的数据，都先转成同一个 Bundle，
再由 Expand 适配成具体引擎的请求。Bundle 只持有 Foundation 的通用记录，
不引用 ``odin_sim`` 或 ``odin_expand``。
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from ..schemas.base import VersionedRecord, as_record, as_record_list
from ..schemas.entities import (
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionSpace,
    OpinionState,
    RoleCard,
)
from ..schemas.events import ExposureEvent, InteractionEvent, Snapshot
from ..schemas.run import RunManifest
from .envelope import ActionEnvelope

__all__ = ["BUNDLE_ENTITIES", "CanonicalBundle"]

BUNDLE_ENTITIES: tuple[str, ...] = (
    "spaces", "agents", "roles", "opinions", "issues", "claims", "edges",
    "contents", "exposures", "interactions", "snapshots", "actions",
)


@dataclass
class CanonicalBundle(VersionedRecord):
    bundle_id: str
    manifest: RunManifest | None = None
    spaces: tuple[OpinionSpace, ...] = ()
    agents: tuple[AgentRecord, ...] = ()
    roles: tuple[RoleCard, ...] = ()
    opinions: tuple[OpinionState, ...] = ()
    issues: tuple[IssueRecord, ...] = ()
    claims: tuple[ClaimRecord, ...] = ()
    edges: tuple[NetworkEdge, ...] = ()
    contents: tuple[ContentRecord, ...] = ()
    exposures: tuple[ExposureEvent, ...] = ()
    interactions: tuple[InteractionEvent, ...] = ()
    snapshots: tuple[Snapshot, ...] = ()
    actions: tuple[ActionEnvelope, ...] = ()

    FIELD_DECODERS = {
        "manifest": as_record(RunManifest),
        "spaces": as_record_list(OpinionSpace),
        "agents": as_record_list(AgentRecord),
        "roles": as_record_list(RoleCard),
        "opinions": as_record_list(OpinionState),
        "issues": as_record_list(IssueRecord),
        "claims": as_record_list(ClaimRecord),
        "edges": as_record_list(NetworkEdge),
        "contents": as_record_list(ContentRecord),
        "exposures": as_record_list(ExposureEvent),
        "interactions": as_record_list(InteractionEvent),
        "snapshots": as_record_list(Snapshot),
        "actions": as_record_list(ActionEnvelope),
    }

    @classmethod
    def empty(cls, bundle_id: str, *, manifest: RunManifest | None = None) -> CanonicalBundle:
        return cls(bundle_id=bundle_id, manifest=manifest)

    def entities(self, name: str) -> tuple[Any, ...]:
        if name not in BUNDLE_ENTITIES:
            raise KeyError(f"未知实体集合：{name}；可用：{BUNDLE_ENTITIES}")
        return tuple(getattr(self, name))

    def iter_entities(self) -> Iterator[tuple[str, Any]]:
        for name in BUNDLE_ENTITIES:
            for record in getattr(self, name):
                yield name, record

    def entity_counts(self) -> dict[str, int]:
        return {name: len(getattr(self, name)) for name in BUNDLE_ENTITIES}

    def get_space(self, space_id: str) -> OpinionSpace | None:
        return next((s for s in self.spaces if s.space_id == space_id), None)

    def get_agent(self, agent_id: str) -> AgentRecord | None:
        return next((a for a in self.agents if a.agent_id == agent_id), None)

    def validate(self) -> Any:
        """返回 ``ValidationReport``；局部导入避免 validation ↔ schemas 循环。"""
        from ..validation.rules import validate_bundle

        return validate_bundle(self)

    def to_dict(self) -> dict[str, Any]:
        payload = super().to_dict()
        payload["entity_counts"] = self.entity_counts()
        return payload

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CanonicalBundle:
        # entity_counts 是派生信息，读入时剔除，避免被当作未知字段。
        cleaned = {k: v for k, v in data.items() if k != "entity_counts"}
        return super().from_dict(cleaned)
