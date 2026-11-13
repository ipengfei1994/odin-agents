"""真实数据实验线的条件解析、Gate 判定与动力学配置。"""
from __future__ import annotations

from typing import Any, Mapping

from experiment_core.protocol import Condition, build_conditions, mechanism_overrides
from odin_expand.dynamics.config import ExpandConfig

FEED_TO_EXPAND = {
    "F0_chronological": "chronological",
    "F1_popularity": "engagement",
    "F2_personalized": "homophily",
    "F3_diversity": "homophily",
}

GOVERNANCE_DOSE = {
    "G0_none": 0,
    "G1_warning_only": 0,
    "G2_bridge_exposure": 3,
    "G3_cross_issue_bridge": 3,
    "G4_random_control": 3,
    "G5_fact_check": 3,
}


def conditions_for_line(config: Mapping[str, Any], line: str) -> list[Condition]:
    """R/H 两条线共享同一条件矩阵，只改变 track、Gate 与初始状态口径。"""
    if line not in ("R", "H"):
        raise ValueError("line 只能是 R 或 H")
    return build_conditions({**config, "track": config["track_by_line"][line]})


def calibration_conditions(conditions: list[Condition]) -> list[Condition]:
    return [item for item in conditions if item.run_split == "calibration"]


def evaluable_conditions(conditions: list[Condition]) -> list[Condition]:
    return [item for item in conditions if item.run_split != "calibration"]


def resolve_dynamics(plan_config: Mapping[str, Any], condition: Condition,
                     seed: int) -> ExpandConfig:
    """把实验条件翻译成 odin-expand 的 ExpandConfig（严格字段校验）。"""
    base = dict(plan_config["dynamics"])
    base.update({
        "n_steps": int(plan_config["n_rounds"]),
        "n_agents": int(plan_config["n_agents"]),
        "n_dims": int(plan_config["n_dims"]),
        "seed": int(seed),
        "feed_policy": FEED_TO_EXPAND[condition.feed_policy],
        "agent_policy": "rule" if condition.agent_backend == "A0_rule" else "llm",
        "governance_policy": "none",
        "beta_gov": 0.0,
        "bridge_strength": 0.0,
        "warning_threshold": float(
            plan_config["warning"].get("single_threshold", base["warning_threshold"])
        ),
    })
    if condition.mechanism_level != "ALL":
        base = mechanism_overrides(condition.mechanism_level, base)
    if condition.overrides:
        base.update(dict(condition.overrides))
    return ExpandConfig.from_mapping(base)


def condition_blocking_reasons(condition: Condition, *, line: str,
                              gate: Mapping[str, Any]) -> list[str]:
    reasons = list(condition.blocking_reasons)
    if line == "R" and gate["blocking_reasons"]:
        reasons.extend(gate["blocking_reasons"])
    if line == "H" and condition.agent_backend != "A0_rule":
        reasons.append("H 线同样不允许 A1/A2 静默退化；需显式注入 LLM client")
    return reasons


def governance_config(plan_config: Mapping[str, Any], condition: Condition) -> dict[str, Any]:
    cfg = dict(plan_config["governance"])
    cfg["max_actions_per_step"] = GOVERNANCE_DOSE.get(condition.governance_policy, 0)
    cfg["total_budget"] = float(cfg["total_budget"]) if cfg["max_actions_per_step"] else 0.0
    cfg["policy"] = condition.governance_policy
    return cfg


def data_versions(plan_config: Mapping[str, Any], dataset_fingerprint: str,
                  snapshot_sha256: str, line: str) -> dict[str, str]:
    return {
        "input_root": str(plan_config["data_root"]),
        "data_fingerprint": dataset_fingerprint,
        "snapshot_sha256": snapshot_sha256,
        "input_line": line,
        "annotation_status": "candidate_not_annotated",
    }
