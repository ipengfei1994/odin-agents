"""M10 治理反馈分项与跨群体曝光率（实施文档 §12.6 / Sprint 5 专文 §8.3）。

第一版只分别导出各分项，不合成唯一奖励分数；没有对应机制的反弹代理指标
保持 ``None``，不伪造数值。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from odin_social.feed import ExposureRecord


@dataclass
class FeedbackObservation:
    """一轮可观测反馈的原始量。"""

    round: int
    metrics: dict[str, float] = field(default_factory=dict)
    cross_group_exposure_rate: float | None = None
    exposure_count: int = 0
    unique_viewers: int = 0
    agent_count: int = 0
    intervention_exposure_count: int = 0
    bridge_edge_count: int = 0
    changed_fields_count: int = 0


class FeedbackRecord(BaseModel):
    """一次反馈分项记录。"""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=0)
    action_id: str | None = None
    components: dict[str, float | None] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


def cross_group_exposure_rate(
    records: Sequence[ExposureRecord], group_labels: Mapping[str, str]
) -> tuple[float | None, int]:
    """跨群体曝光率 = 作者群体与观看者群体不同的曝光数 / 可判定的曝光数。

    返回 ``(rate, unlabeled_count)``；分母为 0 时 rate 为 ``None``，不填 0。
    """
    labeled = 0
    cross = 0
    unlabeled = 0
    for record in records:
        viewer_group = group_labels.get(record.viewer_id)
        author_group = group_labels.get(record.author_id)
        if viewer_group is None or author_group is None:
            unlabeled += 1
            continue
        labeled += 1
        if viewer_group != author_group:
            cross += 1
    if labeled == 0:
        return None, unlabeled
    return cross / labeled, unlabeled


def _difference(
    before: FeedbackObservation, after: FeedbackObservation, key: str
) -> float | None:
    left = before.metrics.get(key)
    right = after.metrics.get(key)
    if left is None or right is None:
        return None
    return right - left


def compute_feedback(
    before: FeedbackObservation,
    after: FeedbackObservation,
    *,
    action_id: str | None = None,
    metric_key: str = "polarization_score.score",
) -> FeedbackRecord:
    """按分项计算动作前后的差异；缺失项保留 ``None`` 并说明原因。"""
    components: dict[str, float | None] = {
        "polarization_change": _difference(before, after, metric_key),
        "opinion_diversity_change": _difference(
            before, after, "opinion_std.std_weighted"
        ),
        "engagement_change": float(after.exposure_count - before.exposure_count),
        "intervention_exposure_count": float(after.intervention_exposure_count),
        "bridge_edge_count": float(after.bridge_edge_count),
        "execution_cost": float(after.changed_fields_count),
        "backlash_proxy": None,
    }
    for name, value in after.metrics.items():
        if name.startswith("dimension_variance.variance.") and name in before.metrics:
            components[f"dimension_change.{name.rsplit('.', 1)[-1]}"] = (
                value - before.metrics[name]
            )
    before_rate = before.cross_group_exposure_rate
    after_rate = after.cross_group_exposure_rate
    components["cross_group_exposure_change"] = (
        after_rate - before_rate
        if before_rate is not None and after_rate is not None
        else None
    )
    components["coverage"] = (
        after.unique_viewers / after.agent_count if after.agent_count else None
    )

    notes = [
        "反馈分项不合成唯一奖励；execution_cost 以本轮改变的环境字段数作代理",
        "参与度以曝光条数作代理，不代表真实阅读或互动",
    ]
    if before_rate is None or after_rate is None:
        notes.append("跨群体曝光率缺少可判定标签的曝光，记为 None 而非 0")
    notes.append("反弹代理指标尚无对应仿真机制，保持 None，不伪造数值")
    if metric_key not in before.metrics or metric_key not in after.metrics:
        notes.append(f"指标 {metric_key} 在动作前后观测中不可得，极化变化记为 None")
    return FeedbackRecord(
        round=after.round,
        action_id=action_id,
        components=components,
        notes=notes,
    )


__all__ = [
    "FeedbackObservation",
    "FeedbackRecord",
    "cross_group_exposure_rate",
    "compute_feedback",
]
