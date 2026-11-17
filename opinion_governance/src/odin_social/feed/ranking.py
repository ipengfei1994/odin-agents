"""M06：可解释、可复现的 Feed 排序与候选池抽样。

第一版规则是仿真用的简化规则，不声称还原真实 Twitter/微博推荐算法。
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence

from .candidate_generator import FeedCandidate

RANKING_POLICY_VERSION = "feed-ranking-v1"
SUPPORTED_POLICIES = ("chronological", "engagement")


def sample_candidates(
    candidates: Iterable[FeedCandidate],
    *,
    pool_size: int,
    seed: int,
) -> list[FeedCandidate]:
    """候选数超过池大小时按固定种子抽样；否则按内容 ID 稳定返回。"""
    ordered = sorted(candidates, key=lambda item: (item.content_id, item.sequence))
    if len(ordered) <= pool_size:
        return ordered
    return random.Random(seed).sample(ordered, pool_size)


def rank_candidates(
    candidates: Sequence[FeedCandidate],
    policy: str,
) -> list[FeedCandidate]:
    """按策略排序；同分时用生成序号和内容 ID 做确定性 tie-break。"""
    if policy == "chronological":
        return sorted(candidates, key=lambda item: (item.sequence, item.content_id))
    if policy == "engagement":
        return sorted(
            candidates,
            key=lambda item: (-item.like_count, item.sequence, item.content_id),
        )
    raise ValueError(
        f"未知 Feed 排序策略: {policy}，可选: {', '.join(SUPPORTED_POLICIES)}"
    )


__all__ = [
    "RANKING_POLICY_VERSION",
    "SUPPORTED_POLICIES",
    "sample_candidates",
    "rank_candidates",
]
