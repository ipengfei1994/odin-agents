"""M08：指标注册表（Sprint 4 专文 §4.1）。

注册表管理指标定义、适用数据、版本、参数与解释口径；同 metric_id
可以存在多个版本，已注册版本不允许被不同实现覆盖。
"""

from __future__ import annotations

import abc
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from .formula_versions import FormulaVersion, FormulaVersionRegistry, version_key
from .metric_validator import validate_context, validate_result
from .models import MetricContext, MetricDefinition, MetricResult, MetricValidation


class MetricInputError(ValueError):
    """指标输入不适用或非法。"""


class MetricResultError(ValueError):
    """指标结果未通过输出校验。"""


class MetricRegistryError(ValueError):
    """注册表登记冲突或缺少公式版本。"""


def _jsonable(value: Any) -> Any:
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return value


class Metric(abc.ABC):
    """单个指标的基类：输入校验 + 计算 + 带版本的结果封装。"""

    definition: MetricDefinition
    required_inputs: tuple[str, ...] = ()

    def __init__(self, parameters: Mapping[str, Any] | None = None) -> None:
        self.parameters: dict[str, Any] = dict(self.definition.parameters)
        if parameters:
            self.parameters.update(dict(parameters))

    def validate_input(self, context: MetricContext) -> MetricValidation:
        validation = validate_context(context)
        for name in self.required_inputs:
            if name == "group_labels":
                if not context.group_labels:
                    validation.skip("缺少实验提供的群体标签，群体类指标不适用")
                elif len(set(context.group_labels.values())) < 2:
                    validation.skip("群体标签不足两个群体，群体类指标不适用")
            elif name == "edges":
                if not context.edges:
                    validation.skip("本轮没有网络边，网络类指标不适用")
            else:
                validation.fail(f"未支持的输入依赖: {name}")
        return validation

    def sample_size(self, context: MetricContext) -> int:
        """默认以 Agent 数为样本量；网络类指标可覆写。"""
        return context.n_agents

    def _effective_parameters(self, context: MetricContext) -> dict[str, Any]:
        params = dict(self.parameters)
        for key in self.definition.parameters:
            if key in context.parameters:
                params[key] = context.parameters[key]
        return params

    def compute(self, context: MetricContext) -> MetricResult:
        validation = self.validate_input(context)
        if not validation.ok:
            raise MetricInputError("；".join(validation.errors))
        if validation.skipped:
            return MetricResult(
                metric_id=self.definition.metric_id,
                version=self.definition.version,
                formula_ref=self.definition.formula_ref,
                round=context.round,
                values={},
                sample_size=0,
                missing_value_policy=context.missing_value_policy,
                parameters=_jsonable(self._effective_parameters(context)),
                computed_at=context.computed_at,
                status="skipped",
                notes=list(validation.notes) + list(validation.warnings),
            )

        params = self._effective_parameters(context)
        values, details = self._compute(context, params)
        result = MetricResult(
            metric_id=self.definition.metric_id,
            version=self.definition.version,
            formula_ref=self.definition.formula_ref,
            round=context.round,
            values={str(key): float(value) for key, value in values.items()},
            sample_size=self.sample_size(context),
            missing_value_policy=context.missing_value_policy,
            parameters=_jsonable(params),
            computed_at=context.computed_at,
            details=_jsonable(details),
            notes=list(validation.warnings),
        )
        check = validate_result(result, self.definition)
        if not check.ok:
            raise MetricResultError("；".join(check.errors))
        return result

    @abc.abstractmethod
    def _compute(
        self,
        context: MetricContext,
        params: dict[str, Any],
    ) -> tuple[dict[str, float], dict[str, Any]]:
        """返回 (指标数值字典, 解释性明细)。"""


class MetricRegistry:
    """指标注册表：管理定义、版本历史、公式版本与批量计算。"""

    def __init__(self, formula_versions: FormulaVersionRegistry | None = None) -> None:
        self._metrics: dict[str, dict[str, Metric]] = {}
        self.formula_versions = formula_versions or FormulaVersionRegistry.with_defaults()

    def register(
        self,
        metric: Metric,
        *,
        formula: FormulaVersion | None = None,
    ) -> None:
        definition = metric.definition
        if formula is not None:
            if (
                formula.metric_id != definition.metric_id
                or formula.version != definition.version
                or formula.formula_ref != definition.formula_ref
            ):
                raise MetricRegistryError("公式版本记录与指标定义不一致")
            self.formula_versions.register(formula)
        try:
            self.formula_versions.get(definition.metric_id, definition.version)
        except KeyError as exc:
            raise MetricRegistryError(
                f"指标 {definition.metric_id}@{definition.version} 缺少公式版本记录"
            ) from exc

        bucket = self._metrics.setdefault(definition.metric_id, {})
        existing = bucket.get(definition.version)
        if existing is not None and type(existing) is not type(metric):
            raise MetricRegistryError(
                f"指标 {definition.metric_id}@{definition.version} 已由其它实现注册"
            )
        bucket[definition.version] = metric

    def metric_ids(self) -> list[str]:
        return sorted(self._metrics)

    def versions(self, metric_id: str) -> list[str]:
        if metric_id not in self._metrics:
            raise KeyError(f"未注册的指标: {metric_id}")
        return sorted(self._metrics[metric_id], key=version_key)

    def get(self, metric_id: str, version: str | None = None) -> Metric:
        if metric_id not in self._metrics:
            raise KeyError(f"未注册的指标: {metric_id}")
        bucket = self._metrics[metric_id]
        if version is None:
            return bucket[self.versions(metric_id)[-1]]
        if version not in bucket:
            raise KeyError(f"指标 {metric_id} 没有版本 {version}")
        return bucket[version]

    def definitions(self, metric_ids: Sequence[str] | None = None) -> list[MetricDefinition]:
        ids = list(metric_ids) if metric_ids is not None else self.metric_ids()
        return [self.get(metric_id).definition for metric_id in ids]

    def compute(
        self,
        metric_ids: Sequence[str],
        context: MetricContext,
    ) -> list[MetricResult]:
        """按给定顺序计算一组指标，结果保持指标向量语义。"""
        return [self.get(metric_id).compute(context) for metric_id in metric_ids]

    def formula_records(self, metric_ids: Sequence[str]) -> list[FormulaVersion]:
        return self.formula_versions.records_for(list(metric_ids))


__all__ = [
    "Metric",
    "MetricRegistry",
    "MetricInputError",
    "MetricResultError",
    "MetricRegistryError",
]
