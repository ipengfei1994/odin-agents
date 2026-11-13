"""ODIN Foundation：独立、跨课题、跨引擎复用的通用数据与工具底座。

依赖规则（架构 v0.2）：
    Foundation 不导入 ``odin_sim`` / ``odin_expand``，不携带研究数据、
    不预设立场语义、不写死任何领域阈值。Expand 通过包依赖使用 Foundation。
"""
from __future__ import annotations

from .contracts import ActionEnvelope, CanonicalBundle, EventEnvelope
from .provenance import AuditTrail, MissingReason, Provenance
from .random import SeedStream, derive_seed
from .schemas import (
    SCHEMA_VERSION,
    AgentRecord,
    ContentRecord,
    NetworkEdge,
    OpinionSpace,
    OpinionState,
    RunManifest,
)
from .validation import ValidationReport, dataset_quality_report, validate_bundle

__version__ = "0.1.0"
SCHEMA_MAJOR = SCHEMA_VERSION.split(".", 1)[0]

__all__ = [
    "SCHEMA_MAJOR",
    "SCHEMA_VERSION",
    "ActionEnvelope",
    "AgentRecord",
    "AuditTrail",
    "CanonicalBundle",
    "ContentRecord",
    "EventEnvelope",
    "MissingReason",
    "NetworkEdge",
    "OpinionSpace",
    "OpinionState",
    "Provenance",
    "RunManifest",
    "SeedStream",
    "ValidationReport",
    "__version__",
    "dataset_quality_report",
    "derive_seed",
    "validate_bundle",
]
