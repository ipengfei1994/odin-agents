"""M08：Sprint 4 内置指标的默认装配。"""

from __future__ import annotations

from typing import Any

from odin_social.inputs.config_models import MetricConfig

from .distribution_diagnostics import DistributionShapeMetric
from .formula_versions import FormulaVersionRegistry
from .metric_registry import MetricRegistry, MetricRegistryError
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

DEFAULT_METRIC_CLASSES: tuple[type[Any], ...] = (
    DimensionVarianceMetric,
    OpinionStdMetric,
    GroupBetweenVarianceMetric,
    GroupCenterDistanceMetric,
    CrossGroupEdgeRatioMetric,
    EdgeOpinionDistanceMetric,
    ModularityMetric,
    DistributionShapeMetric,
    PolarizationScoreMetric,
)


def build_default_registry(
    *,
    metric_config: MetricConfig | None = None,
    formula_versions: FormulaVersionRegistry | None = None,
) -> MetricRegistry:
    """注册第一版指标组，并校验配置中声明的指标都已登记。"""
    registry = MetricRegistry(
        formula_versions or FormulaVersionRegistry.with_defaults()
    )
    for metric_cls in DEFAULT_METRIC_CLASSES:
        registry.register(metric_cls())
    if metric_config is not None:
        unknown = [
            metric_id
            for metric_id in metric_config.metrics
            if metric_id not in registry.metric_ids()
        ]
        if unknown:
            raise MetricRegistryError(f"配置声明了未注册的指标: {unknown}")
    return registry


def default_metric_ids() -> list[str]:
    return [metric_cls.definition.metric_id for metric_cls in DEFAULT_METRIC_CLASSES]


__all__ = ["DEFAULT_METRIC_CLASSES", "build_default_registry", "default_metric_ids"]
