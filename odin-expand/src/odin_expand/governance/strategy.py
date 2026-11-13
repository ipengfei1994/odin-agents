"""治理策略：跨维/跨群桥接动作与预算控制。

**边界**：策略只提交 ``ActionEnvelope``（候选动作），绝不直接写模型状态；
实际应用只能通过 :func:`apply_actions` 在动力学步进中完成，并留审计记录。
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

from odin_foundation.contracts import ActionEnvelope, envelope_id
from odin_foundation.vectors import clip

from ..vector_utils import normalized_distance

if TYPE_CHECKING:  # 避免 governance ↔ dynamics 的运行时循环导入
    from ..dynamics.config import ExpandConfig

__all__ = [
    "ACTION_COST",
    "BridgeStrategy",
    "GovernanceStrategy",
    "NoOpStrategy",
    "StrategyContext",
    "apply_actions",
    "build_strategy",
]

ACTION_COST = 1.0


@dataclass(frozen=True)
class StrategyContext:
    step: int
    run_id: str
    agent_ids: Sequence[str]
    opinions: Sequence[Sequence[float]]
    adjacency: Sequence[Sequence[int]]
    blocks: Sequence[int]
    confidence: float
    repulsion_threshold: float


@runtime_checkable
class GovernanceStrategy(Protocol):
    name: str

    def propose(self, ctx: StrategyContext) -> tuple[ActionEnvelope, ...]: ...


class NoOpStrategy:
    name = "none-v1"

    def propose(self, ctx: StrategyContext) -> tuple[ActionEnvelope, ...]:
        return ()


class BridgeStrategy:
    """选择「距离适中、可桥接」的跨块 Agent 对，提交桥接曝光动作。

    距离过近说明本来同类、过远说明超出可沟通范围，都不优先；阈值完全由配置给出，
    不含领域语义。选择过程确定性，不使用随机源。
    """

    name = "bridge-v1"

    def __init__(self, *, max_actions: int, budget: float) -> None:
        self.max_actions = int(max_actions)
        self.budget = float(budget)

    def propose(self, ctx: StrategyContext) -> tuple[ActionEnvelope, ...]:
        budget = min(self.budget, float(self.max_actions) * ACTION_COST)
        limit = min(self.max_actions, int(budget // ACTION_COST))
        if limit <= 0:
            return ()

        candidates: list[tuple[float, int, int]] = []
        n = len(ctx.opinions)
        for i in range(n):
            for j in range(i + 1, n):
                if ctx.blocks[i] == ctx.blocks[j]:
                    continue
                d = normalized_distance(ctx.opinions[i], ctx.opinions[j])
                if ctx.confidence < d <= ctx.repulsion_threshold:
                    candidates.append((d, i, j))
        # 距离大的优先；同距离按索引稳定排序，保证可复现。
        candidates.sort(key=lambda item: (-item[0], item[1], item[2]))

        actions: list[ActionEnvelope] = []
        for dist, i, j in candidates[:limit]:
            payload = {
                "target_index": i,
                "peer_index": j,
                "distance": float(dist),
            }
            actions.append(ActionEnvelope(
                action_id=envelope_id("act", run_id=ctx.run_id, step=ctx.step,
                                      kind="bridge", target=i, peer=j),
                run_id=ctx.run_id,
                step=ctx.step,
                actor=self.name,
                kind="bridge",
                target_id=ctx.agent_ids[i],
                payload=payload,
                budget_cost=ACTION_COST,
            ))
        return tuple(actions)


def build_strategy(config: ExpandConfig) -> Any:
    if config.governance_policy == "none":
        return NoOpStrategy()
    return BridgeStrategy(
        max_actions=config.max_actions_per_step,
        budget=config.budget_per_step,
    )


def apply_actions(
    opinions: list[list[float]],
    actions: Sequence[ActionEnvelope],
    *,
    config: ExpandConfig,
    susceptibility: Sequence[float] | None = None,
    bounds: Sequence[tuple[float, float]] | None = None,
) -> int:
    """唯一允许动作影响状态的入口：把目标 Agent 向桥接对象拉近。"""
    limits = tuple(bounds or ((0.0, 1.0),) * (len(opinions[0]) if opinions else 0))
    applied = 0
    for action in actions:
        if action.kind != "bridge":
            continue
        i = int(action.payload.get("target_index", -1))
        j = int(action.payload.get("peer_index", -1))
        if not (0 <= i < len(opinions) and 0 <= j < len(opinions)):
            continue
        factor = 1.0 if susceptibility is None else float(susceptibility[i])
        alpha = min(0.9, config.bridge_strength * config.beta_gov * factor)
        if alpha <= 0:
            continue
        updated = [
            value + alpha * (peer - value)
            for value, peer in zip(opinions[i], opinions[j])
        ]
        opinions[i] = [float(v) for v in clip(updated, limits) if v is not None]
        applied += 1
    return applied
