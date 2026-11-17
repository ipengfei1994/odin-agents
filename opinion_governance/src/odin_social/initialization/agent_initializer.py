"""M03：为每个 Agent 建立初始状态引用。"""

from __future__ import annotations

from odin_social.contracts import AgentRef, OpinionState
from odin_social.inputs.manifest import canonical_json, sha256_text

from .models import InitialAgentState


def stable_id(prefix: str, *parts: object) -> str:
    """由业务字段生成确定性 ID，避免依赖时间戳。"""
    digest = sha256_text(canonical_json(list(parts)))
    return f"{prefix}_{digest[:16]}"


def build_initial_agent_states(
    experiment_id: str,
    agent_refs: list[AgentRef],
    opinions: list[OpinionState],
) -> list[InitialAgentState]:
    """把 AgentRef 与 OpinionState 一一配对。"""
    opinion_by_agent = {state.agent_id: state for state in opinions}
    if len(opinion_by_agent) != len(opinions):
        raise ValueError("初始意见中 agent_id 重复")
    ref_ids = {ref.agent_id for ref in agent_refs}
    if ref_ids != set(opinion_by_agent):
        raise ValueError(
            "Agent 与初始意见不是一一对应: "
            f"agents={sorted(ref_ids)}, opinions={sorted(opinion_by_agent)}"
        )

    return [
        InitialAgentState(
            agent_id=ref.agent_id,
            persona_hash=ref.persona_hash,
            opinion_state_id=stable_id("op", experiment_id, ref.agent_id, 0),
            runtime_state_id=stable_id("agent", experiment_id, ref.agent_id, 0),
        )
        for ref in sorted(agent_refs, key=lambda item: item.agent_id)
    ]


__all__ = ["stable_id", "build_initial_agent_states"]
