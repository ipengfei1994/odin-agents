"""M09 滑动特征提取：从 ``P_t`` 时间序列生成滚动特征向量。

红线（实施文档 §11.6 / IT-09）：预警**只能读取当前与历史数据**。
``history_from_timeseries()`` 遇到 ``round > up_to_round`` 立即停止遍历，
不会为了补齐窗口去读取未来快照。
"""

from __future__ import annotations

from typing import Mapping, Sequence

from odin_social.analysis import PolarizationTimeSeries
from odin_social.inputs import WarningConfig

from .rolling_statistics import compute_rolling
from .warning_schema import FeatureVector


class FeatureExtractionError(ValueError):
    """指标键无法解析或特征输入不合法。"""


def resolve_metric_key(values: Mapping[str, float], metric: str) -> str:
    """把规则中的 ``metric`` 解析为 ``P_t`` 的扁平键。

    ``P_t`` 的键形如 ``f"{metric_id}.{key}"``（Sprint 4 交接文档 §4.4）。
    优先精确匹配；否则要求该 metric_id 只对应一个分项，避免任意挑选。
    """
    if metric in values:
        return metric
    prefix = f"{metric}."
    matches = sorted(key for key in values if key.startswith(prefix))
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FeatureExtractionError(f"P_t 中不存在指标键: {metric}")
    raise FeatureExtractionError(
        f"指标 {metric} 在 P_t 中有 {len(matches)} 个分项，规则必须写明完整扁平键"
    )


def history_from_timeseries(
    series: PolarizationTimeSeries, *, up_to_round: int, metric_key: str
) -> list[float | None]:
    """返回 ``round <= up_to_round`` 的指标观测，缺失轮次保留 ``None``。"""
    history: list[float | None] = []
    for snapshot in series.snapshots:
        if snapshot.round > up_to_round:
            break
        history.append(snapshot.values.get(metric_key))
    return history


class FeatureExtractor:
    """按 ``WarningConfig`` 的窗口与基线口径提取特征。"""

    def __init__(self, config: WarningConfig) -> None:
        self.config = config

    def metric_keys(self, snapshot_values: Mapping[str, float]) -> list[str]:
        """确定本次运行分析的扁平指标键列表。"""
        if self.config.metric_keys:
            keys = list(self.config.metric_keys)
        else:
            keys = [
                resolve_metric_key(snapshot_values, rule.metric)
                for rule in self.config.rules
            ]
        seen: set[str] = set()
        ordered: list[str] = []
        for key in keys:
            resolved = resolve_metric_key(snapshot_values, key)
            if resolved not in seen:
                seen.add(resolved)
                ordered.append(resolved)
        if not ordered:
            raise FeatureExtractionError("预警配置未声明任何可分析的指标键")
        return ordered

    def _baseline_zscores(
        self, values: Mapping[str, float], notes: list[str]
    ) -> dict[str, float]:
        """固定基线的 z 分数；尺度过小或缺失时标记阈值不可用，不补 0。"""
        zscores: dict[str, float] = {}
        for name, spec in self.config.baseline.items():
            source = name[: -len("_zscore")] if name.endswith("_zscore") else name
            observed = values.get(source)
            if observed is None:
                notes.append(f"基线 {name} 缺少源特征 {source}，阈值不可用")
                continue
            if spec.std < self.config.min_baseline_std:
                notes.append(f"基线 {name} 的 std={spec.std} 过小或为 0，阈值不可用")
                continue
            zscores[name] = (observed - spec.mean) / spec.std
        return zscores

    def extract(
        self,
        history: Sequence[float | None],
        *,
        round: int,
        metric_key: str,
    ) -> FeatureVector:
        """把一个指标键的历史（仅当前与过去）转成滚动特征向量。"""
        stats = compute_rolling(
            history,
            window_size=self.config.window_size,
            ddof=self.config.variance_ddof,
        )
        notes = list(stats.notes)
        values = stats.as_values()
        if stats.status == "valid":
            values.update(self._baseline_zscores(values, notes))
        return FeatureVector(
            metric_key=metric_key,
            round=round,
            window_size=self.config.window_size,
            ddof=self.config.variance_ddof,
            status=stats.status,
            valid_observations=stats.valid_observations,
            values=values,
            ci95_slope=stats.slope_ci95,
            undefined_features=[
                *stats.undefined_features,
                *[
                    name
                    for name in self.config.baseline
                    if stats.status == "valid" and name not in values
                ],
            ],
            notes=notes,
        )

    def extract_round(
        self, series: PolarizationTimeSeries, *, up_to_round: int
    ) -> list[FeatureVector]:
        """提取第 ``up_to_round`` 轮全部指标键的特征。"""
        baseline_snapshot = series.p0
        keys = self.metric_keys(baseline_snapshot.values)
        features: list[FeatureVector] = []
        for key in keys:
            history: Sequence[float | None] = history_from_timeseries(
                series, up_to_round=up_to_round, metric_key=key
            )
            features.append(self.extract(history, round=up_to_round, metric_key=key))
        return features


__all__ = [
    "FeatureExtractionError",
    "FeatureExtractor",
    "history_from_timeseries",
    "resolve_metric_key",
]
