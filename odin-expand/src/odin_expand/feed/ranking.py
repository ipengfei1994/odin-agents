"""Feed 排序与曝光机会：只使用当前状态与历史互动，不读取未来信息。"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from odin_foundation.vectors import distance

from ..random_compat import SeedStreamProtocol

if TYPE_CHECKING:  # 避免 feed ↔ dynamics 的运行时循环导入
    from ..dynamics.config import ExpandConfig

__all__ = [
    "ChronologicalRanker",
    "EngagementRanker",
    "ExposureDecision",
    "FeedRanker",
    "HomophilyRanker",
    "build_ranker",
    "update_engagement",
]


@dataclass(frozen=True)
class ExposureDecision:
    agent_index: int
    content_index: int
    rank: int
    score: float


@runtime_checkable
class FeedRanker(Protocol):
    name: str

    def rank(
        self,
        opinions: Sequence[Sequence[float]],
        content_stances: Sequence[Sequence[float]],
        *,
        step: int,
        feed_size: int,
        engagement: dict[int, int],
        rng: SeedStreamProtocol,
    ) -> list[ExposureDecision]: ...


class ChronologicalRanker:
    """按内容顺序曝光（基线策略）。"""

    name = "chronological-v1"

    def rank(self, opinions, content_stances, *, step, feed_size, engagement, rng):
        out: list[ExposureDecision] = []
        for i in range(len(opinions)):
            for rank, j in enumerate(range(min(feed_size, len(content_stances)))):
                out.append(ExposureDecision(i, j, rank, float(-rank)))
        return out


class HomophilyRanker:
    """按观点相似度排序：``score = 1 / (1 + distance)``，同分按内容序号稳定打破。"""

    name = "homophily-v1"

    def __init__(self, metric: str = "euclidean") -> None:
        self.metric = metric

    def rank(self, opinions, content_stances, *, step, feed_size, engagement, rng):
        out: list[ExposureDecision] = []
        for i, opinion in enumerate(opinions):
            scored = [
                (1.0 / (1.0 + distance(opinion, stance, self.metric)), j)
                for j, stance in enumerate(content_stances)
            ]
            scored.sort(key=lambda item: (-item[0], item[1]))
            for rank, (score, j) in enumerate(scored[:feed_size]):
                out.append(ExposureDecision(i, j, rank, float(score)))
        return out


class EngagementRanker:
    """历史互动量优先（只累加过去步的互动），相似度作次级排序键。"""

    name = "engagement-v1"

    def rank(self, opinions, content_stances, *, step, feed_size, engagement, rng):
        out: list[ExposureDecision] = []
        for i, opinion in enumerate(opinions):
            scored = []
            for j, stance in enumerate(content_stances):
                popularity = float(engagement.get(j, 0))
                similarity = 1.0 / (1.0 + distance(opinion, stance))
                scored.append((popularity + 1e-6 * similarity, similarity, j))
            scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
            for rank, (score, _, j) in enumerate(scored[:feed_size]):
                out.append(ExposureDecision(i, j, rank, float(score)))
        return out


def build_ranker(config: ExpandConfig) -> Any:
    return {
        "chronological": ChronologicalRanker,
        "homophily": HomophilyRanker,
        "engagement": EngagementRanker,
    }[config.feed_policy]()


def update_engagement(
    counts: dict[int, int], decisions: Sequence[Any]
) -> dict[int, int]:
    """根据「非沉默」互动累计历史热度；返回新字典，不修改入参。"""
    from ..agents.behavior import InteractionKind  # 局部导入避免 feed ↔ agents 循环

    updated = dict(counts)
    for decision in decisions:
        if getattr(decision, "action", InteractionKind.SILENCE) != InteractionKind.SILENCE:
            key = int(decision.content_index)
            updated[key] = updated.get(key, 0) + 1
    return updated
