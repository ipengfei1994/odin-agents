"""M03：S0 初始状态快照的保存 / 加载。"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import OpinionState, SocialState
from odin_social.network import NetworkSnapshot
from odin_social.population import RuntimeManifest

from .models import InitialAgentState, InitializationManifest


class S0Bundle(BaseModel):
    """S0 的完整可持久化表达：Agent、意见、网络、状态与来源。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0", min_length=1)
    experiment_id: str = Field(min_length=1)
    state: SocialState
    opinions: list[OpinionState]
    initial_agents: list[InitialAgentState]
    network_snapshot: NetworkSnapshot
    runtime_manifest: RuntimeManifest
    initialization_manifest: InitializationManifest

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "S0Bundle":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


__all__ = ["S0Bundle"]
