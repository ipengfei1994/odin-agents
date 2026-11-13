"""纯虚拟场景生成器：产出标准 Foundation Canonical Bundle。

生成的是**通用结构**（Agent / OpinionSpace / Claim / Content / NetworkEdge），
不含任何真实平台字段；维度数量、锚点、块数全部来自配置。真实数据适配应生成
同一个 Bundle 形状，缺失观测保留为 ``None``。
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from odin_foundation.contracts import CanonicalBundle
from odin_foundation.provenance import Confidence, Provenance
from odin_foundation.schemas import (
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    OpinionSpace,
    OpinionState,
    RoleCard,
    RunManifest,
    Snapshot,
)
from odin_foundation.schemas.entities import OpinionDimension
from odin_foundation.utilities.hashing import content_hash

from ..random_compat import init_stream
from .network import assign_blocks, build_block_edges

if TYPE_CHECKING:  # 避免 generators ↔ dynamics 的运行时循环导入
    from ..dynamics.config import ExpandConfig

__all__ = ["ISSUE_ID", "ROLE_IDS", "SPACE_ID", "generate_bundle"]

SPACE_ID = "expand-space"
ISSUE_ID = "issue-virtual"
ROLE_IDS = ("role-ordinary", "role-adversarial", "role-governor")
GENERATOR_VERSION = "virtual-generator@0.1.0"


def _provenance(source: str, *, confidence: float = 1.0) -> Provenance:
    return Provenance(
        source=source,
        transform_version="0.1.0",
        transform_chain=(GENERATOR_VERSION,),
        confidence=Confidence(value=confidence, method="synthetic"),
    )


def _space(config: ExpandConfig) -> OpinionSpace:
    return OpinionSpace(
        space_id=SPACE_ID,
        space_version="0.1.0",
        dimensions=tuple(
            OpinionDimension(dim_id=f"dim-{i}", name=f"axis-{i}",
                             lower=0.0, upper=1.0, weight=1.0)
            for i in range(config.n_dims)
        ),
        description="由 Expand 配置声明的通用多维意见空间（不含领域语义）",
        metadata={"n_dims": config.n_dims, "scenario": config.scenario},
    )


def _initial_opinions(
    config: ExpandConfig, blocks: Sequence[int], rng: Any, space: OpinionSpace
) -> list[tuple[float, ...]]:
    opinions: list[tuple[float, ...]] = []
    n_blocks = max(1, config.blocks)
    for block in blocks:
        if config.scenario == "polarized":
            # 块序号奇偶映射到低/高锚点；超过 2 块时按序循环，仍不引入领域语义。
            base = 0.15 if block % 2 == 0 else 0.85
        else:
            base = 0.5
        raw = [base + rng.gauss(0.0, 0.05) for _ in range(config.n_dims)]
        opinions.append(tuple(float(v) for v in space.clip_vector(raw)))
    assert n_blocks >= 1
    return opinions


def generate_bundle(
    *,
    seed: int,
    config: ExpandConfig,
    components: Mapping[str, str] | None = None,
) -> CanonicalBundle:
    """生成并通过 Foundation 校验的初始 Bundle（同 seed + 同结构 -> 逐位一致）。"""
    rng = init_stream(seed, config.init_signature())
    rng_roles = rng.spawn("roles")
    rng_opinions = rng.spawn("opinions")
    rng_network = rng.spawn("network")
    rng_content = rng.spawn("content")

    space = _space(config)
    agent_ids = tuple(f"agent-{i:05d}" for i in range(config.n_agents))
    blocks = tuple(assign_blocks(config.n_agents, config.blocks, rng_roles))
    vectors = _initial_opinions(config, blocks, rng_opinions, space)

    roles = (
        RoleCard(role_id=ROLE_IDS[0], name="ordinary", behavior={"policy": "rule"}),
        RoleCard(role_id=ROLE_IDS[1], name="adversarial", behavior={"amplify": 1.2}),
        RoleCard(role_id=ROLE_IDS[2], name="governor", behavior={"amplify": 0.8}),
    )

    agents: list[AgentRecord] = []
    states: list[OpinionState] = []
    for agent_id, block, vector in zip(agent_ids, blocks, vectors):
        draw = rng_roles.random()
        role_id = ROLE_IDS[1] if draw < 0.08 else (ROLE_IDS[2] if draw < 0.13 else ROLE_IDS[0])
        stubborn = (rng_roles.uniform(0.2, 0.8)
                    if rng_roles.random() < config.stubborn_fraction else 0.0)
        susceptibility = 10.0 ** rng_roles.uniform(-config.susceptibility_spread, 0.0)
        agents.append(AgentRecord(
            agent_id=agent_id,
            role_id=role_id,
            label=None,
            attributes={
                "block": int(block),
                "stubbornness": float(stubborn),
                "susceptibility": float(susceptibility),
            },
            provenance=_provenance("synthetic/virtual-agent"),
        ))
        states.append(OpinionState(
            agent_id=agent_id,
            space_id=SPACE_ID,
            step=0,
            values=vector,
            confidence=1.0,
            provenance=_provenance("synthetic/virtual-opinion"),
        ))

    low = tuple(0.1 for _ in range(config.n_dims))
    high = tuple(0.9 for _ in range(config.n_dims))
    claims = (
        ClaimRecord(claim_id="claim-low", issue_id=ISSUE_ID, text="anchor-low",
                    space_id=SPACE_ID, stance=low, confidence=0.9,
                    provenance=_provenance("synthetic/anchor", confidence=0.9)),
        ClaimRecord(claim_id="claim-high", issue_id=ISSUE_ID, text="anchor-high",
                    space_id=SPACE_ID, stance=high, confidence=0.9,
                    provenance=_provenance("synthetic/anchor", confidence=0.9)),
    )

    n_contents = min(max(4, config.n_agents // 3), 24)
    contents: list[ContentRecord] = []
    for i in range(n_contents):
        author_index = rng_content.randrange(len(agent_ids))
        base = 0.15 if blocks[author_index] % 2 == 0 else 0.85
        stance = tuple(
            float(v) for v in space.clip_vector(
                [base + rng_content.gauss(0.0, 0.08) for _ in range(config.n_dims)]
            )
        )
        contents.append(ContentRecord(
            content_id=f"content-{i:04d}",
            author_id=agent_ids[author_index],
            issue_id=ISSUE_ID,
            claim_id=claims[0].claim_id if base < 0.5 else claims[1].claim_id,
            text="synthetic-content",
            created_at=0,
            stance=stance,
            space_id=SPACE_ID,
            attributes={"author_block": blocks[author_index]},
            provenance=_provenance("synthetic/virtual-content"),
        ))

    edges = build_block_edges(
        agent_ids, blocks,
        in_block_prob=config.in_block_prob,
        cross_prob=config.cross_prob,
        rng=rng_network,
    )

    version_map = {
        "odin_expand": "0.1.0",
        "odin_foundation": "0.1.0",
        **(components or {}),
    }
    manifest = RunManifest.create(
        config.to_dict(), seed=seed, components=version_map, group=config.mode,
    )
    bundle_id = f"bundle-{content_hash({'seed': seed, 'init': config.init_signature()})}"
    bundle = CanonicalBundle(
        bundle_id=bundle_id,
        manifest=manifest,
        spaces=(space,),
        roles=roles,
        agents=tuple(agents),
        opinions=tuple(states),
        issues=(IssueRecord(issue_id=ISSUE_ID, title="virtual-issue", space_id=SPACE_ID),),
        claims=claims,
        edges=edges,
        contents=tuple(contents),
        snapshots=(Snapshot(
            snapshot_id="snap-000000", step=0, space_id=SPACE_ID,
            states=tuple(states), timestamp=0,
            metrics={"n_agents": len(agents), "n_edges": len(edges)},
        ),),
    )
    bundle.validate().raise_for_errors()
    return bundle
