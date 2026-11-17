"""M05：普通社交动作执行器。

Agent 决定“做什么”，平台负责校验并改变平台状态；治理动作不进入此执行器。
follow / unfollow 只产生 :class:`NetworkEvent` 回执，不直接改写 M04 的持久关注图。
"""

from __future__ import annotations

from typing import Iterable

from odin_social.contracts import ActionType, EdgeType, NetworkEdge, PlatformAction
from odin_social.inputs.config_models import PlatformConfig
from odin_social.network import NetworkEvent

from .action_models import ActionExecution, EventStatus, PlatformEvent
from .action_validator import validate_action
from .content_models import Comment, LikeEvent, Post, QuotePost, Repost
from .event_store import PlatformEventStore
from .ids import stable_id
from .platform_state import PlatformState


class PlatformActionExecutor:
    """把 :class:`PlatformAction` 转换为平台事件与内容状态变更。"""

    def __init__(
        self,
        config: PlatformConfig,
        *,
        experiment_id: str | None = None,
        run_id: str | None = None,
        arm_id: str | None = None,
        state: PlatformState | None = None,
        event_store: PlatformEventStore | None = None,
        known_agent_ids: Iterable[str] = (),
        follow_edges: Iterable[NetworkEdge] = (),
    ) -> None:
        self.config = config
        self.experiment_id = experiment_id
        self.run_id = run_id
        self.arm_id = arm_id
        self.state = state if state is not None else PlatformState()
        self.event_store = event_store if event_store is not None else PlatformEventStore()
        self.known_agent_ids = set(known_agent_ids)
        self.follow_edges = [edge.model_copy(deep=True) for edge in follow_edges]

    def execute(
        self,
        action: PlatformAction,
        *,
        round: int,
        issue_id: str | None = None,
    ) -> ActionExecution:
        """执行单个动作；非法动作也会被记录为 REJECTED 事件。"""
        validation = validate_action(
            action,
            config=self.config,
            state=self.state,
            event_store=self.event_store,
            round=round,
            known_agent_ids=self.known_agent_ids or None,
            follow_edges=self.follow_edges,
        )
        nonce = len(self.event_store.events)
        action_id = stable_id(
            "act",
            self.experiment_id,
            self.run_id,
            self.arm_id,
            round,
            action.actor_id,
            action.action_type.value,
            action.target_id,
            action.content,
            nonce,
        )
        event_id = stable_id(
            "evt",
            self.experiment_id,
            self.run_id,
            self.arm_id,
            round,
            action.actor_id,
            action.action_type.value,
            action.target_id,
            nonce,
        )
        common = {
            "experiment_id": self.experiment_id,
            "run_id": self.run_id,
            "arm_id": self.arm_id,
            "round": round,
        }

        if not validation.valid:
            event = PlatformEvent(
                event_id=event_id,
                source_action_id=action_id,
                actor_id=action.actor_id,
                action_type=action.action_type,
                status=EventStatus.REJECTED,
                target_id=action.target_id,
                reason=validation.reason,
                **common,
            )
            self.event_store.append(action, event)
            return ActionExecution(action=action, event=event)

        content = None
        content_id = action.target_id
        created_content_id = None
        follow_event = None

        if action.action_type == ActionType.CREATE_POST:
            content_id = stable_id(
                "post",
                self.experiment_id,
                self.run_id,
                self.arm_id,
                action.actor_id,
                round,
                action.content,
                nonce,
            )
            content = self.state.add_content(
                Post(
                    content_id=content_id,
                    author_id=action.actor_id,
                    text=action.content or "",
                    issue_id=issue_id,
                    **common,
                )
            )
            created_content_id = content.content_id
        elif action.action_type == ActionType.REPLY:
            parent = self.state.get_content(action.target_id)
            new_id = stable_id(
                "cmt",
                self.experiment_id,
                self.run_id,
                self.arm_id,
                action.actor_id,
                round,
                action.target_id,
                action.content,
                nonce,
            )
            content = self.state.add_content(
                Comment(
                    content_id=new_id,
                    author_id=action.actor_id,
                    text=action.content or "",
                    parent_id=action.target_id,
                    issue_id=parent.issue_id if parent else None,
                    **common,
                )
            )
            created_content_id = content.content_id
        elif action.action_type == ActionType.REPOST:
            parent = self.state.get_content(action.target_id)
            new_id = stable_id(
                "rp",
                self.experiment_id,
                self.run_id,
                self.arm_id,
                action.actor_id,
                round,
                action.target_id,
                nonce,
            )
            content = self.state.add_content(
                Repost(
                    content_id=new_id,
                    author_id=action.actor_id,
                    text=parent.text if parent else "",
                    parent_id=action.target_id,
                    original_content_id=action.target_id,
                    issue_id=parent.issue_id if parent else None,
                    **common,
                )
            )
            created_content_id = content.content_id
        elif action.action_type == ActionType.QUOTE_POST:
            parent = self.state.get_content(action.target_id)
            new_id = stable_id(
                "qt",
                self.experiment_id,
                self.run_id,
                self.arm_id,
                action.actor_id,
                round,
                action.target_id,
                action.content,
                nonce,
            )
            content = self.state.add_content(
                QuotePost(
                    content_id=new_id,
                    author_id=action.actor_id,
                    text=action.content or "",
                    parent_id=action.target_id,
                    original_content_id=action.target_id,
                    issue_id=parent.issue_id if parent else None,
                    **common,
                )
            )
            created_content_id = content.content_id
        elif action.action_type == ActionType.LIKE:
            self.state.add_like(
                LikeEvent(
                    event_id=stable_id(
                        "like",
                        self.experiment_id,
                        self.run_id,
                        self.arm_id,
                        action.actor_id,
                        action.target_id,
                        nonce,
                    ),
                    actor_id=action.actor_id,
                    content_id=action.target_id,
                    **common,
                )
            )
        elif action.action_type in {ActionType.FOLLOW, ActionType.UNFOLLOW}:
            content_id = None
            follow_event = NetworkEvent(
                event_type="add" if action.action_type == ActionType.FOLLOW else "remove",
                edge_type=EdgeType.FOLLOW,
                source_id=action.actor_id,
                target_id=action.target_id,
            )

        event = PlatformEvent(
            event_id=event_id,
            source_action_id=action_id,
            actor_id=action.actor_id,
            action_type=action.action_type,
            status=EventStatus.EXECUTED,
            target_id=action.target_id,
            content_id=content_id,
            created_content_id=created_content_id,
            follow_event=follow_event,
            **common,
        )
        self.event_store.append(action, event)
        return ActionExecution(action=action, event=event, content=content)

    def execute_batch(
        self,
        actions: Iterable[PlatformAction],
        *,
        round: int,
        issue_id: str | None = None,
    ) -> list[ActionExecution]:
        """按顺序执行一批动作，逐条受每轮动作数上限约束。"""
        return [
            self.execute(action, round=round, issue_id=issue_id) for action in actions
        ]


__all__ = ["PlatformActionExecutor"]
