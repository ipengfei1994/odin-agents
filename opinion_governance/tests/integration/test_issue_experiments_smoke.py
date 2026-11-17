"""三维议题实验的最小闭环：单峰 vs 双峰必须产生不同的极化轨迹。"""
from __future__ import annotations

from pathlib import Path

import pytest

from odin_social.simulation import run_simulation_from_experiment

ROOT = Path(__file__).resolve().parents[2]
MOCK_RUNTIME = ROOT / "configs" / "agents" / "agent_runtime.mock.yaml"


def _run(name: str, rounds: int = 5):
    result = run_simulation_from_experiment(
        ROOT / "configs" / "experiments" / name,
        ROOT,
        runtime_config_path=MOCK_RUNTIME,
        rounds=rounds,
        seed=7001,
    )
    assert result.timeseries is not None
    return result


def test_single_peak_runs_and_has_three_dimensions() -> None:
    result = _run("exp_issue_01_single_peak.yaml", rounds=3)
    assert result.timeseries.p0.values
    assert result.timeseries.p0.skipped_metrics == {}
    assert result.timeseries.p0.values["dimension_variance.variance.belief_stance"] >= 0
    assert "dimension_variance.variance.affective_stance" in result.timeseries.p0.values
    assert "dimension_variance.variance.behavioral_stance" in result.timeseries.p0.values


def test_bimodal_has_higher_polarization_than_single_peak() -> None:
    single = _run("exp_issue_01_single_peak.yaml", rounds=5)
    bimodal = _run("exp_issue_02_bimodal_symmetric.yaml", rounds=5)
    single_score = single.timeseries.p0.values["polarization_score.score"]
    bimodal_score = bimodal.timeseries.p0.values["polarization_score.score"]
    assert bimodal_score > single_score


def test_issue_evidence_does_not_initialize_opinions() -> None:
    """初始意见由 preset 决定；同一 seed 下英文/中文同一 preset 的 P0 必须一致。"""
    english = _run("exp_issue_01_single_peak.yaml", rounds=1)
    chinese = _run("exp_issue_07_single_peak_zh.yaml", rounds=1)
    assert english.timeseries.p0.values == chinese.timeseries.p0.values
