"""M05：平台事件日志。

原始动作与执行事件分两张表保存；日志不写回 Persona，也不直接改写
关注图，follow / unfollow 只以 :class:`NetworkEvent` 形式记录在事件里。
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import ActionType, PlatformAction

from .action_models import EventStatus, PlatformEvent


class PlatformEventStore(BaseModel):
    """可持久化的平台事件日志。"""

    model_config = ConfigDict(extra="forbid")

    events: list[PlatformEvent] = Field(default_factory=list)
    actions: dict[str, PlatformAction] = Field(default_factory=dict)

    def append(self, action: PlatformAction, event: PlatformEvent) -> None:
        """同时登记原始动作与执行结果。"""
        self.actions[event.source_action_id] = action.model_copy(deep=True)
        self.events.append(event)

    def original_action(self, source_action_id: str) -> PlatformAction | None:
        return self.actions.get(source_action_id)

    def executed_count(self, actor_id: str, round: int) -> int:
        return sum(
            1
            for event in self.events
            if event.actor_id == actor_id
            and event.round == round
            and event.status == EventStatus.EXECUTED
        )

    def has_executed(
        self,
        actor_id: str,
        action_type: ActionType,
        *,
        target_id: str | None = None,
        content_id: str | None = None,
    ) -> bool:
        """查询某动作是否已成功执行过（跨轮次）。"""
        return any(
            event.actor_id == actor_id
            and event.action_type == action_type
            and event.status == EventStatus.EXECUTED
            and (target_id is None or event.target_id == target_id)
            and (content_id is None or event.content_id == content_id)
            for event in self.events
        )

    def by_round(self, round: int) -> list[PlatformEvent]:
        return [event for event in self.events if event.round == round]

    def by_actor(self, actor_id: str) -> list[PlatformEvent]:
        return [event for event in self.events if event.actor_id == actor_id]

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "PlatformEventStore":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


__all__ = ["PlatformEventStore"]
