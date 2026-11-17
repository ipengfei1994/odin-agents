"""M07：把 M04 / M06 提供的网络表达转换为影响可接触矩阵。

follow 边的语义与 M06 一致：``source_id`` 是关注者（viewer），
``target_id`` 是被关注者（意见来源）。因此 ``adjacency[i, j] > 0``
表示 Agent i 本轮可以接触 Agent j 的意见；自环由具体模型决定，
不在此处隐式加入。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

import numpy as np

from odin_social.contracts import EdgeType, NetworkEdge
from odin_social.network import NetworkSnapshot

from .base import OpinionValidationError


def _edge_pairs(network: Any) -> list[tuple[str, str, float]]:
    if isinstance(network, NetworkSnapshot):
        edges: Iterable[NetworkEdge] = network.edges
    elif isinstance(network, (list, tuple)) and (
        not network or isinstance(network[0], NetworkEdge)
    ):
        edges = network
    else:
        raise OpinionValidationError(
            f"不支持的网络类型: {type(network).__name__}；"
            "支持 NetworkSnapshot / NetworkEdge 列表 / N x N 矩阵 / networkx 图"
        )

    pairs: list[tuple[str, str, float]] = []
    for edge in edges:
        if edge.edge_type != EdgeType.FOLLOW or not edge.active:
            continue
        pairs.append((edge.source_id, edge.target_id, float(edge.weight)))
    return pairs


def resolve_adjacency(
    network: Any,
    agent_ids: Sequence[str],
    *,
    default_complete: bool = True,
) -> np.ndarray:
    """返回 N x N 可接触权重矩阵。

    - ``None``：无网络约束（默认所有人可接触），常用于纯数学模型单测；
    - ``N x N`` 数组：直接使用（复制后返回）；
    - ``NetworkSnapshot`` / ``NetworkEdge`` 列表：按 follow 边语义构造；
    - ``networkx`` 图：节点为 agent_id 或 0..N-1 的整数下标。
    """
    n = len(agent_ids)
    index = {agent_id: position for position, agent_id in enumerate(agent_ids)}
    adjacency = np.zeros((n, n), dtype=float)

    if network is None:
        if default_complete:
            adjacency[:] = 1.0
            np.fill_diagonal(adjacency, 0.0)
        return adjacency

    if isinstance(network, np.ndarray):
        matrix = np.asarray(network, dtype=float).copy()
        if matrix.shape != (n, n):
            raise OpinionValidationError(f"影响矩阵形状 {matrix.shape} 应为 {(n, n)}")
        if not np.all(np.isfinite(matrix)) or np.any(matrix < 0):
            raise OpinionValidationError("影响矩阵必须为非负有限数")
        np.fill_diagonal(matrix, 0.0)
        return matrix

    if hasattr(network, "edges") and not isinstance(network, (NetworkSnapshot, list, tuple)):
        try:
            raw_edges = list(network.edges(data=True))
        except TypeError as exc:  # pragma: no cover - networkx 接口保护
            raise OpinionValidationError("无法读取 networkx 图的边") from exc
        for source, target, data in raw_edges:
            source_id = agent_ids[source] if isinstance(source, (int, np.integer)) else str(source)
            target_id = agent_ids[target] if isinstance(target, (int, np.integer)) else str(target)
            if source_id not in index or target_id not in index:
                raise OpinionValidationError("网络边引用了不在 agent_ids 中的节点")
            adjacency[index[source_id], index[target_id]] += float(data.get("weight", 1.0))
        return adjacency

    for source_id, target_id, weight in _edge_pairs(network):
        if source_id not in index or target_id not in index:
            raise OpinionValidationError(
                f"follow 边 ({source_id}, {target_id}) 引用了不在 agent_ids 中的节点"
            )
        adjacency[index[source_id], index[target_id]] += weight
    return adjacency


__all__ = ["resolve_adjacency"]
