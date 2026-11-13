"""治理专用指标：与同种子无治理对照配对的效应量。"""
from __future__ import annotations

from typing import Any

import numpy as np

from .polarization import final_polarization

__all__ = ["ExpandGovernanceEffect"]


class ExpandGovernanceEffect:
    """``requires_control=True``：缺失对照轨迹时明确报错，不退化成绝对值判定。"""

    __odin_expand__ = True
    name = "expand.governance_effect"
    requires_control = True

    def compute(self, ctx: Any) -> dict[str, Any]:
        if ctx.control_traj is None:
            raise ValueError(
                "expand.governance_effect 需要 control_traj：治理效应是与同种子"
                "无治理对照的配对量，缺失对照时不得用绝对变化量代替"
            )
        main = np.asarray(ctx.traj, dtype=float)
        control = np.asarray(ctx.control_traj, dtype=float)
        if main.ndim != 3 or control.ndim != 3:
            raise ValueError("配对指标需要两条 (T, N, D) 轨迹")
        pol_main = final_polarization(
            [[float(v) for v in vector] for vector in main[-1]]
        )
        pol_control = final_polarization(
            [[float(v) for v in vector] for vector in control[-1]]
        )
        reduction = pol_control - pol_main
        relative = reduction / pol_control if pol_control > 0 else None
        return {
            "gov_pol_main": float(pol_main),
            "gov_pol_control": float(pol_control),
            "gov_reduction": float(reduction),
            "gov_relative_reduction": None if relative is None else float(relative),
            "gov_effective": bool(reduction > 0),
        }
