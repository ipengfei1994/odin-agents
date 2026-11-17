"""M06：Feed 候选生成（实施文档 8.2 / 8.5 节）。

Following Feed 只从当前关注对象的内容产生候选；Controlled Feed 可额外
注入实验指定的候选内容（例如干预内容）。关注关系与实际曝光在此严格分开。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import ContentItem, EdgeType, NetworkEdge, SourceType


class FeedCandidate(BaseModel):
    """一条待排序的 Feed 候选内容。"""

    model_config = ConfigDict(extra="forbid")

    content_id: str = Field(min_length=1)
    author_id: str = Field(min_length=1)
    source_type: SourceType
    sequence: int = Field(ge=0)
    like_count: int = Field(default=0, ge=0)
    intervention_id: str | None = None


def generate_candidates(
    viewer_id: str,
    *,
    contents: Iterable[ContentItem],
    follow_edges: Iterable[NetworkEdge],
    extra_content_ids: Iterable[str] = (),
    extra_source_type: SourceType = SourceType.INTERVENTION,
    intervention_enabled: bool = True,
    intervention_id: str | None = None,
    like_counts: Mapping[str, int] | None = None,
) -> list[FeedCandidate]:
    """按关注关系生成候选；治理候选可通过开关单独关闭。"""
    ordered = list(contents)
    sequence_by_id: dict[str, int] = {}
    item_by_id: dict[str, ContentItem] = {}
    for index, item in enumerate(ordered):
        sequence_by_id.setdefault(item.content_id, getattr(item, "sequence", index))
        item_by_id.setdefault(item.content_id, item)

    followed = {
        edge.target_id
        for edge in follow_edges
        if edge.source_id == viewer_id
        and edge.edge_type == EdgeType.FOLLOW
        and edge.active
    }

    candidates: list[FeedCandidate] = []
    seen: set[str] = set()

    def add(content_id: str, source_type: SourceType, *, is_extra: bool = False) -> None:
        item = item_by_id[content_id]
        candidates.append(
            FeedCandidate(
                content_id=content_id,
                author_id=item.author_id,
                source_type=source_type,
                sequence=sequence_by_id[content_id],
                like_count=(like_counts or {}).get(content_id, 0),
                intervention_id=intervention_id if is_extra else None,
            )
        )
        seen.add(content_id)

    for item in ordered:
        if item.author_id in followed and item.author_id != viewer_id:
            add(item.content_id, SourceType.FOLLOW_FEED)

    if intervention_enabled:
        for content_id in extra_content_ids:
            item = item_by_id.get(content_id)
            if item is None or item.author_id == viewer_id or content_id in seen:
                continue
            add(content_id, extra_source_type, is_extra=True)

    return candidates


__all__ = ["FeedCandidate", "generate_candidates"]
