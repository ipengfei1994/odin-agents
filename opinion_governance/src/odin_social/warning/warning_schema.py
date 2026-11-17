"""M09 预警结果 Schema。

指标计算（M08）与风险预警（M09）分离：本模块只描述「由指标历史得到的
风险信号」，不改变任何意见状态、也不产生治理动作。``to_contract()`` 把结果
投影到 M00 的 ``WarningEvent``，只有在真正触发规则时才生成事件。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import RiskLevel, WarningEvent
from odin_social.inputs.manifest import canonical_json, sha256_text


class FeatureVector(BaseModel):
    """一个指标键在某一轮的滚动特征向量。"""

    model_config = ConfigDict(extra="forbid")

    metric_key: str = Field(min_length=1)
    round: int = Field(ge=0)
    window_size: int = Field(ge=2)
    ddof: int = Field(ge=0)
    status: str
    valid_observations: int = Field(ge=0)
    values: dict[str, float] = Field(default_factory=dict)
    ci95_slope: tuple[float, float] | None = None
    undefined_features: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)

    def get(self, feature: str) -> float | None:
        return self.values.get(feature)

    def flat_values(self) -> dict[str, float]:
        """带指标键前缀的扁平特征，避免多指标时键冲突。"""
        return {f"{self.metric_key}::{name}": value for name, value in self.values.items()}


class ConditionEvidence(BaseModel):
    """单个原子条件的命中证据。"""

    model_config = ConfigDict(extra="forbid")

    feature: str
    operator: str
    threshold: float
    observed: float | None = None
    threshold_source: str = "configured"
    status: str  # hit | miss | unavailable | threshold_unavailable
    note: str = ""


class RuleEvidence(BaseModel):
    """一条规则在某一轮的判定明细（含未触发原因）。"""

    model_config = ConfigDict(extra="forbid")

    rule_id: str
    metric_key: str
    risk_level: str
    triggered: bool = False
    conditions: list[ConditionEvidence] = Field(default_factory=list)
    consecutive_windows: int = Field(default=0, ge=0)
    required_consecutive_windows: int = Field(default=1, ge=1)
    threshold_sources: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    feature_snapshot: dict[str, float | None] = Field(default_factory=dict)


class WarningResult(BaseModel):
    """一轮预警输出；``status`` 明确区分触发、未触发与历史不足。"""

    model_config = ConfigDict(extra="forbid")

    warning_id: str = Field(min_length=1)
    run_id: str | None = None
    round: int = Field(ge=0)
    status: str  # ok | no_trigger | insufficient_history
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_level: RiskLevel = RiskLevel.NONE
    triggered_rules: list[str] = Field(default_factory=list)
    feature_values: dict[str, float] = Field(default_factory=dict)
    features: list[FeatureVector] = Field(default_factory=list)
    rule_evidence: list[RuleEvidence] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    warning_model_version: str
    threshold_config_version: str
    evidence_sufficiency: float = Field(default=0.0, ge=0.0, le=1.0)
    metric_ref: str | None = None

    @property
    def triggered(self) -> bool:
        return self.status == "ok" and bool(self.triggered_rules)

    def to_contract(self) -> WarningEvent | None:
        """只在触发规则时生成 M00 ``WarningEvent``（其 ``triggered_rules`` 非空）。"""
        if not self.triggered:
            return None
        return WarningEvent(
            warning_id=self.warning_id,
            round=self.round,
            risk_score=self.risk_score,
            risk_level=self.risk_level,
            triggered_rules=list(self.triggered_rules),
            metric_ref=self.metric_ref,
        )


def warning_result_id(
    *, run_id: str | None, round: int, model_version: str, threshold_version: str,
    triggered_rules: list[str], status: str,
) -> str:
    """确定性预警 ID：不含时间戳 / UUID，同输入可复现。"""
    payload: dict[str, Any] = {
        "run_id": run_id,
        "round": round,
        "model_version": model_version,
        "threshold_version": threshold_version,
        "triggered_rules": sorted(triggered_rules),
        "status": status,
    }
    return f"warn_{sha256_text(canonical_json(payload))[:16]}"


__all__ = [
    "FeatureVector",
    "ConditionEvidence",
    "RuleEvidence",
    "WarningResult",
    "warning_result_id",
]
