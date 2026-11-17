"""治理策略全量注册、单次单策略选择与定向 Feed 注入的单元测试。

覆盖：
- ``loop_config.yaml`` 注册 4 个策略，且每个都能装配成插件；
- ``counter_speech`` 只向目标群体注入对方群体内容（定向），并拒绝无候选场景；
- ``ExperimentDesign.select_arms`` 强制「单次实验只执行一种治理策略」；
- ``build_round_feeds`` 的定向 ``extra_content_ids_by_viewer`` 语义。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from odin_social.contracts import GovernanceActionType, TargetScope
from odin_social.experiments.config import ArmDesign, ExperimentDesign
from odin_social.feed import build_round_feeds
from odin_social.governance import (
    GovernanceEnvironment,
    GovernanceObservation,
    apply_patch,
    create_policy,
    load_governance_setup,
)
from odin_social.inputs import GovernanceConfigFile
from odin_social.inputs.config_models import FeedConfig
from odin_social.platform import Post

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOOP_CONFIG = PROJECT_ROOT / "configs" / "governance" / "loop_config.yaml"

EXPECTED_POLICIES = {
    "no_op": GovernanceActionType.NO_OP,
    "exposure_diversification": GovernanceActionType.EXPOSURE_ADJUSTMENT,
    "bridge_contact": GovernanceActionType.NETWORK_INTERVENTION,
    "counter_speech": GovernanceActionType.COUNTER_SPEECH,
}


def _observation() -> GovernanceObservation:
    return GovernanceObservation(
        round=2,
        run_id="run_test",
        agent_ids=["g1_a", "g1_b", "g2_a", "g2_b"],
        group_labels={
            "g1_a": "group_a",
            "g1_b": "group_a",
            "g2_a": "group_b",
            "g2_b": "group_b",
        },
        cross_group_content_ids=["content_a", "content_b"],
        content_authors={"content_a": "g1_a", "content_b": "g2_a"},
    )


def test_loop_config_registers_all_policies() -> None:
    setup = load_governance_setup(LOOP_CONFIG, PROJECT_ROOT)
    assert set(setup.policy_configs) == set(EXPECTED_POLICIES)
    for policy_id, action_type in EXPECTED_POLICIES.items():
        policy = create_policy(setup.policy_configs[policy_id], policy_id=policy_id)
        assert policy.action_type == action_type


def test_counter_speech_only_targets_group_and_injects_other_group_content() -> None:
    setup = load_governance_setup(LOOP_CONFIG, PROJECT_ROOT)
    policy = setup.policy("counter_speech")

    plan = policy.plan(_observation())

    assert set(plan.parameters["target_agent_ids"]) == {"g1_a", "g1_b"}
    assert plan.parameters["extra_content_ids"] == ["content_b"]
    assert plan.target_content_ids == ["content_b"]
    assert plan.parameters["message"]

    environment = GovernanceEnvironment()
    validation = policy.validate(plan, environment)
    assert validation.ok, validation.errors

    patch = policy.apply(plan, environment, plan.effective_from_step)
    apply_patch(environment, patch)
    assert environment.feed.intervention_enabled is True
    assert environment.feed.target_agent_ids == ["g1_a", "g1_b"]
    assert environment.feed.extra_content_ids == ["content_b"]
    # counter_speech 不得越界到 exposure_diversification 的旋钮
    assert environment.feed.exposure_mix == 0.0
    assert environment.feed.top_k is None


def test_counter_speech_rejects_when_no_counter_content() -> None:
    setup = load_governance_setup(LOOP_CONFIG, PROJECT_ROOT)
    policy = setup.policy("counter_speech")
    observation = _observation().model_copy(
        update={
            "cross_group_content_ids": ["content_a", "content_c"],
            "content_authors": {"content_a": "g1_a", "content_c": "g1_b"},
        }
    )

    plan = policy.plan(observation)
    assert plan.parameters["extra_content_ids"] == []
    validation = policy.validate(plan, GovernanceEnvironment())
    assert validation.ok is False
    assert any("反方候选" in error for error in validation.errors)


def test_counter_speech_rejects_empty_target_scope() -> None:
    config = GovernanceConfigFile(
        strategy_id="counter_speech",
        policy_id="counter_speech",
        action_type=GovernanceActionType.COUNTER_SPEECH,
        intervention_surface="feed",
        target_scope=TargetScope(scope_type="agent_list", agent_ids=["ghost"]),
        parameters={"message": "请参考多方信息来源", "max_extra_contents": 2},
        start_round=0,
        duration_rounds=3,
    )
    policy = create_policy(config, policy_id="counter_speech")

    plan = policy.plan(_observation())
    validation = policy.validate(plan, GovernanceEnvironment())

    assert validation.ok is False
    assert any("目标 Agent 集合为空" in error for error in validation.errors)


def _design(arms: list[ArmDesign]) -> ExperimentDesign:
    return ExperimentDesign(
        design_id="test_design",
        rounds=3,
        seeds=[1],
        arms=arms,
    )


def test_select_arms_requires_explicit_policy_when_multiple_treatments() -> None:
    design = _design(
        [
            ArmDesign(arm_id="control", policy_id="no_op", role="control"),
            ArmDesign(arm_id="feed", policy_id="exposure_diversification"),
            ArmDesign(arm_id="bridge", policy_id="bridge_contact"),
        ]
    )

    with pytest.raises(ValueError, match="单次实验只执行一种策略"):
        design.select_arms()

    selected = design.select_arms("bridge_contact")
    assert selected.arm_ids == ["control", "bridge"]
    # 原设计对象不被修改
    assert len(design.arms) == 3

    with pytest.raises(ValueError, match="没有 policy_id"):
        design.select_arms("counter_speech")


def test_select_arms_keeps_single_treatment_design_unchanged() -> None:
    design = _design(
        [
            ArmDesign(arm_id="control", policy_id="no_op", role="control"),
            ArmDesign(arm_id="feed", policy_id="exposure_diversification"),
        ]
    )
    assert design.select_arms().arm_ids == ["control", "feed"]


def test_allow_multi_treatment_opts_out_of_single_policy_rule() -> None:
    design = _design(
        [
            ArmDesign(arm_id="control", policy_id="no_op", role="control"),
            ArmDesign(arm_id="feed", policy_id="exposure_diversification"),
            ArmDesign(arm_id="bridge", policy_id="bridge_contact"),
        ]
    ).model_copy(update={"allow_multi_treatment": True})

    assert design.select_arms().arm_ids == ["control", "feed", "bridge"]
    # 显式指定时仍然只保留 control + 该策略
    assert design.select_arms("bridge_contact").arm_ids == ["control", "bridge"]


def test_targeted_extra_content_only_reaches_target_viewer() -> None:
    config = FeedConfig(
        schema_version="1.0",
        candidate_pool_size=10,
        feed_size=5,
        ranking="chronological",
    )
    contents = [Post(content_id="c1", author_id="g2_a", text="对方群体内容", sequence=0)]

    feeds = build_round_feeds(
        ["g1_a", "g1_b"],
        contents=contents,
        follow_edges=[],
        config=config,
        seed=7,
        round=3,
        extra_content_ids=["c1"],
        extra_content_ids_by_viewer={"g1_a": ["c1"]},
        intervention_enabled=True,
        intervention_id="act_x",
    )

    assert [item.content_id for item in feeds["g1_a"].items] == ["c1"]
    assert feeds["g1_a"].items[0].intervention_id == "act_x"
    # 未被定向的 viewer 只看关注流，候选集为空
    assert feeds["g1_b"].items == []
