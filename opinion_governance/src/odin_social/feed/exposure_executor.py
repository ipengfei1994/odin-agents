"""M06：把 Feed 排序结果转换为实际曝光事件（实施文档 8.6 节）。

只模拟“内容被送达”：``was_opened`` 默认留空，不把送达自动解释为阅读或理解。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from odin_social.contracts import ExposureEvent
from odin_social.platform.ids import stable_id

from .feed_builder import FeedView


class ExposureRecord(ExposureEvent):
    """带作者、顺序与溯源字段的完整曝光记录。"""

    author_id: str = Field(min_length=1)
    rank_in_feed: int = Field(ge=1)
    shown_at: datetime | None = None
    was_opened: bool | None = None
    was_interacted: bool = False
    ranking_policy_version: str = Field(min_length=1)
    intervention_id: str | None = None


def create_exposures(
    feed: FeedView,
    *,
    experiment_id: str | None = None,
    run_id: str | None = None,
    arm_id: str | None = None,
    shown_at: datetime | None = None,
) -> list[ExposureRecord]:
    """Feed 中每条内容生成且仅生成一条曝光记录。"""
    records: list[ExposureRecord] = []
    for rank, item in enumerate(feed.items, start=1):
        records.append(
            ExposureRecord(
                exposure_id=stable_id(
                    "exposure",
                    experiment_id,
                    run_id,
                    arm_id,
                    feed.round,
                    feed.viewer_id,
                    item.content_id,
                    rank,
                ),
                viewer_id=feed.viewer_id,
                content_id=item.content_id,
                author_id=item.author_id,
                source_type=item.source_type,
                round=feed.round,
                rank_in_feed=rank,
                shown_at=shown_at,
                was_opened=None,
                was_interacted=False,
                ranking_policy_version=feed.ranking_policy_version,
                intervention_id=item.intervention_id,
                experiment_id=experiment_id,
                run_id=run_id,
                arm_id=arm_id,
            )
        )
    return records


__all__ = ["ExposureRecord", "create_exposures"]
