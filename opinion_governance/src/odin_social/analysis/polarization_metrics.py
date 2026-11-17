"""M08：意见离散程度、群体分离与（谨慎使用的）综合分数。

方差衡量分散程度，不等于极化；群体标签必须来自实验设定，
不得按当前意见结果事后划组（Sprint 4 专文 §4.2 / §4.4 / §4.6）。
"""

from __future__ import annotations

import itertools
from typing import Any

import numpy as np

from .formula_versions import formula_reference, formula_version
from .metric_registry import Metric, MetricInputError
from .models import (
    MetricContext,
    MetricDefinition,
    MetricValidation,
    group_array,
    resolve_dimension_weights,
)


def _fixed_ddof(params: dict[str, Any]) -> None:
    if int(params.get("ddof", 0)) != 0:
        raise MetricInputError("改变方差 ddof 口径必须升级指标公式版本，不能静默变更")


def _group_statistics(
    context: MetricContext,
    weights: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, dict[str, list[float]], dict[str, int]]:
    """返回 (组间方差 B_k, 组内方差 W_k, 各组均值, 各组样本量)。"""
    groups = group_array(context)
    if groups is None:  # pragma: no cover - validate_input 已拦截
        raise MetricInputError("缺少群体标签")
    opinions = context.opinions
    n, k = opinions.shape
    overall_mean = opinions.mean(axis=0)
    between = np.zeros(k, dtype=float)
    within = np.zeros(k, dtype=float)
    means: dict[str, list[float]] = {}
    sizes: dict[str, int] = {}
    for label in sorted({str(item) for item in groups.tolist()}):
        mask = groups == label
        block = opinions[mask]
        size = int(block.shape[0])
        if size == 0:
            continue
        group_mean = block.mean(axis=0)
        group_variance = ((block - group_mean) ** 2).mean(axis=0)
        between += (size / n) * (group_mean - overall_mean) ** 2
        within += (size / n) * group_variance
        means[label] = group_mean.tolist()
        sizes[label] = size
    return between, within, means, sizes


class DimensionVarianceMetric(Metric):
    """总体方差 V_k 与多维加权分散度 V_multi。"""

    definition = MetricDefinition(
        metric_id="dimension_variance",
        name="Opinion variance (population, ddof=0)",
        version=formula_version("dimension_variance"),
        scope="population_dimension",
        category="opinion_dispersion",
        input_schema=["opinions", "dimension_names"],
        parameters={"dimension_weights": None, "ddof": 0},
        formula_ref=formula_reference("dimension_variance"),
        direction="context_dependent",
        valid_range=(0.0, 1e9),
        description="逐维总体方差；衡量意见分散程度，不单独等同于极化",
    )

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        _fixed_ddof(params)
        weights = resolve_dimension_weights(context.n_dimensions, params)
        mean = context.opinions.mean(axis=0)
        variance = ((context.opinions - mean) ** 2).mean(axis=0)
        values = {
            f"variance.{name}": float(number)
            for name, number in zip(context.dimension_names, variance)
        }
        values["variance_weighted"] = float(weights @ variance)
        details = {
            "mean": {
                name: float(number) for name, number in zip(context.dimension_names, mean)
            },
            "dimension_weights": weights.tolist(),
            "ddof": 0,
            "group_label_source": context.parameters.get("group_label_source"),
            "interpretation": "方差是离散指标；需与分布形态、群体差异并列报告",
        }
        return values, details


class OpinionStdMetric(Metric):
    """总体标准差 SD_k。"""

    definition = MetricDefinition(
        metric_id="opinion_std",
        name="Opinion standard deviation",
        version=formula_version("opinion_std"),
        scope="population_dimension",
        category="opinion_dispersion",
        input_schema=["opinions", "dimension_names"],
        parameters={"dimension_weights": None, "ddof": 0},
        formula_ref=formula_reference("opinion_std"),
        direction="context_dependent",
        valid_range=(0.0, 1e9),
        description="逐维总体标准差；与方差同样只描述离散程度",
    )

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        _fixed_ddof(params)
        weights = resolve_dimension_weights(context.n_dimensions, params)
        variance = context.opinions.var(axis=0)
        std = np.sqrt(variance)
        values = {
            f"std.{name}": float(number)
            for name, number in zip(context.dimension_names, std)
        }
        values["std_weighted"] = float(weights @ std)
        return values, {"dimension_weights": weights.tolist(), "ddof": 0}


class GroupBetweenVarianceMetric(Metric):
    """组间方差 B_k、组内方差 W_k 与组间占比。"""

    definition = MetricDefinition(
        metric_id="group_between_variance",
        name="Between-group opinion variance",
        version=formula_version("group_between_variance"),
        scope="population_group",
        category="group_separation",
        input_schema=["opinions", "group_labels"],
        parameters={"dimension_weights": None, "ddof": 0},
        formula_ref=formula_reference("group_between_variance"),
        direction="higher_more_separated",
        description="群体分离：组间与组内方差并列输出；群体标签来自实验设定",
    )
    required_inputs = ("group_labels",)

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        _fixed_ddof(params)
        weights = resolve_dimension_weights(context.n_dimensions, params)
        between, within, means, sizes = _group_statistics(context, weights)
        total = between + within
        ratio = np.divide(between, total, out=np.zeros_like(between), where=total > 0)
        values: dict[str, float] = {}
        for index, name in enumerate(context.dimension_names):
            values[f"between.{name}"] = float(between[index])
            values[f"within.{name}"] = float(within[index])
            values[f"between_ratio.{name}"] = float(ratio[index])
        values["between_weighted"] = float(weights @ between)
        values["within_weighted"] = float(weights @ within)
        details = {
            "group_sizes": sizes,
            "group_means": means,
            "dimension_weights": weights.tolist(),
            "group_label_source": context.parameters.get("group_label_source", "unspecified"),
        }
        return values, details


class GroupCenterDistanceMetric(Metric):
    """预先定义群体之间的意见中心距离。"""

    definition = MetricDefinition(
        metric_id="group_center_distance",
        name="Group opinion center distance",
        version=formula_version("group_center_distance"),
        scope="population_group",
        category="group_separation",
        input_schema=["opinions", "group_labels"],
        parameters={"dimension_weights": None},
        formula_ref=formula_reference("group_center_distance"),
        direction="higher_more_separated",
        description="加权欧氏距离下的群体中心距离；不是显著性检验",
    )
    required_inputs = ("group_labels",)

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        weights = resolve_dimension_weights(context.n_dimensions, params)
        _, _, means, sizes = _group_statistics(context, weights)
        labels = sorted(means)
        distances: dict[str, float] = {}
        for first, second in itertools.combinations(labels, 2):
            delta = np.asarray(means[first]) - np.asarray(means[second])
            distances[f"{first}__{second}"] = float(
                np.sqrt(np.dot(weights, delta * delta))
            )
        values: dict[str, float] = {
            "max_center_distance": max(distances.values(), default=0.0),
            "mean_center_distance": (
                float(np.mean(list(distances.values()))) if distances else 0.0
            ),
        }
        for index, name in enumerate(context.dimension_names):
            values[f"max_abs_diff.{name}"] = max(
                (
                    abs(means[first][index] - means[second][index])
                    for first, second in itertools.combinations(labels, 2)
                ),
                default=0.0,
            )
        details = {
            "pair_distances": distances,
            "group_sizes": sizes,
            "dimension_weights": weights.tolist(),
            "group_label_source": context.parameters.get("group_label_source", "unspecified"),
        }
        return values, details


class PolarizationScoreMetric(Metric):
    """固定基线标准化的综合对照分数（谨慎使用）。

    参考均值 / 标准差与权重必须来自配置中的固定基线，
    每轮使用同一组参数，禁止按当前轮次动态重算。
    """

    definition = MetricDefinition(
        metric_id="polarization_score",
        name="Composite polarization score (fixed baseline)",
        version=formula_version("polarization_score"),
        scope="composite",
        category="composite",
        input_schema=["opinions", "group_labels", "fixed_baseline"],
        parameters={
            "dimension_weights": None,
            "ddof": 0,
            "composite": {},
        },
        formula_ref=formula_reference("polarization_score"),
        direction="higher_more_polarized",
        description="谨慎使用的综合对照分数；不能替代分维度、分概念的并列指标",
    )
    required_inputs = ("group_labels",)

    def validate_input(self, context: MetricContext) -> MetricValidation:
        validation = super().validate_input(context)
        if validation.skipped or not validation.ok:
            return validation
        composite = self._composite(context)
        weights = composite.get("weights") or {}
        reference = composite.get("reference") or {}
        total = sum(float(value) for value in weights.values()) if weights else 0.0
        if (
            not weights
            or not reference
            or any(name not in reference for name in weights)
            or abs(total - 1.0) > 1e-9
        ):
            validation.skip("缺少固定基线或归一化权重，综合分数不计算")
        return validation

    def _composite(self, context: MetricContext) -> dict[str, Any]:
        merged = dict(self._effective_parameters(context))
        composite = dict(merged.get("composite") or {})
        if not composite:
            composite = {
                "weights": merged.get("weights"),
                "reference": merged.get("reference"),
            }
        return composite

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        _fixed_ddof(params)
        composite = self._composite(context)
        weights = {str(key): float(value) for key, value in composite["weights"].items()}
        reference = composite["reference"]
        dimension_weights = resolve_dimension_weights(context.n_dimensions, params)
        variance = context.opinions.var(axis=0)
        between, _, _, _ = _group_statistics(context, dimension_weights)
        raw = {
            "variance_weighted": float(dimension_weights @ variance),
            "between_weighted": float(dimension_weights @ between),
        }
        z_scores: dict[str, float] = {}
        for name, alpha in weights.items():
            if name not in raw:
                raise MetricInputError(f"综合分数引用了未知分量: {name}")
            baseline = reference[name]
            sigma = float(baseline["std"])
            if sigma <= 0:
                raise MetricInputError(f"固定基线 {name}.std 必须大于 0")
            z_scores[name] = (raw[name] - float(baseline["mean"])) / sigma
        score = float(sum(alpha * z_scores[name] for name, alpha in weights.items()))
        values = {"score": score}
        values.update({f"z.{name}": float(value) for name, value in z_scores.items()})
        details = {
            "raw_components": raw,
            "weights": weights,
            "fixed_reference": reference,
            "dimension_weights": dimension_weights.tolist(),
            "note": "基线来自配置且逐轮固定；该分数仅为对照，不作为唯一极化结论",
        }
        return values, details


__all__ = [
    "DimensionVarianceMetric",
    "OpinionStdMetric",
    "GroupBetweenVarianceMetric",
    "GroupCenterDistanceMetric",
    "PolarizationScoreMetric",
]
