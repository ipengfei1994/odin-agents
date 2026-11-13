"""通用网络基础统计接口（与具体仿真引擎的图结构无关）。

边只需要具备 ``src_id`` / ``dst_id``，可选 ``weight``；也可直接传
``(src, dst)`` 或 ``(src, dst, weight)`` 元组。Foundation 不依赖 networkx，
也不复制任何引擎私有 API。
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .stats import mean

__all__ = [
    "clustering_coefficient",
    "connected_components",
    "degree_sequence",
    "degree_stats",
    "density",
    "graph_summary",
    "normalize_edges",
]


def normalize_edges(edges: Iterable[Any]) -> list[tuple[str, str, float]]:
    out: list[tuple[str, str, float]] = []
    for edge in edges:
        if isinstance(edge, (tuple, list)) and len(edge) >= 2:
            src, dst = str(edge[0]), str(edge[1])
            weight = float(edge[2]) if len(edge) >= 3 else 1.0
        elif isinstance(edge, Mapping):
            src, dst = str(edge["src_id"]), str(edge["dst_id"])
            weight = float(edge.get("weight", 1.0))
        else:
            src = str(edge.src_id)
            dst = str(edge.dst_id)
            weight = float(getattr(edge, "weight", 1.0))
        out.append((src, dst, weight))
    return out


def degree_sequence(edges: Iterable[Any], *, directed: bool = False) -> dict[str, float]:
    degrees: dict[str, float] = {}
    for src, dst, weight in normalize_edges(edges):
        degrees.setdefault(src, 0.0)
        degrees.setdefault(dst, 0.0)
        degrees[src] += weight
        if not directed:
            degrees[dst] += weight
    return degrees


def degree_stats(edges: Iterable[Any], *, directed: bool = False) -> dict[str, float | None]:
    degrees = list(degree_sequence(edges, directed=directed).values())
    return {
        "n_nodes": len(degrees),
        "mean_degree": mean(degrees),
        "max_degree": max(degrees) if degrees else None,
        "min_degree": min(degrees) if degrees else None,
    }


def density(edges: Iterable[Any], n_nodes: int, *, directed: bool = False) -> float:
    if n_nodes <= 1:
        return 0.0
    unique = {(src, dst) for src, dst, _ in normalize_edges(edges)}
    possible = n_nodes * (n_nodes - 1) / (1 if directed else 2)
    return len(unique) / possible


def connected_components(nodes: Sequence[str], edges: Iterable[Any]) -> list[list[str]]:
    parent = {node: node for node in nodes}

    def find(node: str) -> str:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for src, dst, _ in normalize_edges(edges):
        if src not in parent or dst not in parent:
            continue
        ra, rb = find(src), find(dst)
        if ra != rb:
            parent[rb] = ra

    groups: dict[str, list[str]] = {}
    for node in nodes:
        groups.setdefault(find(node), []).append(node)
    return sorted((sorted(group) for group in groups.values()), key=lambda g: (-len(g), g))


def clustering_coefficient(node: str, edges: Iterable[Any]) -> float:
    """局部聚类系数；邻居数 < 2 时返回 0.0（定义上的空图情形）。"""
    normalized = normalize_edges(edges)
    neighbors = {dst for src, dst, _ in normalized if src == node}
    neighbors |= {src for src, dst, _ in normalized if dst == node}
    neighbors.discard(node)
    if len(neighbors) < 2:
        return 0.0
    links = sum(
        1 for src, dst, _ in normalized
        if src in neighbors and dst in neighbors and src != dst
    )
    return links / (len(neighbors) * (len(neighbors) - 1))


def graph_summary(
    nodes: Sequence[str], edges: Iterable[Any], *, directed: bool = False
) -> dict[str, Any]:
    normalized = normalize_edges(edges)
    components = connected_components(nodes, normalized)
    return {
        "n_nodes": len(nodes),
        "n_edges": len(normalized),
        "directed": directed,
        "density": density(normalized, len(nodes), directed=directed),
        "n_components": len(components),
        "largest_component": len(components[0]) if components else 0,
        "degree": degree_stats(normalized, directed=directed),
    }
