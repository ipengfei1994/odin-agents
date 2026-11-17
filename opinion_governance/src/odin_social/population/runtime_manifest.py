"""M02：运行期来源 manifest（Persona 哈希、模型、动作空间）。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import AgentRef

if TYPE_CHECKING:
    from .persona_adapter import PersonaAdapter
    from .runtime_adapter import AgentAdapter


class RuntimeManifest(BaseModel):
    """记录一次运行使用的 Persona Library、Agent 适配器与模型来源。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: str = Field(default="1.0", min_length=1)
    agent_adapter: str = Field(min_length=1)
    llm_backend: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    persona_library_path: str = Field(min_length=1)
    persona_library_sha256: str = Field(min_length=1)
    agents: list[AgentRef]
    allowed_action_types: list[str]
    persona_hash_verified: bool = False


def build_runtime_manifest(
    persona_adapter: "PersonaAdapter",
    agent_adapter: "AgentAdapter",
) -> RuntimeManifest:
    return RuntimeManifest(
        agent_adapter=agent_adapter.backend_name,
        llm_backend=agent_adapter.llm_backend,
        model_id=agent_adapter.model_id,
        persona_library_path=str(persona_adapter.library_path).replace("\\", "/"),
        persona_library_sha256=persona_adapter.library_sha256,
        agents=persona_adapter.agent_refs(),
        allowed_action_types=list(agent_adapter.allowed_action_types),
        persona_hash_verified=(
            persona_adapter.verify_unchanged() and agent_adapter.verify_persona_hashes()
        ),
    )


__all__ = ["RuntimeManifest", "build_runtime_manifest"]
