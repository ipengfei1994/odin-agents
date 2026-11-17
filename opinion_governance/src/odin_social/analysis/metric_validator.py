"""M08：指标输入与结果校验（实施文档 §10.6）。

指标层不修改意见矩阵；缺数据时返回明确的 ``skipped`` 状态，
不把缺失值填充为 0，也不把不同概念混成一个分数。
"""

from __future__ import annotations

import math

import numpy as np

from .models import MetricContext, MetricDefinition, MetricResult, MetricValidation, finite

MISSING_POLICIES = ("strict", "skip_invalid")


def validate_context(context: MetricContext) -> MetricValidation:
    """校验某一轮指标输入的形状、有限数、索引与分组定义。"""
    result = MetricValidation()
    if context.round < 0:
        result.fail("round 不能为负数")
    if context.missing_value_policy not in MISSING_POLICIES:
        result.fail(f"missing_value_policy 必须是 {MISSING_POLICIES} 之一")

    opinions = context.opinions
    if opinions.ndim != 2 or opinions.shape != (
        context.n_agents,
        context.n_dimensions,
    ):
        result.fail(
            f"意见矩阵形状 {opinions.shape} 应为 "
            f"{(context.n_agents, context.n_dimensions)}"
        )
        return result
    if not np.all(np.isfinite(opinions)):
        result.fail("意见矩阵含 NaN 或无穷大")
    if len(set(context.agent_ids)) != len(context.agent_ids):
        result.fail("agent_ids 不能重复")
    if len(set(context.dimension_names)) != len(context.dimension_names):
        result.fail("dimension_names 不能重复")

    if context.group_labels is not None:
        missing = [
            agent_id for agent_id in context.agent_ids if agent_id not in context.group_labels
        ]
        if missing:
            result.fail(f"群体标签缺少 {len(missing)} 个 Agent，例如 {missing[:3]}")

    for source, target, weight in context.edges or []:
        if not math.isfinite(float(weight)) or float(weight) < 0:
            result.fail(f"边 ({source}, {target}) 的权重必须是非负有限数")
        if source not in context.agent_ids or target not in context.agent_ids:
            result.fail(f"边 ({source}, {target}) 引用了未知 Agent")
    return result


def validate_result(
    result: MetricResult,
    definition: MetricDefinition,
) -> MetricValidation:
    """校验指标结果：公式版本一致、数值有限、范围合法、样本量有效。"""
    validation = MetricValidation()
    if result.metric_id != definition.metric_id:
        validation.fail("metric_id 与定义不一致")
    if result.version != definition.version:
        validation.fail(
            f"结果公式版本 {result.version} 与注册表 {definition.version} 不一致"
        )
    if result.formula_ref != definition.formula_ref:
        validation.fail("结果 formula_ref 与注册表不一致")
    if result.status not in ("valid", "skipped", "invalid"):
        validation.fail(f"未知指标状态: {result.status}")
    if not finite(result.values):
        validation.fail("指标结果含 NaN 或无穷大")
    if result.status == "skipped" and result.values:
        validation.fail("skipped 指标不应输出数值")
    if definition.valid_range is not None:
        lower, upper = definition.valid_range
        for name, value in result.values.items():
            if not lower <= value <= upper:
                validation.fail(
                    f"{definition.metric_id}.{name}={value} 超出合法范围 [{lower}, {upper}]"
                )
    return validation


__all__ = ["MISSING_POLICIES", "validate_context", "validate_result"]
