"""P2 真实分布校准与合成 Agent 初始化（设计稿 §P2 / §22.2 / §23.1）。

边界：
* 只从「可观测行为统计」做分层 bootstrap，不逐人复刻真实身份；
* 意见状态在人工标注/立场投影完成前全部为 ``None``，不伪造立场；
* 固执性、信任阈值等动力学参数由声明的分布独立生成，不从短评论臆测；
* 角色向量 8 维中只有 3 维可观测，其余 5 维保持缺失。
"""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .foundation import spawn_seeds
from .normalize import Normalized
from .util import numeric_summary, quantile, stable_fingerprint


ROLE_VECTOR_FIELDS = (
    "activity", "posting", "commenting", "helping", "evidence_orientation",
    "affect_expression", "cross_group_openness", "sharing",
)


@dataclass
class PopulationResult:
    agents: list[dict[str, Any]] = field(default_factory=list)
    opinion_states: list[dict[str, Any]] = field(default_factory=list)
    recipe: dict[str, Any] = field(default_factory=dict)
    report: dict[str, Any] = field(default_factory=dict)
    seeds: dict[str, int] = field(default_factory=dict)
    fingerprint: str = ""


def _sample_dynamics(spec: Mapping[str, Any], rng: random.Random) -> float | None:
    family = str(spec.get("distribution", ""))
    params = list(spec.get("parameters", []))
    if family == "beta" and len(params) >= 2:
        return round(rng.betavariate(float(params[0]), float(params[1])), 6)
    if family == "uniform" and len(params) >= 2:
        return round(rng.uniform(float(params[0]), float(params[1])), 6)
    if family == "constant" and params:
        return float(params[0])
    return None


def _weighted_pick(items: Sequence[str], weights: Sequence[float], rng: random.Random) -> str:
    total = sum(weights)
    if total <= 0:
        raise ValueError("分层权重和必须为正")
    target = rng.random() * total
    acc = 0.0
    for item, weight in zip(items, weights):
        acc += weight
        if target <= acc:
            return item
    return items[-1]


def build_population(
    normalized: Normalized,
    config: Mapping[str, Any],
    snapshot_hash: str,
) -> PopulationResult:
    pop_cfg = config["population"]
    master = int(config["master_seed"])
    seeds = spawn_seeds(
        master,
        ["population", "opinion", "role", "dynamics", "network", "content", "event", "llm"],
        salt=f"{config['snapshot_id']}|population",
    )
    rng_population = random.Random(seeds["population"])
    rng_role = random.Random(seeds["role"])
    rng_dynamics = random.Random(seeds["dynamics"])

    users = normalized.users
    if not users:
        raise ValueError("用户画像为空，无法做分层 bootstrap")

    by_stratum: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for user in users:
        by_stratum[str(user["activity_stratum"])].append(user)
    strata = sorted(by_stratum)
    weights = [float(len(by_stratum[s])) for s in strata]

    mixture = {k: float(v) for k, v in pop_cfg["role_mixture"].items()}
    role_names = sorted(mixture)
    role_weights = [mixture[k] for k in role_names]

    n_agents = int(pop_cfg["n_agents"])
    dim_ids = [d["dim_id"] for d in config["opinion_space"]["dimensions"]]
    observable = list(pop_cfg.get("observable_role_vector_fields", []))
    unobservable = list(pop_cfg.get("unobservable_role_vector_fields", []))
    dyn_specs = pop_cfg["dynamics_parameters"]

    result = PopulationResult(seeds=seeds)
    for index in range(n_agents):
        stratum = _weighted_pick(strata, weights, rng_population)
        donor = by_stratum[stratum][rng_population.randrange(len(by_stratum[stratum]))]
        role = _weighted_pick(role_names, role_weights, rng_role)
        agent_id = f"agent-p{index:05d}"
        behavior: dict[str, Any] = {}
        for field_name in ROLE_VECTOR_FIELDS:
            behavior[field_name] = (
                donor.get(field_name) if field_name in observable else None
            )
        dynamics = {
            key: _sample_dynamics(spec, rng_dynamics) for key, spec in dyn_specs.items()
        }
        behavior_observed = {
            f"{field_name}_observed": behavior[field_name] is not None
            for field_name in ROLE_VECTOR_FIELDS
        }
        result.agents.append({
            "agent_id": agent_id,
            "role_type": role,
            "data_origin": "empirically_anchored_synthetic",
            "parameter_origin": "empirical_aggregate + design_scenario",
            "calibration_status": "behavior_calibrated_opinion_pending",
            "source_stratum": stratum,
            "source_profile_anon_id": donor["anon_id"],
            "source_evidence_count": donor["evidence_count"],
            "source_profile_confidence": donor["profile_confidence"],
            "behavior_vector": behavior,
            "behavior_vector_observed_mask": behavior_observed,
            "dynamics_parameters": dynamics,
            "dynamics_parameter_origin": "design_scenario",
            "snapshot_sha256": snapshot_hash,
            "contains_real_user_identity": False,
        })
        # 意见状态：标注/投影完成前一律缺失，保留掩码与原因。
        result.opinion_states.append({
            "agent_id": agent_id,
            "space_id": config["opinion_space"]["space_id"],
            "step": 0,
            "values": [None] * len(dim_ids),
            "missing_mask": [True] * len(dim_ids),
            "confidence": None,
            "missing_reason": "not_observed",
            "calibration_status": "pending_projection",
            "last_update_source": None,
            "update_component_flags": [],
            "data_origin": "missing_not_fabricated",
        })

    # 抽样配方：可复现所需的最小信息，不含原始身份。
    result.recipe = {
        "recipe_version": "heihe_structure.sampling_recipe.v1",
        "method": "stratified_bootstrap_with_replacement",
        "master_seed": master,
        "derived_seeds": seeds,
        "seed_derivation": "odin_foundation.random.seeds.spawn_seeds (sha256 based)",
        "n_agents": n_agents,
        "n_source_profiles": len(users),
        "strata": {"names": strata, "counts": [len(by_stratum[s]) for s in strata]},
        "stratum_selection": "probability proportional to stratum size",
        "within_stratum_sampling": "uniform with replacement",
        "role_assignment": {"mixture": mixture, "source_type": "design_scenario"},
        "behavior_vector": {
            "observable_fields": observable,
            "unobservable_fields_kept_missing": unobservable,
            "source_type": "empirically_calibrated (observable behavior only)",
        },
        "dynamics_parameters_origin": "design_scenario / engineering_default",
        "opinion_initialization": "all missing; pending P1 annotation + projection",
        "identity_policy": "pseudonymous donors only; no raw user id or name exported",
        "source_snapshot_sha256": snapshot_hash,
        "opinion_stream": "reserved for P1 projection; not consumed during data construction",
    }

    # 初态报告：只检验可观测边际，意见分布校准留到 G2/G4。
    comparisons: dict[str, Any] = {}
    for field_name in observable:
        emp = sorted(float(u[field_name]) for u in users if u.get(field_name) is not None)
        syn = sorted(float(a["behavior_vector"][field_name]) for a in result.agents
                     if a["behavior_vector"].get(field_name) is not None)
        grid = [0.05, 0.25, 0.5, 0.75, 0.95]
        diffs = [
            abs((quantile(emp, p) or 0.0) - (quantile(syn, p) or 0.0)) for p in grid
        ]
        comparisons[field_name] = {
            "empirical": numeric_summary(emp),
            "synthetic": numeric_summary(syn),
            "quantile_grid": grid,
            "max_quantile_abs_diff": round(max(diffs) if diffs else 0.0, 6),
        }
    role_counts = Counter(a["role_type"] for a in result.agents)
    result.report = {
        "report_version": "heihe_structure.initial_state_report.v1",
        "n_agents": n_agents,
        "role_counts": dict(role_counts),
        "role_shares": {k: round(v / n_agents, 6) for k, v in role_counts.items()},
        "observable_marginal_comparison": comparisons,
        "opinion_state": {
            "n_dimensions": len(dim_ids),
            "n_missing": n_agents * len(dim_ids),
            "missing_rate": 1.0,
            "reason": "P1 人工标注与立场投影尚未完成；禁止用 0 / 随机值伪造初始意见",
        },
        "gate_G2_projection_validity": {
            "status": "deferred",
            "reason": "无人工标注集与投影器评测，不能声称量化效度通过",
        },
        "gate_G4_initial_population_calibration": {
            "status": "partially_evaluable",
            "behavior_marginals": "reported above",
            "opinion_marginals": "not_evaluable_missing",
            "ok": None,
        },
        "identity_check": {
            "raw_user_id_in_output": False,
            "raw_user_name_in_output": False,
            "agent_id_prefix": "agent-p (synthetic index)",
        },
    }
    result.fingerprint = stable_fingerprint({
        "agents": result.agents,
        "opinions": result.opinion_states,
        "recipe": result.recipe,
    })
    return result
