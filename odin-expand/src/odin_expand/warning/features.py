"""风险特征：只从「当前 + 过去」快照计算，绝不读取未来轨迹。"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from odin_foundation.metrics import mean, mean_pairwise_distance, variance

if TYPE_CHECKING:  # 避免 warning ↔ dynamics 的运行时循环导入
    from ..dynamics.config import ExpandConfig

__all__ = ["RiskFeatures", "compute_features", "extreme_flag", "joint_flag", "series_from_history"]


def extreme_flag(vector: Sequence[float], tau_ext: float) -> bool:
    """任一维越过极端阈值（上界或下界）。"""
    return any(v > tau_ext or v < 1.0 - tau_ext for v in vector)


def joint_flag(vector: Sequence[float], tau_joint: float) -> bool:
    """所有维同时越过联合极端阈值。"""
    return all(v > tau_joint or v < 1.0 - tau_joint for v in vector)


@dataclass(frozen=True)
class RiskFeatures:
    step: int
    mean_extreme: float
    joint_extreme: float
    polarization: float
    dispersion: float
    trend: float
    n_snapshots: int

    def to_dict(self) -> dict[str, float | int]:
        return {
            "step": self.step,
            "mean_extreme": self.mean_extreme,
            "joint_extreme": self.joint_extreme,
            "polarization": self.polarization,
            "dispersion": self.dispersion,
            "trend": self.trend,
            "n_snapshots": self.n_snapshots,
        }


def series_from_history(
    history: Sequence[Sequence[Sequence[float]]], config: ExpandConfig
) -> dict[str, list[float]]:
    """把已产生的快照序列转成逐时间步指标；调用时 history 只含过去 + 当前。"""
    extreme: list[float] = []
    joint: list[float] = []
    mean_opinion: list[float] = []
    polarization: list[float] = []
    for snapshot in history:
        if not snapshot:
            extreme.append(0.0)
            joint.append(0.0)
            mean_opinion.append(0.0)
            polarization.append(0.0)
            continue
        n = len(snapshot)
        extreme.append(sum(extreme_flag(v, config.tau_ext) for v in snapshot) / n)
        joint.append(sum(joint_flag(v, config.tau_joint) for v in snapshot) / n)
        flat = [v for vector in snapshot for v in vector]
        mean_opinion.append(float(mean(flat) or 0.0))
        agent_means = [float(mean(vector) or 0.0) for vector in snapshot]
        polarization.append(float(variance(agent_means) or 0.0))
    return {
        "extreme": extreme,
        "joint": joint,
        "mean_opinion": mean_opinion,
        "polarization": polarization,
    }


def compute_features(
    history: Sequence[Sequence[Sequence[float]]], config: ExpandConfig
) -> RiskFeatures:
    """当前时刻特征；``trend`` 由最近 ``warning_window`` 步的联合极端变化得出。"""
    if not history:
        return RiskFeatures(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)
    series = series_from_history(history, config)
    joint = series["joint"]
    window = max(1, config.warning_window)
    previous = joint[max(0, len(joint) - 1 - window)]
    current = history[-1]
    dispersion = float(mean_pairwise_distance(current) or 0.0) if len(current) > 1 else 0.0
    return RiskFeatures(
        step=len(history) - 1,
        mean_extreme=series["extreme"][-1],
        joint_extreme=joint[-1],
        polarization=series["polarization"][-1],
        dispersion=dispersion,
        trend=joint[-1] - previous,
        n_snapshots=len(history),
    )
