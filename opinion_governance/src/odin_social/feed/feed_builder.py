"""M06：为每个 Agent 构建本轮 Feed。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import ContentItem, NetworkEdge, SourceType
from odin_social.inputs.config_models import FeedConfig
from odin_social.inputs.manifest import canonical_json, sha256_text

from .candidate_generator import FeedCandidate, generate_candidates
from .ranking import RANKING_POLICY_VERSION, rank_candidates, sample_candidates


class FeedView(BaseModel):
    """某个 Agent 某一轮实际送达顺序的内容列表。"""

    model_config = ConfigDict(extra="forbid")

    viewer_id: str = Field(min_length=1)
    round: int = Field(ge=0)
    ranking_policy: str = Field(min_length=1)
    ranking_policy_version: str = Field(min_length=1)
    items: list[FeedCandidate] = Field(default_factory=list)


def build_feed(
    viewer_id: str,
    *,
    contents: Iterable[ContentItem],
    follow_edges: Iterable[NetworkEdge],
    config: FeedConfig,
    seed: int,
    round: int,
    extra_content_ids: Iterable[str] = (),
    extra_source_type: SourceType = SourceType.INTERVENTION,
    intervention_enabled: bool = True,
    intervention_id: str | None = None,
    like_counts: Mapping[str, int] | None = None,
    ranking_policy_version: str = RANKING_POLICY_VERSION,
) -> FeedView:
    """生成候选、抽样、排序并截断为 ``feed_size`` 条。"""
    candidates = generate_candidates(
        viewer_id,
        contents=contents,
        follow_edges=follow_edges,
        extra_content_ids=extra_content_ids,
        extra_source_type=extra_source_type,
        intervention_enabled=intervention_enabled,
        intervention_id=intervention_id,
        like_counts=like_counts,
    )
    sample_seed = int(
        sha256_text(canonical_json([seed, round, viewer_id]))[:16], 16
    )
    pool = sample_candidates(
        candidates, pool_size=config.candidate_pool_size, seed=sample_seed
    )
    ranked = rank_candidates(pool, config.ranking)
    return FeedView(
        viewer_id=viewer_id,
        round=round,
        ranking_policy=config.ranking,
        ranking_policy_version=ranking_policy_version,
        items=ranked[: config.feed_size],
    )


def build_round_feeds(
    viewer_ids: Iterable[str],
    *,
    extra_content_ids_by_viewer: Mapping[str, Iterable[str]] | None = None,
    **kwargs,
) -> dict[str, FeedView]:
    """按同一平台状态为多个 Agent 构建同一轮的 Feed。

    ``extra_content_ids_by_viewer`` 非空时表示**定向注入**：只有出现在映射里的
    viewer 才会拿到干预候选，其余 viewer 的候选集只来自关注关系；为空时沿用
    ``extra_content_ids`` 的广播口径。
    """
    broadcast_extra = kwargs.pop("extra_content_ids", ())
    feeds: dict[str, FeedView] = {}
    for viewer_id in sorted(set(viewer_ids)):
        extra = (
            broadcast_extra
            if extra_content_ids_by_viewer is None
            else extra_content_ids_by_viewer.get(viewer_id, ())
        )
        feeds[viewer_id] = build_feed(
            viewer_id, extra_content_ids=extra, **kwargs
        )
    return feeds


__all__ = ["FeedView", "build_feed", "build_round_feeds"]
