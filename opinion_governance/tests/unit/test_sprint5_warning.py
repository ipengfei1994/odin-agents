"""Sprint 5 · M09 单元测试：滚动特征、窗口不足、规则组合与预警评估。"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from odin_social.contracts import RiskLevel, WarningEvent
from odin_social.inputs import (
    BaselineFeatureSpec,
    RuleCondition,
    WarningConfig,
    WarningRule,
    load_experiment,
)
from odin_social.warning import (
    DEFAULT_METRIC_KEY,
    FeatureExtractionError,
    RuleBasedWarningModel,
    autocorrelation_lag1,
    compare_feature_responses,
    compute_rolling,
    evaluate_warning_signals,
    history_from_timeseries,
    resolve_metric_key,
    rolling_variance,
    series_from_values,
    synthetic_series,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROOT_CONFIG = PROJECT_ROOT / "configs" / "experiments" / "exp_demo.yaml"


def _demo_config() -> WarningConfig:
    return load_experiment(ROOT_CONFIG, PROJECT_ROOT).loaded_experiment.warning_config


def _simple_config(**overrides: object) -> WarningConfig:
    fields: dict[str, object] = {
        "schema_version": "1.0",
        "window_size": 3,
        "variance_ddof": 1,
        "metric_keys": [DEFAULT_METRIC_KEY],
        "warning_model_version": "test_model@1.0.0",
        "threshold_config_version": "test_thresholds@1.0.0",
        "rules": [
            WarningRule(
                rule_id="rising",
                metric=DEFAULT_METRIC_KEY,
                feature="trend_slope",
                operator="increase",
                threshold=0.01,
                risk_level="high",
            )
        ],
    }
    fields.update(overrides)
    return WarningConfig.model_validate(fields)


def test_rolling_features_match_closed_form_values() -> None:
    stats = compute_rolling([1.0, 2.0, 3.0, 4.0, 5.0], window_size=5, ddof=1)
    assert stats.status == "valid"
    assert stats.mean == pytest.approx(3.0)
    assert stats.variance == pytest.approx(2.5)  # ddof=1，总体方差为 2.0
    assert stats.ac1 == pytest.approx(0.4)
    assert stats.trend_slope == pytest.approx(1.0)
    assert stats.level == pytest.approx(5.0)
    assert stats.change == pytest.approx(1.0)
    assert stats.r_squared == pytest.approx(1.0)


def test_variance_ddof_is_fixed_and_recorded() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    sample = compute_rolling(values, window_size=5, ddof=1)
    population = rolling_variance(values, window_size=5, ddof=0)
    assert sample.ddof == 1
    assert sample.variance == pytest.approx(2.5)
    assert population == pytest.approx(2.0)
    assert compute_rolling(values, window_size=5).ddof == 1


def test_insufficient_history_never_fills_zero() -> None:
    stats = compute_rolling([0.1, 0.2, 0.3], window_size=5)
    assert stats.status == "insufficient_history"
    assert stats.valid_observations == 3
    assert stats.as_values() == {}
    assert any("insufficient_history" in note for note in stats.notes)


def test_ac1_is_none_for_constant_window_and_not_zero() -> None:
    stats = compute_rolling([0.4] * 5, window_size=5)
    assert stats.status == "valid"
    assert stats.ac1 is None
    assert "ac1" not in stats.as_values()
    assert "ac1" in stats.undefined_features
    assert autocorrelation_lag1(np.asarray([0.4] * 5)) is None


def test_missing_and_non_finite_observations_are_not_filled() -> None:
    stats = compute_rolling(
        [0.1, None, 0.2, float("nan"), 0.3, 0.4, 0.5], window_size=5
    )
    assert stats.status == "valid"
    assert stats.valid_observations == 5
    assert stats.mean == pytest.approx(0.3)
    assert any("缺失" in note for note in stats.notes)
    assert any("非有限" in note for note in stats.notes)


def test_ols_slope_reports_standard_error_and_confidence_interval() -> None:
    values = [0.10, 0.13, 0.14, 0.19, 0.22]
    stats = compute_rolling(values, window_size=5)
    assert stats.slope_stderr is not None and stats.slope_stderr > 0
    assert stats.slope_ci95 is not None
    lower, upper = stats.slope_ci95
    assert lower <= stats.trend_slope <= upper
    assert stats.r_squared is not None and 0 < stats.r_squared < 1


def test_resolve_metric_key_exact_unique_prefix_and_ambiguous() -> None:
    values = {
        "polarization_score.score": 0.2,
        "dimension_variance.variance.economy": 0.1,
        "dimension_variance.variance.environment": 0.3,
    }
    assert resolve_metric_key(values, "polarization_score.score") == "polarization_score.score"
    assert (
        resolve_metric_key(values, "polarization_score") == "polarization_score.score"
    )
    with pytest.raises(FeatureExtractionError, match="个分项"):
        resolve_metric_key(values, "dimension_variance")


def test_feature_extractor_only_reads_current_and_history() -> None:
    config = _demo_config()
    values = [0.20 + 0.01 * index for index in range(12)]
    series = series_from_values(values)
    model = RuleBasedWarningModel(config)
    before = model.extractor.extract_round(series, up_to_round=5)

    future = float(series.get(6).values[DEFAULT_METRIC_KEY])
    series.get(6).values[DEFAULT_METRIC_KEY] = 999.0
    after = model.extractor.extract_round(series, up_to_round=5)

    assert len(history_from_timeseries(series, up_to_round=5, metric_key=DEFAULT_METRIC_KEY)) == 6
    assert before[0].model_dump() == after[0].model_dump()
    assert future != 999.0
    assert 999.0 not in history_from_timeseries(
        series, up_to_round=5, metric_key=DEFAULT_METRIC_KEY
    )


def test_warning_config_thresholds_and_versions_are_traceable() -> None:
    config = _demo_config()
    assert config.rules[0].threshold == 0.75
    assert config.window_size == 5
    assert config.variance_ddof == 1

    results = RuleBasedWarningModel(config).evaluate_timeseries(
        series_from_values([0.20 + 0.01 * i for i in range(8)]), run_id="r1"
    )
    assert results[0].status == "insufficient_history"
    assert results[-1].warning_model_version == config.warning_model_version
    assert results[-1].threshold_config_version == config.threshold_config_version
    assert results[-1].features[0].ddof == config.variance_ddof
    assert results[-1].rule_evidence[0].threshold_sources == ["configured"]
    assert all(item.required_consecutive_windows >= 1 for item in results[-1].rule_evidence)


def test_rule_combination_and_min_consecutive_windows() -> None:
    config = _simple_config(
        rules=[
            WarningRule(
                rule_id="combo",
                metric=DEFAULT_METRIC_KEY,
                risk_level="high",
                min_consecutive_windows=2,
                all=[
                    RuleCondition(feature="trend_slope", operator="gte", threshold=0.01),
                    RuleCondition(feature="variance", operator="gt", threshold=0.0),
                ],
            )
        ]
    )
    results = RuleBasedWarningModel(config).evaluate_timeseries(
        series_from_values([0.10, 0.12, 0.14, 0.16, 0.18]), run_id="r2"
    )
    evidence = [result.rule_evidence[0] for result in results]
    assert evidence[2].consecutive_windows == 1 and not evidence[2].triggered
    assert evidence[3].consecutive_windows == 2 and evidence[3].triggered
    assert results[3].triggered_rules == ["combo"]
    assert results[3].risk_level == RiskLevel.HIGH
    assert results[3].risk_score == pytest.approx(0.8)
    assert results[3].rule_evidence[0].conditions[0].status == "hit"


def test_baseline_zscore_unavailable_when_std_is_zero() -> None:
    config = _simple_config(
        baseline={"variance_zscore": BaselineFeatureSpec(mean=0.0, std=0.0)},
        rules=[
            WarningRule(
                rule_id="zscore",
                metric=DEFAULT_METRIC_KEY,
                feature="variance_zscore",
                operator="gte",
                threshold=-100.0,
                risk_level="low",
                threshold_source="baseline_zscore",
            )
        ],
    )
    results = RuleBasedWarningModel(config).evaluate_timeseries(
        series_from_values([0.10, 0.12, 0.14, 0.16]), run_id="r3"
    )
    feature = results[-1].features[0]
    assert "variance_zscore" not in feature.values
    assert "variance_zscore" in feature.undefined_features
    assert any("不可用" in note for note in feature.notes)
    assert not results[-1].triggered
    assert results[-1].rule_evidence[0].conditions[0].status == "threshold_unavailable"


def test_warning_result_to_contract_only_when_triggered() -> None:
    config = _simple_config()
    results = RuleBasedWarningModel(config).evaluate_timeseries(
        series_from_values([0.10, 0.12, 0.14, 0.16]), run_id="r4"
    )
    assert results[0].to_contract() is None
    event = results[-1].to_contract()
    assert isinstance(event, WarningEvent)
    assert event.triggered_rules == ["rising"]
    assert event.round == results[-1].round
    assert 0.0 <= event.risk_score <= 1.0


def test_warning_evaluation_is_deterministic() -> None:
    config = _demo_config()
    values = [0.20 + 0.015 * index for index in range(10)]
    first = RuleBasedWarningModel(config).evaluate_timeseries(
        series_from_values(values), run_id="r5"
    )
    second = RuleBasedWarningModel(config).evaluate_timeseries(
        series_from_values(values), run_id="r5"
    )
    assert [item.warning_id for item in first] == [item.warning_id for item in second]
    assert [item.feature_values for item in first] == [item.feature_values for item in second]
    assert [item.triggered_rules for item in first] == [
        item.triggered_rules for item in second
    ]


def test_compare_feature_responses_on_constructed_series() -> None:
    comparison = compare_feature_responses(_demo_config(), length=20, seed=7)
    rising = comparison["rising"]
    stable = comparison["stable"]
    volatile = comparison["volatile"]
    assert rising["trend_slope"] is not None and rising["trend_slope"] > 0.01
    assert stable["trend_slope"] is not None and abs(stable["trend_slope"]) < 0.01
    assert volatile["variance"] > stable["variance"]
    assert volatile["ac1"] < rising["ac1"]
    assert all(math.isfinite(value) for item in comparison.values() for value in item.values() if value is not None)


def test_evaluation_reports_false_positive_negative_and_lead_time() -> None:
    config = _demo_config()
    stable = synthetic_series("stable", length=20, seed=11)
    stable_eval = evaluate_warning_signals(stable, config, label="no_transition")
    assert stable_eval.change_point is None
    assert not stable_eval.detected
    assert 0.0 <= stable_eval.false_positive_rate <= 1.0
    assert any("无转变" in note for note in stable_eval.notes)

    values = synthetic_series("transition", length=20, seed=11, change_point=10)
    transition = evaluate_warning_signals(values, config, change_point=10)
    assert transition.detected
    assert transition.first_trigger_round is not None
    assert transition.lead_time is not None and transition.lead_time >= 0
    assert 0.0 <= transition.false_negative_rate <= 1.0
    assert 0.0 <= transition.false_positive_rate <= 1.0
    assert all(result.round == index for index, result in enumerate(transition.results))
