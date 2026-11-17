"""Sprint 5 完成标志联调：M08 → M09 → M10 → M06 闭环与动作生效轮次。"""

from __future__ import annotations

import json
from pathlib import Path

from odin_social.cli import main
from odin_social.governance import run_governance_from_experiment
from odin_social.inputs import load_experiment
from odin_social.simulation import run_simulation_from_experiment
from odin_social.warning import DEFAULT_METRIC_KEY, RuleBasedWarningModel

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT_ROOT / "configs" / "experiments" / "exp_demo.yaml"


def _run(policy_id: str | None = None, rounds: int = 8):
    return run_governance_from_experiment(
        CONFIG, PROJECT_ROOT, rounds=rounds, policy_id=policy_id
    )


def _changed(result):
    return [
        record for record in result.actions.records if record.changed_fields
    ]


def test_it09_warning_uses_only_current_and_history() -> None:
    result = _run("exposure_diversification", rounds=8)
    for warning in result.warnings:
        assert warning.round == warning.features[0].round
        for feature in warning.features:
            assert feature.valid_observations <= warning.round + 1
    assert result.warnings[0].status == "insufficient_history"
    assert result.warnings[0].to_contract() is None

    cfg = load_experiment(CONFIG, PROJECT_ROOT).loaded_experiment.warning_config
    simulation = run_simulation_from_experiment(CONFIG, PROJECT_ROOT, rounds=8)
    assert simulation.timeseries is not None
    series = simulation.timeseries
    before = RuleBasedWarningModel(cfg).evaluate_timeseries(
        series, up_to_round=6, run_id="it09"
    )
    series.get(7).values[DEFAULT_METRIC_KEY] = 999.0
    after = RuleBasedWarningModel(cfg).evaluate_timeseries(
        series, up_to_round=6, run_id="it09"
    )
    assert [item.model_dump() for item in before] == [
        item.model_dump() for item in after
    ]


def test_it10_warning_triggers_policy_or_no_op() -> None:
    result = _run("exposure_diversification", rounds=8)
    triggered = set(result.metadata["warning_triggered_rounds"])
    assert triggered
    records = result.actions.records
    assert any(record.policy_id == "exposure_diversification" for record in records)
    assert any(record.policy_id == "no_op" for record in records)
    for record in records:
        if record.planned_at_step not in triggered:
            assert record.policy_id == "no_op"
            assert record.status != "rejected"
    assert result.warnings[0].status == "insufficient_history"


def test_it11_plan_has_explicit_surface_and_effective_round() -> None:
    for policy_id in ("no_op", "exposure_diversification", "bridge_contact"):
        result = _run(policy_id, rounds=8)
        for record in result.actions.records:
            plan = record.plan
            assert plan is not None
            assert plan.effective_from_step == plan.planned_at_step + 1
            assert plan.intervention_surface in {"none", "feed", "network"}
            assert plan.to_contract().start_round == plan.effective_from_step
            if record.changed_fields:
                surface = plan.intervention_surface
                assert all(
                    field.startswith(f"{surface}.")
                    for field in record.changed_fields
                )


def test_completion_flag_feed_exposure_changes_after_action() -> None:
    result = _run("exposure_diversification", rounds=8)
    changed = _changed(result)
    assert changed
    effective = min(record.applied_at_step for record in changed)
    assert result.completion_flag
    assert result.metadata["effective_from"] == "next_round"
    assert all(
        summary.intervention_exposure_count == 0
        for summary in result.feed_history
        if summary.round < effective
    )
    assert any(
        summary.intervention_exposure_count > 0
        for summary in result.feed_history
        if summary.round >= effective
    )
    assert result.environment_history[effective - 1].feed["intervention_enabled"] is False
    assert result.environment_history[effective].feed["intervention_enabled"] is True

    control = _run("no_op", rounds=8)
    assert not control.completion_flag
    assert not _changed(control)
    assert len({item.environment_hash for item in control.environment_history}) == 1
    assert all(summary.intervention_exposure_count == 0 for summary in control.feed_history)


def test_action_lifecycle_before_after_hash_and_idempotency() -> None:
    result = _run("exposure_diversification", rounds=12)
    changed = _changed(result)
    assert changed
    ids = [record.action_id for record in result.actions.records]
    assert len(ids) == len(set(ids))
    assert set(result.actions.applied_ids()) <= set(ids)

    for record in changed:
        assert record.before_environment_hash != record.after_environment_hash
        assert [item.status for item in record.status_history][:4] == [
            "proposed", "validated", "scheduled", "applied",
        ]
        assert record.applied_at_step == record.effective_from_step
        assert record.ended_at_step == record.effective_from_step + record.duration_steps - 1
        assert record.feedback
        if record.expired_at_step is not None:
            assert record.expired_at_step == record.ended_at_step + 1
            assert (
                record.result_summary["restore_hash"]["after"]
                == record.before_environment_hash
            )
        else:
            assert record.ended_at_step > result.metadata["rounds"]
    assert any(record.status == "expired" for record in changed)


def test_bridge_policy_affects_follow_edges_and_environment() -> None:
    result = _run("bridge_contact", rounds=8)
    changed = _changed(result)
    assert changed
    assert all(
        record.changed_fields == ["network.bridge_edges"] for record in changed
    )
    assert result.completion_flag
    assert max(summary.bridge_edge_count for summary in result.feed_history) > 0
    assert all(
        summary.intervention_exposure_count == 0
        for summary in result.feed_history
    )
    effective = changed[0].applied_at_step
    assert result.feed_history[effective - 1].bridge_edge_count == 0
    assert result.feed_history[effective].bridge_edge_count > 0


def test_cli_run_governance_writes_output_and_is_deterministic(tmp_path: Path) -> None:
    first_path = tmp_path / "governance1.json"
    second_path = tmp_path / "governance2.json"
    for output in (first_path, second_path):
        main(
            [
                "run-governance",
                "--config", str(CONFIG),
                "--project-root", str(PROJECT_ROOT),
                "--rounds", "6",
                "--output", str(output),
            ]
        )
    first = json.loads(first_path.read_text(encoding="utf-8"))
    second = json.loads(second_path.read_text(encoding="utf-8"))
    for key in ("warnings", "governance_actions", "environment_history", "feed_history"):
        assert first[key] == second[key]
    assert first["run_metadata"]["run_id"] == second["run_metadata"]["run_id"]
    assert first["run_metadata"]["completion_flag"]

    simulation_path = tmp_path / "simulation.json"
    main(
        [
            "run-simulation",
            "--config", str(CONFIG),
            "--project-root", str(PROJECT_ROOT),
            "--rounds", "2",
            "--output", str(simulation_path),
        ]
    )
    assert json.loads(simulation_path.read_text(encoding="utf-8"))["metric_timeseries"][
        "snapshot_rounds"
    ] == [0, 1, 2]
