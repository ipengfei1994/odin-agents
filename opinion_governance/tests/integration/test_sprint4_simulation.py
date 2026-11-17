"""Sprint 4 完成标志：多轮意见演化 + 可解释的极化时间序列（联调）。"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from odin_social.analysis import PolarizationTimeSeries
from odin_social.cli import main
from odin_social.initialization import build_s0_from_experiment
from odin_social.inputs import load_experiment
from odin_social.opinion import OpinionValidationError, hash_matrix
from odin_social.simulation import run_simulation, run_simulation_from_experiment

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT_ROOT / "configs/experiments/exp_demo.yaml"


def _s0_and_loaded() -> tuple[Any, Any]:
    resolved = load_experiment(CONFIG, PROJECT_ROOT)
    bundle = build_s0_from_experiment(CONFIG, PROJECT_ROOT).bundle
    return bundle, resolved.loaded_experiment


def test_end_to_end_produces_p0_and_round_by_round_pt(tmp_path: Path) -> None:
    output = tmp_path / "simulation.json"
    result = run_simulation_from_experiment(
        CONFIG, PROJECT_ROOT, rounds=4, output_path=output
    )
    series = result.timeseries
    assert series is not None
    assert series.snapshot_rounds == [0, 1, 2, 3, 4]
    assert len(result.states) == 5
    assert result.rounds == 4
    assert result.metadata["model_name"] == "multi_hk"
    assert result.metadata["opinion_seed_source"] == "seed_bundle.extra.opinion_update"

    p0 = series.p0
    p4 = series.get(4)
    assert p4.values["dimension_variance.variance_weighted"] < p0.values[
        "dimension_variance.variance_weighted"
    ]
    assert series.pt("dimension_variance", "variance.economy")[0] != series.pt(
        "dimension_variance", "variance.economy"
    )[-1]

    for snapshot in series.snapshots:
        assert all(np.isfinite(value) for value in snapshot.values.values())
        assert set(snapshot.metric_versions) == set(result.metadata["metric_ids"])
        assert snapshot.metric_versions == result.metadata["metric_versions"]
        assert snapshot.formula_refs == result.metadata["formula_refs"]
    assert len(series.formula_versions) == len(result.metadata["metric_ids"])
    assert {definition.metric_id for definition in series.metric_definitions} == set(
        result.metadata["metric_ids"]
    )

    logs = result.update_logs.records
    assert [record.round for record in logs] == [1, 2, 3, 4]
    assert logs[0].input_hash == hash_matrix(result.initial_state.values)
    for previous, current in zip(logs, logs[1:]):
        assert previous.output_hash == current.input_hash
    assert all(record.status == "ok" for record in logs)
    assert all(
        record.network_snapshot_id == result.metadata["network_snapshot_id"]
        for record in logs
    )
    assert all(record.parameters_hash == result.metadata["model_parameters_hash"] for record in logs)
    assert all(record.diagnostics["invalid_value_count"] == 0 for record in logs)
    assert logs[0].diagnostics["max_abs_delta"] > 0

    lower = np.asarray(result.metadata["opinion_bounds"]["lower"])
    upper = np.asarray(result.metadata["opinion_bounds"]["upper"])
    for state in result.states:
        assert np.all(state.values >= lower) and np.all(state.values <= upper)
    np.testing.assert_array_equal(result.states[0].values, result.initial_state.values)

    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["metric_timeseries"]["snapshots"][0]["round"] == 0
    assert saved["run_metadata"]["round_semantics"].startswith("P0 = 初始化 X0")
    restored = PolarizationTimeSeries.model_validate(saved["metric_timeseries"])
    assert restored.p0.metric_versions == p0.metric_versions
    assert len(saved["opinion_history"]) == 5
    assert len(saved["update_logs"]["records"]) == 4


def test_same_seed_reproduces_states_metrics_and_run_id() -> None:
    bundle, loaded = _s0_and_loaded()
    first = run_simulation(bundle, loaded, rounds=3, seed=77)
    second = run_simulation(bundle, loaded, rounds=3, seed=77)

    assert first.run_id == second.run_id
    assert first.metadata["final_state_hash"] == second.metadata["final_state_hash"]
    assert first.timeseries is not None and second.timeseries is not None
    assert first.timeseries.rows() == second.timeseries.rows()
    np.testing.assert_array_equal(first.states[-1].values, second.states[-1].values)


def test_exposure_and_interaction_refs_are_traceable() -> None:
    bundle, loaded = _s0_and_loaded()
    result = run_simulation(
        bundle,
        loaded,
        rounds=2,
        exposure_provider=lambda round_index: [
            SimpleNamespace(exposure_id=f"exp_{round_index}")
        ],
        interaction_provider=lambda round_index: [
            SimpleNamespace(event_id=f"evt_{round_index}")
        ],
    )
    assert [record.exposure_refs for record in result.update_logs.records] == [
        ["exp_0"],
        ["exp_1"],
    ]
    assert [record.interaction_refs for record in result.update_logs.records] == [
        ["evt_0"],
        ["evt_1"],
    ]
    assert result.metadata["feed_coupling"] == "exposure_provider"


def test_invalid_s0_is_rejected_before_p0() -> None:
    bundle, loaded = _s0_and_loaded()
    broken = bundle.model_copy(deep=True)
    broken.opinions[0].values["economy"] = 5.0
    with pytest.raises(OpinionValidationError):
        run_simulation(broken, loaded, rounds=1)


def test_cli_run_simulation_writes_timeseries(tmp_path: Path, capsys: Any) -> None:
    output = tmp_path / "cli_simulation.json"
    code = main(
        [
            "run-simulation",
            "--config",
            str(CONFIG),
            "--project-root",
            str(PROJECT_ROOT),
            "--rounds",
            "2",
            "--output",
            str(output),
        ]
    )
    assert code == 0 and output.is_file()
    assert '"pt_rounds"' in capsys.readouterr().out
    saved = json.loads(output.read_text(encoding="utf-8"))
    assert saved["metric_timeseries"]["snapshot_rounds"] == [0, 1, 2]
