"""通用实体记录：Agent / Role / OpinionSpace / OpinionState / Issue / Claim / Edge / Content。

这里只描述「研究对象长什么样」，不预设维度数量、锚点语义、立场方向、
更新方程或平台字段。具体语义由研究配置或 Expand 插件声明。
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..provenance.models import Provenance, missing_mask
from .base import (
    VersionedRecord,
    as_float_tuple,
    as_record,
    as_record_list,
)

__all__ = [
    "AgentRecord",
    "ClaimRecord",
    "ContentRecord",
    "IssueRecord",
    "NetworkEdge",
    "OpinionDimension",
    "OpinionSpace",
    "OpinionState",
    "RoleCard",
]


@dataclass
class AgentRecord(VersionedRecord):
    """Agent 的静态标识与外部引用；行为语义放在 ``RoleCard`` / ``attributes``。"""

    agent_id: str
    role_id: str | None = None
    label: str | None = None
    external_ref: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    provenance: Provenance | None = None

    FIELD_DECODERS = {"provenance": as_record(Provenance)}


@dataclass
class RoleCard(VersionedRecord):
    """角色/行为配置容器，不预设人格语义。"""

    role_id: str
    name: str = ""
    behavior: dict[str, Any] = field(default_factory=dict)
    weight: float = 1.0
    description: str | None = None


@dataclass
class OpinionDimension(VersionedRecord):
    """一个意见维度：ID、值域、可选正负锚点与权重。"""

    dim_id: str
    name: str = ""
    lower: float = 0.0
    upper: float = 1.0
    negative_anchor: str | None = None
    positive_anchor: str | None = None
    weight: float = 1.0

    def __post_init__(self) -> None:
        if float(self.upper) <= float(self.lower):
            raise ValueError(f"维度 {self.dim_id}: upper 必须大于 lower")
        if float(self.weight) < 0:
            raise ValueError(f"维度 {self.dim_id}: weight 不能为负")

    def contains(self, value: float) -> bool:
        return float(self.lower) <= float(value) <= float(self.upper)


@dataclass
class OpinionSpace(VersionedRecord):
    """意见空间：维度定义集合 + 版本。维度数量完全由数据/配置决定。"""

    space_id: str
    dimensions: tuple[OpinionDimension, ...] = ()
    space_version: str = "1.0.0"
    description: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    FIELD_DECODERS = {"dimensions": as_record_list(OpinionDimension)}

    def __post_init__(self) -> None:
        object.__setattr__(self, "dimensions", tuple(self.dimensions))
        ids = [dim.dim_id for dim in self.dimensions]
        if len(set(ids)) != len(ids):
            raise ValueError(f"意见空间 {self.space_id} 存在重复维度 ID：{ids}")

    @property
    def n_dims(self) -> int:
        return len(self.dimensions)

    @property
    def dim_ids(self) -> tuple[str, ...]:
        return tuple(dim.dim_id for dim in self.dimensions)

    @property
    def bounds(self) -> tuple[tuple[float, float], ...]:
        return tuple((float(d.lower), float(d.upper)) for d in self.dimensions)

    @property
    def weights(self) -> tuple[float, ...]:
        return tuple(float(d.weight) for d in self.dimensions)

    def clip_vector(self, values: Sequence[float | None]) -> tuple[float | None, ...]:
        """裁剪到值域；``None`` 保持缺失，不补 0。"""
        out: list[float | None] = []
        for value, dim in zip(values, self.dimensions):
            if value is None:
                out.append(None)
            else:
                out.append(min(max(float(value), float(dim.lower)), float(dim.upper)))
        return tuple(out)

    def validate_vector(self, values: Sequence[float | None], *, where: str = "vector") -> None:
        if len(values) != self.n_dims:
            raise ValueError(
                f"{where} 维度不匹配：期望 {self.n_dims}，实际 {len(values)}"
            )
        for index, (value, dim) in enumerate(zip(values, self.dimensions)):
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{where}[{index}] 必须是数值或 None，实际 {value!r}")
            if not dim.contains(float(value)):
                raise ValueError(
                    f"{where}[{index}]={value} 超出维度 {dim.dim_id} 的值域 "
                    f"[{dim.lower}, {dim.upper}]"
                )


@dataclass
class OpinionState(VersionedRecord):
    """某 Agent 在某 OpinionSpace、某时刻的动态意见值。"""

    agent_id: str
    space_id: str
    step: int = 0
    values: tuple[float | None, ...] = ()
    missing_mask: tuple[bool, ...] = ()
    confidence: float | None = None
    provenance: Provenance | None = None

    FIELD_DECODERS = {
        "values": as_float_tuple,
        "missing_mask": lambda v: tuple(bool(x) for x in v) if v is not None else (),
        "provenance": as_record(Provenance),
    }

    def __post_init__(self) -> None:
        self.values = tuple(self.values)
        expected = missing_mask(self.values)
        if not self.missing_mask:
            self.missing_mask = expected
        else:
            self.missing_mask = tuple(bool(x) for x in self.missing_mask)
        if len(self.missing_mask) != len(self.values):
            raise ValueError("OpinionState.missing_mask 长度必须与 values 一致")
        if self.confidence is not None and not 0.0 <= float(self.confidence) <= 1.0:
            raise ValueError("OpinionState.confidence 必须在 [0, 1]")

    @property
    def is_complete(self) -> bool:
        return not any(self.missing_mask)


@dataclass
class IssueRecord(VersionedRecord):
    """议题：只是一组主张的容器，不预设立场。"""

    issue_id: str
    title: str = ""
    space_id: str | None = None
    description: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClaimRecord(VersionedRecord):
    """具体主张；``stance`` 是在某个 OpinionSpace 下的投影结果（可缺失）。"""

    claim_id: str
    issue_id: str
    text: str = ""
    space_id: str | None = None
    stance: tuple[float | None, ...] = ()
    confidence: float | None = None
    provenance: Provenance | None = None

    FIELD_DECODERS = {
        "stance": as_float_tuple,
        "provenance": as_record(Provenance),
    }


@dataclass
class NetworkEdge(VersionedRecord):
    """关系边：类型、方向、权重与生效步区间。"""

    src_id: str
    dst_id: str
    edge_type: str = "social"
    directed: bool = False
    weight: float = 1.0
    valid_from: int | None = None
    valid_to: int | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    def active_at(self, step: int) -> bool:
        after_start = self.valid_from is None or step >= int(self.valid_from)
        before_end = self.valid_to is None or step <= int(self.valid_to)
        return after_start and before_end


@dataclass
class ContentRecord(VersionedRecord):
    """帖子、评论或其他内容；``stance`` 是可选的投影结果，不是必填观测量。"""

    content_id: str
    author_id: str
    issue_id: str
    claim_id: str | None = None
    text: str = ""
    created_at: str | int | float | None = None
    stance: tuple[float | None, ...] = ()
    space_id: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    provenance: Provenance | None = None

    FIELD_DECODERS = {
        "stance": as_float_tuple,
        "provenance": as_record(Provenance),
    }
