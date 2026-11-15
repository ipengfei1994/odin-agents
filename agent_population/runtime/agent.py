"""Lightweight Agent Runtime (Layer 2 config + Layer 3 state).

The Runtime owns state and memory; the LLM owns situational judgement and
natural-language generation. Layer 1 Persona records are read-only (frozen
Pydantic models) and are never written back.

Standard interface for downstream ODIN experiments:
    runtime.agent_ids()
    runtime.load_persona(agent_id) -> PersonaRecord
    runtime.act(agent_id, context, action_space=None) -> AgentAction
    runtime.observe_interaction(agent_id, other_agent_id, content)
    runtime.get_actions(agent_id)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from llm.registry import build_llm_adapter
from odin_persona.io import read_records
from odin_persona.schema import PersonaRecord

from .config import FORBIDDEN_ACTION_TOKENS, RuntimeConfig
from .prompt import (
    persona_digest,
    prompt_digest,
    render_context_message,
    render_system_prompt,
)
from .store import AgentStateStore


@dataclass(frozen=True)
class AgentAction:
    agent_id: str
    turn: int
    action_type: str
    content: str
    prompt_hash: str
    model_id: str
    persona_sha256: str
    context_snapshot: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""


def _parse_action(text: str, allowed: list[str]) -> tuple[str, str]:
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            obj = json.loads(stripped)
            action_type = str(obj.get("type", "post"))
            content = str(obj.get("content", stripped))
            if action_type in allowed:
                return action_type, content
        except json.JSONDecodeError:
            pass
    return "post", stripped


class AgentRuntime:
    def __init__(
        self,
        persona_source: str | Path | dict[str, PersonaRecord],
        config: RuntimeConfig | None = None,
        llm: Any | None = None,
        store: AgentStateStore | None = None,
    ) -> None:
        self.config = config or RuntimeConfig()
        self.llm = llm or build_llm_adapter(self.config.llm_backend)
        self.store = store or AgentStateStore(self.config.db_path)
        self.personas = self._load(persona_source)
        self._digests = {aid: persona_digest(p) for aid, p in self.personas.items()}

    @staticmethod
    def _load(source: str | Path | dict[str, PersonaRecord]) -> dict[str, PersonaRecord]:
        if isinstance(source, dict):
            return dict(source)
        personas = [PersonaRecord(**row) for row in read_records(source, fmt="jsonl")]
        return {p.agent_id: p for p in personas}

    def agent_ids(self) -> list[str]:
        return sorted(self.personas)

    def load_persona(self, agent_id: str) -> PersonaRecord:
        try:
            return self.personas[agent_id]
        except KeyError as exc:
            raise KeyError(f"Unknown agent_id: {agent_id}") from exc

    def _check_action_space(self, action_space: list[str]) -> None:
        for action in action_space:
            for token in FORBIDDEN_ACTION_TOKENS:
                if token in action.lower():
                    raise ValueError(
                        f"Action '{action}' is outside this module's boundary "
                        "(no governance / opinion / network intervention)."
                    )

    def act(
        self,
        agent_id: str,
        context: dict[str, Any],
        action_space: list[str] | None = None,
    ) -> AgentAction:
        persona = self.load_persona(agent_id)
        space = list(action_space or self.config.action_space)
        self._check_action_space(space)

        state = self.store.get_state(agent_id)
        turn = int(state.get("turn", 0)) + 1
        memories = self.store.get_memories(agent_id, limit=self.config.memory_window)

        system = render_system_prompt(persona, self.config)
        user = render_context_message({**context, "turn": turn}, memories)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        text = str(self.llm.generate(messages, **self.config.decoding_params))
        action_type, content = _parse_action(text, space)

        phash = prompt_digest(system, user)
        pdigest = self._digests[agent_id]
        snapshot = {
            "turn": turn,
            "context": context,
            "memories": memories,
            "prompt_template_id": self.config.prompt_template_id,
        }
        action_payload = {"type": action_type, "content": content}
        self.store.log_action(
            agent_id=agent_id,
            turn=turn,
            context=snapshot,
            prompt_hash=phash,
            model_id=str(getattr(self.llm, "model_id", "unknown")),
            persona_sha256=pdigest,
            action=action_payload,
        )
        self.store.append_memory(agent_id, f"T{turn}: {content[:160]}", kind="episodic")
        self.store.set_state(agent_id, {"turn": turn, "last_action_type": action_type})

        return AgentAction(
            agent_id=agent_id,
            turn=turn,
            action_type=action_type,
            content=content,
            prompt_hash=phash,
            model_id=str(getattr(self.llm, "model_id", "unknown")),
            persona_sha256=pdigest,
            context_snapshot=snapshot,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )

    def observe_interaction(self, agent_id: str, other_agent_id: str, content: str) -> None:
        """Record another agent's message into this agent's memory."""
        self.load_persona(agent_id)
        self.store.append_memory(
            agent_id,
            f"Interaction with {other_agent_id}: {content[:200]}",
            kind="interaction_history",
        )

    def get_actions(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        return self.store.get_actions(agent_id)

    def assert_persona_unchanged(self, agent_id: str) -> bool:
        return self.store.assert_persona_unchanged(agent_id, self._digests[agent_id])

    def close(self) -> None:
        self.store.close()


__all__ = ["AgentRuntime", "AgentAction"]
