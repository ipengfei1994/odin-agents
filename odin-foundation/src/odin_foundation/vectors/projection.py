"""投影器接口与投影结果容器。

Foundation **只提供接口**：具体立场投影模型、阈值、人审标注口径由研究配置或
Expand 插件实现。缺省投影器返回「全部缺失」，绝不把未知立场编造成 0。
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from ..provenance.models import (
    Confidence,
    MissingReason,
    MissingValue,
    Provenance,
    Uncertainty,
    missing_mask,
)
from ..schemas.base import ValueObject, as_record
from .space import as_float_vector

__all__ = ["CallableProjector", "NullProjector", "ProjectionResult", "Projector"]


@dataclass
class ProjectionResult(ValueObject):
    values: tuple[float | None, ...]
    method: str
    confidence: Confidence | None = None
    uncertainty: Uncertainty | None = None
    missing: tuple[MissingValue, ...] = ()
    provenance: Provenance | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    FIELD_DECODERS = {
        "values": as_float_vector,
        "confidence": lambda v: Confidence.from_dict(v) if isinstance(v, dict) else v,
        "uncertainty": lambda v: Uncertainty.from_dict(v) if isinstance(v, dict) else v,
        "missing": lambda v: tuple(
            MissingValue.from_dict(item) if isinstance(item, dict) else item for item in v
        ),
        "provenance": as_record(Provenance),
    }

    @property
    def missing_mask(self) -> tuple[bool, ...]:
        return missing_mask(self.values)

    @property
    def is_complete(self) -> bool:
        return not any(self.missing_mask)

    @classmethod
    def all_missing(
        cls,
        n_dims: int,
        *,
        method: str = "null-projector",
        reason: MissingReason = MissingReason.NOT_OBSERVED,
    ) -> ProjectionResult:
        return cls(
            values=(None,) * n_dims,
            method=method,
            confidence=Confidence(value=0.0, method="no_evidence"),
            missing=tuple(
                MissingValue(field=f"values[{i}]", reason=reason) for i in range(n_dims)
            ),
        )


@runtime_checkable
class Projector(Protocol):
    """把一条内容/记录投影到某个 OpinionSpace。"""

    name: str

    def project(
        self,
        record: Any,
        space: Any,
    ) -> ProjectionResult:
        ...


class NullProjector:
    """保守占位实现：任何输入都返回缺失，供尚未接入投影模型时使用。"""

    name = "null-projector-v1"

    def project(self, record: Any, space: Any) -> ProjectionResult:
        n_dims = int(getattr(space, "n_dims", 0))
        return ProjectionResult.all_missing(n_dims, method=self.name)


class CallableProjector:
    """把外部函数适配成 Projector；函数需返回向量或 :class:`ProjectionResult`。"""

    name = "callable-projector-v1"

    def __init__(
        self,
        fn: Callable[[Any, Any], Sequence[float | None] | ProjectionResult],
        *,
        name: str | None = None,
        space_validator: Callable[[Sequence[float | None]], None] | None = None,
    ) -> None:
        self._fn = fn
        if name:
            self.name = name
        self._validator = space_validator

    def project(self, record: Any, space: Any) -> ProjectionResult:
        raw = self._fn(record, space)
        result = raw if isinstance(raw, ProjectionResult) else ProjectionResult(
            values=as_float_vector(raw), method=self.name
        )
        if self._validator is not None:
            self._validator(result.values)
        elif hasattr(space, "validate_vector"):
            space.validate_vector(result.values, where=f"Projector({self.name})")
        return result
