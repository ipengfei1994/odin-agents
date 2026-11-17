"""M07 模型 A：DeGroot 加权平均（Sprint 4 专文 §2.1）。

    X_{t+1} = W X_t,  w_ij >= 0,  sum_j w_ij = 1

主要用作数值正确性基线：行随机权重下所有意见落在当前意见的凸包内。
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .base import OpinionUpdateModel, ValidationResult


class DeGrootModel(OpinionUpdateModel):
    """按网络可接触矩阵构造行随机影响矩阵。"""

    model_name = "degroot"
    model_version = "1.0.0"

    def validate_config(self, config: dict[str, Any] | None = None) -> ValidationResult:
        result = super().validate_config(config)
        cfg = self.config if config is None else config
        self_weight = float(cfg.get("self_weight", 1.0))
        if not np.isfinite(self_weight) or self_weight < 0:
            result.fail("self_weight 必须是非负有限数")
        return result

    def _compute(
        self,
        matrix: np.ndarray,
        adjacency: np.ndarray,
        params: dict[str, Any],
        agent_params: dict[str, Any],
        rng: np.random.Generator,
        context: dict[str, Any],
    ) -> tuple[np.ndarray, np.ndarray | None, dict[str, float]]:
        del rng, agent_params, context  # DeGroot 是确定性模型，不使用随机流
        weights = np.asarray(adjacency, dtype=float).copy()
        np.fill_diagonal(weights, float(params.get("self_weight", 1.0)))
        row_sums = weights.sum(axis=1, keepdims=True)
        normalized = np.divide(
            weights, row_sums, out=np.zeros_like(weights), where=row_sums > 0
        )
        empty_rows = row_sums.ravel() <= 0
        if np.any(empty_rows):
            normalized[empty_rows, :] = np.eye(weights.shape[0])[empty_rows, :]

        opinions_next = normalized @ matrix
        off_diagonal = normalized.copy()
        np.fill_diagonal(off_diagonal, 0.0)
        diagnostics = {
            "interaction_count": float(np.count_nonzero(off_diagonal > 0)),
            "row_stochastic_max_error": float(
                np.max(np.abs(normalized.sum(axis=1) - 1.0))
            ),
        }
        return opinions_next, normalized, diagnostics


__all__ = ["DeGrootModel"]
