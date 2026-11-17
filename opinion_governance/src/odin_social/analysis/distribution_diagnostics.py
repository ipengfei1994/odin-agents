"""M08：分布形态与双峰性诊断（Sprint 4 专文 §4.3）。

偏度、超额峰度、双峰系数与平滑直方图峰数都是**诊断量**，
不是双峰显著性检验；有限样本、边界截断与分箱数都会影响结论。
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .formula_versions import formula_reference, formula_version
from .metric_registry import Metric
from .models import MetricContext, MetricDefinition


def histogram_peaks(
    values: np.ndarray,
    bins: int,
) -> tuple[int, list[float]]:
    """平滑直方图局部极大数（启发式），返回 (峰数, 峰所在箱中心)。"""
    counts, edges = np.histogram(values, bins=max(4, int(bins)))
    if int(counts.sum()) == 0:
        return 0, []
    padded = np.pad(counts.astype(float), 1)
    smoothed = (padded[:-2] + padded[1:-1] + padded[2:]) / 3.0
    prominence = max(1.0, 0.02 * len(values))
    centers: list[float] = []
    index = 0
    while index < len(smoothed):
        end = index
        while (
            end + 1 < len(smoothed)
            and abs(smoothed[end + 1] - smoothed[index]) < 1e-9
        ):
            end += 1
        height = smoothed[index]
        left = smoothed[index - 1] if index > 0 else 0.0
        right = smoothed[end + 1] if end + 1 < len(smoothed) else 0.0
        if (
            height > 0
            and height > left
            and height >= right
            and height - min(left, right) >= prominence
        ):
            centers.append(float((edges[index] + edges[end + 1]) / 2))
        index = end + 1
    return len(centers), centers


def bimodality_coefficient(
    skew: float,
    excess_kurtosis: float,
    sample_size: int,
) -> float | None:
    """BC = (skew^2 + 1) / (excess_kurtosis + 3(n-1)^2/((n-2)(n-3)))。"""
    if sample_size <= 3:
        return None
    denominator = excess_kurtosis + (
        3 * (sample_size - 1) ** 2 / ((sample_size - 2) * (sample_size - 3))
    )
    if denominator <= 0:
        return None
    return (skew**2 + 1) / denominator


class DistributionShapeMetric(Metric):
    """逐维偏度、超额峰度、双峰系数与直方图峰数。"""

    definition = MetricDefinition(
        metric_id="distribution_shape",
        name="Opinion distribution shape diagnostics",
        version=formula_version("distribution_shape"),
        scope="distribution",
        category="distribution_shape",
        input_schema=["opinions", "dimension_names"],
        parameters={"histogram_bins": 10},
        formula_ref=formula_reference("distribution_shape"),
        direction="context_dependent",
        description="分布形态诊断：偏度/峰度/BC/峰数；不能单独判定社会极化",
    )

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        bins = int(params.get("histogram_bins", 10))
        n = context.n_agents
        values: dict[str, float] = {}
        details: dict[str, Any] = {
            "histogram_bins": bins,
            "sample_size": n,
            "peak_centers": {},
            "note": "BC 与峰数为启发式诊断；小样本或边界截断需结合其它指标解释",
        }
        notes: list[str] = []
        for column, name in enumerate(context.dimension_names):
            column_values = context.opinions[:, column]
            mean = float(column_values.mean())
            centered = column_values - mean
            m2 = float(np.mean(centered**2))
            m3 = float(np.mean(centered**3))
            m4 = float(np.mean(centered**4))
            if m2 <= 1e-12:
                skew = 0.0
                excess_kurtosis = -3.0
                details.setdefault("constant_dimensions", []).append(name)
            else:
                skew = m3 / (m2**1.5)
                excess_kurtosis = m4 / (m2**2) - 3.0
            peaks, centers = histogram_peaks(column_values, bins)
            bc = bimodality_coefficient(skew, excess_kurtosis, n)
            values[f"skew.{name}"] = float(skew)
            values[f"excess_kurtosis.{name}"] = float(excess_kurtosis)
            values[f"peak_count.{name}"] = float(peaks)
            if bc is not None:
                values[f"bimodality_coefficient.{name}"] = float(bc)
            else:
                notes.append(f"维度 {name} 样本量不足或分母非正，未输出双峰系数")
            details["peak_centers"][name] = centers
        details["notes"] = notes
        return values, details


__all__ = [
    "DistributionShapeMetric",
    "histogram_peaks",
    "bimodality_coefficient",
]
