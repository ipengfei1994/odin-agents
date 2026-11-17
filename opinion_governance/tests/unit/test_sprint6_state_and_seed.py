"""Sprint 6 单元测试：状态复制、种子管理、实验组工厂与组间比较。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from odin_social.experiments import (
    ExperimentDesign,
    SeedManager,
    assert_same_baseline,
    clone_state,
    compare_arms,
    derive_seed,
    run_id_for,
    verify_isolation,
)
from odin_social.experiments.arm_factory import build_arms
from odin_social.experiments.state_forker import ExperimentState, StateIsolationError
from odin_social.governance.config import load_governance_setup
from odin_social.governance.environment import GovernanceEnvironment
from odin_social.initialization import build_s0
from odin_social.inputs import load_experiment
from odin_social.population import AgentRuntimeConfig

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT_ROOT / "configs" / "experiments" / "exp_sprint6.yaml"
LOOP = PROJECT_ROOT / "configs" / "governance" / "loop_config.yaml"


@pytest.fixture(scope="module")
def baseline() -> ExperimentState:
    resolved = load_experiment(CONFIG, PROJECT_ROOT)
    plan = SeedManager([7001]).plans()[0]
    loaded = resolved.loaded_experiment.model_copy(deep=True)
    s0 = build_s0(
        loaded,
        PROJECT_ROOT,
        AgentRuntimeConfig(),
        output_path=None,
        input_manifest=resolved.manifest,
    )
    return ExperimentState(
        bundle=s0.bundle,
        loaded=loaded,
        environment=GovernanceEnvironment(),
        seed_plan=plan,
        group_labels=dict(loaded.metric_config.parameters["group_labels"]),
        project_root=PROJECT_ROOT,
        config_hash=resolved.manifest.config_hash,
        design_hash="design_test",
    )


@pytest.fixture(scope="module")
def design() -> ExperimentDesign:
    return ExperimentDesign(
        design_id="unit_test",
        rounds=3,
        seeds=[7001, 7002],
        repeat_count=2,
        arms=[
            {"arm_id": "control", "policy_id": "no_op", "role": "control"},
            {"arm_id": "feed", "policy_id": "exposure_diversification"},
            {"arm_id": "bridge", "policy_id": "bridge_contact"},
        ],
    )


def test_seed_manager_derives_independent_reproducible_streams() -> None:
    assert derive_seed(7001, 0, "network") == derive_seed(7001, 0, "network")
    assert derive_seed(7001, 0, "network") != derive_seed(7001, 0, "feed_sampling")
    assert derive_seed(7001, 0, "network") != derive_seed(7002, 0, "network")
    assert derive_seed(7001, 0, "network") != derive_seed(7001, 1, "network")
    plans = SeedManager([7001, 7002, 7003, 7004, 7005]).plans()
    assert len(plans) == 5
    assert [plan.repeat_index for plan in plans] == [0, 1, 2, 3, 4]
    assert len({plan.seed("opinion_init") for plan in plans}) == 5
    assert plans[0].as_bundle()["network"] == plans[0].seed("network")
    with pytest.raises(ValueError):
        derive_seed(7001, 0, "unknown_stream")
    with pytest.raises(ValueError):
        SeedManager([7001, 7001])


def test_clone_state_is_isolated_but_hash_equal(baseline: ExperimentState) -> None:
    copies = [clone_state(baseline) for _ in range(3)]
    verify_isolation(copies)
    assert assert_same_baseline(copies) == baseline.baseline_hash()
    copies[0].group_labels["sprint6_agent_00"] = "changed"
    copies[0].environment.feed.extra_content_ids.append("post_new")
    assert copies[1].group_labels["sprint6_agent_00"] == "group_a"
    assert copies[1].environment.feed.extra_content_ids == []
    assert copies[1].baseline_hash() == baseline.baseline_hash()


def test_verify_isolation_rejects_shared_mutable_state(baseline: ExperimentState) -> None:
    first = clone_state(baseline)
    second = clone_state(baseline)
    second.group_labels = first.group_labels
    with pytest.raises(StateIsolationError):
        verify_isolation([first, second])


def test_arm_factory_control_and_same_baseline(
    baseline: ExperimentState, design: ExperimentDesign
) -> None:
    setup = load_governance_setup(LOOP, project_root=PROJECT_ROOT)
    arms = build_arms(
        baseline,
        design,
        setup,
        repeat_index=0,
        master_seed=7001,
        config_hash=baseline.config_hash,
    )
    assert [arm.arm_id for arm in arms] == ["control", "feed", "bridge"]
    assert arms[0].policy_id == "no_op"
    assert len({arm.run_id for arm in arms}) == 3
    assert {arm.initial_state_hash for arm in arms} == {baseline.baseline_hash()}
    verify_isolation([arm.state for arm in arms])
    arms_again = build_arms(
        baseline,
        design,
        setup,
        repeat_index=0,
        master_seed=7001,
        config_hash=baseline.config_hash,
    )
    assert [arm.run_id for arm in arms_again] == [arm.run_id for arm in arms]


def test_run_id_is_deterministic() -> None:
    payload = dict(
        experiment_id="exp",
        design_id="design",
        arm_id="control",
        master_seed=7001,
        repeat_index=0,
        config_hash="cfg",
        design_hash="dsg",
        baseline_hash="s0",
    )
    assert run_id_for(**payload) == run_id_for(**payload)
    assert run_id_for(**payload) != run_id_for(**{**payload, "arm_id": "bridge"})


def _fake_run(arm_id: str, seed: int, repeat_index: int, values: list[float]):
    return SimpleNamespace(
        run_id=f"run_{arm_id}_{seed}",
        arm_id=arm_id,
        policy_id="no_op" if arm_id == "control" else "treatment",
        seed=seed,
        repeat_index=repeat_index,
        timeseries=SimpleNamespace(
            snapshots=[SimpleNamespace(values={"polarization_score.score": value}) for value in values]
        ),
        warnings=[],
        actions=SimpleNamespace(records=[]),
        metadata={"intervention_exposure_total": 0},
    )


def test_compare_arms_closed_form(design: ExperimentDesign) -> None:
    runs = [
        _fake_run("control", 7001, 0, [0.2, 0.4, 0.6]),
        _fake_run("control", 7002, 1, [0.4, 0.6, 0.8]),
        _fake_run("feed", 7001, 0, [0.3, 0.5, 0.7]),
        _fake_run("feed", 7002, 1, [0.5, 0.7, 0.9]),
    ]
    report = compare_arms(runs, design)
    control = report["arms"]["control"]["aggregate"]
    # 终值 0.6 / 0.8 → mean 0.7，样本标准差 sqrt(0.02)，标准误 0.1
    assert control["final_value"]["mean"] == pytest.approx(0.7)
    assert control["final_value"]["sample_std"] ** 2 == pytest.approx(0.02)
    assert control["final_value"]["standard_error"] == pytest.approx(0.1)
    # AUC = (0.2+0.4)/2 + (0.4+0.6)/2 = 0.8
    assert report["arms"]["control"]["per_seed"][0]["auc"] == pytest.approx(0.8)
    paired = report["paired_differences"]["feed"]["metrics"]["final_value"]
    assert paired["differences"] == pytest.approx([0.1, 0.1])
    assert paired["mean_difference"] == pytest.approx(0.1)
    assert paired["paired_correlation"] == pytest.approx(1.0)
    assert report["causal_scope"]
