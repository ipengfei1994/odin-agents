"""M04：按配置生成 follow 关系图。

第一版支持随机图、BA 优先连接、小世界和随机块模型；所有随机性来自
SeedBundle.network，固定种子可复现。非 follow 关系不在此生成。
"""

from __future__ import annotations

import math

import networkx as nx

from odin_social.inputs.config_models import NetworkConfig


def _directed_undirected_copy(graph: nx.Graph, directed: bool) -> nx.Graph:
    """把无向拓扑按较小编号 -> 较大编号定向，避免双向重复边。"""
    if not directed:
        return graph
    result = nx.DiGraph()
    result.add_nodes_from(graph.nodes())
    for u, v in graph.edges():
        source, target = sorted((int(u), int(v)))
        result.add_edge(source, target)
    return result


def generate_follow_graph(
    agent_ids: list[str],
    config: NetworkConfig,
    seed: int,
) -> nx.Graph:
    """生成节点为 0..n-1 的图，节点下标对应 ``sorted(agent_ids)``。"""
    node_ids = sorted(agent_ids)
    n = len(node_ids)
    params = dict(config.parameters)
    directed = bool(params.get("directed", True))
    graph: nx.Graph = nx.DiGraph() if directed else nx.Graph()
    if n == 0:
        return graph
    graph.add_nodes_from(range(n))

    graph_type = config.graph_type.lower().replace("_", "-")
    if n == 1:
        return graph

    if graph_type in {"random", "erdos-renyi", "gnp"}:
        p = float(params.get("p", 0.1))
        if "average_degree" in params:
            p = float(params["average_degree"]) / (n - 1)
        p = min(1.0, max(0.0, p))
        generated = nx.gnp_random_graph(n, p, seed=seed, directed=directed)
        graph.clear()
        graph.add_nodes_from(generated.nodes())
        graph.add_edges_from(generated.edges())
        return graph

    if graph_type in {"barabasi-albert", "ba", "preferential-attachment"}:
        m = int(params.get("m", 2))
        m = min(max(1, m), n - 1)
        generated = nx.barabasi_albert_graph(n, m, seed=seed)
        return _directed_undirected_copy(generated, directed)

    if graph_type in {"small-world", "watts-strogatz"}:
        k = int(params.get("k", 4))
        k = min(k, n - 1)
        k = k if k % 2 == 0 else k - 1
        p = min(1.0, max(0.0, float(params.get("p", 0.1))))
        if k < 2:
            generated = nx.gnp_random_graph(n, p, seed=seed, directed=directed)
            graph.clear()
            graph.add_nodes_from(generated.nodes())
            graph.add_edges_from(generated.edges())
            return graph
        generated = nx.watts_strogatz_graph(n, k, p, seed=seed)
        return _directed_undirected_copy(generated, directed)

    if graph_type in {"sbm", "stochastic-block-model", "community"}:
        communities = int(params.get("community_count", 2))
        communities = min(max(1, communities), n)
        base, remainder = divmod(n, communities)
        sizes = [base + (1 if i < remainder else 0) for i in range(communities)]
        p_in = min(1.0, max(0.0, float(params.get("p_in", 0.3))))
        p_out = min(1.0, max(0.0, float(params.get("p_out", 0.05))))
        probs = [[p_in if i == j else p_out for j in range(communities)]
                 for i in range(communities)]
        generated = nx.stochastic_block_model(
            sizes, probs, seed=seed, directed=directed, selfloops=False
        )
        graph.clear()
        graph.add_nodes_from(range(n))
        graph.add_edges_from(generated.edges())
        return graph

    raise ValueError(
        f"不支持的 graph_type: {config.graph_type} "
        "(支持 random / barabasi_albert / small_world / sbm)"
    )


def edges_from_graph(
    graph: nx.Graph,
    agent_ids: list[str],
    *,
    weight: float = 1.0,
) -> list[tuple[str, str]]:
    """把下标边转换为 Agent ID 边，不包含自环。"""
    node_ids = sorted(agent_ids)
    if not math.isfinite(weight) or not 0.0 <= weight <= 1.0:
        raise ValueError("follow 边权重必须在 [0, 1] 内")
    return [
        (node_ids[int(u)], node_ids[int(v)])
        for u, v in graph.edges()
        if int(u) != int(v)
    ]


__all__ = ["generate_follow_graph", "edges_from_graph"]
