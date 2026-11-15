import json
from pathlib import Path

import pytest

from odin_persona.io import read_records
from odin_persona.schema import PersonaRecord
from runtime.agent import AgentRuntime
from runtime.config import RuntimeConfig
from runtime.prompt import render_system_prompt

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "data/library/personas.jsonl"


class EchoLLM:
    """A second, trivially different backend to prove swap-ability."""

    model_id = "echo-test-v0"

    def generate(self, messages, **kwargs):
        return "echo response"


def build_runtime(tmp_path, count=5, llm=None):
    personas = [PersonaRecord(**row) for row in read_records(LIBRARY, fmt="jsonl")][:count]
    cfg = RuntimeConfig(db_path=str(tmp_path / "runtime.db"), llm_backend="mock", memory_window=8)
    runtime = AgentRuntime({p.agent_id: p for p in personas}, config=cfg, llm=llm)
    return runtime, personas, cfg


def test_five_agents_have_distinct_system_prompts(tmp_path):
    runtime, personas, cfg = build_runtime(tmp_path)
    prompts = [render_system_prompt(p, cfg) for p in personas]
    assert len(personas) == 5
    assert len(set(prompts)) == 5
    assert all("EXPRESSION_STYLE_CONTRACT" in prompt for prompt in prompts)
    runtime.close()


def test_persona_never_changes_across_turns(tmp_path):
    runtime, personas, _ = build_runtime(tmp_path)
    for turn in range(4):
        for persona in personas:
            runtime.act(persona.agent_id, {"scenario_id": "X", "prompt": f"turn {turn}"})
    assert all(runtime.assert_persona_unchanged(p.agent_id) for p in personas)
    assert len(runtime.get_actions()) == 20
    runtime.close()


def test_memory_is_stored_separately_from_persona(tmp_path):
    runtime, personas, _ = build_runtime(tmp_path, count=2)
    agent_id = personas[0].agent_id
    before = runtime.load_persona(agent_id).model_dump(mode="json")
    runtime.act(agent_id, {"prompt": "hello"})
    runtime.observe_interaction(agent_id, "another_agent", "a short note")
    memories = runtime.store.get_memories(agent_id)
    assert len(memories) >= 2
    assert any(m["kind"] == "interaction_history" for m in memories)
    assert runtime.load_persona(agent_id).model_dump(mode="json") == before
    runtime.close()


def test_action_log_contains_full_context(tmp_path):
    runtime, personas, _ = build_runtime(tmp_path, count=1)
    context = {"scenario_id": "S", "prompt": "what happened", "extra": {"k": 1}}
    runtime.act(personas[0].agent_id, context)
    log = runtime.get_actions(personas[0].agent_id)
    assert len(log) == 1
    snapshot = json.loads(log[0]["context_json"])
    assert snapshot["context"] == context
    assert len(log[0]["prompt_hash"]) == 64
    assert len(log[0]["persona_sha256"]) == 64
    runtime.close()


def test_forbidden_governance_action_is_rejected(tmp_path):
    runtime, personas, _ = build_runtime(tmp_path, count=1)
    with pytest.raises(ValueError, match="boundary"):
        runtime.act(
            personas[0].agent_id,
            {"prompt": "x"},
            action_space=["post", "governance_set_exposure"],
        )
    runtime.close()


def test_llm_backend_is_swappable_without_touching_persona(tmp_path):
    runtime_a, personas, _ = build_runtime(tmp_path, count=2)
    runtime_b, _, _ = build_runtime(tmp_path / "b", count=2, llm=EchoLLM())
    try:
        action = runtime_b.act(personas[0].agent_id, {"prompt": "hello"})
        assert action.model_id == "echo-test-v0"
        assert action.content == "echo response"
        assert runtime_a.load_persona(personas[0].agent_id).model_dump(mode="json") == \
               runtime_b.load_persona(personas[0].agent_id).model_dump(mode="json")
    finally:
        runtime_a.close()
        runtime_b.close()


def test_each_turn_increments_state(tmp_path):
    runtime, personas, _ = build_runtime(tmp_path, count=1)
    aid = personas[0].agent_id
    a1 = runtime.act(aid, {"prompt": "one"})
    a2 = runtime.act(aid, {"prompt": "two"})
    assert (a1.turn, a2.turn) == (1, 2)
    assert runtime.store.get_state(aid)["turn"] == 2
    runtime.close()
