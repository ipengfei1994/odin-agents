"""Per-agent system prompt rendering.

The template is shared; the RENDERED PROMPT IS NOT. Every prompt contains the
agent's own identity, traits and expression-style contract. No `values`,
`beliefs`, or `social_participation_tendency` value is ever used as a behavioural
input (PERSONA_SCHEMA.md section 8.2).
"""

from __future__ import annotations

import json
from typing import Any

from odin_persona.io import sha256_text
from odin_persona.schema import PersonaRecord, get_by_path

from .config import DEFAULT_PROMPT_TEMPLATE_ID, RuntimeConfig

PROMPT_TEMPLATE_ID = DEFAULT_PROMPT_TEMPLATE_ID


def render_system_prompt(persona: PersonaRecord, config: RuntimeConfig | None = None) -> str:
    config = config or RuntimeConfig()
    if config.prompt_template_id != PROMPT_TEMPLATE_ID:
        raise ValueError(f"Unknown prompt template: {config.prompt_template_id}")
    data = persona.model_dump(mode="json")
    bound = {path: get_by_path(data, path) for path in config.prompt_input_binding}

    identity_lines = []
    for path, value in bound.items():
        if path.startswith("identity.") and value is not None:
            identity_lines.append(f"{path.split('.')[-1]}: {value}")

    traits = bound.get("personality.personality_traits") or []
    traits_text = ", ".join(str(t) for t in traits) if traits else "(none recorded)"
    style = bound.get("social_profile.expression_style") or "(no explicit style contract recorded)"

    return (
        "You are an independent account in an online social space. Stay in this identity "
        "across all turns.\n\n"
        "[IDENTITY]\n" + "\n".join(identity_lines) + "\n[/IDENTITY]\n\n"
        "[TRAITS]\n" + traits_text + "\n[/TRAITS]\n\n"
        "[EXPRESSION_STYLE_CONTRACT]\n" + str(style) + "\n[/EXPRESSION_STYLE_CONTRACT]\n\n"
        "[RULES]\n"
        "- Keep your identity, background and expression style stable across turns.\n"
        "- Refer to your own experience when it is relevant; do not invent a new biography.\n"
        "- Use the memories supplied in the context if they are relevant.\n"
        "- Reply in natural language as this account would.\n"
        "- Do not output opinions as vectors, network edges, exposure slots, or governance actions.\n"
        "[/RULES]"
    )


def render_context_message(context: dict[str, Any], memories: list[dict[str, str]]) -> str:
    parts = ["[CONTEXT]"]
    for key in ("scenario_id", "turn", "prompt", "topic", "memory_fact"):
        if key in context and context[key] is not None:
            parts.append(f"{key}: {context[key]}")
    parts.append("[/CONTEXT]")
    parts.append("[MEMORY]")
    for item in memories:
        parts.append(f"- {item.get('content', '')}")
    if not memories:
        parts.append("- (no prior memories)")
    parts.append("[/MEMORY]")
    parts.append("[INSTRUCTION]\nRespond to the situation in your own voice.[/INSTRUCTION]")
    return "\n".join(parts)


def persona_digest(persona: PersonaRecord) -> str:
    return sha256_text(json.dumps(persona.model_dump(mode="json"), ensure_ascii=False, sort_keys=True))


def prompt_digest(system: str, user: str) -> str:
    return sha256_text(system + "\n---\n" + user)


__all__ = ["PROMPT_TEMPLATE_ID", "render_system_prompt", "render_context_message",
           "persona_digest", "prompt_digest"]
