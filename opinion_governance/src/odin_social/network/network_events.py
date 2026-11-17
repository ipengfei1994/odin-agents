"""M04：网络事件。

只有 ``edge_type=follow`` 的 add / remove 事件会改变持久关注边。
reply / exposure 等行为与曝光事件不会被写成关注边。
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, model_validator

from odin_social.contracts import EdgeType, NetworkEdge


class NetworkEvent(BaseModel):
    """一条网络变更事件。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    event_type: str = Field(min_length=1)
    edge_type: EdgeType
    source_id: str = Field(min_length=1)
    target_id: str = Field(min_length=1)

    @model_validator(mode="after")
    def check_event_type(self) -> "NetworkEvent":
        if self.event_type not in {"add", "remove"}:
            raise ValueError("event_type 只能是 add 或 remove")
        if self.source_id == self.target_id:
            raise ValueError("网络事件不允许自环")
        return self


def apply_network_events(
    edges: list[NetworkEdge],
    events: list[NetworkEvent],
) -> list[NetworkEdge]:
    """返回应用事件后的 follow 边列表，不修改输入。"""
    result = [edge.model_copy(deep=True) for edge in edges]

    for event in events:
        if event.edge_type != EdgeType.FOLLOW:
            continue
        index = next(
            (
                i
                for i, edge in enumerate(result)
                if edge.source_id == event.source_id
                and edge.target_id == event.target_id
                and edge.edge_type == EdgeType.FOLLOW
            ),
            None,
        )
        if event.event_type == "add":
            if index is None:
                result.append(
                    NetworkEdge(
                        source_id=event.source_id,
                        target_id=event.target_id,
                        edge_type=EdgeType.FOLLOW,
                    )
                )
        elif index is not None:
            result.pop(index)
    return result


__all__ = ["NetworkEvent", "apply_network_events"]
