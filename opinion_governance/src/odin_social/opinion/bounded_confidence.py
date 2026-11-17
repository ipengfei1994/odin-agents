"""M07 模型 B：多维有界信任 HK（Sprint 4 专文 §2.2，MVP）。

    d_ij = sqrt(sum_k omega_k (x_ik - x_jk)^2)
    N_i  = {j | A_ij > 0 且 d_ij <= epsilon_i} ∪ {i}
    x_i' = x_i + mu * (mean_{j in N_i} x_j - x_i)

``mu`` 为 ``convergence_rate``：mu=1 是经典 HK 一步平均，
0 < mu < 1 是显式声明的松弛更新。网络可接触约束与意见相似性约束
分开记录，便于区分「接触不到」与「不愿接受影响」。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from .base import OpinionConfigurationError, OpinionUpdateModel, ValidationResult


def _agent_vector(
    value: Any,
    agent_ids: Sequence[str],
    *,
    default: float,
    name: str,
) -> np.ndarray:
    """把标量 / 序列 / {agent_id: value} 转换为长度 N 的参数向量。"""
    if value is None:
        return np.full(len(agent_ids), float(default), dtype=float)
    if isinstance(value, Mapping):
        missing = [agent_id for agent_id in agent_ids if agent_id not in value]
        if missing:
            raise OpinionConfigurationError(f"{name} 缺少 Agent 参数: {missing[:3]}")
        vector = np.asarray([float(value[agent_id]) for agent_id in agent_ids], dtype=float)
    elif np.isscalar(value):
        vector = np.full(len(agent_ids), float(value), dtype=float)
    else:
        vector = np.asarray(value, dtype=float)
        if vector.shape != (len(agent_ids),):
            raise OpinionConfigurationError(
                f"{name} 长度必须为 {len(agent_ids)}，收到 {vector.shape}"
            )
    if not np.all(np.isfinite(vector)):
        raise OpinionConfigurationError(f"{name} 不能含 NaN 或无穷大")
    return vector


class MultiHKModel(OpinionUpdateModel):
    """多维加权欧氏距离下的有界信任模型。"""

    model_name = "multi_hk"
    model_version = "1.0.0"

    def validate_config(self, config: dict[str, Any] | None = None) -> ValidationResult:
        result = super().validate_config(config)
        cfg = self.config if config is None else config
        rate = float(cfg.get("convergence_rate", 1.0))
        if not np.isfinite(rate) or not 0.0 <= rate <= 1.0:
            result.fail("convergence_rate 必须位于 [0, 1]")
        threshold = cfg.get("confidence_threshold", 0.35)
        if np.isscalar(threshold) and (
            not np.isfinite(float(threshold)) or float(threshold) < 0
        ):
            result.fail("confidence_threshold 必须是非负有限数")
        weights = cfg.get("dimension_weights")
        if weights is not None:
            array = np.asarray(weights, dtype=float)
            if array.ndim != 1 or np.any(array < 0) or float(array.sum()) <= 0:
                result.fail("dimension_weights 必须是一维非负且总和大于 0 的向量")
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
        del rng  # HK 是确定性模型；rng 由基类记录，供后续随机扩展使用
        n, k = matrix.shape
        agent_ids: list[str] = list(context.get("agent_ids", []))
        if len(agent_ids) != n:
            raise OpinionConfigurationError("多轮 HK 需要完整的 agent_ids 映射")

        raw_weights = params.get("dimension_weights")
        if raw_weights is None:
            dimension_weights = np.full(k, 1.0 / k, dtype=float)
        else:
            dimension_weights = np.asarray(raw_weights, dtype=float)
            if dimension_weights.shape != (k,):
                raise OpinionConfigurationError(
                    f"dimension_weights 长度必须为 {k}，收到 {dimension_weights.shape}"
                )
            if np.any(dimension_weights < 0) or float(dimension_weights.sum()) <= 0:
                raise OpinionConfigurationError("dimension_weights 必须非负且总和大于 0")
            dimension_weights = dimension_weights / dimension_weights.sum()

        threshold_value = agent_params.get(
            "confidence_threshold", params.get("confidence_threshold", 0.35)
        )
        epsilon = _agent_vector(
            threshold_value,
            agent_ids,
            default=0.35,
            name="confidence_threshold",
        )
        if np.any(epsilon < 0):
            raise OpinionConfigurationError("confidence_threshold 不能为负数")

        rate = float(params.get("convergence_rate", 1.0))
        include_self = bool(params.get("include_self", True))

        difference = matrix[:, None, :] - matrix[None, :, :]
        distance = np.sqrt(
            np.einsum("ijk,k->ij", difference * difference, dimension_weights)
        )
        accessible = adjacency > 0
        within_confidence = distance <= epsilon[:, None]
        trusted = accessible & within_confidence

        eye = np.eye(n, dtype=bool)
        network_restricted = int(np.count_nonzero((~accessible) & within_confidence & ~eye))
        confidence_rejected = int(np.count_nonzero(accessible & (~within_confidence) & ~eye))
        if include_self:
            trusted |= eye
        trusted[np.arange(n), np.arange(n)] = True  # 保证信任集合非空

        counts = trusted.sum(axis=1, keepdims=True)
        weights = trusted.astype(float) / counts
        target = weights @ matrix
        opinions_next = matrix + rate * (target - matrix)

        off_diagonal = trusted & ~eye
        diagnostics = {
            "interaction_count": float(np.count_nonzero(off_diagonal)),
            "network_restricted_count": float(network_restricted),
            "confidence_rejected_count": float(confidence_rejected),
            "convergence_rate": rate,
            "mean_trust_set_size": float(np.mean(counts.ravel())),
        }
        return opinions_next, weights, diagnostics


__all__ = ["MultiHKModel"]
