"""信息曝光契约。"""

from __future__ import annotations

from pydantic import Field

from .base import ODINBaseModel
from .enums import SourceType


class ExposureEvent(ODINBaseModel):
    """一条实际发生的信息送达记录。

    曝光与关注、行为关系分别记录（实施文档 6.2 节）。
    """

    exposure_id: str = Field(min_length=1)
    viewer_id: str = Field(min_length=1)
    content_id: str = Field(min_length=1)
    source_type: SourceType
    round: int = Field(ge=0)
