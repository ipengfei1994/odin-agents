"""Sprint 5 · M10 单元测试：策略插件、环境 hash、生效轮次、幂等与日志。"""

from __future__ import annotations

from pathlib import Path

import pytest

from odin_social.contracts import (
    ActionType,
    GovernanceActionType,
    InterventionPlan,
    RiskLevel,
    SourceType,
    TargetScope,
    WarningEvent,
)
from odin_social.feed import ExposureRecord
from odin_social.governance import (
    EnvironmentPatch,
    FeedbackObservation,
    GovernanceActionLog,
    GovernanceEnvironment,
    GovernanceExecutor,
    GovernanceObservation,
    GovernancePolicy,
    NoOpPolicy,
    PolicyConfigError,
    UnknownPolicyError,
    apply_patch,
    compute_feedback,
    create_policy,
    cross_group_exposure_rate,
    load_governance_setup,
)
from odin_social.inputs import (
    GovernanceConfigFile,
    GovernanceLoopConfig,
    PolicyRef,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOOP_CONFIG = PROJECT_ROOT / "configs" / "governance" / "loop_config.yaml"


def _config(
    strategy_id: str,
    action_type: GovernanceActionType,
    parameters: dict[str, object] | None = None,
    **kwargs: object,
) -> GovernanceConfigFile:
    return GovernanceConfigFile(
        strategy_id=strategy_id,
        action_type=action_type,
        target_scope=TargetScope(scope_type="all"),
        parameters=parameters or {},
        start_round=0,
        **kwargs,
    )


def _no_op() -> GovernancePolicy:
    return create_policy(
        _config("none", GovernanceActionType.NO_OP), policy_id="no_op"
    )


def _exposure_policy(*, duration_rounds: int = 4, **params: object) -> GovernancePolicy:
    parameters: dict[str, object] = {
        "exposure_mix": 0.3,
        "max_extra_contents": 2,
        "top_k": 8,
    }
    parameters.update(params)
    return create_policy(
        _config(
            "exposure_diversification",
            GovernanceActionType.EXPOSURE_ADJUSTMENT,
            parameters,
            duration_rounds=duration_rounds,
        ),
        policy_id="exposure_diversification",
    )


def _bridge_policy() -> GovernancePolicy:
    return create_policy(
        _config(
            "bridge_contact",
            GovernanceActionType.NETWORK_INTERVENTION,
            {"bridges_per_group_pair": 1, "edge_weight": 1.0},
        ),
        policy_id="bridge_contact",
    )


def _observation(round: int = 4, *, with_warning: bool = True) -> GovernanceObservation:
    env_hash = GovernanceEnvironment().environment_hash()
    return GovernanceObservation(
        round=round,
        run_id="test_run",
        metrics={"polarization_score.score": 0.42},
        warning_event=(
            WarningEvent(
                warning_id="w1",
                round=round,
                risk_score=0.8,
                risk_level=RiskLevel.HIGH,
                triggered_rules=["combo"],
            )
            if with_warning
            else None
        ),
        agent_ids=["a1", "a2", "a3"],
        group_labels={"a1": "g1", "a2": "g1", "a3": "g2"},
        cross_group_content_ids=["c3"],
        environment_hash=env_hash,
    )


def test_no_op_does_not_change_environment_but_logs_decision() -> None:
    policy = _no_op()
    executor = GovernanceExecutor(
        run_id="test_run", policy=policy, fallback_policy=policy, effective_offset=1
    )
    plan, record = executor.decide(_observation())
    assert plan.action_type == GovernanceActionType.NO_OP
    assert record.status == "scheduled"
    before = executor.environment.environment_hash()

    applied = executor.apply_due(plan.effective_from_step)

    assert len(applied) == 1
    assert applied[0].changed_fields == []
    assert applied[0].before_environment_hash == before
    assert applied[0].after_environment_hash == before
    assert executor.environment.environment_hash() == before
    assert [item.status for item in record.status_history] == [
        "proposed", "validated", "scheduled", "applied",
    ]
    assert plan.to_contract().action_type == GovernanceActionType.NO_OP


def test_exposure_policy_changes_only_feed_fields() -> None:
    policy = _exposure_policy()
    env = GovernanceEnvironment()
    plan = policy.plan(_observation(), _observation().warning_event, effective_offset=1)
    assert policy.validate(plan, env).ok
    patch = policy.apply(plan, env, plan.effective_from_step)

    assert patch.changed_fields
    assert all(name.startswith("feed.") for name in patch.changed_fields)
    assert patch.network == {}
    before_state = env.fingerprint()
    before, after, restore = apply_patch(env, patch)
    assert before != after
    assert env.feed.intervention_enabled is True
    assert env.feed.exposure_mix == pytest.approx(0.3)
    assert env.feed.top_k == 8
    assert env.network.bridge_edges == []
    assert set(restore) == set(patch.changed_fields)
    report = policy.report(plan, before_state, env.fingerprint())
    assert report["changed"]
    assert report["effect_surface"] == "feed"
    assert all(name.startswith("feed.") for name in report["changed_fields"])


def test_bridge_policy_changes_only_network_fields() -> None:
    policy = _bridge_policy()
    env = GovernanceEnvironment()
    plan = policy.plan(_observation(), _observation().warning_event, effective_offset=1)
    assert policy.validate(plan, env).ok
    patch = policy.apply(plan, env, plan.effective_from_step)

    assert patch.changed_fields == ["network.bridge_edges"]
    assert patch.feed == {}
    apply_patch(env, patch)
    assert len(env.network.bridge_edges) == 1
    bridge = env.network.bridge_edges[0]
    assert {bridge.source_id, bridge.target_id} <= {"a1", "a2", "a3"}
    assert env.feed.intervention_enabled is False
    assert env.feed.exposure_mix == 0.0


def test_policy_config_validation_rejects_wrong_action_type() -> None:
    with pytest.raises(PolicyConfigError, match="action_type"):
        create_policy(
            _config("exposure_diversification", GovernanceActionType.NO_OP),
            policy_id="exposure_diversification",
        )


def test_unknown_policy_is_rejected() -> None:
    with pytest.raises(UnknownPolicyError, match="未注册"):
        create_policy(_config("unknown", GovernanceActionType.NO_OP))


def test_plan_validation_rejects_invalid_parameters() -> None:
    policy = _exposure_policy(exposure_mix=1.5)
    env = GovernanceEnvironment()
    obs = _observation()
    plan = policy.plan(obs, obs.warning_event)
    validation = policy.validate(plan, env)
    assert not validation.ok
    assert any("exposure_mix" in error for error in validation.errors)

    executor = GovernanceExecutor(
        run_id="test_run", policy=policy, fallback_policy=_no_op(), effective_offset=1
    )
    _, record = executor.decide(obs)
    assert record.status == "rejected"
    assert record.notes
    assert executor.apply_due(plan.effective_from_step) == []


def test_plan_to_contract_uses_governance_action_type() -> None:
    policy = _exposure_policy()
    plan = policy.plan(_observation(), _observation().warning_event)
    contract = plan.to_contract()
    assert isinstance(contract, InterventionPlan)
    assert contract.action_type == GovernanceActionType.EXPOSURE_ADJUSTMENT
    assert contract.action_type.value not in {item.value for item in ActionType}
    assert contract.start_round == plan.effective_from_step
    assert contract.end_round == plan.ended_at_step
    assert plan.target_scope.scope_type == "all"


def test_environment_hash_changes_only_when_variables_change() -> None:
    env = GovernanceEnvironment()
    initial = env.environment_hash()
    env.round = 7
    env.active_action_ids.append("act_x")
    assert env.environment_hash() == initial
    env.feed.exposure_mix = 0.4
    changed = env.environment_hash()
    assert changed != initial
    env.feed.exposure_mix = 0.0
    assert env.environment_hash() == initial


def test_action_applies_only_at_effective_round() -> None:
    executor = GovernanceExecutor(
        run_id="test_run",
        policy=_exposure_policy(),
        fallback_policy=_no_op(),
        effective_offset=1,
    )
    obs = _observation(round=4)
    plan, record = executor.decide(obs)
    assert plan.planned_at_step == 4
    assert plan.effective_from_step == 5
    assert record.status == "scheduled"
    before = executor.environment.environment_hash()

    assert executor.apply_due(4) == []
    assert executor.environment.environment_hash() == before
    applied = executor.apply_due(5)
    assert len(applied) == 1
    assert applied[0].applied_at_step == 5
    assert applied[0].before_environment_hash == before
    assert applied[0].after_environment_hash != before


def test_action_duration_and_expiry_restores_environment() -> None:
    policy = _exposure_policy(duration_rounds=3)
    executor = GovernanceExecutor(
        run_id="test_run", policy=policy, fallback_policy=_no_op(), effective_offset=1
    )
    plan, _ = executor.decide(_observation(round=4))
    assert plan.duration_steps == 3
    assert plan.ended_at_step == 7
    baseline = executor.environment.environment_hash()

    executor.apply_due(5)
    assert executor.environment.environment_hash() != baseline
    assert executor.expire(7) == []
    assert executor.environment.environment_hash() != baseline

    expired = executor.expire(8)
    assert len(expired) == 1
    assert expired[0].expired_at_step == 8
    assert expired[0].status == "expired"
    assert executor.environment.environment_hash() == baseline
    assert executor.environment.active_action_ids == []


def test_repeated_apply_is_idempotent() -> None:
    executor = GovernanceExecutor(
        run_id="test_run", policy=_exposure_policy(), fallback_policy=_no_op()
    )
    plan, _ = executor.decide(_observation())
    first = executor.apply_due(plan.effective_from_step)
    after_first = executor.environment.environment_hash()
    assert executor.apply_due(plan.effective_from_step) == []
    assert executor.environment.environment_hash() == after_first
    assert executor.action_log.applied_ids() == {first[0].action_id}


def test_action_log_roundtrip_and_status_history(tmp_path: Path) -> None:
    executor = GovernanceExecutor(
        run_id="test_run", policy=_exposure_policy(), fallback_policy=_no_op()
    )
    plan, record = executor.decide(_observation())
    executor.apply_due(plan.effective_from_step)
    executor.measure(round=plan.effective_from_step, feedback={"polarization_change": 0.01})
    path = tmp_path / "actions.json"
    executor.action_log.save_json(path)
    restored = GovernanceActionLog.load_json(path)
    assert restored.records == executor.action_log.records
    assert [item.status for item in record.status_history] == [
        "proposed", "validated", "scheduled", "applied", "measured",
    ]
    assert record.result_summary["report"]["changed_fields"]
    assert record.feedback == {"polarization_change": 0.01}


def test_feedback_components_are_separate_and_no_fake_backlash() -> None:
    before = FeedbackObservation(
        round=4,
        metrics={"polarization_score.score": 0.30, "opinion_std.std_weighted": 0.50},
        exposure_count=2,
        unique_viewers=2,
        agent_count=3,
        cross_group_exposure_rate=0.5,
    )
    after = FeedbackObservation(
        round=5,
        metrics={"polarization_score.score": 0.28, "opinion_std.std_weighted": 0.48},
        exposure_count=4,
        unique_viewers=3,
        agent_count=3,
        intervention_exposure_count=2,
        changed_fields_count=5,
        cross_group_exposure_rate=0.6,
    )
    feedback = compute_feedback(before, after, action_id="act_1")
    assert feedback.components["polarization_change"] == pytest.approx(-0.02)
    assert feedback.components["opinion_diversity_change"] == pytest.approx(-0.02)
    assert feedback.components["cross_group_exposure_change"] == pytest.approx(0.1)
    assert feedback.components["engagement_change"] == 2.0
    assert feedback.components["coverage"] == pytest.approx(1.0)
    assert feedback.components["backlash_proxy"] is None
    assert "cross_group_exposure_change" in feedback.components
    assert any("不合成唯一奖励" in note for note in feedback.notes)


def test_cross_group_exposure_rate_ignores_unlabeled_and_returns_none_when_empty() -> None:
    def record(exposure_id: str, viewer: str, author: str) -> ExposureRecord:
        return ExposureRecord(
            exposure_id=exposure_id,
            viewer_id=viewer,
            author_id=author,
            content_id=f"c_{exposure_id}",
            source_type=SourceType.FOLLOW_FEED,
            round=0,
            rank_in_feed=1,
            ranking_policy_version="v1",
        )

    rate, unlabeled = cross_group_exposure_rate(
        [record("e1", "a1", "a3"), record("e2", "a2", "unknown")],
        {"a1": "g1", "a2": "g1", "a3": "g2"},
    )
    assert rate == pytest.approx(1.0)
    assert unlabeled == 1
    assert cross_group_exposure_rate([], {})[0] is None
    assert cross_group_exposure_rate([record("e3", "x", "y")], {})[0] is None


def test_governance_setup_loads_all_policies_with_versions() -> None:
    setup = load_governance_setup(LOOP_CONFIG, PROJECT_ROOT)
    assert set(setup.policy_configs) == {
        "no_op", "exposure_diversification", "bridge_contact", "counter_speech",
    }
    policies = setup.policies()
    assert isinstance(policies["no_op"], NoOpPolicy)
    assert policies["exposure_diversification"].policy_version == "1.0.0"
    assert policies["bridge_contact"].intervention_surface == "network"
    assert policies["counter_speech"].intervention_surface == "feed"
    assert policies["counter_speech"].action_type == GovernanceActionType.COUNTER_SPEECH
    assert setup.loop.effective_offset == 1
    assert load_governance_setup(LOOP_CONFIG, PROJECT_ROOT).config_hash == setup.config_hash


def test_effective_round_offset_is_configurable_at_executor_level() -> None:
    executor = GovernanceExecutor(
        run_id="test_run",
        policy=_exposure_policy(),
        fallback_policy=_no_op(),
        effective_offset=0,
    )
    plan, _ = executor.decide(_observation(round=4))
    assert plan.effective_from_step == plan.planned_at_step == 4
    assert executor.apply_due(4)
    with pytest.raises(ValueError, match="next_round"):
        GovernanceLoopConfig(
            schema_version="1.0",
            effective_from="same_round",
            default_policy_id="no_op",
            policies=[PolicyRef(policy_id="no_op", strategy_id="none", path="x.yaml")],
        )


def test_empty_patch_restores_original_hash() -> None:
    env = GovernanceEnvironment()
    baseline = env.environment_hash()
    before, after, restore = apply_patch(env, EnvironmentPatch(action_id="act_empty"))
    assert before == after == baseline
    assert restore == {}
