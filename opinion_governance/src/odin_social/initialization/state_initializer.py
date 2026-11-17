"""M03：生成初始社会状态 S0。"""

from __future__ import annotations

from odin_social.contracts import OpinionState, SocialState
from odin_social.network import NetworkSnapshot

from .agent_initializer import stable_id


def build_initial_social_state(
    experiment_id: str,
    opinions: list[OpinionState],
    network_snapshot: NetworkSnapshot,
) -> SocialState:
    """把意见 ID 与网络快照 ID 装配为 S0。"""
    opinion_ids = [
        stable_id("op", experiment_id, state.agent_id, 0)
        for state in sorted(opinions, key=lambda item: item.agent_id)
    ]
    return SocialState(
        state_id=stable_id("s0", experiment_id, opinion_ids, network_snapshot.snapshot_id),
        round=0,
        opinion_state_ids=opinion_ids,
        network_snapshot_id=network_snapshot.snapshot_id,
    )


__all__ = ["build_initial_social_state"]
