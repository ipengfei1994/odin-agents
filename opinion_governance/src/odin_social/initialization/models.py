"""M03：初始状态相关结构。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class InitialAgentState(BaseModel):
    """一个 Agent 在 S0 的初始运行引用（不嵌入 Persona）。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    agent_id: str = Field(min_length=1)
    persona_hash: str = Field(min_length=1)
    opinion_state_id: str = Field(min_length=1)
    runtime_state_id: str = Field(min_length=1)


class InitializationManifest(BaseModel):
    """初始化方法、参数、种子和版本登记。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0", min_length=1)
    method: str = Field(min_length=1)
    opinion_distribution: str = Field(min_length=1)
    dimension_schema_id: str = Field(min_length=1)
    issue_id: str = Field(min_length=1)
    seeds: dict[str, int]
    parameters: dict[str, object] = Field(default_factory=dict)
    parameters_hash: str = Field(min_length=1)
    persona_library_sha256: str = Field(min_length=1)
    network_snapshot_id: str = Field(min_length=1)


__all__ = ["InitialAgentState", "InitializationManifest"]
