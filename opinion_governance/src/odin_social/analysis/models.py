"""M08：指标上下文、定义与结果的数据结构。

``P_t`` 是指标向量而非单一分数；每个 ``MetricResult`` 都携带
公式版本、参数、样本量、缺失值口径与计算时间（Sprint 4 专文 §4.1）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Sequence

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import EdgeType
from odin_social.network import NetworkSnapshot


@dataclass
class MetricContext:
    """计算某一轮 P_t 所需的全部输入。"""

    round: int
    opinions: np.ndarray
    agent_ids: list[str]
    dimension_names: list[str]
    group_labels: dict[str, str] | None = None
    edges: list[tuple[str, str, float]] | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    missing_value_policy: str = "strict"
    computed_at: datetime | None = None

    def __post_init__(self) -> None:
        self.opinions = np.asarray(self.opinions, dtype=float).copy()

    @property
    def n_agents(self) -> int:
        return len(self.agent_ids)

    @property
    def n_dimensions(self) -> int:
        return len(self.dimension_names)

    @classmethod
    def from_matrix(
        cls,
        matrix: Any,
        **kwargs: Any,
    ) -> "MetricContext":
        """从 ``OpinionMatrix``（鸭子类型）构造指标上下文。"""
        round_value = kwargs.pop("round", None)
        return cls(
            round=int(matrix.round if round_value is None else round_value),
            opinions=np.asarray(matrix.values, dtype=float).copy(),
            agent_ids=list(matrix.agent_ids),
            dimension_names=list(matrix.dimension_names),
            **kwargs,
        )


class MetricDefinition(BaseModel):
    """注册表管理的指标元数据层。"""

    model_config = ConfigDict(extra="forbid")

    metric_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    version: str = Field(min_length=1, pattern=r"^\d+\.\d+\.\d+$")
    scope: str = Field(min_length=1)
    category: str = Field(min_length=1)
    input_schema: list[str] = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
    formula_ref: str = Field(min_length=1)
    direction: str = Field(min_length=1)
    valid_range: tuple[float, float] | None = None
    description: str = ""


class MetricResult(BaseModel):
    """单个指标在一轮的输出。"""

    model_config = ConfigDict(extra="forbid")

    metric_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    formula_ref: str = Field(min_length=1)
    round: int = Field(ge=0)
    values: dict[str, float] = Field(default_factory=dict)
    sample_size: int = Field(ge=0)
    missing_value_policy: str = "strict"
    parameters: dict[str, Any] = Field(default_factory=dict)
    computed_at: datetime | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    status: str = "valid"
    notes: list[str] = Field(default_factory=list)


@dataclass
class MetricValidation:
    """指标输入 / 结果校验结果；``skipped`` 表示缺少适用数据而非计算错误。"""

    ok: bool = True
    skipped: bool = False
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def fail(self, message: str) -> "MetricValidation":
        self.ok = False
        self.errors.append(message)
        return self

    def warn(self, message: str) -> "MetricValidation":
        self.warnings.append(message)
        return self

    def skip(self, message: str) -> "MetricValidation":
        self.skipped = True
        self.notes.append(message)
        return self


def edges_from_snapshot(snapshot: NetworkSnapshot) -> list[tuple[str, str, float]]:
    """把 M04 的 follow 边转换为指标层使用的 (viewer, followee, weight)。"""
    return [
        (edge.source_id, edge.target_id, float(edge.weight))
        for edge in snapshot.edges
        if edge.edge_type == EdgeType.FOLLOW and edge.active
    ]


def resolve_dimension_weights(
    n_dimensions: int,
    params: Mapping[str, Any] | None = None,
) -> np.ndarray:
    """解析并归一化逐维权重 omega_k（sum = 1）。"""
    raw = (params or {}).get("dimension_weights")
    if raw is None:
        return np.full(n_dimensions, 1.0 / n_dimensions, dtype=float)
    weights = np.asarray(raw, dtype=float)
    if weights.shape != (n_dimensions,):
        raise ValueError(f"dimension_weights 长度必须为 {n_dimensions}")
    if np.any(weights < 0) or float(weights.sum()) <= 0:
        raise ValueError("dimension_weights 必须非负且总和大于 0")
    return weights / weights.sum()


def group_array(context: MetricContext) -> np.ndarray | None:
    """按 agent_ids 稳定顺序返回群体标签数组；缺少标签返回 None。"""
    if context.group_labels is None:
        return None
    return np.asarray(
        [context.group_labels[agent_id] for agent_id in context.agent_ids], dtype=object
    )


def edge_indices(
    context: MetricContext,
) -> list[tuple[int, int, float]]:
    """把边端点 ID 映射为矩阵行索引，忽略引用未知 Agent 的边。"""
    index = {agent_id: position for position, agent_id in enumerate(context.agent_ids)}
    return [
        (index[source], index[target], weight)
        for source, target, weight in (context.edges or [])
        if source in index and target in index
    ]


def finite(values: Mapping[str, float] | Sequence[float]) -> bool:
    """判断一组数值是否全部为有限数。"""
    items = values.values() if isinstance(values, Mapping) else values
    return all(np.isfinite(float(item)) for item in items)


__all__ = [
    "MetricContext",
    "MetricDefinition",
    "MetricResult",
    "MetricValidation",
    "edges_from_snapshot",
    "resolve_dimension_weights",
    "group_array",
    "edge_indices",
    "finite",
]
