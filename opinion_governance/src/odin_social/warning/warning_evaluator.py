"""M09 工程验收：在人工构造的上升 / 稳定 / 波动 / 转变序列上评估预警特征。

这里是**流水线验收**，不是研究结论：误报率、漏报率与提前量仅针对构造序列
与当前阈值配置计算，不能外推为真实社会系统的预警性能。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from odin_social.analysis import PolarizationSnapshot, PolarizationTimeSeries
from odin_social.inputs import WarningConfig

from .feature_extractor import resolve_metric_key
from .rule_based_warning import RuleBasedWarningModel
from .warning_schema import WarningResult

DEFAULT_METRIC_KEY = "polarization_score.score"


def synthetic_series(
    kind: str, *, length: int = 20, seed: int = 7, change_point: int | None = None
) -> list[float]:
    """生成固定种子的构造序列：``rising`` / ``stable`` / ``volatile`` / ``transition``。"""
    rng = np.random.default_rng(seed)
    noise = rng.normal(0.0, 0.004, size=length)
    values: list[float] = []
    for index in range(length):
        if kind == "rising":
            base = 0.20 + 0.020 * index
        elif kind == "stable":
            base = 0.40
        elif kind == "volatile":
            base = 0.40 + 0.08 * (1 if index % 2 == 0 else -1)
        elif kind == "transition":
            point = change_point if change_point is not None else length // 2
            base = 0.30 if index < point else 0.30 + 0.035 * (index - point + 1)
        else:
            raise ValueError(f"未知构造序列类型: {kind}")
        values.append(float(base + noise[index]))
    return values


def series_from_values(
    values: Sequence[float],
    *,
    metric_key: str = DEFAULT_METRIC_KEY,
    run_id: str = "warning_eval",
) -> PolarizationTimeSeries:
    """把构造序列包装成与生产一致的 ``P_t`` 时间序列。"""
    timeseries = PolarizationTimeSeries(
        experiment_id="warning_eval",
        run_id=run_id,
        model_name="synthetic",
        model_version="1.0.0",
    )
    for round_index, value in enumerate(values):
        timeseries.append(
            PolarizationSnapshot(
                round=round_index,
                values={metric_key: float(value)},
                sample_size=1,
            )
        )
    return timeseries


@dataclass
class WarningEvaluation:
    """一次构造序列评估的分项结果（不合成单一「准确率」结论）。"""

    label: str
    metric_key: str
    window_size: int
    change_point: int | None
    results: list[WarningResult] = field(default_factory=list)
    triggered_rounds: list[int] = field(default_factory=list)
    detected: bool = False
    first_trigger_round: int | None = None
    lead_time: int | None = None
    false_positive_rate: float = 0.0
    false_negative_rate: float = 0.0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "label": self.label,
            "metric_key": self.metric_key,
            "window_size": self.window_size,
            "change_point": self.change_point,
            "triggered_rounds": list(self.triggered_rounds),
            "detected": self.detected,
            "first_trigger_round": self.first_trigger_round,
            "lead_time": self.lead_time,
            "false_positive_rate": self.false_positive_rate,
            "false_negative_rate": self.false_negative_rate,
            "notes": list(self.notes),
        }


def evaluate_warning_signals(
    values: Sequence[float],
    config: WarningConfig,
    *,
    change_point: int | None = None,
    metric_key: str = DEFAULT_METRIC_KEY,
    label: str = "synthetic",
    run_id: str = "warning_eval",
) -> WarningEvaluation:
    """逐轮评估构造序列，计算触发轮次、提前量、误报率与漏报率。"""
    for rule in config.rules:
        resolve_metric_key({metric_key: 0.0}, rule.metric)

    timeseries = series_from_values(values, metric_key=metric_key, run_id=run_id)
    model = RuleBasedWarningModel(config)
    results = model.evaluate_timeseries(timeseries, run_id=run_id)
    triggered_rounds = [result.round for result in results if result.triggered]
    first = triggered_rounds[0] if triggered_rounds else None

    before = [result.round for result in results
              if change_point is not None and result.round < change_point]
    after = [result.round for result in results
             if change_point is not None and result.round >= change_point]
    before_hits = len([round_index for round_index in triggered_rounds
                       if change_point is not None and round_index < change_point])
    after_hits = len([round_index for round_index in triggered_rounds
                      if change_point is not None and round_index >= change_point])

    if change_point is None:
        false_positive = len(triggered_rounds) / len(results) if results else 0.0
        false_negative = 0.0
        detected = False
        lead_time = None
        notes = [
            "无转变场景：所有触发轮次都按误报计数；detected 固定为 False",
            "该比例只针对当前构造序列与阈值配置，不是统计意义上的误报率",
        ]
    else:
        false_positive = before_hits / len(before) if before else 0.0
        false_negative = (len(after) - after_hits) / len(after) if after else 0.0
        detected = first is not None
        lead_time = (
            change_point - first
            if first is not None and first <= change_point
            else (0 if first is not None else None)
        )
        notes = [
            "lead_time = 已知转变点 - 首次触发轮次；转变后才触发记为 0",
            "转变后未触发的轮次按漏报计数，未做功效或显著性评估",
        ]

    return WarningEvaluation(
        label=label,
        metric_key=metric_key,
        window_size=config.window_size,
        change_point=change_point,
        results=results,
        triggered_rounds=triggered_rounds,
        detected=detected,
        first_trigger_round=first,
        lead_time=lead_time,
        false_positive_rate=round(false_positive, 6),
        false_negative_rate=round(false_negative, 6),
        notes=notes,
    )


def compare_feature_responses(
    config: WarningConfig,
    *,
    length: int = 20,
    seed: int = 7,
    metric_key: str = DEFAULT_METRIC_KEY,
) -> dict[str, dict[str, float | None]]:
    """对比上升 / 稳定 / 波动序列最后一轮的斜率、方差与 AC1。"""
    comparison: dict[str, dict[str, float | None]] = {}
    for kind in ("rising", "stable", "volatile"):
        values = synthetic_series(kind, length=length, seed=seed)
        timeseries = series_from_values(values, metric_key=metric_key, run_id=f"eval_{kind}")
        extractor = RuleBasedWarningModel(config).extractor
        feature = extractor.extract_round(timeseries, up_to_round=length - 1)[0]
        comparison[kind] = {
            "trend_slope": feature.get("trend_slope"),
            "variance": feature.get("variance"),
            "ac1": feature.get("ac1"),
        }
    return comparison


__all__ = [
    "DEFAULT_METRIC_KEY",
    "WarningEvaluation",
    "synthetic_series",
    "series_from_values",
    "evaluate_warning_signals",
    "compare_feature_responses",
]
