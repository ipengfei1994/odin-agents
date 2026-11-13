"""纯虚拟线的 S0 初始快照：直接复用构造器的不可变 Bundle。

同一 scenario 的所有 condition 共享完全相同的 Bundle 对象（Agent、意见、网络、
内容、议题），只有 condition 处理因素不同；配对 Run 的初态哈希必须一致。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from experiment_core.bundle import bundle_fingerprint
from odin_foundation.contracts import CanonicalBundle

from .adapter import VirtualDataset


@dataclass
class InitialSnapshot:
    bundle: CanonicalBundle
    scenario: dict[str, Any]
    content_meta: dict[str, dict[str, Any]]
    role_types: tuple[str, ...]
    has_fact_base: bool
    initial_engagement: dict[int, int]
    initial_state_hash: str
    metadata: dict[str, Any]


def build_initial_snapshot(
    dataset: VirtualDataset,
    config: Mapping[str, Any],
    *,
    scenario_id: str,
) -> InitialSnapshot:
    if scenario_id not in dataset.bundles:
        raise KeyError(
            f"场景 {scenario_id} 未 materialize；可用：{dataset.materialized_scenarios}"
        )
    bundle = dataset.bundles[scenario_id]
    scenario = next(
        item for item in dataset.scenario_index["scenarios"]
        if str(item["scenario_id"]) == scenario_id
    )
    role_types = tuple(
        str(agent.attributes.get("role_type", "contributor"))
        for agent in bundle.agents
    )
    validation = dataset.scenario_validation[scenario_id]
    return InitialSnapshot(
        bundle=bundle,
        scenario=dict(scenario),
        content_meta=dict(dataset.content_meta[scenario_id]),
        role_types=role_types,
        has_fact_base=bool(dataset.fact_base.get("claims")),
        initial_engagement={},
        initial_state_hash=bundle_fingerprint(bundle),
        metadata={
            "scenario_id": scenario_id,
            "scenario_seed": scenario["scenario_seed"],
            "initial_distribution": scenario["initial_distribution"],
            "network_kind": scenario["network_kind"],
            "issue_coupling_id": scenario["issue_coupling_id"],
            "feed_policy": scenario["feed_policy"],
            "n_agents": len(bundle.agents),
            "n_dims": bundle.spaces[0].n_dims if bundle.spaces else 0,
            "n_edges": len(bundle.edges),
            "n_contents": len(bundle.contents),
            "gate_V1_ok": validation.get("gate_V1", {}).get("ok"),
            "data_origin": "synthetic_only",
            "parameter_origin": "design_scenario",
            "initial_hotness_source": "none_simulated_actions_only",
            "fact_base_version": dataset.fact_base.get("fact_base_version"),
        },
    )
