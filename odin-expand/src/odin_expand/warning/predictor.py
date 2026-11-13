"""阈值预警器与阈值校准（第一版：离线可标定、在线只用过去信息）。"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from odin_foundation.metrics import quantile

from .features import RiskFeatures

__all__ = ["RiskSignal", "ThresholdPredictor", "calibrate_threshold",
           "find_event_step", "lead_time"]


@dataclass(frozen=True)
class RiskSignal:
    step: int
    score: float
    alert: bool
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {"step": self.step, "score": self.score,
                "alert": self.alert, "reason": self.reason}


def _score(features: RiskFeatures) -> float:
    raw = (
        0.60 * features.joint_extreme
        + 0.30 * min(1.0, features.polarization * 4.0)
        + 0.10 * max(0.0, features.trend)
    )
    return min(1.0, max(0.0, raw))


class ThresholdPredictor:
    """基于当前/历史特征的阈值预警；不做任何未来数据窥探。"""

    name = "threshold-v1"

    def __init__(self, threshold: float, *, min_snapshots: int = 1) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("threshold 必须在 [0, 1]")
        self.threshold = float(threshold)
        self.min_snapshots = int(min_snapshots)

    def predict(self, features: RiskFeatures) -> RiskSignal:
        score = _score(features)
        if features.n_snapshots < self.min_snapshots:
            return RiskSignal(features.step, score, False, "insufficient_history")
        alert = score >= self.threshold
        return RiskSignal(
            step=features.step,
            score=score,
            alert=alert,
            reason="score>=threshold" if alert else "below_threshold",
        )


def calibrate_threshold(scores: Sequence[float], target_alert_rate: float) -> float:
    """离线标定：给定历史风险分数与目标报警率，返回分位数阈值。"""
    if not 0.0 < target_alert_rate <= 1.0:
        raise ValueError("target_alert_rate 必须在 (0, 1]")
    if not scores:
        raise ValueError("标定需要非空的历史分数序列")
    value = quantile(scores, 1.0 - target_alert_rate)
    if value is None:
        raise ValueError("历史分数全部缺失，无法标定阈值")
    return float(value)


def find_event_step(series: Sequence[float], threshold: float) -> int:
    for index, value in enumerate(series):
        if value > threshold:
            return index
    return -1


def lead_time(alert_step: int, event_step: int) -> int:
    """提前量；事件未发生或预警晚于事件时返回 -1（删失，不伪造数值）。"""
    if alert_step < 0 or event_step < 0 or alert_step >= event_step:
        return -1
    return int(event_step - alert_step)
