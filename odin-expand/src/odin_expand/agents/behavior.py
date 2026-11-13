"""Agent 决策：规则 Agent 与 LLM Agent 接口（不引入任何 Provider SDK）。"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from odin_foundation.vectors import clip

from ..random_compat import SeedStreamProtocol

if TYPE_CHECKING:  # 避免 agents ↔ dynamics 的运行时循环导入
    from ..dynamics.config import ExpandConfig

__all__ = [
    "AgentDecision",
    "AgentPolicy",
    "InteractionKind",
    "LLMAgentPolicy",
    "RuleAgentPolicy",
    "apply_interactions",
    "build_policy",
]


class InteractionKind(str, Enum):
    SILENCE = "silence"
    LIKE = "like"
    COMMENT = "comment"
    SHARE = "share"


@dataclass(frozen=True)
class AgentDecision:
    agent_index: int
    content_index: int
    action: InteractionKind
    weight: float


@runtime_checkable
class AgentPolicy(Protocol):
    name: str

    def decide(
        self,
        exposures: Sequence[Any],
        rng: SeedStreamProtocol,
    ) -> list[AgentDecision]: ...


class RuleAgentPolicy:
    """按固定概率产生沉默/点赞/评论/转发；同 seed 逐位可复现。"""

    name = "rule-v1"

    def __init__(self, *, like_prob: float, comment_prob: float, share_prob: float) -> None:
        self.like_prob = float(like_prob)
        self.comment_prob = float(comment_prob)
        self.share_prob = float(share_prob)

    def decide(self, exposures, rng):
        out: list[AgentDecision] = []
        for exposure in exposures:
            draw = rng.random()
            if draw < self.share_prob:
                action, weight = InteractionKind.SHARE, 1.0
            elif draw < self.share_prob + self.comment_prob:
                action, weight = InteractionKind.COMMENT, 0.6
            elif draw < self.share_prob + self.comment_prob + self.like_prob:
                action, weight = InteractionKind.LIKE, 0.3
            else:
                action, weight = InteractionKind.SILENCE, 0.0
            out.append(AgentDecision(
                agent_index=int(exposure.agent_index),
                content_index=int(exposure.content_index),
                action=action,
                weight=weight,
            ))
        return out


class LLMAgentPolicy:
    """LLM Agent 的**接口占位**：需要调用方注入 client，不绑定任何 SDK。

    ``client`` 需提供 ``decide(prompt: str, context: dict) -> str``，返回值为
    ``InteractionKind`` 的取值。未注入时调用 ``decide`` 会明确报错，不会静默
    退化成规则 Agent。
    """

    name = "llm-v1"

    def __init__(self, client: Any | None = None) -> None:
        self.client = client

    @property
    def available(self) -> bool:
        return self.client is not None and hasattr(self.client, "decide")

    def decide(self, exposures, rng):
        if not self.available:
            raise RuntimeError(
                "LLMAgentPolicy 需要注入具备 decide() 的 client；"
                "请在研究配置中提供，或改用 agent_policy='rule'"
            )
        out: list[AgentDecision] = []
        for exposure in exposures:
            raw = self.client.decide(
                "Choose one of silence/like/comment/share",
                {"agent_index": exposure.agent_index,
                 "content_index": exposure.content_index,
                 "rank": exposure.rank, "score": exposure.score},
            )
            action = InteractionKind(str(raw))
            out.append(AgentDecision(
                agent_index=int(exposure.agent_index),
                content_index=int(exposure.content_index),
                action=action,
                weight=0.0 if action is InteractionKind.SILENCE else 0.6,
            ))
        return out


def build_policy(config: ExpandConfig) -> Any:
    if config.agent_policy == "llm":
        return LLMAgentPolicy()  # 需研究侧注入 client；此处不隐式启用
    return RuleAgentPolicy(
        like_prob=config.like_prob,
        comment_prob=config.comment_prob,
        share_prob=config.share_prob,
    )


def apply_interactions(
    opinions: list[list[float]],
    decisions: Sequence[AgentDecision],
    content_stances: Sequence[Sequence[float]],
    *,
    strength: float = 0.01,
    bounds: Sequence[tuple[float, float]] | None = None,
) -> int:
    """把互动效果作用到当前意见（评论/转发向内容立场轻微靠拢）。

    这是 Agent 影响状态的唯一入口；改动有界且可裁剪，不写回 Foundation Bundle。
    """
    limits = tuple(bounds or ((0.0, 1.0),) * (len(opinions[0]) if opinions else 0))
    applied = 0
    for decision in decisions:
        if decision.action in (InteractionKind.SILENCE, InteractionKind.LIKE):
            continue
        i, j = decision.agent_index, decision.content_index
        if not (0 <= i < len(opinions) and 0 <= j < len(content_stances)):
            continue
        delta = strength * decision.weight
        updated = [
            value + delta * (target - value)
            for value, target in zip(opinions[i], content_stances[j])
        ]
        opinions[i] = [float(v) for v in clip(updated, limits) if v is not None]
        applied += 1
    return applied
