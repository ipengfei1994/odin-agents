"""溯源、缺失值与变换记录的值对象。

缺失值必须带原因（``MissingReason``），不能靠「填 0」表达。Foundation 只提供
容器与掩码工具，具体缺失策略由研究配置或 Expand 插件声明。
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..schemas.base import ValueObject, as_record_list, as_string_tuple

__all__ = [
    "Confidence",
    "MissingReason",
    "MissingValue",
    "Provenance",
    "TransformRecord",
    "Uncertainty",
    "apply_missing_reason",
    "missing_mask",
]


class MissingReason(str, Enum):
    NOT_OBSERVED = "not_observed"
    NOT_APPLICABLE = "not_applicable"
    WITHHELD = "withheld"
    PARSE_FAILED = "parse_failed"
    LOW_CONFIDENCE = "low_confidence"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class MissingValue(ValueObject):
    field: str
    reason: MissingReason = MissingReason.UNKNOWN
    detail: str | None = None

    FIELD_DECODERS = {"reason": lambda v: MissingReason(v)}


@dataclass(frozen=True)
class Confidence(ValueObject):
    """置信度：只记录数值与依据，不解释业务语义。"""

    value: float
    method: str = "unspecified"
    evidence_count: int | None = None

    def __post_init__(self) -> None:
        if not 0.0 <= float(self.value) <= 1.0:
            raise ValueError("Confidence.value 必须在 [0, 1]")


@dataclass(frozen=True)
class Uncertainty(ValueObject):
    """不确定性区间/标准差；``None`` 表示未知而非「没有不确定性」。"""

    std: float | None = None
    lower: float | None = None
    upper: float | None = None
    level: float | None = None


@dataclass(frozen=True)
class TransformRecord(ValueObject):
    """一次变换的 lineage 条目。"""

    name: str
    version: str
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    params_hash: str | None = None
    timestamp: str | None = None

    FIELD_DECODERS = {
        "inputs": as_string_tuple,
        "outputs": as_string_tuple,
    }


@dataclass(frozen=True)
class Provenance(ValueObject):
    """数据来源、变换链、缺失说明与置信度。"""

    source: str | None = None
    source_ref: str | None = None
    transform_version: str | None = None
    transform_chain: tuple[str, ...] = ()
    collected_at: str | None = None
    confidence: Confidence | None = None
    missing: tuple[MissingValue, ...] = ()
    attributes: dict[str, Any] = field(default_factory=dict)

    FIELD_DECODERS = {
        "transform_chain": as_string_tuple,
        "confidence": lambda v: (
            Confidence.from_dict(v) if isinstance(v, dict) else v
        ),
        "missing": as_record_list(MissingValue),
    }

    def with_transform(self, record: TransformRecord) -> Provenance:
        label = f"{record.name}@{record.version}"
        return Provenance(
            source=self.source,
            source_ref=self.source_ref,
            transform_version=record.version,
            transform_chain=(*self.transform_chain, label),
            collected_at=self.collected_at,
            confidence=self.confidence,
            missing=self.missing,
            attributes=dict(self.attributes),
        )


def missing_mask(values: Sequence[Any]) -> tuple[bool, ...]:
    """``True`` 表示该位置缺失。"""
    return tuple(value is None for value in values)


def apply_missing_reason(
    values: Sequence[Any],
    *,
    field_name: str,
    reason: MissingReason = MissingReason.NOT_OBSERVED,
) -> tuple[MissingValue, ...]:
    """为向量中的缺失位置生成带原因的掩码说明。"""
    return tuple(
        MissingValue(field=f"{field_name}[{index}]", reason=reason)
        for index, value in enumerate(values)
        if value is None
    )
