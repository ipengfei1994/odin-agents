"""预警专用指标：从轨迹重算预警步、事件步与提前量。"""
from __future__ import annotations

from typing import Any

import numpy as np
from odin_foundation.metrics import mean

from ..warning.features import joint_flag
from ..warning.predictor import find_event_step, lead_time

__all__ = ["ExpandWarningLead"]

DEFAULT_TAU_ALERT = 0.5
DEFAULT_TAU_EVENT = 0.6
DEFAULT_TAU_JOINT = 0.75


class ExpandWarningLead:
    """指标口径独立重算，不直接采用模型自报的 alert_step。

    模型自报值仍作为 ``model_alert_step`` 返回，便于交叉核对；指标本身只使用
    轨迹与阈值，因此也可用于其他模型产出的 (T, N, D) 轨迹。
    """

    __odin_expand__ = True
    name = "expand.warning_lead"
    requires_control = False

    def compute(self, ctx: Any) -> dict[str, Any]:
        params = dict(ctx.params or {})
        tau_joint = float(params.get("tau_joint", DEFAULT_TAU_JOINT))
        tau_alert = float(params.get("tau_alert", DEFAULT_TAU_ALERT))
        tau_event = float(params.get("tau_event", DEFAULT_TAU_EVENT))
        traj = np.asarray(ctx.traj, dtype=float)
        if traj.ndim != 3:
            raise ValueError(f"expand 指标需要 (T, N, D) 轨迹，实际 {traj.shape}")
        joint_series = [
            sum(joint_flag(vector, tau_joint) for vector in frame) / max(1, len(frame))
            for frame in traj
        ]
        alert_step = find_event_step(joint_series, tau_alert)
        event_step = find_event_step(joint_series, tau_event)
        return {
            "alert_step": int(alert_step),
            "event_step": int(event_step),
            "lead_time": int(lead_time(alert_step, event_step)),
            "censored": bool(event_step < 0),
            "model_alert_step": int(params.get("alert_step", -1)),
            "max_joint": float(max(joint_series, default=0.0)),
            "mean_joint": float(mean(joint_series) or 0.0),
        }
