"""纯虚拟实验线的 A/B/C 系列、M0–M5 消融与动力学配置。

设计依据：v0.3 §24.2 / §27.1 / §27.3 / §30.1。
"""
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
    "G0_none": 0, "G1_warning_only": 0, "G2_bridge_exposure": 3,
    "G3_cross_issue_bridge": 3, "G4_random_control": 3, "G5_fact_check": 3,
}


def build_virtual_conditions(config: Mapping[str, Any]) -> list[Condition]:
    return build_conditions(config)


def calibration_conditions(conditions: list[Condition]) -> list[Condition]:
    return [item for item in conditions if item.run_split == "calibration"]


def resolve_dynamics(config: Mapping[str, Any], condition: Condition, seed: int,
                     scenario: Mapping[str, Any]) -> tuple[ExpandConfig, dict[str, Any]]:
    base = dict(config["dynamics"])
    coupling = float(scenario.get("issue_coupling", {}).get("value", 0.0))
    base.update({
        "n_steps": int(config["n_rounds"]),
        "n_agents": int(config["n_agents"]),
        "n_dims": int(config["n_dims"]),
        "blocks": int(scenario.get("network_params", {}).get("groups", 2)),
        "seed": int(seed),
        "feed_policy": FEED_TO_EXPAND[condition.feed_policy],
        "agent_policy": "rule" if condition.agent_backend == "A0_rule" else "llm",
        "governance_policy": "none",
        "beta_gov": 0.0,
        "bridge_strength": 0.0,
        "coupling": abs(coupling),
        "warning_threshold": float(config["warning"]["single_threshold"]),
    })
    if condition.mechanism_level != "ALL":
        base = mechanism_overrides(condition.mechanism_level, base)
    if condition.overrides:
        base.update(dict(condition.overrides))
    notes = {
        "issue_coupling_id": scenario.get("issue_coupling_id"),
        "issue_coupling_kind": scenario.get("issue_coupling", {}).get("kind"),
        "issue_coupling_declared_value": coupling,
        "coupling_sign_not_supported": coupling < 0,
        "note": "odin-expand 的 coupling 是标量向心耦合；负号/有向矩阵需上游支持后单列实验",
    }
    return ExpandConfig.from_mapping(base), notes


def governance_config(config: Mapping[str, Any], condition: Condition) -> dict[str, Any]:
    cfg = dict(config["governance"])
    cfg["max_actions_per_step"] = GOVERNANCE_DOSE.get(condition.governance_policy, 0)
    cfg["total_budget"] = float(cfg["total_budget"]) if cfg["max_actions_per_step"] else 0.0
    cfg["policy"] = condition.governance_policy
    return cfg


def data_versions(config: Mapping[str, Any], dataset_manifest: Mapping[str, Any],
                  scenario: Mapping[str, Any]) -> dict[str, str]:
    return {
        "input_root": str(config["data_root"]),
        "track": "V_synthetic_only",
        "generator_version": str(dataset_manifest.get("generator_version")),
        "scenario_id": str(scenario["scenario_id"]),
        "master_seed": str(dataset_manifest.get("master_seed")),
        "source": "synthetic_only/no_empirical_input",
    }
