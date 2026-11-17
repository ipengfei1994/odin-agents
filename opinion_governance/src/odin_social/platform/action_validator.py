"""M05：动作 Schema 与平台规则校验（实施文档 7.3 / 7.7 节）。

校验只判断“该动作能否执行”，不改变平台状态；执行由
:class:`PlatformActionExecutor` 负责。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

from pydantic import BaseModel, ConfigDict

from odin_social.contracts import ActionType, EdgeType, NetworkEdge, PlatformAction
from odin_social.inputs.config_models import PlatformConfig

from .action_models import EventStatus
from .platform_state import PlatformState

if TYPE_CHECKING:
    from .event_store import PlatformEventStore


UNSUPPORTED_ACTIONS = {ActionType.MUTE}


class ValidationResult(BaseModel):
    """校验结果；``reason`` 为空表示允许执行。"""

    model_config = ConfigDict(extra="forbid")

    valid: bool
    reason: str | None = None


def current_follow_targets(
    actor_id: str,
    follow_edges: Iterable[NetworkEdge],
    event_store: "PlatformEventStore",
) -> set[str]:
    """由初始关注边 + 已执行 follow 事件推导当前关注对象。"""
    targets = {
        edge.target_id
        for edge in follow_edges
        if edge.source_id == actor_id
        and edge.edge_type == EdgeType.FOLLOW
        and edge.active
    }
    for event in event_store.events:
        if (
            event.status != EventStatus.EXECUTED
            or event.actor_id != actor_id
            or event.follow_event is None
        ):
            continue
        follow = event.follow_event
        if follow.event_type == "add":
            targets.add(follow.target_id)
        elif follow.event_type == "remove":
            targets.discard(follow.target_id)
    return targets


def validate_action(
    action: PlatformAction,
    *,
    config: PlatformConfig,
    state: PlatformState,
    event_store: "PlatformEventStore",
    round: int,
    known_agent_ids: set[str] | None = None,
    follow_edges: Iterable[NetworkEdge] = (),
) -> ValidationResult:
    """校验动作类型、目标、重复动作与每轮动作数上限。"""
    if known_agent_ids is not None and action.actor_id not in known_agent_ids:
        return ValidationResult(valid=False, reason=f"动作发起者不存在: {action.actor_id}")
    if config.allowed_action_types and action.action_type.value not in config.allowed_action_types:
        return ValidationResult(
            valid=False, reason=f"动作类型不在平台白名单: {action.action_type.value}"
        )
    if action.action_type in UNSUPPORTED_ACTIONS:
        return ValidationResult(
            valid=False, reason=f"第一版平台暂不支持动作: {action.action_type.value}"
        )

    if event_store.executed_count(action.actor_id, round) >= config.max_actions_per_round:
        return ValidationResult(
            valid=False,
            reason=f"第 {round} 轮动作数已达上限 {config.max_actions_per_round}",
        )

    target = action.target_id
    if action.action_type == ActionType.CREATE_POST:
        if not (action.content or "").strip():
            return ValidationResult(valid=False, reason="create_post 的 content 不能为空")
    elif action.action_type in {
        ActionType.REPLY,
        ActionType.REPOST,
        ActionType.QUOTE_POST,
        ActionType.LIKE,
    }:
        if not target or state.get_content(target) is None:
            return ValidationResult(valid=False, reason=f"内容不存在: {target}")
        if action.action_type == ActionType.QUOTE_POST and not (action.content or "").strip():
            return ValidationResult(valid=False, reason="quote_post 的 content 不能为空")
        if action.action_type in {ActionType.REPOST, ActionType.LIKE} and event_store.has_executed(
            action.actor_id, action.action_type, target_id=target
        ):
            return ValidationResult(
                valid=False, reason=f"重复动作: {action.action_type.value} {target}"
            )
    elif action.action_type in {ActionType.FOLLOW, ActionType.UNFOLLOW}:
        if not target:
            return ValidationResult(valid=False, reason="缺少 target_agent_id")
        if target == action.actor_id:
            return ValidationResult(valid=False, reason="不允许关注或取消关注自己")
        if known_agent_ids is not None and target not in known_agent_ids:
            return ValidationResult(valid=False, reason=f"目标 Agent 不存在: {target}")
        targets = current_follow_targets(action.actor_id, follow_edges, event_store)
        if action.action_type == ActionType.FOLLOW and target in targets:
            return ValidationResult(valid=False, reason=f"重复关注: {target}")
        if action.action_type == ActionType.UNFOLLOW and target not in targets:
            return ValidationResult(valid=False, reason=f"未关注目标，无法取消关注: {target}")

    return ValidationResult(valid=True)


__all__ = ["ValidationResult", "UNSUPPORTED_ACTIONS", "current_follow_targets", "validate_action"]
