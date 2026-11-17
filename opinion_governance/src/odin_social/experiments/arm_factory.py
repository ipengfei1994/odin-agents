"""M11：实验组工厂（Sprint 6 专文 §10.2 / 实施文档 §13.5）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from odin_social.governance.config import GovernanceSetup
from odin_social.governance.policies import GovernancePolicy, create_policy
from odin_social.opinion.base import hash_payload

from .config import ExperimentDesign
from .state_forker import (
    ExperimentState,
    assert_same_baseline,
    clone_state,
    verify_isolation,
)


@dataclass
class Arm:
    """一个实验组：独立状态 + 独立策略实例 + 可复现 run_id。"""

    arm_id: str
    policy_id: str
    role: str
    policy: GovernancePolicy
    fallback_policy: GovernancePolicy
    state: ExperimentState
    run_id: str
    seed: int
    repeat_index: int
    initial_state_hash: str
    trigger_on_override: str | None = None


def run_id_for(
    *,
    experiment_id: str,
    design_id: str,
    arm_id: str,
    master_seed: int,
    repeat_index: int,
    config_hash: str,
    design_hash: str,
    baseline_hash: str,
) -> str:
    """确定性 run_id：不含时间戳 / UUID，重复运行完全一致。"""
    digest = hash_payload(
        {
            "experiment_id": experiment_id,
            "design_id": design_id,
            "arm_id": arm_id,
            "master_seed": master_seed,
            "repeat_index": repeat_index,
            "config_hash": config_hash,
            "design_hash": design_hash,
            "baseline_hash": baseline_hash,
        }
    )
    return f"run_{digest[:16]}"


def build_arms(
    baseline: ExperimentState,
    design: ExperimentDesign,
    setup: GovernanceSetup,
    *,
    repeat_index: int,
    master_seed: int,
    config_hash: str,
) -> list[Arm]:
    """所有组从同一个 ``baseline`` 深拷贝，并校验哈希一致与引用隔离。"""
    fallback = setup.policy(setup.loop.fallback_policy_id)
    baseline_hash = baseline.baseline_hash()
    arms: list[Arm] = []
    for arm_design in design.arms:
        config = setup.policy_configs.get(arm_design.policy_id)
        if config is None:
            raise ValueError(
                f"实验组 {arm_design.arm_id} 引用了未注册策略 {arm_design.policy_id}；"
                f"可用: {sorted(setup.policy_configs)}"
            )
        policy_config = config.model_copy(deep=True)
        if arm_design.trigger_on is not None:
            policy_config = policy_config.model_copy(
                update={"trigger_on": arm_design.trigger_on}
            )
        if arm_design.parameters:
            policy_config = policy_config.model_copy(
                update={
                    "parameters": {
                        **dict(policy_config.parameters),
                        **dict(arm_design.parameters),
                    }
                }
            )
        policy = create_policy(policy_config, policy_id=arm_design.policy_id)
        state = clone_state(baseline)
        arms.append(
            Arm(
                arm_id=arm_design.arm_id,
                policy_id=arm_design.policy_id,
                role=arm_design.role,
                policy=policy,
                fallback_policy=fallback,
                state=state,
                run_id=run_id_for(
                    experiment_id=baseline.loaded.experiment_config.experiment_id,
                    design_id=design.design_id,
                    arm_id=arm_design.arm_id,
                    master_seed=master_seed,
                    repeat_index=repeat_index,
                    config_hash=config_hash,
                    design_hash=baseline.design_hash,
                    baseline_hash=baseline_hash,
                ),
                seed=master_seed,
                repeat_index=repeat_index,
                initial_state_hash=baseline_hash,
                trigger_on_override=arm_design.trigger_on,
            )
        )
    verify_isolation([arm.state for arm in arms])
    assert_same_baseline([arm.state for arm in arms])
    return arms


def arm_manifest(arms: list[Arm]) -> list[dict[str, Any]]:
    return [
        {
            "arm_id": arm.arm_id,
            "role": arm.role,
            "policy_id": arm.policy_id,
            "policy_version": arm.policy.policy_version,
            "trigger_on": arm.policy.config.trigger_on,
            "parameters": dict(arm.policy.config.parameters),
            "run_id": arm.run_id,
            "seed": arm.seed,
            "repeat_index": arm.repeat_index,
            "initial_state_hash": arm.initial_state_hash,
        }
        for arm in arms
    ]


__all__ = ["Arm", "build_arms", "run_id_for", "arm_manifest"]
