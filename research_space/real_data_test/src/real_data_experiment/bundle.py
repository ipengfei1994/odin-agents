"""R/H 两条真实数据线的初始状态（S0）构造。

R 线：意见与立场全部缺失，Bundle 结构合法但 ``missing_policy="raise"`` 会拒绝
进入仿真，这是 G2 Gate 的技术落点；不伪造任何意见值。
H 线：Agent 行为参数与初始热度来自经验聚合分布；意见初值、内容与补充网络
均为显式声明的虚拟设定，逐条标注 ``data_origin`` / ``parameter_origin``。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from experiment_core.bootstrap import DETERMINISTIC_TIMESTAMP
from experiment_core.bundle import (
    build_bundle as core_build_bundle,
    make_run_manifest,
    make_space,
    to_engine_value,
)
from odin_foundation.contracts import CanonicalBundle
from odin_foundation.provenance import Confidence, MissingReason, MissingValue, Provenance
from odin_foundation.random import SeedStream, derive_seed
from odin_foundation.schemas import (
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionState,
    RoleCard,
)
from odin_foundation.utilities.hashing import content_hash

from .adapter import (
    RealDataset,
    behavior_and_dynamics,
    population_subset,
    source_stratum_block,
)
from .conditions import data_versions

H_CONTENT_PREFIX = "h-content"
TEMPLATES = (
    "stance_statement", "experience_narrative", "information_supplement",
    "questioning", "help_request", "cross_stance_response",
)


@dataclass
class InitialSnapshot:
    bundle: CanonicalBundle
    content_meta: dict[str, dict[str, Any]]
    role_types: tuple[str, ...]
    has_fact_base: bool
    initial_engagement: dict[int, int]
    initial_state_hash: str
    metadata: dict[str, Any]


def _provenance(source: str, *, confidence: float | None,
                attributes: Mapping[str, Any]) -> Provenance:
    return Provenance(
        source=source,
        transform_version="0.1.0",
        transform_chain=("odin_experiment_core@0.1.0.real_initial_state",),
        collected_at=DETERMINISTIC_TIMESTAMP,
        confidence=Confidence(value=confidence, method="declared_design_scenario")
        if confidence is not None else None,
        attributes=dict(attributes),
    )


def _missing_provenance(n_dims: int) -> Provenance:
    return Provenance(
        source="empirical/unannotated",
        transform_version="0.1.0",
        transform_chain=("odin_experiment_core@0.1.0.real_initial_state",),
        collected_at=DETERMINISTIC_TIMESTAMP,
        missing=tuple(
            MissingValue(
                field=f"values[{d}]",
                reason=MissingReason.NOT_OBSERVED,
                detail="P1 人工标注与立场投影评测未完成，禁止补 0",
            )
            for d in range(n_dims)
        ),
        attributes={"null_to_zero_forbidden": True, "data_origin": "empirical"},
    )


def _agents_and_roles(
    subset: Sequence[Mapping[str, Any]], config: Mapping[str, Any], line: str
) -> tuple[tuple[AgentRecord, ...], tuple[RoleCard, ...], tuple[str, ...], tuple[int, ...]]:
    agents: list[AgentRecord] = []
    roles: dict[str, float] = {}
    role_types: list[str] = []
    blocks: list[int] = []
    for row in subset:
        role = str(row.get("role_type", "contributor"))
        role_types.append(role)
        roles.setdefault(role, 0.0)
        roles[role] += 1.0 / len(subset)
        behavior, dynamics = behavior_and_dynamics(row)
        block = source_stratum_block(row)
        blocks.append(block)
        agents.append(AgentRecord(
            agent_id=str(row["agent_id"]),
            role_id=f"role-{role}",
            label=None,
            external_ref=None,
            attributes={
                "block": block,
                "stubbornness": float(dynamics.get("stubbornness", 0.0)),
                "susceptibility": float(dynamics.get("influence_sensitivity", 1.0)),
                "behavior_vector": behavior,
                "behavior_vector_observed_fields": ["activity", "posting", "commenting"],
                "behavior_vector_unobserved_fields_kept_null": [
                    "helping", "evidence_orientation", "affect_expression",
                    "cross_group_openness", "sharing",
                ],
                "dynamics_parameter_origin": "design_scenario",
                "source_profile_anon_id": row.get("source_profile_anon_id"),
                "source_evidence_count": row.get("source_evidence_count"),
                "profile_confidence": row.get("source_profile_confidence"),
                "block_source": "P2 activity_stratum (observed)",
                "data_origin": "empirically_anchored_synthetic",
                "contains_real_user_identity": False,
                "line": line,
            },
            provenance=_provenance(
                "empirical/population_seed_aggregate",
                confidence=float(row.get("source_profile_confidence") or 0.0) or None,
                attributes={"anonymized": True, "calibration": "behavior_only"},
            ),
        ))
    role_cards = tuple(
        RoleCard(role_id=f"role-{name}", name=name, weight=round(weight, 6),
                 behavior={"source_type": "design_scenario", "inferred_from_text": False},
                 description="设计稿声明的参与方式，不从真实用户文本推断")
        for name, weight in sorted(roles.items())
    )
    return tuple(agents), role_cards, tuple(role_types), tuple(blocks)


def _opinions(subset: Sequence[Mapping[str, Any]], space_id: str, n_dims: int,
              *, line: str, config: Mapping[str, Any], scenario_id: str,
              blocks: Sequence[int]) -> tuple[OpinionState, ...]:
    if line == "R":
        return tuple(
            OpinionState(
                agent_id=str(row["agent_id"]), space_id=space_id, step=0,
                values=(None,) * n_dims, missing_mask=(True,) * n_dims,
                confidence=None, provenance=_missing_provenance(n_dims),
            )
            for row in subset
        )
    spec = config["anchored_opinion_initialization"]
    seed = derive_seed(config["master_seed"], "H_anchored_initial_opinion",
                       scenario_id, spec["distribution"], len(subset), n_dims)
    rng = SeedStream(seed, label="h_anchored_opinion")
    mu = float(spec["mu_design"])
    sigma = float(spec["sigma_design"])
    states: list[OpinionState] = []
    for row in subset:
        values = []
        for _ in range(n_dims):
            design = min(1.0, max(-1.0, rng.gauss(mu, sigma)))
            values.append(to_engine_value(design))
        states.append(OpinionState(
            agent_id=str(row["agent_id"]), space_id=space_id, step=0,
            values=tuple(values), confidence=1.0,
            provenance=_provenance(
                "synthetic/declared_initial_opinion",
                confidence=1.0,
                attributes={
                    "data_origin": "synthetic_only",
                    "parameter_origin": "design_scenario",
                    "distribution": spec["distribution"],
                    "calibration_status": spec["calibration_status"],
                    "note": "不是真实立场投影值",
                },
            ),
        ))
    return tuple(states)


def _issues_claims(space_id: str, dims: Sequence[Mapping[str, Any]]) -> tuple[
    tuple[IssueRecord, ...], tuple[ClaimRecord, ...]
]:
    issues = tuple(
        IssueRecord(
            issue_id=f"issue-{item['dim_id']}",
            title=f"候选议题：{item['name']}",
            space_id=space_id,
            description="候选意见维度容器；具体 Claim 需 P1 人工标注后确定",
            metadata={
                "annotation_status": "candidate_not_annotated",
                "claim_status": "candidate_dimensions_only",
                "semantic_embedding": None,
                "stance_score": None,
                "opinion_vector": None,
                "data_origin": "empirical_candidate",
            },
        )
        for item in dims
    )
    claims = tuple(
        ClaimRecord(
            claim_id=f"claim-{item['dim_id']}",
            issue_id=f"issue-{item['dim_id']}",
            text=f"[candidate claim] {item['name']}: "
                 f"{item['negative_anchor']} <-> {item['positive_anchor']}",
            space_id=space_id,
            stance=(),
            confidence=None,
            provenance=_provenance(
                "empirical/candidate_claim", confidence=None,
                attributes={"annotation_status": "candidate_not_annotated"},
            ),
        )
        for item in dims
    )
    return issues, claims


def _edges(subset: Sequence[Mapping[str, Any]], dataset: RealDataset,
           blocks: Sequence[int], config: Mapping[str, Any],
           scenario_id: str, line: str) -> tuple[tuple[NetworkEdge, ...], dict[str, Any]]:
    agent_ids = [str(row["agent_id"]) for row in subset]
    profile_to_agent = {
        str(row.get("source_profile_anon_id")): str(row["agent_id"])
        for row in subset
    }
    proxy_pairs: set[tuple[str, str]] = set()
    for edge in dataset.interaction_edges:
        src = profile_to_agent.get(str(edge.get("src_anon_id")))
        dst = profile_to_agent.get(str(edge.get("dst_anon_id")))
        if src and dst and src != dst:
            proxy_pairs.add((min(src, dst), max(src, dst)))
    edges: list[NetworkEdge] = [
        NetworkEdge(
            src_id=src, dst_id=dst, edge_type="author_commenter_proxy",
            directed=False, weight=1.0, valid_from=0, valid_to=None,
            attributes={
                "data_origin": "empirical_proxy",
                "causal_claim": False,
                "reply_edges_observed": False,
                "note": "只表示帖子作者—评论者—帖子的共现代理，不是影响因果边",
            },
        )
        for src, dst in sorted(proxy_pairs)
    ]
    synthetic_edges: list[NetworkEdge] = []
    if line == "H":
        seed = derive_seed(config["master_seed"], "H_declared_network",
                           scenario_id, len(subset))
        rng = SeedStream(seed, label="h_declared_network")
        in_prob = float(config["dynamics"]["in_block_prob"])
        cross_prob = float(config["dynamics"]["cross_prob"])
        for i in range(len(subset)):
            for j in range(i + 1, len(subset)):
                probability = in_prob if blocks[i] == blocks[j] else cross_prob
                if rng.random() < probability:
                    attributes = {
                        "data_origin": "synthetic_declared",
                        "parameter_origin": "design_scenario",
                        "generator": "declared_sbm_on_observed_strata",
                        "note": "声明的补充关系网络，不冒充真实平台连边",
                    }
                    synthetic_edges.append(NetworkEdge(
                        src_id=agent_ids[i], dst_id=agent_ids[j],
                        edge_type="declared_synthetic_social", directed=False,
                        weight=1.0, valid_from=0, valid_to=None,
                        attributes=attributes,
                    ))
    all_edges = tuple(edges + synthetic_edges)
    stats = {
        "n_empirical_proxy_edges": len(edges),
        "n_declared_synthetic_edges": len(synthetic_edges),
        "proxy_edge_note": "parent_id 缺失，不构造评论者之间回复边",
        "declared_network_note": "H 线显式声明的合成网络，条件无关、同 seed 可重建",
    }
    return all_edges, stats


def _h_contents(agent_ids: Sequence[str], issues: Sequence[IssueRecord],
                dims: Sequence[Mapping[str, Any]], space_id: str,
                config: Mapping[str, Any], dataset: RealDataset,
                scenario_id: str) -> tuple[tuple[ContentRecord, ...], dict[str, Any], dict[int, int]]:
    n_posts = int(config.get("n_template_posts", 12))
    n_dims = len(dims)
    contents: list[ContentRecord] = []
    content_meta: dict[str, dict[str, Any]] = {}
    from .adapter import empirical_hotness

    hotness = empirical_hotness(
        dataset, n_posts, master_seed=int(config["master_seed"]), scenario_id=scenario_id
    )
    for index in range(n_posts):
        content_id = f"{H_CONTENT_PREFIX}-{index:04d}"
        author = agent_ids[index % len(agent_ids)]
        issue = issues[index % len(issues)]
        target_dim = index % n_dims
        stance = [0.5] * n_dims
        stance[target_dim] = 0.2 if index % 2 == 0 else 0.8
        template = TEMPLATES[index % len(TEMPLATES)]
        contents.append(ContentRecord(
            content_id=content_id,
            author_id=author,
            issue_id=issue.issue_id,
            claim_id=None,
            text=f"[synthetic_template:{template}] virtual post {index:04d}",
            created_at=0,
            stance=tuple(float(value) for value in stance),
            space_id=space_id,
            attributes={
                "content_type": template,
                "source_type": "synthetic_template",
                "data_origin": "synthetic_only",
                "parameter_origin": "design_scenario",
                "published_round": 0,
                "ttl": int(config["n_rounds"]),
                "quality": 0.5,
                "visible_seconds": 1.0,
                "fact_status": None,
                "minority_visible": None,
                "target_dimension_index": target_dim,
                "empirical_hotness_calibration": hotness.get(index),
                "engagement_counters_observed": False,
                "note": "不包含任何真实帖子正文；初始热度仅由真实聚合分位数校准",
            },
            provenance=_provenance(
                "synthetic/template_post", confidence=1.0,
                attributes={"source_type": "synthetic_template"},
            ),
        ))
        content_meta[content_id] = {
            "author_id": author,
            "issue_id": issue.issue_id,
            "published_round": 0,
            "ttl": int(config["n_rounds"]),
            "quality": 0.5,
            "visible_seconds": 1.0,
            "fact_status": None,
            "minority_visible": None,
            "target_dimension_index": target_dim,
            "data_origin": "synthetic_only",
        }
    return tuple(contents), content_meta, hotness


def build_initial_snapshot(
    dataset: RealDataset,
    config: Mapping[str, Any],
    *,
    line: str,
    condition_id: str,
    scenario_id: str,
    seed: int,
    pair_id: str,
    components: Mapping[str, str],
) -> InitialSnapshot:
    """构造与 condition 无关的 S0；配对 Run 必须共享完全相同的初态。"""
    dims = list(config["opinion_dimensions"])[:int(config["n_dims"])]
    subset = population_subset(dataset, int(config["n_agents"]))
    space = make_space(
        str(config["opinion_space_id"]), dims,
        data_origin="empirically_anchored_synthetic" if line == "H" else "empirical",
        extra_metadata={
            "line": line,
            "scenario_id": scenario_id,
            "annotation_status": "candidate_not_annotated",
            "calibration_status": "pending_projection" if line == "R"
            else config["anchored_opinion_initialization"]["calibration_status"],
        },
    )
    agents, roles, role_types, blocks = _agents_and_roles(subset, config, line)
    opinions = _opinions(subset, space.space_id, len(dims), line=line,
                         config=config, scenario_id=scenario_id, blocks=blocks)
    issues, claims = _issues_claims(space.space_id, dims)
    edges, edge_stats = _edges(subset, dataset, blocks, config, scenario_id, line)
    if line == "H":
        contents, content_meta, hotness = _h_contents(
            [agent.agent_id for agent in agents], issues, dims,
            space.space_id, config, dataset, scenario_id,
        )
    else:
        contents, content_meta, hotness = (), {}, {}
    identity = {
        "track": config["track"],
        "line": line,
        "scenario_id": scenario_id,
        "condition_id": condition_id,
        "seed": seed,
        "data_fingerprint": dataset.data_fingerprint,
        "design_reference": config["design_reference"],
    }
    manifest = make_run_manifest(
        identity, seed=seed, components=components,
        data_versions=data_versions(config, dataset.data_fingerprint,
                                    dataset.snapshot_sha256, line),
        group=condition_id, pair_id=pair_id,
        notes=(
            "R 线：意见/立场缺失，G2 未通过，禁止运行仿真"
            if line == "R" else
            "H 线：行为参数为经验聚合校准；意见/内容/补充网络为声明的虚拟设定"
        ),
    )
    bundle = core_build_bundle(
        bundle_id=f"bundle-{line.lower()}-{content_hash(identity, length=12)}",
        manifest=manifest, space=space, agents=agents, opinions=opinions,
        edges=edges, contents=contents, issues=issues, claims=claims, roles=roles,
        snapshot_metrics={
            "line": line,
            "scenario_id": scenario_id,
            "opinion_missing_rate": 1.0 if line == "R" else 0.0,
            "g2_projection_validity": "deferred",
            **edge_stats,
        },
    )
    from experiment_core.bundle import bundle_fingerprint

    return InitialSnapshot(
        bundle=bundle, content_meta=content_meta, role_types=role_types,
        has_fact_base=False, initial_engagement=hotness,
        initial_state_hash=bundle_fingerprint(bundle),
        metadata={
            "line": line,
            "scenario_id": scenario_id,
            "n_agents": len(agents),
            "n_dims": len(dims),
            "n_contents": len(contents),
            "n_edges": len(edges),
            "edge_stats": edge_stats,
            "opinion_source": (
                "empirical_missing" if line == "R"
                else config["anchored_opinion_initialization"]["distribution"]
            ),
            "initial_hotness_source": (
                "empirical_baseline_quantiles_calibrated_simulated_counter"
                if line == "H" else "not_applicable"
            ),
            "data_versions": manifest.data_versions,
        },
    )
