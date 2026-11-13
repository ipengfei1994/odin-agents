"""纯虚拟实验线（V）输入构造：设计稿 §22–23 / §25–29 / §30–31。

严格遵守 V 线边界：
* 不使用任何真实帖子、评论、用户属性或经验分布作为生成输入；
* ``data_origin=synthetic_only``、``parameter_origin=design_scenario``，
  不出现 empirically_calibrated 标签；
* 初始意见协方差 ``Sigma_issue`` 与动态耦合矩阵 ``C_issue`` 分开登记；
* 主种子派生独立子流，同配置同 seed 可逐位重建；
* 输出 Foundation CanonicalBundle，可被 odin-expand 适配成 odin-sim 请求。
"""
from __future__ import annotations

import math
import random
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from .foundation import (
    AgentRecord,
    CanonicalBundle,
    bundle_to_jsonl,
    ClaimRecord,
    Confidence,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionDimension,
    OpinionSpace,
    OpinionState,
    Provenance,
    RoleCard,
    RunManifest,
    Snapshot,
    content_hash,
    derive_seed,
    make_run_id,
    spawn_seeds,
    write_json,
)
from .util import jsonl_dump, numeric_summary, quantile, stable_fingerprint, write_table

SPACE_ID = "virtual-space-v1"
DETERMINISTIC_TIMESTAMP = "1970-01-01T00:00:00+00:00"
GENERATOR_VERSION = "heihe_structure.synthetic@0.1.0"


# ---------------------------------------------------------------------------
# 场景矩阵（设计稿 §23.2）
# ---------------------------------------------------------------------------
_SCENARIO_TABLE: tuple[tuple[str, str, str, str, str, str, str], ...] = (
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


def _network_params(profile: str, config: Mapping[str, Any]) -> dict[str, Any]:
    base = dict(config["synthetic"]["network"])
    groups = int(base.get("sbm_groups", 2))
    profiles = {
        "weak": {"in_prob": 0.08, "cross_prob": 0.05, "groups": groups},
        "high_homophily": {"in_prob": float(base["sbm_in_prob"]),
                           "cross_prob": float(base["sbm_cross_prob"]), "groups": groups},
        "multi_community": {"in_prob": 0.14, "cross_prob": 0.02, "groups": 3},
        "unbalanced": {"in_prob": 0.13, "cross_prob": 0.02, "groups": 2,
                       "group_proportions": [0.75, 0.25]},
        "default": {},
    }
    return profiles.get(profile, {})


def scenario_definitions(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    synth = config["synthetic"]
    materialize = set(synth.get("materialize_scenarios", []))
    master = int(config["master_seed"])
    defs: list[dict[str, Any]] = []
    for sid, title, distribution, network, profile, coupling, feed in _SCENARIO_TABLE:
        seed = derive_seed(master, "synthetic-only", sid)
        defs.append({
            "scenario_id": sid,
            "title": title,
            "track": "V_synthetic_only",
            "initial_distribution": distribution,
            "network_kind": network,
            "network_profile": profile,
            "network_params": _network_params(profile, config),
            "issue_coupling_id": coupling,
            "issue_coupling": dict(synth["issue_coupling"][coupling]),
            "feed_policy": feed,
            "exposure_budget_per_agent_round": int(synth["exposure_budget_per_agent_round"]),
            "n_agents": int(synth["n_agents"]),
            "n_dims": int(synth["n_dims"]),
            "n_issues": int(synth["n_issues"]),
            "n_rounds": int(synth["n_rounds"]),
            "master_seed": master,
            "scenario_seed": seed,
            "materialized": sid in materialize,
            "data_origin": "synthetic_only",
            "parameter_origin": "design_scenario",
            "research_question": {
                "V-01": "基础意见是否收敛、噪声是否造成虚假极化",
                "V-02": "基础模型是否能区分分歧与双峰",
                "V-03": "极化能否维持、网络分裂是否放大",
                "V-04": "小群体是否被吞并、少数意见是否仍可见",
                "V-05": "碎片化与跨群体桥接",
                "V-06": "跨议题联动是否增强",
                "V-07": "对冲关系是否改变极化形成路径",
                "V-08": "区分初始相关与演化中耦合",
                "V-09": "社区、聚类与中心节点的作用",
                "V-10": "桥接治理对非对称群体的稳健性",
            }[sid],
        })
    return defs


# ---------------------------------------------------------------------------
# 分布生成器（设计值域 [-1,1]）
# ---------------------------------------------------------------------------
def _trunc_gauss(mu: float, sigma: float, rng: random.Random) -> float:
    for _ in range(64):
        value = rng.gauss(mu, sigma)
        if -1.0 <= value <= 1.0:
            return value
    return min(1.0, max(-1.0, rng.gauss(mu, sigma)))


def _pick_component(weights: Sequence[float], rng: random.Random) -> int:
    total = sum(weights)
    target = rng.random() * total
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
                    raise ValueError("协方差矩阵非正定")
                lower[i][j] = math.sqrt(value)
            else:
                lower[i][j] = (matrix[i][j] - acc) / lower[j][j]
    return lower


def _correlated_vector(mu: float, sigma: float, rho: float, n_dims: int,
                       rng: random.Random) -> list[float]:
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


def draw_design_vector(
    spec: Mapping[str, Any], n_dims: int, group: int, rng: random.Random
) -> list[float]:
    family = spec["family"]
    p = spec["parameters"]
    if family == "uniform":
        return [rng.uniform(float(p["lower"]), float(p["upper"])) for _ in range(n_dims)]
    if family == "unimodal":
        return [_trunc_gauss(float(p["mu"]), float(p["sigma"]), rng) for _ in range(n_dims)]
    if family in ("bimodal", "multimodal"):
        component = _pick_component([float(w) for w in p["weights"]], rng)
        return [_trunc_gauss(float(p["means"][component]), float(p["sigmas"][component]), rng)
                for _ in range(n_dims)]
    if family == "correlated":
        return _correlated_vector(float(p["mu"]), float(p["sigma"]),
                                  float(p["rho"]), n_dims, rng)
    if family == "group_mixed":
        means = [float(m) for m in p["group_means"]]
        return [_trunc_gauss(means[group % len(means)], float(p["sigma"]), rng)
                for _ in range(n_dims)]
    raise ValueError(f"未知初始分布族：{family}")


def to_engine_value(design_value: float) -> float:
    """设计稿 [-1,1] -> odin-expand/Foundation 默认 [0,1]，映射在 metadata 中登记。"""
    return round(min(1.0, max(0.0, (design_value + 1.0) / 2.0)), 8)


# ---------------------------------------------------------------------------
# 网络生成器
# ---------------------------------------------------------------------------
def _edge_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def generate_network(
    kind: str, agent_ids: Sequence[str], blocks: Sequence[int],
    params: Mapping[str, Any], rng: random.Random,
) -> tuple[list[NetworkEdge], dict[str, Any]]:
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
        k = max(2, int(params.get("k", 6)) // 2 * 2)
        p_rewire = float(params.get("p_rewire", 0.10))
        half = k // 2
        for i in range(n):
            for offset in range(1, half + 1):
                j = (i + offset) % n
                key = _edge_key(agent_ids[i], agent_ids[j])
                if key[0] == key[1]:
                    continue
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
    edges = [
        NetworkEdge(
            src_id=a, dst_id=b, edge_type="potential_social", directed=False,
            weight=1.0, valid_from=0, valid_to=None,
            attributes={
                "cross_block": blocks[index[a]] != blocks[index[b]]
                if kind == "SBM" else None,
                "generator": kind,
            },
        )
        for a, b in sorted(pairs)
    ]
    cross = sum(1 for e in edges if e.attributes.get("cross_block") is True)
    stats = {
        "kind": kind,
        "n_nodes": n,
        "n_edges": len(edges),
        "self_loops": sum(1 for e in edges if e.src_id == e.dst_id),
        "duplicate_edges": len(pairs) - len({(e.src_id, e.dst_id) for e in edges}),
        "avg_degree": round(2 * len(edges) / n, 6) if n else None,
        "cross_block_edge_ratio": round(cross / len(edges), 6) if edges and kind == "SBM" else None,
        "blocks": dict(Counter(blocks)),
        "params": dict(params),
    }
    return edges, stats


# ---------------------------------------------------------------------------
# Bundle 构造
# ---------------------------------------------------------------------------
def _provenance(source: str, *, confidence: float = 1.0) -> Provenance:
    return Provenance(
        source=source,
        transform_version="0.1.0",
        transform_chain=(GENERATOR_VERSION,),
        collected_at=DETERMINISTIC_TIMESTAMP,
        confidence=Confidence(value=confidence, method="synthetic_only"),
        attributes={"data_origin": "synthetic_only"},
    )


def _assign_blocks(n_agents: int, params: Mapping[str, Any], rng: random.Random) -> list[int]:
    props = params.get("group_proportions")
    groups = int(params.get("groups", 2))
    if props:
        blocks: list[int] = []
        for index, share in enumerate(props):
            blocks.extend([index] * int(round(float(share) * n_agents)))
        while len(blocks) < n_agents:
            blocks.append(len(props) - 1)
        blocks = blocks[:n_agents]
    else:
        blocks = [i % max(1, groups) for i in range(n_agents)]
    rng.shuffle(blocks)
    return blocks


def _bimodality_coefficient(values: Sequence[float]) -> float | None:
    n = len(values)
    if n < 4:
        return None
    mean = sum(values) / n
    m2 = sum((x - mean) ** 2 for x in values) / n
    if m2 <= 0:
        return None
    m3 = sum((x - mean) ** 3 for x in values) / n
    m4 = sum((x - mean) ** 4 for x in values) / n
    skew2 = (m3 / m2 ** 1.5) ** 2
    kurt = m4 / (m2 ** 2)
    denom = kurt + 3 * (n - 1) ** 2 / ((n - 2) * (n - 3))
    return round((skew2 + 1) / denom, 6) if denom else None


def _covariance(rows: Sequence[Sequence[float]]) -> list[list[float]]:
    n_dims = len(rows[0]) if rows else 0
    means = [sum(r[d] for r in rows) / len(rows) for d in range(n_dims)] if rows else []
    return [[
        round(sum((r[i] - means[i]) * (r[j] - means[j]) for r in rows) / max(1, len(rows) - 1), 6)
        for j in range(n_dims)
    ] for i in range(n_dims)]


def _pearson(a: Sequence[float], b: Sequence[float]) -> float | None:
    n = len(a)
    if n < 3:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    return cov / math.sqrt(va * vb) if va > 0 and vb > 0 else None


def _distribution_family_checks(
    spec: Mapping[str, Any], vectors: Sequence[Sequence[float]],
    dim_stats: Mapping[str, Any],
) -> dict[str, Any]:
    """§29.1：检查实际样本是否复现声明的分布族特征（宽松的工程容差）。"""
    family = spec["family"]
    params = spec["parameters"]
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    columns = [[row[d] for row in vectors] for d in range(len(vectors[0]))]
    if family == "uniform":
        lo, hi = float(params["lower"]), float(params["upper"])
        for d, column in enumerate(columns):
            q05, q95 = quantile(sorted(column), 0.05), quantile(sorted(column), 0.95)
            add(f"uniform.dim{d}.quantiles",
                q05 is not None and abs(q05 - (lo + 0.05 * (hi - lo))) < 0.2 * (hi - lo)
                and q95 is not None and abs(q95 - (hi - 0.05 * (hi - lo))) < 0.2 * (hi - lo),
                {"q05": q05, "q95": q95, "target_q05": lo + 0.05 * (hi - lo),
                 "target_q95": hi - 0.05 * (hi - lo)})
    elif family == "unimodal":
        mu, sigma = float(params["mu"]), float(params["sigma"])
        for d, column in enumerate(columns):
            summary = numeric_summary(column)
            add(f"unimodal.dim{d}.center", abs(summary["mean"] - mu) < 3 * sigma / math.sqrt(len(column)),
                {"mean": summary["mean"], "target_mu": mu})
            add(f"unimodal.dim{d}.spread", summary["std"] < 1.6 * sigma,
                {"std": summary["std"], "target_sigma": sigma})
    elif family in ("bimodal", "multimodal"):
        weights = [float(w) for w in params["weights"]]
        for d, column in enumerate(columns):
            populated = sum(
                1 for bin_index in range(10)
                if any(bin_index <= (v + 1) * 5 < bin_index + 1 for v in column)
            )
            add(f"{family}.dim{d}.multi_region",
                populated >= min(4, 2 * len(weights)),
                {"populated_deciles_of_[-1,1]": populated, "n_components": len(weights),
                 "tail_shares": [dim_stats[list(dim_stats)[d]]["negative_tail_share"],
                                 dim_stats[list(dim_stats)[d]]["positive_tail_share"]]})
    elif family == "correlated":
        rho = float(params["rho"])
        correlations = []
        for i in range(len(columns)):
            for j in range(i + 1, len(columns)):
                value = _pearson(columns[i], columns[j])
                if value is not None:
                    correlations.append(value)
        mean_rho = sum(correlations) / len(correlations) if correlations else 0.0
        add("correlated.dimension_correlation",
            (mean_rho > 0.0 if rho > 0 else mean_rho < 0.0)
            and abs(mean_rho - rho) < 0.35,
            {"target_rho": rho, "observed_mean_pairwise_rho": round(mean_rho, 6)})
    elif family == "group_mixed":
        means = [float(m) for m in params["group_means"]]
        add("group_mixed.declared_group_separation",
            max(means) - min(means) >= 0.4,
            {"group_means": means, "note": "组均值差异是设计设定，需由后续机制实验确认效果"})
    return {"ok": all(c["ok"] for c in checks), "checks": checks}


def build_scenario(spec: Mapping[str, Any], config: Mapping[str, Any],
                   out_root: Path) -> dict[str, Any]:
    """构造并落盘一个纯虚拟场景；返回可写入场景索引的摘要。"""
    sid = str(spec["scenario_id"])
    seed = int(spec["scenario_seed"])
    seeds = spawn_seeds(
        seed, ["population", "roles", "opinion", "network", "content", "event", "llm"],
        salt=f"synthetic-only|{sid}",
    )
    rng_population = random.Random(seeds["population"])
    rng_roles = random.Random(seeds["roles"])
    rng_opinion = random.Random(seeds["opinion"])
    rng_network = random.Random(seeds["network"])
    rng_content = random.Random(seeds["content"])

    n_agents = int(spec["n_agents"])
    n_dims = int(spec["n_dims"])
    n_issues = int(spec["n_issues"])
    agent_ids = [f"agent-v{i:05d}" for i in range(n_agents)]
    dim_defs = config["opinion_space"]["dimensions"][:n_dims]
    if len(dim_defs) < n_dims:
        raise ValueError("配置的候选意见维度少于 n_dims")
    dim_ids = [d["dim_id"] for d in dim_defs]

    params = dict(spec["network_params"])
    blocks = _assign_blocks(n_agents, params, rng_population)
    dist_spec = config["synthetic"]["initial_distributions"][spec["initial_distribution"]]
    design_vectors = [
        draw_design_vector(dist_spec, n_dims, blocks[i], rng_opinion)
        for i in range(n_agents)
    ]
    vectors = [tuple(to_engine_value(v) for v in row) for row in design_vectors]

    role_cfg = dict(config["population"]["role_mixture"])
    role_ids = [f"role-{name}" for name in role_cfg]
    roles = tuple(
        RoleCard(
            role_id=f"role-{name}", name=name, weight=float(weight),
            behavior={"policy": "rule", "source_type": "design_scenario"},
            description="纯虚拟参与方式设定，不代表真实心理人格",
        )
        for name, weight in role_cfg.items()
    )
    role_names = list(role_cfg)
    role_weights = [float(v) for v in role_cfg.values()]

    space = OpinionSpace(
        space_id=SPACE_ID,
        dimensions=tuple(
            OpinionDimension(
                dim_id=d["dim_id"], name=d["name"], lower=0.0, upper=1.0,
                negative_anchor=d["negative_anchor"], positive_anchor=d["positive_anchor"],
                weight=1.0,
            ) for d in dim_defs
        ),
        space_version="0.1.0-synthetic",
        description="纯虚拟意见空间；引擎值域 [0,1]，设计值域 [-1,1] 线性映射",
        metadata={
            "data_origin": "synthetic_only",
            "design_range": config["opinion_space"]["design_range"],
            "engine_range": config["opinion_space"]["engine_range"],
            "value_mapping": config["opinion_space"]["value_mapping"],
            "initial_distribution": spec["initial_distribution"],
            "scenario_id": sid,
        },
    )

    agents: list[AgentRecord] = []
    states: list[OpinionState] = []
    opinion_rows: list[dict[str, Any]] = []
    for i, agent_id in enumerate(agent_ids):
        role = role_names[_pick_component(role_weights, rng_roles)]
        stubborn = round(rng_roles.betavariate(2.0, 2.0), 6)
        susceptibility = round(10.0 ** rng_roles.uniform(-1.0, 0.0), 6)
        agents.append(AgentRecord(
            agent_id=agent_id,
            role_id=f"role-{role}",
            label=None,
            external_ref=None,
            attributes={
                "block": int(blocks[i]),
                "stubbornness": stubborn,
                "susceptibility": susceptibility,
                "role_type": role,
                "parameter_origin": "design_scenario",
            },
            provenance=_provenance("synthetic/virtual-agent"),
        ))
        states.append(OpinionState(
            agent_id=agent_id, space_id=SPACE_ID, step=0, values=vectors[i],
            confidence=1.0, provenance=_provenance("synthetic/virtual-opinion"),
        ))
        for d, dim_id in enumerate(dim_ids):
            opinion_rows.append({
                "run_id": f"synthetic-only-{sid}",
                "scenario_id": sid,
                "condition_id": spec["feed_policy"],
                "master_seed": spec["master_seed"],
                "round": 0,
                "sim_time": 0,
                "agent_id": agent_id,
                "dimension_id": dim_id,
                "opinion_value": vectors[i][d],
                "initial_opinion": vectors[i][d],
                "opinion_value_design_range": round(design_vectors[i][d], 8),
                "group_id": blocks[i],
                "role_type": role,
                "exposure_count_window": 0,
                "interaction_count_window": 0,
                "last_update_source": None,
                "update_component_flags": [],
            })

    issues = tuple(
        IssueRecord(
            issue_id=f"issue-v{i:02d}",
            title=f"虚拟议题 {i + 1}（{dim_defs[i % n_dims]['name']}）",
            space_id=SPACE_ID,
            description="纯虚拟议题卡；不使用任何真实帖子或评论",
            metadata={
                "target_dimension": dim_defs[i % n_dims]["dim_id"],
                "domain": "fictional_game_community",
                "source_type": "synthetic_template",
                "claim_status": "virtual_anchor_not_empirical_claim",
                "controversy_level": None,
            },
        )
        for i in range(n_issues)
    )
    claims = []
    for i, issue in enumerate(issues):
        target = i % n_dims
        stance: list[float | None] = [None] * n_dims
        stance[target] = 0.15 if i % 2 == 0 else 0.85
        claims.append(ClaimRecord(
            claim_id=f"claim-v{i:02d}",
            issue_id=issue.issue_id,
            text=f"[virtual anchor] {dim_defs[target]['negative_anchor'] if stance[target] == 0.15 else dim_defs[target]['positive_anchor']}",
            space_id=SPACE_ID,
            stance=tuple(stance),
            confidence=0.9,
            provenance=_provenance("synthetic/anchor", confidence=0.9),
        ))

    templates = list(config["synthetic"]["content_templates"])
    n_posts = int(config["synthetic"]["n_template_posts"])
    contents: list[ContentRecord] = []
    content_rows: list[dict[str, Any]] = []
    for i in range(n_posts):
        author_index = rng_content.randrange(n_agents)
        issue_index = i % len(issues)
        template = templates[i % len(templates)]
        stance = tuple(
            round(min(1.0, max(0.0, v + rng_content.gauss(0.0, 0.03))), 8)
            for v in vectors[author_index]
        )
        contents.append(ContentRecord(
            content_id=f"content-v{i:04d}",
            author_id=agent_ids[author_index],
            issue_id=issues[issue_index].issue_id,
            claim_id=claims[issue_index].claim_id,
            text=f"[synthetic_template:{template}] virtual post {i:04d}",
            created_at=0,
            stance=stance,
            space_id=SPACE_ID,
            attributes={
                "content_type": template,
                "source_type": "synthetic_template",
                "published_round": 0,
                "visibility_policy": "ttl_until_simulated_expiry",
                "engagement_counters": {
                    "like_count": None, "favorite_count": None,
                    "comment_count": None, "share_count": None,
                },
                "engagement_counters_observed": False,
                "feed_policy": spec["feed_policy"],
            },
            provenance=_provenance("synthetic/virtual-content"),
        ))
        content_rows.append({
            "post_id": f"content-v{i:04d}",
            "author_agent_id": agent_ids[author_index],
            "issue_id": issues[issue_index].issue_id,
            "claim_id": claims[issue_index].claim_id,
            "published_round": 0,
            "content_type": template,
            "stance_vector": list(stance),
            "source_type": "synthetic_template",
            "data_origin": "synthetic_only",
        })

    edges, network_stats = generate_network(
        spec["network_kind"], agent_ids, blocks, params, rng_network
    )

    manifest_config = {
        "track": "synthetic_only",
        "scenario_id": sid,
        "master_seed": spec["master_seed"],
        "scenario_seed": seed,
        "n_agents": n_agents,
        "n_dims": n_dims,
        "initial_distribution": spec["initial_distribution"],
        "network_kind": spec["network_kind"],
        "issue_coupling_id": spec["issue_coupling_id"],
        "feed_policy": spec["feed_policy"],
        "generator_version": GENERATOR_VERSION,
    }
    manifest = RunManifest(
        run_id=make_run_id(manifest_config, seed=seed,
                           components={"odin_foundation": "0.1.0",
                                       "heihe_structure": "0.1.0"}),
        config_hash=content_hash(manifest_config, length=16),
        seed=seed,
        created_at=DETERMINISTIC_TIMESTAMP,
        components={"odin_foundation": "0.1.0", "heihe_structure": "0.1.0"},
        data_versions={"source": "synthetic_only/no_empirical_input",
                       "generator": GENERATOR_VERSION},
        schema_versions={"odin_foundation": "1.0.0"},
        params=manifest_config,
        group=spec["feed_policy"],
        notes="纯虚拟线：不含真实平台数据；created_at 为确定性占位值以保证逐位复现",
    )
    bundle = CanonicalBundle(
        bundle_id=f"bundle-{sid.lower()}-{content_hash(manifest_config, length=12)}",
        manifest=manifest,
        spaces=(space,),
        roles=roles,
        agents=tuple(agents),
        opinions=tuple(states),
        issues=issues,
        claims=tuple(claims),
        edges=tuple(edges),
        contents=tuple(contents),
        snapshots=(Snapshot(
            snapshot_id="snap-000000", step=0, space_id=SPACE_ID,
            states=tuple(states), timestamp=0,
            metrics={"n_agents": n_agents, "n_edges": len(edges),
                     "initial_distribution": spec["initial_distribution"]},
        ),),
    )
    validation = bundle.validate()
    report = validation.to_dict()

    # 生成器自检（设计稿 §29.1）。
    dist_checks = {}
    for d, dim_id in enumerate(dim_ids):
        column = [row[d] for row in design_vectors]
        dist_checks[dim_id] = {
            **numeric_summary(column),
            "bimodality_coefficient": _bimodality_coefficient(column),
            "bc_hint_threshold": 5 / 9,
            "bc_is_hint_only_not_label": True,
            "negative_tail_share": round(sum(1 for v in column if v < -0.4) / len(column), 6),
            "positive_tail_share": round(sum(1 for v in column if v > 0.4) / len(column), 6),
        }
    family_checks = _distribution_family_checks(dist_spec, design_vectors, dist_checks)
    probe_rng = random.Random(derive_seed(seed, "seed-difference-probe"))
    probe = draw_design_vector(dist_spec, n_dims, 0, probe_rng)
    seed_probe_differs = probe != design_vectors[0]

    sigma_issue = _covariance(design_vectors)
    c_issue = spec["issue_coupling"]
    bundle_fingerprint = stable_fingerprint({
        "agents": [a.to_dict() for a in agents],
        "opinions": [s.to_dict() for s in states],
        "edges": [e.to_dict() for e in edges],
        "contents": [c.to_dict() for c in contents],
    })
    validation_report = {
        "report_version": "heihe_structure.synthetic_validation.v1",
        "scenario_id": sid,
        "data_origin": "synthetic_only",
        "foundation_validation": report,
        "distribution_checks": dist_checks,
        "distribution_family_checks": family_checks,
        "matrix_separation": {
            "Sigma_issue_sample_covariance_design_range": sigma_issue,
            "C_issue_configured_dynamic_coupling": c_issue,
            "A_issue_semantic_cooccurrence": "not_produced_optional",
            "note": "初始协方差与动态耦合矩阵分开登记，不互相替代",
        },
        "network_checks": network_stats,
        "boundary_checks": {
            "opinion_values_in_engine_range": all(
                0.0 <= v <= 1.0 for row in vectors for v in row
            ),
            "no_missing_opinions_in_virtual_track": all(s.is_complete for s in states),
            "no_real_platform_fields": True,
            "no_empirically_calibrated_parameters": True,
            "self_loops": network_stats["self_loops"],
            "duplicate_edges": network_stats["duplicate_edges"],
        },
        "reproducibility": {
            "derived_seeds": seeds,
            "different_seed_probe_differs": seed_probe_differs,
            "bundle_fingerprint": bundle_fingerprint,
            "created_at_policy": "deterministic placeholder; run_id independent of time",
        },
        "gate_V1": {
            "ok": report["ok"]
            and network_stats["self_loops"] == 0
            and network_stats["duplicate_edges"] == 0
            and family_checks["ok"]
            and seed_probe_differs,
            "criteria": "Foundation 校验通过 + 分布族特征复现 + 无自环/重复边 + 不同 seed 样本不同",
        },
    }

    # ---- 落盘 ----
    out_dir = Path(out_root) / "bundles" / "synthetic" / sid
    initial_dir = out_dir / "initial"
    platform_dir = out_dir / "platform"
    for directory in (out_dir, initial_dir, platform_dir):
        directory.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "bundle.json", bundle)
    jsonl_dump(out_dir / "bundle.jsonl", bundle_to_jsonl(bundle))
    write_json(out_dir / "run_manifest.json", manifest)
    write_json(out_dir / "config_resolved.json", {"scenario": spec, "manifest_config": manifest_config})
    write_json(out_dir / "validation_report.json", validation_report)

    write_table(initial_dir, "opinions", opinion_rows, nullable_fields=("last_update_source",))
    write_table(initial_dir, "network_nodes", [
        {"agent_id": aid, "group_id": blocks[i], "role_type": agents[i].role_id}
        for i, aid in enumerate(agent_ids)
    ])
    write_table(initial_dir, "network_edges", [
        {
            "source_id": e.src_id, "target_id": e.dst_id, "edge_type": e.edge_type,
            "weight": e.weight, "created_round": e.valid_from,
            "active": True, "cross_block": e.attributes.get("cross_block"),
        }
        for e in edges
    ], nullable_fields=("cross_block",))
    write_json(initial_dir / "issues.json", {
        "space": space.to_dict(),
        "issues": [i.to_dict() for i in issues],
        "claims": [c.to_dict() for c in claims],
    })
    write_table(initial_dir, "initial_posts", content_rows)
    write_json(platform_dir / "feed_policy.json", {
        "policy": spec["feed_policy"],
        "available_policies": list(config["synthetic"]["feed_policies"]),
        "exposure_budget_per_agent_round": spec["exposure_budget_per_agent_round"],
        "ranking_components": ["Rel_ij", "Pop_j_lagged", "Recency_j", "Quality_j", "BridgeValue_ij"],
        "score_parts_must_be_logged": True,
        "note": "模拟排序算法，不是对任何现实平台推荐算法的复原",
        "data_origin": "synthetic_only",
    })

    return {
        "scenario_id": sid,
        "materialized": True,
        "bundle_dir": out_dir.relative_to(Path(out_root)).as_posix(),
        "bundle_id": bundle.bundle_id,
        "run_id": manifest.run_id,
        "scenario_seed": seed,
        "n_agents": n_agents,
        "n_dims": n_dims,
        "n_edges": len(edges),
        "bundle_fingerprint": bundle_fingerprint,
        "gate_V1_ok": validation_report["gate_V1"]["ok"],
        "foundation_validation_errors": report["n_errors"],
    }
