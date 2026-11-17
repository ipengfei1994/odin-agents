"""M08：极化指标分析（Sprint 4）。

典型用法::

    registry = build_default_registry(metric_config=loaded.metric_config)
    series = build_timeseries(registry, experiment_id=..., run_id=...,
                              model_name=..., model_version=..., metric_ids=...)
    series.append(compute_snapshot(registry, context_t0, metric_ids))   # P0
    series.append(compute_snapshot(registry, context_t1, metric_ids))   # P1

``P_t`` 是指标向量；公式版本记录与指标定义随时间序列一起保存，
历史结果不受后续公式变更覆盖。
"""

from .distribution_diagnostics import (
    DistributionShapeMetric,
    bimodality_coefficient,
    histogram_peaks,
)
from .formula_versions import (
    FORMULA_SPECS,
    FormulaVersion,
    FormulaVersionConflict,
    FormulaVersionRegistry,
    default_formula_records,
    formula_reference,
    formula_version,
)
from .metric_registry import (
    Metric,
    MetricInputError,
    MetricRegistry,
    MetricRegistryError,
    MetricResultError,
)
from .metric_validator import validate_context, validate_result
from .models import (
    MetricContext,
    MetricDefinition,
    MetricResult,
    MetricValidation,
    edges_from_snapshot,
    resolve_dimension_weights,
)
from .network_metrics import (
    CrossGroupEdgeRatioMetric,
    EdgeOpinionDistanceMetric,
    ModularityMetric,
)
from .polarization_metrics import (
    DimensionVarianceMetric,
    GroupBetweenVarianceMetric,
    GroupCenterDistanceMetric,
    OpinionStdMetric,
    PolarizationScoreMetric,
)
from .registry_setup import (
    DEFAULT_METRIC_CLASSES,
    build_default_registry,
    default_metric_ids,
)
from .timeseries import (
    PolarizationSnapshot,
    PolarizationTimeSeries,
    build_timeseries,
    compute_snapshot,
)

__all__ = [
    "MetricContext",
    "MetricDefinition",
    "MetricResult",
    "MetricValidation",
    "Metric",
    "MetricRegistry",
    "MetricInputError",
    "MetricResultError",
    "MetricRegistryError",
    "validate_context",
    "validate_result",
    "edges_from_snapshot",
    "resolve_dimension_weights",
    "FORMULA_SPECS",
    "FormulaVersion",
    "FormulaVersionConflict",
    "FormulaVersionRegistry",
    "default_formula_records",
    "formula_reference",
    "formula_version",
    "DimensionVarianceMetric",
    "OpinionStdMetric",
    "GroupBetweenVarianceMetric",
    "GroupCenterDistanceMetric",
    "PolarizationScoreMetric",
    "CrossGroupEdgeRatioMetric",
    "EdgeOpinionDistanceMetric",
    "ModularityMetric",
    "DistributionShapeMetric",
    "histogram_peaks",
    "bimodality_coefficient",
    "DEFAULT_METRIC_CLASSES",
    "default_metric_ids",
    "build_default_registry",
    "PolarizationSnapshot",
    "PolarizationTimeSeries",
    "compute_snapshot",
    "build_timeseries",
]
