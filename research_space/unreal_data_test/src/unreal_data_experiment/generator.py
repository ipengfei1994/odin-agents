"""纯虚拟（Synthetic-only）结构化输入数据构造器。

设计依据：v0.3 §21–§23 / §25 / §28–§29 / §31。
边界（强制）：
* 不使用任何真实帖子、评论、用户属性或经验分布作为生成输入；
* ``data_origin=synthetic_only``，参数标签只允许 design_scenario / engineering_default；
* ``Sigma_issue``（初始意见协方差）与 ``C_issue``（动态跨维耦合）分开登记；
* master_seed 派生独立子流，同配置同 seed 可逐位重建；
* 输出 Foundation CanonicalBundle + 场景索引 + 参数登记表 + 校验报告 + 事实库。
"""
from __future__ import annotations

import math
import random
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from odin_foundation.contracts import CanonicalBundle
from odin_foundation.io import write_json, write_jsonl
from odin_foundation.provenance import Confidence, Provenance
from odin_foundation.random import derive_seed, spawn_seeds
from odin_foundation.schemas import (
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionState,
    RoleCard,
    RunManifest,
    Snapshot,
)
from odin_foundation.utilities.hashing import sha256_file

from experiment_core.bootstrap import DETERMINISTIC_TIMESTAMP
from experiment_core.bundle import make_space, to_engine_value
from experiment_core.protocol import write_parameter_registry

GENERATOR_VERSION = "odin_unreal_structure@0.1.0"
INDEX_VERSION = "odin_unreal.scenario_index.v1"

SCENARIO_TABLE: tuple[tuple[str, str, str, str, str, str, str], ...] = (
    ("V-01", "单峰/共识附近", "S1_unimodal", "SBM", "weak", "C00_none", "F0_chronological"),
    ("V-02", "均匀连续分散", "S0_uniform", "ER", "default", "C00_none", "F0_chronological"),
    ("V-03", "对称双峰", "S2_bimodal_symmetric", "SBM", "high_homophily", "C00_none", "F1_popularity"),
    ("V-04", "非对称双峰", "S3_bimodal_asymmetric", "SBM", "high_homophily", "C00_none", "F1_popularity"),
    ("V-05", "多峰/多簇", "S4_multimodal", "SBM", "multi_community", "C00_none", "F3_diversity"),
    ("V-06", "多维相关 + 正向耦合", "S5_correlated_multi_issue", "SBM", "weak", "C01_positive", "F2_personalized"),
    ("V-07", "多维相关 + 负向/混合耦合", "S5_correlated_multi_issue", "SBM", "weak", "C02_negative", "F2_personalized"),
    ("V-08", "初始维度独立 + 动态耦合", "S0_uniform", "SBM", "weak", "C03_mixed", "F1_popularity"),
    ("V-09", "群体与意见弱相关", "S6_mixed", "WS", "default", "C00_none", "F0_chronological"),
    ("V-10", "群体比例不均衡", "S3_bimodal_asymmetric", "SBM", "unbalanced", "C03_mixed", "F3_diversity"),
)

DISTRIBUTIONS: dict[str, dict[str, Any]] = {
    "S0_uniform": {"family": "uniform", "parameters": {"lower": -1.0, "upper": 1.0}},
    "S1_unimodal": {"family": "unimodal", "parameters": {"mu": 0.0, "sigma": 0.25}},
    "S2_bimodal_symmetric": {
        "family": "bimodal",
        "parameters": {"weights": [0.5, 0.5], "means": [-0.6, 0.6], "sigmas": [0.12, 0.12]},
    },
    "S3_bimodal_asymmetric": {
        "family": "bimodal",
        "parameters": {"weights": [0.75, 0.25], "means": [-0.55, 0.6], "sigmas": [0.12, 0.15]},
    },
    "S4_multimodal": {
        "family": "multimodal",
        "parameters": {
            "weights": [0.3, 0.3, 0.25, 0.15],
            "means": [-0.75, -0.2, 0.35, 0.8],
            "sigmas": [0.08, 0.08, 0.08, 0.08],
        },
    },
    "S5_correlated_multi_issue": {
        "family": "correlated", "parameters": {"mu": 0.0, "sigma": 0.35, "rho": 0.6},
    },
    "S6_mixed": {
        "family": "group_mixed",
        "parameters": {"group_means": [-0.55, 0.1, 0.65], "sigma": 0.18},
    },
}

COUPLING: dict[str, dict[str, Any]] = {
    "C00_none": {"kind": "none", "value": 0.0},
    "C01_positive": {"kind": "positive", "value": 0.10},
    "C02_negative": {"kind": "negative", "value": -0.10},
    "C03_mixed": {"kind": "mixed", "value": 0.08},
}

ROLE_MIXTURE = {
    "lurker": 0.35, "contributor": 0.30, "high_engagement": 0.12,
    "helper": 0.10, "critic": 0.08, "bridge_oriented": 0.05,
}
ROLE_VECTOR_FIELDS = (
    "activity", "posting", "commenting", "helping", "evidence_orientation",
    "affect_expression", "cross_group_openness", "sharing",
)
CONTENT_TEMPLATES = (
    "stance_statement", "experience_narrative", "information_supplement",
    "questioning", "help_request", "cross_stance_response",
)
DIMENSIONS = (
    {"dim_id": "v01_balance", "name": "虚拟平衡性改动",
     "negative_anchor": "强烈反对该改动", "positive_anchor": "强烈支持该改动"},
    {"dim_id": "v02_economy", "name": "虚拟资源分配",
     "negative_anchor": "认为分配不合理", "positive_anchor": "认为分配合理"},
    {"dim_id": "v03_difficulty", "name": "虚拟难度曲线",
     "negative_anchor": "认为难度过高", "positive_anchor": "认为难度适中"},
)


def _trunc_gauss(mu: float, sigma: float, rng: random.Random) -> float:
    for _ in range(64):
        value = rng.gauss(mu, sigma)
        if -1.0 <= value <= 1.0:
            return value
    return min(1.0, max(-1.0, rng.gauss(mu, sigma)))


def _pick(weights: Sequence[float], rng: random.Random) -> int:
    target = rng.random() * sum(weights)
    acc = 0.0
    for index, weight in enumerate(weights):
        acc += weight
        if target <= acc:
            return index
    return len(weights) - 1


def _cholesky(matrix: Sequence[Sequence[float]]) -> list[list[float]]:
    n = len(matrix)
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            acc = sum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                value = matrix[i][i] - acc
                if value <= 0:
                    raise ValueError("Sigma_issue 非正定，无法构造相关初态")
                lower[i][j] = math.sqrt(value)
            else:
                lower[i][j] = (matrix[i][j] - acc) / lower[j][j]
    return lower


def draw_design_vector(spec: Mapping[str, Any], n_dims: int, group: int,
                       rng: random.Random) -> list[float]:
    family = spec["family"]
    p = spec["parameters"]
    if family == "uniform":
        return [rng.uniform(float(p["lower"]), float(p["upper"])) for _ in range(n_dims)]
    if family == "unimodal":
        return [_trunc_gauss(float(p["mu"]), float(p["sigma"]), rng) for _ in range(n_dims)]
    if family in ("bimodal", "multimodal"):
        index = _pick([float(w) for w in p["weights"]], rng)
        return [_trunc_gauss(float(p["means"][index]), float(p["sigmas"][index]), rng)
                for _ in range(n_dims)]
    if family == "correlated":
        rho, sigma, mu = float(p["rho"]), float(p["sigma"]), float(p["mu"])
        cov = [[sigma * sigma * (rho if i != j else 1.0) for j in range(n_dims)]
               for i in range(n_dims)]
        lower = _cholesky(cov)
        for _ in range(64):
            z = [rng.gauss(0.0, 1.0) for _ in range(n_dims)]
            vector = [mu + sum(lower[i][j] * z[j] for j in range(i + 1))
                      for i in range(n_dims)]
            if all(-1.0 <= v <= 1.0 for v in vector):
                return vector
        return [min(1.0, max(-1.0, v)) for v in vector]
    if family == "group_mixed":
        means = [float(m) for m in p["group_means"]]
        return [_trunc_gauss(means[group % len(means)], float(p["sigma"]), rng)
                for _ in range(n_dims)]
    raise ValueError(f"未知初始分布族：{family}")


def _network_params(profile: str) -> dict[str, float]:
    return {
        "weak": {"in_prob": 0.08, "cross_prob": 0.05, "groups": 2},
        "high_homophily": {"in_prob": 0.12, "cross_prob": 0.015, "groups": 2},
        "multi_community": {"in_prob": 0.14, "cross_prob": 0.02, "groups": 3},
        "unbalanced": {"in_prob": 0.13, "cross_prob": 0.02, "groups": 2},
        "default": {},
    }.get(profile, {})


def _edge_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def generate_network(kind: str, agent_ids: Sequence[str], blocks: Sequence[int],
                     params: Mapping[str, Any], rng: random.Random) -> tuple[
                         tuple[NetworkEdge, ...], dict[str, Any]]:
    pairs: set[tuple[str, str]] = set()
    n = len(agent_ids)
    if kind == "ER":
        p = float(params.get("p", 0.06))
        for i in range(n):
            for j in range(i + 1, n):
                if rng.random() < p:
                    pairs.add(_edge_key(agent_ids[i], agent_ids[j]))
    elif kind == "BA":
        m = max(1, min(int(params.get("m", 3)), n - 1))
        initial = list(range(m + 1))
        for i in initial:
            for j in initial:
                if i < j:
                    pairs.add(_edge_key(agent_ids[i], agent_ids[j]))
        degrees = [float(len(initial) - 1)] * len(initial)
        for new in range(len(initial), n):
            targets = rng.choices(list(range(new)), weights=degrees, k=m)
            for target in dict.fromkeys(targets):
                pairs.add(_edge_key(agent_ids[new], agent_ids[target]))
            degrees.append(float(m))
            for target in targets:
                degrees[int(target)] += 1.0
    elif kind == "WS":
        half = max(1, int(params.get("k", 6)) // 2)
        p_rewire = float(params.get("p_rewire", 0.10))
        for i in range(n):
            for offset in range(1, half + 1):
                j = (i + offset) % n
                if rng.random() < p_rewire:
                    candidates = [
                        q for q in range(n)
                        if q != i and _edge_key(agent_ids[i], agent_ids[q]) not in pairs
                    ]
                    if candidates:
                        j = rng.choice(candidates)
                pairs.add(_edge_key(agent_ids[i], agent_ids[j]))
    elif kind == "SBM":
        in_prob = float(params.get("in_prob", 0.12))
        cross_prob = float(params.get("cross_prob", 0.015))
        for i in range(n):
            for j in range(i + 1, n):
                p = in_prob if blocks[i] == blocks[j] else cross_prob
                if rng.random() < p:
                    pairs.add(_edge_key(agent_ids[i], agent_ids[j]))
    else:
        raise ValueError(f"未知网络生成器：{kind}")
    index = {aid: i for i, aid in enumerate(agent_ids)}
    edges = tuple(
        NetworkEdge(
            src_id=a, dst_id=b, edge_type="potential_social", directed=False,
            weight=1.0, valid_from=0, valid_to=None,
            attributes={
                "cross_block": blocks[index[a]] != blocks[index[b]] if kind == "SBM" else None,
                "generator": kind,
                "data_origin": "synthetic_only",
            },
        )
        for a, b in sorted(pairs)
        if a != b
    )
    stats = {
        "kind": kind, "n_nodes": n, "n_edges": len(edges),
        "self_loops": sum(1 for edge in edges if edge.src_id == edge.dst_id),
        "duplicate_edges": len(pairs) - len({(e.src_id, e.dst_id) for e in edges}),
        "avg_degree": round(2 * len(edges) / n, 6) if n else None,
        "cross_block_edge_ratio": (
            round(sum(1 for e in edges if e.attributes.get("cross_block")) / len(edges), 6)
            if edges and kind == "SBM" else None
        ),
        "block_sizes": dict(Counter(blocks)),
        "params": dict(params),
    }
    return edges, stats


def _prov(source: str, *, confidence: float = 1.0) -> Provenance:
    return Provenance(
        source=source, transform_version="0.1.0",
        transform_chain=(GENERATOR_VERSION,),
        collected_at=DETERMINISTIC_TIMESTAMP,
        confidence=Confidence(value=confidence, method="synthetic_only"),
        attributes={"data_origin": "synthetic_only",
                    "parameter_origin": "design_scenario"},
    )


def _assign_blocks(n: int, params: Mapping[str, Any], rng: random.Random) -> list[int]:
    groups = int(params.get("groups", 2))
    props = params.get("group_proportions")
    if props:
        blocks: list[int] = []
        for index, share in enumerate(props):
            blocks.extend([index] * int(round(float(share) * n)))
        while len(blocks) < n:
            blocks.append(len(props) - 1)
        blocks = blocks[:n]
    else:
        blocks = [i % max(1, groups) for i in range(n)]
    rng.shuffle(blocks)
    return blocks


def _numeric_summary(values: Sequence[float]) -> dict[str, float]:
    n = len(values)
    center = sum(values) / n if n else 0.0
    var = sum((v - center) ** 2 for v in values) / max(1, n - 1)
    return {"mean": round(center, 6), "std": round(math.sqrt(var), 6),
            "min": round(min(values), 6), "max": round(max(values), 6)}


def _covariance(rows: Sequence[Sequence[float]]) -> list[list[float]]:
    n_dims = len(rows[0]) if rows else 0
    centers = [sum(row[d] for row in rows) / len(rows) for d in range(n_dims)] if rows else []
    return [[
        round(sum((row[i] - centers[i]) * (row[j] - centers[j]) for row in rows)
              / max(1, len(rows) - 1), 6)
        for j in range(n_dims)
    ] for i in range(n_dims)]


def build_scenario(spec: Mapping[str, Any], config: Mapping[str, Any],
                   out_root: Path) -> dict[str, Any]:
    """构造并落盘一个纯虚拟场景；返回场景索引摘要。"""
    sid = str(spec["scenario_id"])
    seed = int(spec["scenario_seed"])
    n_agents = int(spec["n_agents"])
    n_dims = int(spec["n_dims"])
    n_issues = int(spec["n_issues"])
    seeds = spawn_seeds(
        seed, ["population", "roles", "opinion", "network", "content", "event", "llm"],
        salt=f"synthetic-only|{sid}",
    )
    rng_roles = random.Random(seeds["roles"])
    rng_opinion = random.Random(seeds["opinion"])
    rng_network = random.Random(seeds["network"])
    rng_content = random.Random(seeds["content"])
    rng_blocks = random.Random(seeds["population"])

    agent_ids = [f"agent-v{i:05d}" for i in range(n_agents)]
    dims = list(DIMENSIONS)[:n_dims]
    if len(dims) < n_dims:
        raise ValueError(f"意见维度候选不足：需要 {n_dims}，只有 {len(dims)}")
    params = dict(spec["network_params"])
    if spec["network_profile"] == "unbalanced":
        params["group_proportions"] = [0.75, 0.25]
    blocks = _assign_blocks(n_agents, params, rng_blocks)
    dist_spec = DISTRIBUTIONS[spec["initial_distribution"]]
    design_vectors = [
        draw_design_vector(dist_spec, n_dims, blocks[i], rng_opinion)
        for i in range(n_agents)
    ]
    vectors = [tuple(to_engine_value(value) for value in row) for row in design_vectors]

    space = make_space(
        "virtual-space-v1", dims, data_origin="synthetic_only",
        extra_metadata={
            "initial_distribution": spec["initial_distribution"],
            "scenario_id": sid,
            "space_status": "declared_virtual_anchors",
        },
    )
    roles = tuple(
        RoleCard(role_id=f"role-{name}", name=name, weight=float(weight),
                 behavior={"policy": "rule", "source_type": "design_scenario"},
                 description="纯虚拟参与方式设定，不代表真实心理人格")
        for name, weight in ROLE_MIXTURE.items()
    )
    role_names = list(ROLE_MIXTURE)
    role_weights = list(ROLE_MIXTURE.values())

    agents: list[AgentRecord] = []
    states: list[OpinionState] = []
    agent_rows: list[dict[str, Any]] = []
    opinion_rows: list[dict[str, Any]] = []
    for i, agent_id in enumerate(agent_ids):
        role = role_names[_pick(role_weights, rng_roles)]
        behavior = {field: round(rng_roles.betavariate(2.0, 2.0), 6)
                    for field in ROLE_VECTOR_FIELDS}
        stubborn = round(rng_roles.betavariate(2.0, 2.0), 6)
        susceptibility = round(10.0 ** rng_roles.uniform(-1.0, 0.0), 6)
        agents.append(AgentRecord(
            agent_id=agent_id, role_id=f"role-{role}", label=None, external_ref=None,
            attributes={
                "block": int(blocks[i]),
                "stubbornness": stubborn,
                "susceptibility": susceptibility,
                "role_type": role,
                "behavior_vector": behavior,
                "parameter_origin": "design_scenario",
                "data_origin": "synthetic_only",
            },
            provenance=_prov("synthetic/virtual-agent"),
        ))
        states.append(OpinionState(
            agent_id=agent_id, space_id=space.space_id, step=0,
            values=vectors[i], confidence=1.0,
            provenance=_prov("synthetic/virtual-opinion"),
        ))
        agent_rows.append({
            "agent_id": agent_id, "group_id": blocks[i], "role_type": role,
            "stubbornness": stubborn, "susceptibility": susceptibility,
            "data_origin": "synthetic_only",
        })
        for d, dim in enumerate(dims):
            opinion_rows.append({
                "run_id": f"synthetic-only-{sid}",
                "scenario_id": sid, "condition_id": spec["feed_policy"],
                "master_seed": spec["master_seed"], "round": 0, "sim_time": 0,
                "agent_id": agent_id, "dimension_id": dim["dim_id"],
                "opinion_value": vectors[i][d],
                "opinion_value_design_range": round(design_vectors[i][d], 8),
                "initial_opinion": vectors[i][d],
                "group_id": blocks[i], "role_type": role,
                "exposure_count_window": 0, "interaction_count_window": 0,
                "last_update_source": None, "update_component_flags": [],
            })

    issues = tuple(
        IssueRecord(
            issue_id=f"issue-v{i:02d}",
            title=f"虚拟议题 {i + 1}（{dims[i % n_dims]['name']}）",
            space_id=space.space_id,
            description="纯虚拟议题卡；不使用任何真实帖子或评论",
            metadata={
                "target_dimension": dims[i % n_dims]["dim_id"],
                "domain": "fictional_game_community",
                "source_type": "synthetic_template",
                "claim_status": "virtual_anchor_not_empirical_claim",
                "controversy_level": None,
                "stance_anchor_negative": dims[i % n_dims]["negative_anchor"],
                "stance_anchor_positive": dims[i % n_dims]["positive_anchor"],
                "semantic_embedding": None,
            },
        )
        for i in range(n_issues)
    )
    claims = tuple(
        ClaimRecord(
            claim_id=f"claim-v{i:02d}", issue_id=issue.issue_id,
            text="[virtual anchor] " + (
                dims[i % n_dims]["negative_anchor"] if i % 2 == 0
                else dims[i % n_dims]["positive_anchor"]
            ),
            space_id=space.space_id,
            stance=tuple(0.15 if d == i % n_dims else 0.5 for d in range(n_dims))
            if i % 2 == 0 else
            tuple(0.85 if d == i % n_dims else 0.5 for d in range(n_dims)),
            confidence=0.9, provenance=_prov("synthetic/anchor", confidence=0.9),
        )
        for i, issue in enumerate(issues)
    )

    # 预声明世界事实库：用于治理代价中的事实准确率评估，不来自真实数据。
    fact_base = {
        "fact_base_version": "odin_unreal.fact_base.v1",
        "world": "fictional_game_community",
        "claims": [
            {"claim_id": claim.claim_id, "verified_truth": "declared_world_fact",
             "note": "虚拟世界事实，仅用于仿真内部一致性评估"}
            for claim in claims
        ],
        "data_origin": "synthetic_only",
    }
    n_posts = int(config["n_template_posts"])
    contents: list[ContentRecord] = []
    content_rows: list[dict[str, Any]] = []
    content_meta: dict[str, dict[str, Any]] = {}
    for i in range(n_posts):
        author_index = rng_content.randrange(n_agents)
        issue_index = i % len(issues)
        target_dim = issue_index % n_dims
        template = CONTENT_TEMPLATES[i % len(CONTENT_TEMPLATES)]
        stance = [0.5] * n_dims
        stance[target_dim] = 0.15 if i % 2 == 0 else 0.85
        fact_status = "verified_true" if i % 3 != 0 else "uncertain"
        minority_visible = bool(blocks[author_index] != 0)
        content_id = f"content-v{i:04d}"
        meta = {
            "author_id": agent_ids[author_index], "issue_id": issues[issue_index].issue_id,
            "published_round": 0, "ttl": int(spec["n_rounds"]),
            "quality": 0.6, "visible_seconds": 1.0,
            "fact_status": fact_status, "minority_visible": minority_visible,
            "target_dimension_index": target_dim,
            "data_origin": "synthetic_only",
        }
        contents.append(ContentRecord(
            content_id=content_id, author_id=meta["author_id"],
            issue_id=meta["issue_id"], claim_id=claims[issue_index].claim_id,
            text=f"[synthetic_template:{template}] virtual post {i:04d}",
            created_at=0, stance=tuple(float(v) for v in stance),
            space_id=space.space_id,
            attributes={
                "content_type": template, "source_type": "synthetic_template",
                "published_round": 0, "ttl": meta["ttl"],
                "quality": meta["quality"], "visible_seconds": meta["visible_seconds"],
                "fact_status": fact_status, "minority_visible": minority_visible,
                "target_dimension_index": target_dim,
                "engagement_counters": {
                    "like_count": None, "favorite_count": None,
                    "comment_count": None, "share_count": None,
                },
                "engagement_counters_observed": False,
                "feed_policy": spec["feed_policy"],
                "data_origin": "synthetic_only",
            },
            provenance=_prov("synthetic/virtual-content"),
        ))
        content_meta[content_id] = meta
        content_rows.append({
            "post_id": content_id, "author_agent_id": meta["author_id"],
            "issue_id": meta["issue_id"], "claim_id": claims[issue_index].claim_id,
            "published_round": 0, "content_type": template,
            "stance_vector": list(stance), "fact_status": fact_status,
            "minority_visible": minority_visible,
            "source_type": "synthetic_template", "data_origin": "synthetic_only",
        })

    edges, network_stats = generate_network(
        spec["network_kind"], agent_ids, blocks, params, rng_network
    )
    manifest_config = {
        "track": "V_synthetic_only", "scenario_id": sid,
        "master_seed": spec["master_seed"], "scenario_seed": seed,
        "n_agents": n_agents, "n_dims": n_dims,
        "initial_distribution": spec["initial_distribution"],
        "network_kind": spec["network_kind"],
        "issue_coupling_id": spec["issue_coupling_id"],
        "feed_policy": spec["feed_policy"],
        "generator_version": GENERATOR_VERSION,
    }
    from odin_foundation.experiments import config_hash, make_run_id
    from odin_foundation.utilities.hashing import content_hash

    manifest = RunManifest(
        run_id=make_run_id(manifest_config, seed=seed,
                           components={"odin_foundation": "0.1.0",
                                       "unreal_data_experiment": "0.1.0"}),
        config_hash=config_hash(manifest_config), seed=seed,
        created_at=DETERMINISTIC_TIMESTAMP,
        components={"odin_foundation": "0.1.0", "unreal_data_experiment": "0.1.0"},
        data_versions={"source": "synthetic_only/no_empirical_input",
                       "generator": GENERATOR_VERSION},
        schema_versions={"odin_foundation": "1.0.0"},
        params=manifest_config, group=spec["feed_policy"], pair_id=None,
        notes="纯虚拟线：不含真实平台数据；created_at 为确定性占位值",
    )
    bundle = CanonicalBundle(
        bundle_id=f"bundle-{sid.lower()}-{content_hash(manifest_config, length=12)}",
        manifest=manifest, spaces=(space,), roles=roles,
        agents=tuple(agents), opinions=tuple(states), issues=issues, claims=claims,
        edges=edges, contents=tuple(contents),
        snapshots=(Snapshot(
            snapshot_id="snap-000000", step=0, space_id=space.space_id,
            states=tuple(states), timestamp=0,
            metrics={"n_agents": n_agents, "n_edges": len(edges),
                     "initial_distribution": spec["initial_distribution"],
                     "snapshot_type": "S0_initial"},
        ),),
    )
    validation = bundle.validate()
    report = validation.to_dict()
    distribution_checks = {
        dims[d]["dim_id"]: _numeric_summary([row[d] for row in design_vectors])
        for d in range(n_dims)
    }
    probe = draw_design_vector(
        dist_spec, n_dims, 0, random.Random(derive_seed(seed, "seed-difference-probe"))
    )
    seed_probe_differs = probe != design_vectors[0]
    family_ok = (
        distribution_checks[dims[0]["dim_id"]]["min"] >= -1.0
        and distribution_checks[dims[0]["dim_id"]]["max"] <= 1.0
    )
    validation_report = {
        "report_version": "odin_unreal.scenario_validation.v1",
        "scenario_id": sid,
        "data_origin": "synthetic_only",
        "foundation_validation": report,
        "distribution_checks": distribution_checks,
        "matrix_separation": {
            "Sigma_issue_sample_covariance_design_range": _covariance(design_vectors),
            "C_issue_configured_dynamic_coupling": spec["issue_coupling"],
            "A_issue_semantic_cooccurrence": "not_produced_optional",
            "note": "初始协方差与动态耦合矩阵分开登记，不互相替代",
        },
        "network_checks": network_stats,
        "boundary_checks": {
            "opinion_values_in_engine_range": all(
                0.0 <= v <= 1.0 for row in vectors for v in row
            ),
            "no_missing_opinions": all(state.is_complete for state in states),
            "no_real_platform_fields": True,
            "no_empirically_calibrated_parameters": True,
            "self_loops": network_stats["self_loops"],
            "duplicate_edges": network_stats["duplicate_edges"],
        },
        "reproducibility": {
            "derived_seeds": seeds,
            "different_seed_probe_differs": seed_probe_differs,
            "bundle_fingerprint": content_hash({
                "agents": [item.to_dict() for item in agents],
                "opinions": [item.to_dict() for item in states],
                "edges": [item.to_dict() for item in edges],
                "contents": [item.to_dict() for item in contents],
            }, length=24),
        },
        "gate_V1": {
            "ok": report["ok"] and network_stats["self_loops"] == 0
            and network_stats["duplicate_edges"] == 0 and family_ok and seed_probe_differs,
            "criteria": "Foundation 校验 + 值域 + 无自环/重复边 + 不同 seed 样本不同",
        },
    }

    out_dir = out_root / "scenarios" / sid
    for directory in (out_dir, out_dir / "initial", out_dir / "platform",
                      out_root / "world"):
        directory.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "bundle.json", bundle)
    write_jsonl(out_dir / "bundle.jsonl", [
        {"entity": "manifest", "record": manifest.to_dict()},
        *({"entity": kind, "record": record.to_dict()}
          for kind, record in _iter_bundle_entities(bundle)),
    ], atomic=True)
    write_json(out_dir / "run_manifest.json", manifest)
    write_json(out_dir / "config_resolved.json", {
        "scenario": spec, "manifest_config": manifest_config,
    })
    write_json(out_dir / "validation_report.json", validation_report)
    write_json(out_dir / "content_meta.json", content_meta)
    write_json(out_root / "world" / "fact_base.json", fact_base)
    write_jsonl(out_dir / "initial" / "agents.jsonl", agent_rows, atomic=True)
    write_jsonl(out_dir / "initial" / "opinions.jsonl", opinion_rows, atomic=True)
    write_jsonl(out_dir / "initial" / "network_nodes.jsonl", [
        {"agent_id": aid, "group_id": blocks[i], "role_type": agents[i].role_id}
        for i, aid in enumerate(agent_ids)
    ], atomic=True)
    write_jsonl(out_dir / "initial" / "network_edges.jsonl", [
        {"source_id": edge.src_id, "target_id": edge.dst_id,
         "edge_type": edge.edge_type, "weight": edge.weight,
         "created_round": edge.valid_from, "active": True,
         "cross_block": edge.attributes.get("cross_block")}
        for edge in edges
    ], atomic=True)
    write_json(out_dir / "initial" / "issues.json", {
        "space": space.to_dict(),
        "issues": [item.to_dict() for item in issues],
        "claims": [item.to_dict() for item in claims],
    })
    write_jsonl(out_dir / "initial" / "initial_posts.jsonl", content_rows, atomic=True)
    write_json(out_dir / "platform" / "feed_policy.json", {
        "policy": spec["feed_policy"],
        "available_policies": ["F0_chronological", "F1_popularity",
                               "F2_personalized", "F3_diversity"],
        "exposure_budget_per_agent_round": spec["exposure_budget_per_agent_round"],
        "ranking_components": ["Rel_ij", "Pop_j_lagged", "Recency_j",
                               "Quality_j", "BridgeValue_ij", "Novelty_ij"],
        "score_parts_must_be_logged": True,
        "note": "模拟排序算法，不是对任何现实平台推荐算法的复原",
        "data_origin": "synthetic_only",
    })
    return {
        "scenario_id": sid, "scenario_dir": out_dir.relative_to(out_root).as_posix(),
        "materialized": True, "bundle_id": bundle.bundle_id,
        "run_id": manifest.run_id, "scenario_seed": seed,
        "n_agents": n_agents, "n_dims": n_dims, "n_edges": len(edges),
        "gate_V1_ok": validation_report["gate_V1"]["ok"],
        "foundation_validation_errors": report["n_errors"],
    }


def _iter_bundle_entities(bundle: CanonicalBundle):
    for kind, record in bundle.iter_entities():
        yield kind, record


def scenario_definitions(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    master = int(config["master_seed"])
    materialize = set(config["materialize_scenarios"])
    defs: list[dict[str, Any]] = []
    for sid, title, distribution, network, profile, coupling, feed in SCENARIO_TABLE:
        params = dict(_network_params(profile))
        params.update({"er_p": config["network"]["er_p"],
                       "ba_m": config["network"]["ba_m"],
                       "ws_k": config["network"]["ws_k"],
                       "ws_rewire": config["network"]["ws_rewire"]})
        defs.append({
            "scenario_id": sid, "title": title, "track": "V_synthetic_only",
            "initial_distribution": distribution, "network_kind": network,
            "network_profile": profile, "network_params": params,
            "issue_coupling_id": coupling, "issue_coupling": dict(COUPLING[coupling]),
            "feed_policy": feed,
            "exposure_budget_per_agent_round": int(config["exposure_budget_per_agent_round"]),
            "n_agents": int(config["n_agents"]), "n_dims": int(config["n_dims"]),
            "n_issues": int(config["n_issues"]), "n_rounds": int(config["n_rounds"]),
            "master_seed": master, "scenario_seed": derive_seed(master, "synthetic-only", sid),
            "materialized": sid in materialize,
            "data_origin": "synthetic_only", "parameter_origin": "design_scenario",
        })
    return defs


def parameter_registry(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    def add(parameter_id: str, definition: str, unit: str, value: Any,
            source_type: str, source_reference: str, reason: str) -> None:
        rows.append({
            "parameter_id": parameter_id, "definition": definition, "unit": unit,
            "value": value, "source_type": source_type,
            "source_reference": source_reference, "reason": reason,
            "changed_in_experiment": False,
        })
    add("master_seed", "主随机种子，派生全部子流", "int", config["master_seed"],
        "engineering_default", "v0.3 §23.1", "可复现性锚点")
    add("n_agents", "虚拟 Agent 数量", "agents", config["n_agents"],
        "design_scenario", "v0.3 §30.1 MVP", "工程起点，非理论标准")
    add("n_dims", "意见维度数", "dimensions", config["n_dims"],
        "design_scenario", "v0.3 §30.1 MVP", "每维有独立正负锚点")
    add("n_rounds", "仿真轮数", "rounds", config["n_rounds"],
        "engineering_default", "pilot", "所有对照组终止轮次一致")
    for name, weight in ROLE_MIXTURE.items():
        add(f"role_mixture.{name}", "虚拟角色比例", "share", weight,
            "design_scenario", "v0.3 §22.2 / §31 示例结构", "角色是行为设定，不代表人格")
    for name in ROLE_VECTOR_FIELDS:
        add(f"role_vector.{name}", "8 维行为倾向（Beta(2,2) 边缘）", "[0,1]", "beta(2,2)",
            "design_scenario", "v0.3 §22.2", "不能声称是人类真实分布")
    for distribution in DISTRIBUTIONS:
        add(f"initial_distribution.{distribution}", "初始意见分布族", "distribution",
            DISTRIBUTIONS[distribution]["family"], "design_scenario",
            "v0.3 §22.3", "人工情景，不是现实社会意见分布")
    for coupling in COUPLING:
        add(f"C_issue.{coupling}", "动态跨维耦合矩阵条目", "float",
            COUPLING[coupling]["value"], "design_scenario", "v0.3 §22.5",
            "与初始协方差 Sigma_issue 分开登记")
    add("exposure_budget_per_agent_round", "每 Agent 每轮曝光预算", "posts",
        config["exposure_budget_per_agent_round"], "design_scenario",
        "v0.3 §25.2", "保证排序效应与总曝光量效应不混淆")
    return rows


def build_virtual_data(out_root: str | Path, config: Mapping[str, Any]) -> dict[str, Any]:
    """构造 ``data/unreal_structure_data``；不使用任何真实数据作为输入。"""
    root = Path(out_root)
    root.mkdir(parents=True, exist_ok=True)
    definitions = scenario_definitions(config)
    summaries: list[dict[str, Any]] = []
    for spec in definitions:
        if spec["materialized"]:
            summaries.append(build_scenario(spec, config, root))
    index = {
        "index_version": INDEX_VERSION,
        "master_seed": config["master_seed"],
        "track": "V_synthetic_only",
        "data_origin": "synthetic_only",
        "n_scenarios_registered": len(definitions),
        "n_scenarios_materialized": len(summaries),
        "note": "未 materialize 的场景只登记定义与派生种子，不生成数据",
        "scenarios": [
            {**spec, "summary": next(
                (item for item in summaries
                 if item["scenario_id"] == spec["scenario_id"]), None
            )}
            for spec in definitions
        ],
    }
    write_json(root / "scenario_index.json", index)
    write_parameter_registry(parameter_registry(config), root / "parameter_registry.csv")
    write_json(root / "baselines" / "virtual_baseline.json", {
        "baseline_version": "odin_unreal.virtual_baseline.v1",
        "data_origin": "synthetic_only",
        "track": "V_synthetic_only",
        "n_materialized": len(summaries),
        "usage_boundary": [
            "只能支持『在所定义的模型条件下』的机制结论",
            "不能单独支持现实平台效果或真实人群行为预测",
            "参数不得标记为 empirically_calibrated",
        ],
    })
    gates = {
        "V1_generator_verification": {
            "ok": bool(summaries) and all(item["gate_V1_ok"] for item in summaries),
            "per_scenario": {item["scenario_id"]: item["gate_V1_ok"] for item in summaries},
        },
        "G1_data_admission": {
            "ok": bool(summaries) and all(
                item["foundation_validation_errors"] == 0 for item in summaries
            ),
            "forbid_null_to_zero": True,
            "no_real_platform_fields": True,
        },
        "G2_projection_validity": {
            "ok": None, "status": "not_applicable",
            "reason": "纯虚拟线意见值由设计分布直接生成，不需要文本立场投影",
        },
    }
    manifest = {
        "manifest_version": "odin_unreal.build_manifest.v1",
        "generator_version": GENERATOR_VERSION,
        "design_reference": "ODIN_完整仿真实验设计与阶段实施路线图_v0.3_含纯虚拟实验线.md",
        "master_seed": config["master_seed"],
        "tracks": ["V_synthetic_only"],
        "created_at_policy": "deterministic; no wall-clock field in build manifest",
        "gates": gates,
        "limitations": [
            "不使用任何真实帖子、评论、用户属性或经验分布",
            "参数仅标注 design_scenario / engineering_default",
            "Sigma_issue 与 C_issue 分开登记，不互相替代",
            "Parquet 未生成（不引入 pyarrow 硬依赖）；以 JSON/JSONL/CSV 交付",
        ],
        "outputs": [],
    }
    write_json(root / "validation_report.json", {
        "report_version": "odin_unreal.validation_report.v1",
        "gates": gates,
        "notes": ["本管线只完成虚拟输入构造与准入，不执行仿真实验"],
    })
    files = sorted(path for path in root.rglob("*") if path.is_file())
    outputs = [
        {"path": path.relative_to(root).as_posix(),
         "bytes": path.stat().st_size, "sha256": sha256_file(path)}
        for path in files
    ]
    manifest["outputs"] = outputs
    write_json(root / "build_manifest.json", manifest)
    return {
        "out_root": root.as_posix(),
        "n_scenarios": len(summaries),
        "n_files": len(outputs) + 1,
        "gates": gates,
        "scenarios": summaries,
    }
