"""网络关系契约。"""

from __future__ import annotations

from pydantic import Field, model_validator

from .base import ODINBaseModel
from .enums import EdgeType


class NetworkEdge(ODINBaseModel):
    """一条网络边。

    ``edge_type`` 区分关注（follow）、行为（reply / repost 等）与曝光（exposure），
    三类关系不合并为一张含义不清的网络。
    """

    source_id: str = Field(min_length=1)
    target_id: str = Field(min_length=1)
    edge_type: EdgeType
    active: bool = True
    weight: float = Field(default=1.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def check_distinct_endpoints(self) -> "NetworkEdge":
        if self.source_id == self.target_id:
            raise ValueError("source_id 与 target_id 不能相同（不允许自环）")
        return self
