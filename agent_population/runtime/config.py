"""Layer 2: replaceable runtime configuration.

Deliberately stores only a prompt TEMPLATE id and field bindings -- never the
rendered system prompt. Each agent's prompt is rendered from its own Persona.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict

DEFAULT_PROMPT_TEMPLATE_ID = "odin.agent.v1"
DEFAULT_ACTION_SPACE: tuple[str, ...] = ("post", "comment", "like", "follow", "none")
FORBIDDEN_ACTION_TOKENS: tuple[str, ...] = (
    "governance", "intervention", "inject_opinion", "set_opinion",
    "set_edge", "set_exposure", "boost", "polarization",
)


class RuntimeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_template_id: str = DEFAULT_PROMPT_TEMPLATE_ID
    prompt_input_binding: list[str] = [
        "identity.name",
        "identity.username",
        "identity.age_group",
        "identity.background",
        "personality.personality_traits",
        "social_profile.expression_style",
    ]
    llm_backend: str = "mock"
    model_id: str | None = None
    decoding_params: dict[str, Any] = {}
    db_path: str = "data/runtime/odin_agents.db"
    memory_window: int = 6
    action_space: list[str] = list(DEFAULT_ACTION_SPACE)


__all__ = ["RuntimeConfig", "DEFAULT_PROMPT_TEMPLATE_ID",
           "DEFAULT_ACTION_SPACE", "FORBIDDEN_ACTION_TOKENS"]
