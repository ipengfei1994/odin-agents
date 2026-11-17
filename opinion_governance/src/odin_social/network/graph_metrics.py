"""M04：网络基础统计。"""

from __future__ import annotations

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field


class NetworkStats(BaseModel):
    """网络快照的基础统计量。"""

    model_config = ConfigDict(extra="forbid")

    node_count: int = Field(ge=0)
    edge_count: int = Field(ge=0)
    density: float = Field(ge=0.0, le=1.0)
    avg_in_degree: float = Field(ge=0.0)
    avg_out_degree: float = Field(ge=0.0)
    avg_clustering: float = Field(ge=0.0, le=1.0)
    connected: bool
    components: int = Field(ge=0)
    directed: bool


def compute_network_stats(graph: nx.Graph, *, directed: bool) -> NetworkStats:
    """计算度、密度、聚类系数与连通性；空图返回零值。"""
    n = graph.number_of_nodes()
    m = graph.number_of_edges()
    if n == 0:
        return NetworkStats(
            node_count=0,
            edge_count=0,
            density=0.0,
            avg_in_degree=0.0,
            avg_out_degree=0.0,
            avg_clustering=0.0,
            connected=True,
            components=0,
            directed=directed,
        )

    if directed and isinstance(graph, nx.DiGraph):
        in_degrees = [float(d) for _, d in graph.in_degree()]
        out_degrees = [float(d) for _, d in graph.out_degree()]
        components = nx.number_weakly_connected_components(graph)
        connected = nx.is_weakly_connected(graph)
    else:
        degrees = [float(d) for _, d in graph.degree()]
        in_degrees = degrees
        out_degrees = degrees
        components = nx.number_connected_components(graph)
        connected = nx.is_connected(graph)

    clustering = nx.average_clustering(graph.to_undirected()) if n >= 3 else 0.0
    return NetworkStats(
        node_count=n,
        edge_count=m,
        density=round(float(nx.density(graph)), 6),
        avg_in_degree=round(sum(in_degrees) / n, 6),
        avg_out_degree=round(sum(out_degrees) / n, 6),
        avg_clustering=round(float(clustering), 6),
        connected=bool(connected),
        components=int(components),
        directed=directed,
    )


__all__ = ["NetworkStats", "compute_network_stats"]
