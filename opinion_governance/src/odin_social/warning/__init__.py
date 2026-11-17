"""M09：极化风险预警（Sprint 5）。

典型用法::

    model = RuleBasedWarningModel(loaded.warning_config)
    warnings = model.evaluate_timeseries(simulation.timeseries, run_id=simulation.run_id)
    event = warnings[-1].to_contract()   # 未触发时为 None

只读取当前与历史 ``P_t``；窗口不足返回 ``insufficient_history``，不填充 0。
"""

from .feature_extractor import (
    FeatureExtractionError,
    FeatureExtractor,
    history_from_timeseries,
    resolve_metric_key,
)
from .rolling_statistics import (
    INSUFFICIENT_HISTORY,
    VALID,
    RollingStats,
    autocorrelation_lag1,
    compute_rolling,
    ols_slope,
    rolling_mean,
    rolling_variance,
)
from .rule_based_warning import (
    OPERATORS,
    RISK_SCORES,
    RuleBasedWarningModel,
    compare,
)
from .warning_evaluator import (
    DEFAULT_METRIC_KEY,
    WarningEvaluation,
    compare_feature_responses,
    evaluate_warning_signals,
    series_from_values,
    synthetic_series,
)
from .warning_schema import (
    ConditionEvidence,
    FeatureVector,
    RuleEvidence,
    WarningResult,
    warning_result_id,
)

__all__ = [
    "FeatureExtractor",
    "FeatureExtractionError",
    "history_from_timeseries",
    "resolve_metric_key",
    "RollingStats",
    "INSUFFICIENT_HISTORY",
    "VALID",
    "compute_rolling",
    "rolling_mean",
    "rolling_variance",
    "autocorrelation_lag1",
    "ols_slope",
    "RuleBasedWarningModel",
    "RISK_SCORES",
    "OPERATORS",
    "compare",
    "WarningResult",
    "FeatureVector",
    "RuleEvidence",
    "ConditionEvidence",
    "warning_result_id",
    "WarningEvaluation",
    "synthetic_series",
    "series_from_values",
    "evaluate_warning_signals",
    "compare_feature_responses",
    "DEFAULT_METRIC_KEY",
]
