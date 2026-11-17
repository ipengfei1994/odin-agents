"""M04：NetworkSnapshot 的构造与持久化。"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import EdgeType, NetworkEdge
from odin_social.inputs.config_models import NetworkConfig
from odin_social.inputs.manifest import canonical_json, sha256_text

from .graph_factory import edges_from_graph, generate_follow_graph
from .graph_metrics import NetworkStats, compute_network_stats


class NetworkSnapshot(BaseModel):
    """某一轮的 follow 网络快照。"""

    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(min_length=1)
    round: int = Field(ge=0)
    graph_type: str = Field(min_length=1)
    directed: bool
    seed: int = Field(ge=0)
    node_ids: list[str]
    edges: list[NetworkEdge] = Field(default_factory=list)
    stats: NetworkStats
    parameters_hash: str = Field(min_length=1)

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "NetworkSnapshot":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


def create_network_snapshot(
    agent_ids: list[str],
    config: NetworkConfig,
    seed: int,
    *,
    round: int = 0,
) -> NetworkSnapshot:
    """按配置与随机种子生成可复现的 follow 网络快照。"""
    graph = generate_follow_graph(agent_ids, config, seed)
    node_ids = sorted(agent_ids)
    directed = bool(config.parameters.get("directed", True))
    params = dict(config.parameters)
    edge_pairs = edges_from_graph(graph, node_ids, weight=float(params.get("weight", 1.0)))
    edges = [
        NetworkEdge(
            source_id=source,
            target_id=target,
            edge_type=EdgeType.FOLLOW,
            weight=float(params.get("weight", 1.0)),
        )
        for source, target in edge_pairs
    ]
    stats = compute_network_stats(graph, directed=directed)

    parameters_hash = sha256_text(
        canonical_json(
            {
                "graph_type": config.graph_type,
                "parameters": params,
                "seed": seed,
                "node_ids": node_ids,
            }
        )
    )
    snapshot_id = f"net_s{round}_{parameters_hash[:16]}"
    return NetworkSnapshot(
        snapshot_id=snapshot_id,
        round=round,
        graph_type=config.graph_type,
        directed=directed,
        seed=seed,
        node_ids=node_ids,
        edges=edges,
        stats=stats,
        parameters_hash=parameters_hash,
    )


__all__ = ["NetworkSnapshot", "create_network_snapshot"]
