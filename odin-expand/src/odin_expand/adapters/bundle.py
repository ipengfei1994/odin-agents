"""Foundation Canonical Bundle ↔ ODIN-Sim 公开协议适配层。

方向一：Bundle -> InitialState / NetworkSpec / Network / RunRequest。
方向二：RunRequest / 轨迹 -> RunManifest / Snapshot（保持 Foundation 契约形状）。

这里不复制 Foundation 的 Schema 或 I/O 代码，只做形状转换；也不修改 Sim 源码。
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from odin_foundation.contracts import CanonicalBundle
from odin_foundation.schemas import (
    AgentRecord,
    ContentRecord,
    NetworkEdge,
    OpinionSpace,
    RunManifest,
    Snapshot,
)
from odin_foundation.schemas.entities import OpinionState

from ..plugins.metadata import DYNAMICS_NAME, TOPOLOGY_NAME
from .sim_types import make_network, make_network_spec, make_run_request

__all__ = [
    "ExpandTopology",
    "InitialState",
    "bundle_to_initial_state",
    "edges_to_index_pairs",
    "manifest_from_request",
    "network_spec_from_bundle",
    "run_request_from_manifest",
    "snapshot_from_opinions",
]


@dataclass
class InitialState:
    """模型内部使用的初始状态（全部是完整数值，缺失已在适配层显式处理）。"""

    space: OpinionSpace
    agent_ids: tuple[str, ...]
    opinions: list[list[float]]
    initial_opinions: tuple[tuple[float, ...], ...]
    adjacency: tuple[tuple[int, ...], ...]
    blocks: tuple[int, ...]
    is_adv: tuple[bool, ...]
    is_gov: tuple[bool, ...]
    stubbornness: tuple[float, ...]
    susceptibility: tuple[float, ...]
    content_ids: tuple[str, ...]
    content_stances: tuple[tuple[float, ...], ...]

    @property
    def n_agents(self) -> int:
        return len(self.agent_ids)


def _primary_space(bundle: CanonicalBundle) -> OpinionSpace:
    if not bundle.spaces:
        raise ValueError("Bundle 不含 OpinionSpace，无法构造初始状态")
    return bundle.spaces[0]


def _role_flags(agent: AgentRecord) -> tuple[bool, bool]:
    is_adv = agent.role_id == "role-adversarial"
    is_gov = agent.role_id == "role-governor"
    return is_adv, is_gov


def bundle_to_initial_state(
    bundle: CanonicalBundle,
    *,
    step: int = 0,
    missing_policy: str = "raise",
) -> InitialState:
    """把 Bundle 转成模型初始状态。

    ``missing_policy="raise"``：观测缺失直接报错，**绝不补 0**；
    ``missing_policy="exclude"``：剔除意见不完整的 Agent 及其相关边。
    """
    if missing_policy not in ("raise", "exclude"):
        raise ValueError("missing_policy 只能是 'raise' 或 'exclude'")
    space = _primary_space(bundle)
    report = bundle.validate()
    report.raise_for_errors()

    states: dict[str, OpinionState] = {}
    for state in bundle.opinions:
        if int(state.step) == step and state.agent_id not in states:
            states[state.agent_id] = state

    ordered_agents = list(bundle.agents)
    incomplete = [a.agent_id for a in ordered_agents
                  if a.agent_id not in states or not states[a.agent_id].is_complete]
    if incomplete and missing_policy == "raise":
        raise ValueError(
            f"{len(incomplete)} 个 Agent 的意见状态缺失/不完整（示例：{incomplete[:3]}）；"
            "Foundation 不允许用 0 伪造缺失观测，请补全数据或显式使用 "
            "missing_policy='exclude'"
        )
    if missing_policy == "exclude":
        ordered_agents = [a for a in ordered_agents if a.agent_id not in incomplete]

    agent_ids = tuple(a.agent_id for a in ordered_agents)
    index = {agent_id: i for i, agent_id in enumerate(agent_ids)}
    opinions: list[list[float]] = []
    for agent_id in agent_ids:
        values = tuple(float(v) for v in states[agent_id].values if v is not None)
        space.validate_vector(values, where=f"OpinionState({agent_id})")
        opinions.append(list(values))

    adjacency_sets: list[set[int]] = [set() for _ in agent_ids]
    for edge in bundle.edges:
        if not edge.active_at(step):
            continue
        if edge.src_id not in index or edge.dst_id not in index:
            continue
        u, v = index[edge.src_id], index[edge.dst_id]
        if u == v:
            continue
        adjacency_sets[u].add(v)
        adjacency_sets[v].add(u)

    flags = [_role_flags(a) for a in ordered_agents]
    blocks = tuple(int(a.attributes.get("block", 0)) for a in ordered_agents)
    stubbornness = tuple(float(a.attributes.get("stubbornness", 0.0)) for a in ordered_agents)
    susceptibility = tuple(float(a.attributes.get("susceptibility", 1.0)) for a in ordered_agents)

    contents: list[ContentRecord] = []
    for content in bundle.contents:
        if not content.stance or any(v is None for v in content.stance):
            if missing_policy == "raise":
                raise ValueError(f"内容 {content.content_id} 的立场向量缺失，不能补 0")
            continue
        values = tuple(float(v) for v in content.stance if v is not None)
        space.validate_vector(values, where=f"ContentRecord({content.content_id})")
        contents.append(content)

    return InitialState(
        space=space,
        agent_ids=agent_ids,
        opinions=opinions,
        initial_opinions=tuple(tuple(row) for row in opinions),
        adjacency=tuple(tuple(sorted(s)) for s in adjacency_sets),
        blocks=blocks,
        is_adv=tuple(flag[0] for flag in flags),
        is_gov=tuple(flag[1] for flag in flags),
        stubbornness=stubbornness,
        susceptibility=susceptibility,
        content_ids=tuple(c.content_id for c in contents),
        content_stances=tuple(
            tuple(float(v) for v in c.stance if v is not None) for c in contents
        ),
    )


def edges_to_index_pairs(
    edges: Sequence[NetworkEdge], agent_ids: Sequence[str]
) -> list[tuple[int, int, float]]:
    index = {agent_id: i for i, agent_id in enumerate(agent_ids)}
    pairs: list[tuple[int, int, float]] = []
    for edge in edges:
        if edge.src_id in index and edge.dst_id in index and edge.src_id != edge.dst_id:
            pairs.append((index[edge.src_id], index[edge.dst_id], float(edge.weight)))
    return pairs


def network_spec_from_bundle(
    bundle: CanonicalBundle,
    *,
    seed: int,
    kind: str = TOPOLOGY_NAME,
    options: Mapping[str, Any] | None = None,
) -> Any:
    """把 Foundation 的 NetworkEdge 集合装进 Sim 的 ``NetworkSpec.options``。"""
    agent_ids = tuple(a.agent_id for a in bundle.agents)
    pairs = edges_to_index_pairs(bundle.edges, agent_ids)
    payload: dict[str, Any] = {
        "bundle_id": bundle.bundle_id,
        "agent_ids": list(agent_ids),
        "edges": [[u, v, weight] for u, v, weight in pairs],
        "blocks": [int(a.attributes.get("block", 0)) for a in bundle.agents],
        "n_agents": len(agent_ids),
    }
    payload.update(dict(options or {}))
    return make_network_spec(kind=kind, n=len(agent_ids), seed=int(seed), options=payload)


class ExpandTopology:
    """实现 Sim 的 ``TopologyModel.build(NetworkSpec) -> Network``。"""

    __odin_expand__ = True
    name = TOPOLOGY_NAME

    def build(self, spec: Any) -> Any:
        if spec.kind not in (TOPOLOGY_NAME, "expand-blocks"):
            raise ValueError(f"不支持的拓扑类型：{spec.kind}；期望 {TOPOLOGY_NAME}")
        opts = dict(spec.options or {})
        pairs = opts.get("edges")
        if pairs is None:
            raise ValueError("NetworkSpec.options 缺少 edges；请用 network_spec_from_bundle 构造")
        n = int(opts.get("n_agents", spec.n))
        src: list[int] = []
        dst: list[int] = []
        for item in pairs:
            u, v = int(item[0]), int(item[1])
            if not (0 <= u < n and 0 <= v < n) or u == v:
                raise ValueError(f"非法边索引：({u}, {v})，n={n}")
            src.extend((u, v))
            dst.extend((v, u))
        src_array = np.asarray(src, dtype=np.int32)
        dst_array = np.asarray(dst, dtype=np.int32)
        deg = np.bincount(src_array, minlength=n).astype(np.int32)
        digest = hashlib.sha1()
        digest.update(src_array.tobytes())
        digest.update(dst_array.tobytes())

        blocks = [int(b) for b in opts.get("blocks", [])]
        cross = sum(1 for u, v, _ in pairs
                    if u < len(blocks) and v < len(blocks) and blocks[u] != blocks[v])
        ratio = cross / len(pairs) if pairs else float("nan")
        return make_network(
            src=src_array,
            dst=dst_array,
            deg=deg,
            n_edges=len(pairs),
            hash=digest.hexdigest()[:16],
            extra={"kind": spec.kind, "cross_edge_ratio": ratio},
        )


def manifest_from_request(
    request: Any,
    *,
    config: Any,
    components: Mapping[str, str] | None = None,
) -> RunManifest:
    return RunManifest.create(
        config.to_dict(),
        seed=int(request.seed),
        components={
            "odin_expand": "0.1.0",
            "odin_foundation": "0.1.0",
            **(components or {}),
        },
        group=str(request.mode),
    )


def run_request_from_manifest(
    manifest: RunManifest,
    *,
    seed: int | None = None,
    model_name: str = DYNAMICS_NAME,
) -> Any:
    """由 Manifest 还原 RunRequest；扩展参数以 ``expand.<key>`` 形式回传。"""
    params = dict(manifest.params or {})
    run_level = ("mode", "placement", "beta_gov", "tau", "scenario", "seed")
    overrides = {
        f"expand.{key}": value for key, value in params.items() if key not in run_level
    }
    return make_run_request(
        mode=str(params.get("mode", "governed")),
        seed=int(manifest.seed if seed is None else seed),
        placement=str(params.get("placement", "ba")),
        beta_gov=float(params.get("beta_gov", 0.0)),
        tau=int(params.get("tau", 0)),
        scenario=str(params.get("scenario", "polarized")),
        param_overrides=overrides,
    )


def snapshot_from_opinions(
    bundle: CanonicalBundle,
    opinions: Sequence[Sequence[float]],
    *,
    step: int,
    action_ids: Sequence[str] = (),
    metrics: Mapping[str, Any] | None = None,
) -> Snapshot:
    """把模型内部轨迹的一个时间切面写成 Foundation Snapshot，供回放/审计。"""
    space = _primary_space(bundle)
    agent_ids = [a.agent_id for a in bundle.agents]
    if len(opinions) != len(agent_ids):
        raise ValueError("opinions 行数与 Bundle 中 Agent 数不一致")
    states = tuple(
        OpinionState(agent_id=agent_id, space_id=space.space_id, step=step,
                     values=tuple(float(v) for v in row))
        for agent_id, row in zip(agent_ids, opinions)
    )
    return Snapshot(
        snapshot_id=f"snap-{step:06d}",
        step=step,
        space_id=space.space_id,
        states=states,
        metrics=dict(metrics or {}),
        action_ids=tuple(action_ids),
    )
