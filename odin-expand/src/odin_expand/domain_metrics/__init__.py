"""研究专用指标：极化、预警、治理（实现 odin-sim 的 Metric 协议）。"""
from typing import Any

from .governance_metrics import ExpandGovernanceEffect
from .polarization import ExpandExtremeShare, ExpandPolarization, final_polarization
from .warning_metrics import ExpandWarningLead

__all__ = [
    "ExpandExtremeShare",
    "ExpandGovernanceEffect",
    "ExpandPolarization",
    "ExpandWarningLead",
    "build_metrics",
    "final_polarization",
]


def build_metrics() -> tuple[Any, ...]:
    """按插件元数据里的固定顺序构造指标实例。"""
    return (
        ExpandPolarization(),
        ExpandExtremeShare(),
        ExpandWarningLead(),
        ExpandGovernanceEffect(),
    )
