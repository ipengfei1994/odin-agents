"""M05：第一版平台内容对象（实施文档 7.2 节）。

所有内容均以 M00 的 :class:`ContentItem` 为基类，不新增含义重叠的
``author`` / ``text`` 字段；``sequence`` 是平台内单调递增的生成序号，
用于可复现的时间排序，不依赖 ``created_at`` 时钟。
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, model_validator

from odin_social.contracts import ContentItem, ContentType, ODINBaseModel


class ContentRecord(ContentItem):
    """带平台生成序号的内容记录。"""

    sequence: int = Field(default=0, ge=0)


class Post(ContentRecord):
    """主帖。"""

    content_type: Literal[ContentType.POST] = ContentType.POST


class Comment(ContentRecord):
    """评论 / 回复，必须关联父内容。"""

    content_type: Literal[ContentType.COMMENT] = ContentType.COMMENT

    @model_validator(mode="after")
    def check_parent(self) -> "Comment":
        if not self.parent_id:
            raise ValueError("评论必须提供 parent_id")
        return self


class Repost(ContentRecord):
    """转发，显式记录被转发的原始内容。"""

    content_type: Literal[ContentType.REPOST] = ContentType.REPOST
    original_content_id: str = Field(min_length=1)


class QuotePost(ContentRecord):
    """引用转发，显式记录被引用的原始内容。"""

    content_type: Literal[ContentType.QUOTE] = ContentType.QUOTE
    original_content_id: str = Field(min_length=1)


class LikeEvent(ODINBaseModel):
    """一次点赞事件，与内容本体分开记录。"""

    event_id: str = Field(min_length=1)
    actor_id: str = Field(min_length=1)
    content_id: str = Field(min_length=1)


ContentObject = Annotated[
    Post | Comment | Repost | QuotePost,
    Field(discriminator="content_type"),
]
"""持久化时保留内容子类型的判别联合。"""


__all__ = [
    "ContentObject",
    "ContentRecord",
    "Post",
    "Comment",
    "Repost",
    "QuotePost",
    "LikeEvent",
]
