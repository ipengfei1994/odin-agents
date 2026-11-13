"""研究专用指标：意见极化与极端占比。

阈值从 ``MetricContext.params`` 读取（模型解析后的实际参数），缺失时给出明确
回退值；Foundation 只提供通用统计函数，不写死领域口径。
"""
from __future__ import annotations

from typing import Any

import numpy as np
from odin_foundation.metrics import mean, mean_pairwise_distance, variance

from ..warning.features import extreme_flag, joint_flag

__all__ = ["ExpandExtremeShare", "ExpandPolarization", "final_polarization"]

DEFAULT_TAU_EXT = 0.8
DEFAULT_TAU_JOINT = 0.75


def _last_frame(ctx: Any) -> list[list[float]]:
    traj = np.asarray(ctx.traj, dtype=float)
    if traj.ndim != 3:
        raise ValueError(f"expand 指标需要 (T, N, D) 轨迹，实际 {traj.shape}")
    return [[float(v) for v in vector] for vector in traj[-1]]


def final_polarization(frame: list[list[float]]) -> float:
    """以「每个 Agent 跨维均值的方差」作为极化操作性定义。"""
    agent_means = [float(mean(vector) or 0.0) for vector in frame]
    return float(variance(agent_means) or 0.0)


class ExpandPolarization:
    __odin_expand__ = True
    name = "expand.polarization"
    requires_control = False

    def compute(self, ctx: Any) -> dict[str, Any]:
        traj = np.asarray(ctx.traj, dtype=float)
        first = [[float(v) for v in vector] for vector in traj[0]]
        last = _last_frame(ctx)
        pol_t0 = final_polarization(first)
        pol_final = final_polarization(last)
        return {
            "pol_t0": float(pol_t0),
            "pol_final": float(pol_final),
            "pol_delta": float(pol_final - pol_t0),
            "pol_mean_pairwise": float(mean_pairwise_distance(last) or 0.0),
        }


class ExpandExtremeShare:
    __odin_expand__ = True
    name = "expand.extreme_share"
    requires_control = False

    def compute(self, ctx: Any) -> dict[str, Any]:
        params = dict(ctx.params or {})
        tau_ext = float(params.get("tau_ext", DEFAULT_TAU_EXT))
        tau_joint = float(params.get("tau_joint", DEFAULT_TAU_JOINT))
        traj = np.asarray(ctx.traj, dtype=float)
        first = [[float(v) for v in vector] for vector in traj[0]]
        last = _last_frame(ctx)
        n = max(1, len(last))
        return {
            "extreme_t0": sum(extreme_flag(v, tau_ext) for v in first) / n,
            "extreme_final": sum(extreme_flag(v, tau_ext) for v in last) / n,
            "joint_t0": sum(joint_flag(v, tau_joint) for v in first) / n,
            "joint_final": sum(joint_flag(v, tau_joint) for v in last) / n,
        }
