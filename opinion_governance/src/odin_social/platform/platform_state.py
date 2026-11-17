"""M05：平台内容状态。"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .content_models import ContentObject, LikeEvent


class PlatformState(BaseModel):
    """某一仿真时点的平台内容状态，可随实验快照保存。"""

    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(default=0, ge=0)
    contents: list[ContentObject] = Field(default_factory=list)
    likes: list[LikeEvent] = Field(default_factory=list)

    def get_content(self, content_id: str) -> ContentObject | None:
        return next(
            (item for item in self.contents if item.content_id == content_id), None
        )

    def add_content(self, content: ContentObject) -> ContentObject:
        """写入内容并分配平台内生成序号；不修改传入对象。"""
        stored = content.model_copy(update={"sequence": self.sequence}, deep=True)
        self.sequence += 1
        self.contents.append(stored)
        return stored

    def add_like(self, like: LikeEvent) -> LikeEvent:
        stored = like.model_copy(deep=True)
        self.likes.append(stored)
        return stored

    def has_liked(self, actor_id: str, content_id: str) -> bool:
        return any(
            like.actor_id == actor_id and like.content_id == content_id
            for like in self.likes
        )

    def like_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for like in self.likes:
            counts[like.content_id] = counts.get(like.content_id, 0) + 1
        return counts

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "PlatformState":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


__all__ = ["PlatformState"]
