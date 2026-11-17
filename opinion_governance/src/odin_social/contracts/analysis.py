"""极化指标与风险预警契约。

指标计算（当前状态）与风险预警（指标时间序列）分离，见实施文档 0.2 节。
"""

from __future__ import annotations

from pydantic import Field

from .base import ODINBaseModel
from .enums import RiskLevel


class PolarizationMetrics(ODINBaseModel):
    """某轮极化分析结果。"""

    metric_id: str = Field(min_length=1)
    round: int = Field(ge=0)
    dimension_values: dict[str, float] = Field(min_length=1)
    overall_score: float | None = Field(default=None, ge=0.0, le=1.0)


class WarningEvent(ODINBaseModel):
    """由指标时间序列触发的风险预警。"""

    warning_id: str = Field(min_length=1)
    round: int = Field(ge=0)
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_level: RiskLevel
    triggered_rules: list[str] = Field(min_length=1)
    metric_ref: str | None = None
