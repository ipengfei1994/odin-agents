"""社会状态快照契约。"""

from __future__ import annotations

from pydantic import Field

from .base import ODINBaseModel


class SocialState(ODINBaseModel):
    """某轮社会状态快照 S_t。

    各状态以 ID 引用的形式记录，避免把意见、网络、Feed 状态混成一张大表。
    """

    state_id: str = Field(min_length=1)
    round: int = Field(ge=0)
    opinion_state_ids: list[str] = Field(default_factory=list)
    network_snapshot_id: str | None = None
    feed_state_id: str | None = None
    content_ids: list[str] = Field(default_factory=list)
