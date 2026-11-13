"""虚拟网络生成：随机块结构 + 跨块桥接边（全部落成 Foundation NetworkEdge）。"""
from __future__ import annotations

from collections.abc import Sequence

from odin_foundation.schemas import NetworkEdge

from ..random_compat import SeedStreamProtocol

__all__ = ["assign_blocks", "build_block_edges", "edges_to_adjacency"]


def assign_blocks(n_agents: int, n_blocks: int, rng: SeedStreamProtocol) -> list[int]:
    """均衡分块后打乱；调用顺序固定时同一 seed 得到同一划分。"""
    if n_blocks < 1:
        raise ValueError("n_blocks 必须 >= 1")
    blocks = [i % n_blocks for i in range(n_agents)]
    rng.shuffle(blocks)
    return blocks


def build_block_edges(
    agent_ids: Sequence[str],
    blocks: Sequence[int],
    *,
    in_block_prob: float,
    cross_prob: float,
    rng: SeedStreamProtocol,
) -> tuple[NetworkEdge, ...]:
    """按块内/跨块概率生成无向社交边；保证至少存在一条块内边。"""
    if len(agent_ids) != len(blocks):
        raise ValueError("agent_ids 与 blocks 长度不一致")
    edges: list[NetworkEdge] = []
    for i in range(len(agent_ids)):
        for j in range(i + 1, len(agent_ids)):
            cross = blocks[i] != blocks[j]
            p = cross_prob if cross else in_block_prob
            if rng.random() < p:
                edges.append(NetworkEdge(
                    src_id=agent_ids[i],
                    dst_id=agent_ids[j],
                    edge_type="social",
                    directed=False,
                    weight=1.0,
                    valid_from=0,
                    valid_to=None,
                    attributes={"cross_block": cross},
                ))
    if not any(not bool(e.attributes.get("cross_block")) for e in edges):
        # 退化保护：至少保证每个块内相邻节点相连，避免空图导致无定义指标。
        for i in range(len(agent_ids) - 1):
            if blocks[i] == blocks[i + 1]:
                edges.append(NetworkEdge(
                    src_id=agent_ids[i], dst_id=agent_ids[i + 1],
                    edge_type="social", directed=False, weight=1.0,
                    valid_from=0, valid_to=None,
                    attributes={"cross_block": False},
                ))
                break
    return tuple(edges)


def edges_to_adjacency(
    edges: Sequence[NetworkEdge], agent_ids: Sequence[str], *, step: int | None = None
) -> dict[str, list[str]]:
    """把边表转成邻接表；``step`` 给定时只保留当时生效的边。"""
    adjacency: dict[str, list[str]] = {agent_id: [] for agent_id in agent_ids}
    for edge in edges:
        if step is not None and not edge.active_at(step):
            continue
        if edge.src_id not in adjacency or edge.dst_id not in adjacency:
            continue
        adjacency[edge.src_id].append(edge.dst_id)
        adjacency[edge.dst_id].append(edge.src_id)
    return {key: sorted(set(value)) for key, value in adjacency.items()}
