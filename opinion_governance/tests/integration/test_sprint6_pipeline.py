"""Sprint 6 端到端验收：IT-12 / IT-13 / IT-14 与完成标志。

pytest 默认跑 20 Agent、2 维意见、8 轮、5 个 seed、1 对照 + 2 治理组；
完整 30 轮 × 5 seed 的演示配置通过 ``ODIN_SPRINT6_FULL_E2E=1`` 触发。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
import pytest

from odin_social.cli import main
from odin_social.dataset import Transition
from odin_social.experiments import (
    ExperimentResult,
    load_experiment_design,
    run_experiment,
)
from odin_social.storage import PARQUET_TABLES, RunStore

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT_ROOT / "configs" / "experiments" / "exp_sprint6.yaml"
DESIGN = PROJECT_ROOT / "configs" / "experiments" / "sprint6_design.yaml"
PRIMARY = "polarization_score.score"


@pytest.fixture(scope="module")
def experiment(tmp_path_factory: pytest.TempPathFactory) -> tuple[ExperimentResult, Path]:
    output = tmp_path_factory.mktemp("sprint6_dataset")
    result = run_experiment(
        CONFIG,
        PROJECT_ROOT,
        design_path=DESIGN,
        rounds=8,
        seeds=[7001, 7002, 7003, 7004, 7005],
        output_dir=output,
        code_commit="test_commit",
    )
    return result, output


def test_it12_state_fork_multi_seed_and_completion(
    experiment: tuple[ExperimentResult, Path]
) -> None:
    result, _ = experiment
    assert result.completion_flag is True
    assert len(result.runs) == 15
    assert {run.arm_id for run in result.runs} == {"control", "feed_diversity", "bridge"}
    assert len({run.run_id for run in result.runs}) == 15
    repeats = result.metadata["repeat_manifests"]
    assert len(repeats) == 5
    assert len({item["baseline_state_hash"] for item in repeats}) == 5
    for item in repeats:
        assert len(item["arms"]) == 3
        assert len({arm["initial_state_hash"] for arm in item["arms"]}) == 1
        assert item["arms"][0]["initial_state_hash"] == item["baseline_state_hash"]
        assert len(set(item["seed_plan"]["streams"].values())) == 5
    assert all(run.completion_flag for run in result.runs)
    manifest = RunStore(result.output_dir).load_trace().rows("experiment_manifest")
    assert len(manifest) == 15
    for row in manifest:
        assert row["config_hash"] and row["design_hash"]
        assert row["model_version"] and row["metric_versions"]
        assert row["warning_model_version"] and row["threshold_config_version"]
        assert row["seed_derivation"] and row["group_label_source"]
        assert row["code_commit"] == "test_commit"
        assert row["config_snapshot"]["seed_plans"]


def test_it13_full_chain_reconstruction(
    experiment: tuple[ExperimentResult, Path]
) -> None:
    result, output = experiment
    store = RunStore(output)
    trace = store.load_trace()
    for run in result.runs:
        timeline = trace.reconstruction(run.run_id)
        assert [item["step"] for item in timeline] == list(range(9))
        assert len({item["state_hash"] for item in timeline}) == 9
        assert all(item["metric_count"] > 0 for item in timeline)
        assert all(item["event_ids"] for item in timeline)
        assert len(timeline[0]["decision_ids"]) == 1
    event_ids = [row["event_id"] for row in trace.rows("event_log")]
    assert len(event_ids) == len(set(event_ids))
    snapshot = store.load_snapshot(trace.rows("step_state", run_id=result.runs[0].run_id)[0]["snapshot_ref"])
    assert len(snapshot["opinions"]["agent_ids"]) == 20
    assert len(snapshot["opinions"]["dimension_names"]) == 2
    assert snapshot["state_hash"]
    assert result.validation["ok"] is True, result.validation["errors"]

    for table in PARQUET_TABLES:
        parquet = output / f"{table}.parquet"
        assert parquet.is_file()
        frame = pd.read_parquet(parquet)
        assert list(frame.columns) == list(store.dataset_manifest()["tables"][table]["columns"])
    transition_schema = store.parquet_schema("governance_transitions")
    assert transition_schema["transition_id"] == "string"
    assert transition_schema["step"] == "Int64"
    assert transition_schema["feedback_valid"] == "boolean"


def test_it14_transitions_built_from_m12_records(
    experiment: tuple[ExperimentResult, Path]
) -> None:
    result, output = experiment
    rows = [
        json.loads(line)
        for line in (output / "transitions.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) == len(result.transitions) == 120
    assert {row["run_id"] for row in rows} == {run.run_id for run in result.runs}
    assert all(row["transition_id"].startswith("tr_") for row in rows)
    assert result.transition_validation["ok"] is True, result.transition_validation["errors"]
    assert result.transition_validation["no_op_count"] > 0
    assert result.transition_validation["treatment_count"] > 0
    for row in rows:
        assert row["action_effective_step"] == row["step"] + 1
        assert row["next_observation"]["next_round"] == row["step"] + 1
        assert not any(key.startswith("next_") for key in row["observation"])
        assert row["observation"]["polarization_metrics"][PRIMARY] is not None
        assert row["full_state_ref"] != row["next_full_state_ref"]
        assert row["done"] == (row["step"] == 7)
    sample = Transition.model_validate(rows[0])
    assert sample.to_contract().decision_id == sample.decision_id
    parquet_rows = pd.read_parquet(output / "governance_transitions.parquet")
    assert len(parquet_rows) == len(rows)
    assert set(parquet_rows["is_no_op"].dropna().tolist()) <= {True, False}
    assert sample.reward is None  # 未预注册奖励权重


def test_arm_effects_and_paired_comparison(
    experiment: tuple[ExperimentResult, Path]
) -> None:
    result, output = experiment
    runs = {run.arm_id: run for run in result.runs if run.seed == 7001}
    assert runs["control"].metadata["changed_fields_total"] == 0
    assert runs["control"].metadata["intervention_exposure_total"] == 0
    assert runs["feed_diversity"].metadata["intervention_exposure_total"] > 0
    assert runs["bridge"].metadata["changed_fields_total"] > 0
    trace = RunStore(output).load_trace()
    bridge_rows = trace.rows("network_edges", run_id=runs["bridge"].run_id)
    assert any(row["is_bridge"] for row in bridge_rows)
    assert any(
        row["observation"]["network_summary"]["edge_count"] > 36
        for row in trace.rows("step_state", run_id=runs["bridge"].run_id)
    )
    comparison = result.comparison
    assert comparison["arms"]["control"]["aggregate"]["final_value"]["repeats"] == 5
    assert comparison["arms"]["control"]["aggregate"]["final_value"]["standard_error"] > 0
    assert set(comparison["paired_differences"]) == {"feed_diversity", "bridge"}
    assert abs(
        comparison["paired_differences"]["bridge"]["metrics"]["auc"]["mean_difference"]
    ) > 0
    assert comparison["causal_scope"]


def test_determinism_and_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first = run_experiment(
        CONFIG,
        PROJECT_ROOT,
        design_path=DESIGN,
        rounds=3,
        seeds=[7001],
        output_dir=tmp_path / "a",
        code_commit="test_commit",
    )
    second = run_experiment(
        CONFIG,
        PROJECT_ROOT,
        design_path=DESIGN,
        rounds=3,
        seeds=[7001],
        output_dir=tmp_path / "b",
        code_commit="test_commit",
    )
    assert [run.run_id for run in first.runs] == [run.run_id for run in second.runs]
    for name in ("transitions.jsonl", "polarization_metrics.jsonl", "step_state.jsonl"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()

    main(
        [
            "run-experiment",
            "--config",
            str(CONFIG),
            "--project-root",
            str(PROJECT_ROOT),
            "--design",
            str(DESIGN),
            "--rounds",
            "2",
            "--seeds",
            "7002",
            "--output-dir",
            str(tmp_path / "cli"),
            "--code-commit",
            "test_commit",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["completion_flag"] is True
    assert payload["run_count"] == 3
    assert payload["validation_ok"] is True


def test_full_design_config_is_30_rounds_and_5_seeds() -> None:
    design = load_experiment_design(DESIGN, PROJECT_ROOT)
    assert design.rounds == 30
    assert len(design.seeds) == 5
    assert [arm.role for arm in design.arms].count("control") == 1
    assert design.reward_weights is None


@pytest.mark.skipif(
    os.getenv("ODIN_SPRINT6_FULL_E2E") != "1",
    reason="完整 30 轮 × 5 seed 验收由 ODIN_SPRINT6_FULL_E2E=1 触发",
)
def test_full_scale_end_to_end(tmp_path: Path) -> None:
    result = run_experiment(
        CONFIG,
        PROJECT_ROOT,
        design_path=DESIGN,
        output_dir=tmp_path / "full",
        code_commit="test_commit",
    )
    assert result.completion_flag is True
    assert len(result.runs) == 15
    assert len(result.transitions) == 450
