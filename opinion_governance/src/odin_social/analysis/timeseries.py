"""M08：``P_0`` 与逐轮 ``P_t`` 的指标向量时间序列。

时间语义（Sprint 4 专文 §4.7）：

    t=0：初始化 X0 → 计算 P0
    第 t 轮：Xt + Feed_t → X(t+1) → 校验 → 计算 P(t+1)

``P_t`` 是指标向量，不压成不可解释的唯一分数；每轮结果连同
公式版本、指标定义与版本清单一起保存，历史数据不被后续公式变更覆盖。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import PolarizationMetrics

from .formula_versions import FormulaVersion
from .metric_registry import MetricRegistry
from .models import MetricContext, MetricDefinition, MetricResult


class PolarizationSnapshot(BaseModel):
    """某一轮的 P_t（扁平化的指标向量）。"""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=0)
    values: dict[str, float] = Field(default_factory=dict)
    metric_versions: dict[str, str] = Field(default_factory=dict)
    formula_refs: dict[str, str] = Field(default_factory=dict)
    skipped_metrics: dict[str, str] = Field(default_factory=dict)
    sample_size: int = Field(ge=0)
    missing_value_policy: str = "strict"
    computed_at: datetime | None = None

    def to_contract(self) -> PolarizationMetrics:
        """转换为 M00 的 ``PolarizationMetrics`` 快照（不设置唯一总分）。"""
        return PolarizationMetrics(
            metric_id="polarization_vector",
            round=self.round,
            dimension_values=dict(self.values),
            overall_score=None,
        )

    def series(self, metric_id: str, key: str | None = None) -> list[float]:
        """取某一指标（可指定分项键）在当前快照中的数值。"""
        if key is not None:
            exact = f"{metric_id}.{key}"
            return [self.values[exact]] if exact in self.values else []
        prefix = f"{metric_id}."
        return [value for name, value in self.values.items() if name.startswith(prefix)]


class PolarizationTimeSeries(BaseModel):
    """一次运行从 P0 到 P_T 的完整指标时间序列。"""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    snapshot_rounds: list[int] = Field(default_factory=list)
    snapshots: list[PolarizationSnapshot] = Field(default_factory=list)
    formula_versions: list[FormulaVersion] = Field(default_factory=list)
    metric_definitions: list[MetricDefinition] = Field(default_factory=list)
    created_at: datetime | None = None

    def append(self, snapshot: PolarizationSnapshot) -> None:
        if self.snapshots and snapshot.round <= self.snapshots[-1].round:
            raise ValueError("P_t 必须按轮次严格递增追加；P0 只能计算一次")
        self.snapshots.append(snapshot)
        self.snapshot_rounds.append(snapshot.round)

    @property
    def p0(self) -> PolarizationSnapshot:
        if not self.snapshots or self.snapshots[0].round != 0:
            raise ValueError("时间序列缺少 P0")
        return self.snapshots[0]

    def get(self, round: int) -> PolarizationSnapshot:
        for snapshot in self.snapshots:
            if snapshot.round == round:
                return snapshot
        raise KeyError(f"没有第 {round} 轮的 P_t")

    def pt(self, metric_id: str, key: str | None = None) -> list[float | None]:
        """按轮次返回某指标分项序列；未指定 key 且指标含多个分项时返回 None。"""
        series: list[float | None] = []
        for snapshot in self.snapshots:
            if key is not None:
                series.append(snapshot.values.get(f"{metric_id}.{key}"))
                continue
            matches = snapshot.series(metric_id)
            series.append(matches[0] if len(matches) == 1 else None)
        return series

    def rows(self) -> list[dict[str, Any]]:
        """长表格式，便于逐条核对公式版本与数值。"""
        rows: list[dict[str, Any]] = []
        for snapshot in self.snapshots:
            versions = snapshot.metric_versions
            refs = snapshot.formula_refs
            for key, value in snapshot.values.items():
                metric_id = key.split(".", 1)[0]
                rows.append(
                    {
                        "run_id": self.run_id,
                        "experiment_id": self.experiment_id,
                        "round": snapshot.round,
                        "metric_id": metric_id,
                        "key": key,
                        "value": value,
                        "version": versions.get(metric_id),
                        "formula_ref": refs.get(metric_id),
                    }
                )
        return rows

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "PolarizationTimeSeries":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


def compute_snapshot(
    registry: MetricRegistry,
    context: MetricContext,
    metric_ids: Sequence[str],
) -> PolarizationSnapshot:
    """计算一轮 P_t；skipped 指标记录原因而不填充 0。"""
    results: list[MetricResult] = registry.compute(metric_ids, context)
    values: dict[str, float] = {}
    versions: dict[str, str] = {}
    formula_refs: dict[str, str] = {}
    skipped: dict[str, str] = {}
    sample_size = 0
    for result in results:
        versions[result.metric_id] = result.version
        formula_refs[result.metric_id] = result.formula_ref
        if result.status == "skipped":
            skipped[result.metric_id] = "；".join(result.notes) or "输入不适用"
            continue
        sample_size = max(sample_size, result.sample_size)
        for key, value in result.values.items():
            flat_key = f"{result.metric_id}.{key}"
            if flat_key in values:
                raise ValueError(f"P_t 指标键重复: {flat_key}")
            values[flat_key] = float(value)
    return PolarizationSnapshot(
        round=context.round,
        values=values,
        metric_versions=versions,
        formula_refs=formula_refs,
        skipped_metrics=skipped,
        sample_size=sample_size,
        missing_value_policy=context.missing_value_policy,
        computed_at=context.computed_at,
    )


def build_timeseries(
    registry: MetricRegistry,
    *,
    experiment_id: str,
    run_id: str,
    model_name: str,
    model_version: str,
    metric_ids: Sequence[str],
    created_at: datetime | None = None,
) -> PolarizationTimeSeries:
    """创建空时间序列，携带本次运行使用的公式版本与指标定义快照。"""
    return PolarizationTimeSeries(
        experiment_id=experiment_id,
        run_id=run_id,
        model_name=model_name,
        model_version=model_version,
        formula_versions=registry.formula_records(list(metric_ids)),
        metric_definitions=registry.definitions(metric_ids),
        created_at=created_at,
    )


__all__ = [
    "PolarizationSnapshot",
    "PolarizationTimeSeries",
    "compute_snapshot",
    "build_timeseries",
]
