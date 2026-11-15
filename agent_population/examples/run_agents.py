"""Run at least 5 independent example agents end-to-end.

    python examples/run_agents.py
    python examples/run_agents.py --library data/library/personas.real.jsonl
    ODIN_LLM_BACKEND=openai_compat python examples/run_agents.py

Outputs: examples/outputs/example_agents.jsonl  (one row per agent action)
The LLM backend is selected by ODIN_LLM_BACKEND (default 'mock', offline).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

# Allow `python examples/run_agents.py` from the project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from odin_persona.dedup import jaccard, tokenize
from odin_persona.io import read_records, sha256_text, write_jsonl
from odin_persona.schema import PersonaRecord
from runtime.agent import AgentRuntime
from runtime.config import RuntimeConfig
from runtime.prompt import render_system_prompt

SCENARIOS: list[dict[str, str]] = [
    {
        "scenario_id": "S1_identity",
        "prompt": "A new neighbour asks you to introduce yourself in one short message.",
    },
    {
        "scenario_id": "S2_notice",
        "prompt": "The community board posts a notice about a changed bin collection day.",
    },
    {
        "scenario_id": "S3_routine",
        "prompt": "Someone asks what a normal Tuesday looks like for you.",
    },
    {
        "scenario_id": "S4_memory",
        "prompt": "Referring to our earlier exchange, what did you say about your week?",
    },
]


def select_diverse_agents(personas: list[PersonaRecord], count: int = 5) -> list[PersonaRecord]:
    """Greedy farthest-first selection on expression_style tokens."""
    if len(personas) <= count:
        return personas[:count]
    signatures = [tokenize(p.social_profile.expression_style or "") for p in personas]
    chosen: list[int] = [0]
    while len(chosen) < count:
        best_idx, best_score = None, float("inf")
        for idx in range(len(personas)):
            if idx in chosen:
                continue
            score = max(jaccard(signatures[idx], signatures[j]) for j in chosen)
            if score < best_score:
                best_idx, best_score = idx, score
        if best_idx is None:
            break
        chosen.append(best_idx)
    return [personas[i] for i in chosen]


def style_features(text: str) -> dict[str, Any]:
    letters = [c for c in text if c.isalpha()]
    upper_ratio = sum(1 for c in letters if c.isupper()) / len(letters) if letters else 0.0
    return {
        "length": len(text),
        "word_count": len(text.split()),
        "upper_ratio": round(upper_ratio, 3),
        "exclamation": text.count("!"),
        "question": text.count("?"),
        "emoji_like": sum(1 for c in text if ord(c) > 0x1F000),
        "has_hashtag": "#" in text,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--library", default="data/library/personas.jsonl")
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--db", default="data/runtime/example_agents.db")
    parser.add_argument("--output", default="examples/outputs/example_agents.jsonl")
    args = parser.parse_args()

    personas = [PersonaRecord(**row) for row in read_records(args.library, fmt="jsonl")]
    selected = select_diverse_agents(personas, args.count)
    if len(selected) < 5:
        raise SystemExit(f"Need at least 5 agents, library has {len(personas)}")

    db_path = Path(args.db)
    if db_path.exists():
        db_path.unlink()
    llm_backend = os.environ.get("ODIN_LLM_BACKEND") or "mock"
    config = RuntimeConfig(db_path=str(db_path), llm_backend=llm_backend, memory_window=5)
    runtime = AgentRuntime({p.agent_id: p for p in selected}, config=config)

    rows: list[dict[str, Any]] = []
    prompts: set[str] = set()
    system_hashes = {sha256_text(render_system_prompt(p, config)) for p in selected}
    for scenario in SCENARIOS:
        for persona in selected:
            action = runtime.act(persona.agent_id, scenario)
            prompts.add(action.prompt_hash)
            rows.append({
                "agent_id": persona.agent_id,
                "name": persona.identity.name,
                "source_dataset": persona.provenance.source_dataset,
                "expression_style": persona.social_profile.expression_style,
                "scenario_id": scenario["scenario_id"],
                "turn": action.turn,
                "prompt": scenario["prompt"],
                "output": action.content,
                "action_type": action.action_type,
                "model_id": action.model_id,
                "prompt_hash": action.prompt_hash,
                "persona_sha256": action.persona_sha256,
                "style_features": style_features(action.content),
            })

    count = write_jsonl(args.output, rows)
    summary = {
        "library": args.library,
        "library_records": len(personas),
        "example_agents": len(selected),
        "turns_per_agent": len(SCENARIOS),
        "actions_written": count,
        "distinct_prompt_hashes": len(prompts),
        "distinct_system_prompts": len(system_hashes),
        "all_system_prompts_distinct": len(system_hashes) == len(selected),
        "persona_unchanged": all(runtime.assert_persona_unchanged(p.agent_id) for p in selected),
        "logged_actions": len(runtime.get_actions()),
        "llm_backend": llm_backend,
        "output": args.output,
        "note": ("Offline deterministic mock backend. Mechanism demonstration, NOT an anthropomorphism claim."
                 if llm_backend == "mock" else
                 "LLM backend: " + llm_backend + ". Outputs are model-dependent, NOT an anthropomorphism claim."),
    }
    Path(args.output).with_suffix(".summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    runtime.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
