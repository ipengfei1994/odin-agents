"""M02：把 Runtime 动作归一化为 M00 普通社交动作。

治理 / 意见注入 / 网络干预类动作一律拒绝；来源元信息（model_id、
prompt_hash、context_snapshot）必须原样保留。
"""

from __future__ import annotations

import copy
from typing import Any, Mapping

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import ActionType, PlatformAction

FORBIDDEN_ACTION_TOKENS: tuple[str, ...] = (
    "governance",
    "intervention",
    "inject_opinion",
    "set_opinion",
    "set_edge",
    "set_exposure",
    "boost",
    "polarization",
)

UPSTREAM_TO_ACTION_TYPE: dict[str, ActionType | None] = {
    "post": ActionType.CREATE_POST,
    "create_post": ActionType.CREATE_POST,
    "comment": ActionType.REPLY,
    "reply": ActionType.REPLY,
    "repost": ActionType.REPOST,
    "quote": ActionType.QUOTE_POST,
    "quote_post": ActionType.QUOTE_POST,
    "like": ActionType.LIKE,
    "follow": ActionType.FOLLOW,
    "unfollow": ActionType.UNFOLLOW,
    "mute": ActionType.MUTE,
    "none": None,
}

ACTION_TYPE_TO_UPSTREAM: dict[ActionType, str] = {
    ActionType.CREATE_POST: "post",
    ActionType.REPLY: "comment",
    ActionType.REPOST: "repost",
    ActionType.QUOTE_POST: "quote",
    ActionType.LIKE: "like",
    ActionType.FOLLOW: "follow",
    ActionType.UNFOLLOW: "unfollow",
    ActionType.MUTE: "mute",
}


class NormalizedAgentAction(BaseModel):
    """保留 Runtime 来源信息的归一化动作。"""

    model_config = ConfigDict(extra="forbid")

    agent_id: str = Field(min_length=1)
    turn: int = Field(ge=0)
    raw_action_type: str = Field(min_length=1)
    action_type: ActionType | None = None
    content: str = ""
    target_id: str | None = None
    model_id: str = Field(min_length=1)
    prompt_hash: str = Field(min_length=1)
    persona_hash: str = Field(min_length=1)
    context_snapshot: dict[str, Any] = Field(default_factory=dict)
    created_at: str | None = None

    def to_platform_action(self) -> PlatformAction:
        """转换为平台可执行的普通社交动作；``none`` 不是平台动作。"""
        if self.action_type is None:
            raise ValueError("动作类型为 none，不能转换为 PlatformAction")
        return PlatformAction(
            actor_id=self.agent_id,
            action_type=self.action_type,
            target_id=self.target_id,
            content=self.content or None,
        )


def assert_no_governance_action(action_type: str) -> str:
    """普通 Agent 的 action_space / 动作不得含治理或干预语义。"""
    lowered = action_type.lower()
    for token in FORBIDDEN_ACTION_TOKENS:
        if token in lowered:
            raise ValueError(f"普通社交 Agent 不得使用治理类动作: {action_type}")
    return action_type


def to_upstream_action_space(action_types: list[str] | tuple[str, ...]) -> list[str]:
    """把 M00 动作名转换为上游 Runtime 使用的 action_space。"""
    upstream: list[str] = []
    for name in action_types:
        assert_no_governance_action(name)
        try:
            action_type = ActionType(name)
        except ValueError as exc:
            raise ValueError(f"未知普通社交动作: {name}") from exc
        upstream.append(ACTION_TYPE_TO_UPSTREAM[action_type])
    if not upstream:
        raise ValueError("action_space 不能为空")
    return upstream


def normalize_agent_action(action: Any) -> NormalizedAgentAction:
    """解析上游 AgentAction（或同结构对象），不修改原始对象。"""
    raw = str(getattr(action, "action_type", "") or "").strip()
    if not raw:
        raise ValueError("AgentAction 缺少 action_type")
    assert_no_governance_action(raw)

    if raw in UPSTREAM_TO_ACTION_TYPE:
        action_type = UPSTREAM_TO_ACTION_TYPE[raw]
    else:
        try:
            action_type = ActionType(raw)
        except ValueError as exc:
            raise ValueError(f"未知 AgentAction 类型: {raw}") from exc

    snapshot = copy.deepcopy(dict(getattr(action, "context_snapshot", {}) or {}))
    target_id = getattr(action, "target_id", None) or snapshot.get("target_id")
    persona_hash = str(
        getattr(action, "persona_sha256", None)
        or getattr(action, "persona_hash", "")
        or snapshot.get("persona_hash", "")
    )
    if not persona_hash:
        raise ValueError("AgentAction 缺少 persona_sha256，无法校验 Persona 未变化")

    return NormalizedAgentAction(
        agent_id=str(getattr(action, "agent_id", "")),
        turn=int(getattr(action, "turn", 0) or 0),
        raw_action_type=raw,
        action_type=action_type,
        content=str(getattr(action, "content", "") or ""),
        target_id=str(target_id) if target_id else None,
        model_id=str(getattr(action, "model_id", "") or "unknown"),
        prompt_hash=str(getattr(action, "prompt_hash", "") or "unknown"),
        persona_hash=persona_hash,
        context_snapshot=snapshot,
        created_at=getattr(action, "created_at", None),
    )


def normalize_action_mapping(payload: Mapping[str, Any], *, agent_id: str, turn: int) -> NormalizedAgentAction:
    """把简单 dict 动作（如 Mock 脚本）包装成 AgentAction 结构后归一化。"""

    class _SimpleAction:
        def __init__(self) -> None:
            self.agent_id = agent_id
            self.turn = turn
            self.action_type = str(payload.get("action_type", "post"))
            self.content = str(payload.get("content", ""))
            self.model_id = str(payload.get("model_id", "mock-script-v1"))
            self.prompt_hash = str(payload.get("prompt_hash", "unknown"))
            self.persona_sha256 = str(payload.get("persona_hash", ""))
            self.context_snapshot = dict(payload.get("context_snapshot", {}))
            self.created_at = None

    return normalize_agent_action(_SimpleAction())


__all__ = [
    "FORBIDDEN_ACTION_TOKENS",
    "NormalizedAgentAction",
    "assert_no_governance_action",
    "to_upstream_action_space",
    "normalize_agent_action",
    "normalize_action_mapping",
]
