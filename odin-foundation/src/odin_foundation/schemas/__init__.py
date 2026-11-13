"""稳定数据对象与 Schema 版本（F0 稳定数据契约）。

所有顶层记录都带 ``schema_version``；主版本不兼容时读取会抛
:class:`~odin_foundation.utilities.errors.SchemaVersionError`。
"""
from .base import (
    SCHEMA_MAJOR,
    SCHEMA_VERSION,
    Serializable,
    ValueObject,
    VersionedRecord,
    decode_record,
    decode_records,
    encode_value,
)
from .entities import (
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionDimension,
    OpinionSpace,
    OpinionState,
    RoleCard,
)
from .events import ExposureEvent, InteractionEvent, Snapshot
from .run import RunManifest

__all__ = [
    "SCHEMA_MAJOR",
    "SCHEMA_VERSION",
    "AgentRecord",
    "ClaimRecord",
    "ContentRecord",
    "ExposureEvent",
    "InteractionEvent",
    "IssueRecord",
    "NetworkEdge",
    "OpinionDimension",
    "OpinionSpace",
    "OpinionState",
    "RoleCard",
    "RunManifest",
    "Serializable",
    "Snapshot",
    "ValueObject",
    "VersionedRecord",
    "decode_record",
    "decode_records",
    "encode_value",
]
