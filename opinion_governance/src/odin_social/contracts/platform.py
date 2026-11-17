"""平台行动与内容契约。"""

from __future__ import annotations

from pydantic import Field, model_validator

from .base import ODINBaseModel
from .enums import ActionType, ContentType


class PlatformAction(ODINBaseModel):
    """普通社交 Agent 的一次行动。

    治理动作不属于此类；治理动作见 :class:`odin_social.contracts.governance.InterventionPlan`。
    """

    actor_id: str = Field(min_length=1)
    action_type: ActionType
    target_id: str | None = None
    content: str | None = None
    content_id: str | None = None

    @model_validator(mode="after")
    def check_payload(self) -> "PlatformAction":
        if self.action_type == ActionType.CREATE_POST and not self.content:
            raise ValueError("create_post 必须提供非空 content")
        if self.action_type in {
            ActionType.REPLY,
            ActionType.REPOST,
            ActionType.QUOTE_POST,
            ActionType.LIKE,
            ActionType.FOLLOW,
            ActionType.UNFOLLOW,
            ActionType.MUTE,
        } and not self.target_id:
            raise ValueError(f"{self.action_type.value} 必须提供 target_id")
        return self


class ContentItem(ODINBaseModel):
    """平台上的一条帖子或评论。"""

    content_id: str = Field(min_length=1)
    author_id: str = Field(min_length=1)
    content_type: ContentType
    text: str = Field(min_length=1)
    parent_id: str | None = None
    issue_id: str | None = None
