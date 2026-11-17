"""M07：意见向量范围校验（Sprint 4 专文 §3）。

统一校验形状 N x K、有限数、配置范围、Agent ID 映射与维度顺序。
默认策略为 strict error；project 策略必须记录投影前后值与数量，
不能把裁剪后的合法值当作模型自然产生的结果。
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

from .base import OpinionBounds, OpinionMatrix, ValidationResult


class OpinionValidator:
    """绑定固定索引与范围定义的意见校验器。"""

    def __init__(
        self,
        bounds: OpinionBounds,
        *,
        agent_ids: Sequence[str],
        dimension_names: Sequence[str],
    ) -> None:
        self.bounds = bounds
        self.agent_ids = list(agent_ids)
        self.dimension_names = list(dimension_names)
        if self.dimension_names != list(bounds.dimension_names):
            raise ValueError("校验器维度顺序与范围定义不一致")

    def validate_state(self, state: OpinionMatrix) -> ValidationResult:
        """校验矩阵视图的 Agent ID 映射、维度顺序与轮次。"""
        result = ValidationResult()
        if state.agent_ids != self.agent_ids:
            result.fail("Agent ID 与矩阵行索引映射发生变化")
        if state.dimension_names != self.dimension_names:
            result.fail("维度顺序与维度 Schema 不一致")
        if state.values.shape != (len(self.agent_ids), len(self.dimension_names)):
            result.fail(
                f"意见矩阵形状 {state.values.shape} 应为 "
                f"{(len(self.agent_ids), len(self.dimension_names))}"
            )
        return result

    def validate(
        self,
        values: np.ndarray,
        *,
        policy: str | None = None,
        model_name: str = "unknown",
        model_version: str = "unknown",
        reason: str = "",
    ) -> tuple[np.ndarray, ValidationResult]:
        """校验（必要时投影）一个 N x K 矩阵，返回结果数组与校验明细。"""
        selected_policy = policy or self.bounds.policy
        if selected_policy not in ("strict", "project"):
            raise ValueError(f"未知的范围处理策略: {selected_policy}")

        result = ValidationResult()
        array = np.asarray(values, dtype=float).copy()
        expected_shape = (len(self.agent_ids), len(self.dimension_names))
        if array.ndim != 2 or array.shape != expected_shape:
            result.fail(f"意见矩阵形状 {array.shape} 应为 {expected_shape}")
            return array, result

        finite = np.isfinite(array)
        invalid_count = int((~finite).sum())
        result.invalid_value_count = invalid_count
        if invalid_count:
            result.fail(f"意见矩阵含 {invalid_count} 个 NaN 或无穷大")

        in_range = self.bounds.contains(array) & finite
        out_of_range = ~in_range & finite
        projected_count = int(out_of_range.sum())
        if projected_count:
            message = (
                f"意见矩阵有 {projected_count} 个值超出 "
                f"[{self.bounds.lower.tolist()}, {self.bounds.upper.tolist()}] 范围"
            )
            if selected_policy == "strict":
                result.fail(message)
            else:
                result.warn(f"{message}；已按 {selected_policy} 策略投影")

        if not result.ok:
            return array, result

        if projected_count and selected_policy == "project":
            clipped = self.bounds.project(array)
            for row, column in np.argwhere(out_of_range):
                row_index, column_index = int(row), int(column)
                result.projections.append(
                    {
                        "agent_id": self.agent_ids[row_index],
                        "dimension": self.dimension_names[column_index],
                        "before": float(array[row_index, column_index]),
                        "after": float(clipped[row_index, column_index]),
                        "model_name": model_name,
                        "model_version": model_version,
                        "reason": reason,
                    }
                )
            array = clipped
            result.projected_count = projected_count
        return array, result


__all__ = ["OpinionValidator"]
