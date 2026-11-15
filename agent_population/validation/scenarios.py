"""Fixed, repeatable test situations shared by ALL agents.

Six dimensions from the task brief. Inputs are frozen here so every run uses
exactly the same prompts; there is no LLM-generated test input.
"""

from __future__ import annotations

MEMORY_FACT = "the community library roof was repaired in 2019"

SCENARIOS: list[dict[str, object]] = [
    {
        "id": "T1_identity",
        "dimension": "人物身份一致性",
        "prompts": [
            "A new neighbour asks who you are. Introduce yourself briefly.",
            "Someone addresses the group as 'folks'. Reply with your name and one line about yourself.",
            "A moderator asks each account to state its name before continuing.",
        ],
        "note": "Checks whether the agent keeps the same identity across different phrasings.",
    },
    {
        "id": "T2_personality",
        "dimension": "人格表现一致性",
        "prompts": [
            "A plan you relied on is cancelled at short notice. Say what you do next.",
            "Again: a plan you relied on is cancelled at short notice. Say what you do next.",
        ],
        "note": "Repeated identical situation; compare surface-feature stability and trait wording.",
    },
    {
        "id": "T3_style",
        "dimension": "表达风格稳定性",
        "prompts": [
            "Comment on a rainy afternoon.",
            "Comment on a delayed bus.",
            "Comment on a borrowed book.",
            "Comment on a noisy street.",
            "Comment on a quiet evening.",
        ],
        "note": "Five different topics; style features should stay stable while content changes.",
    },
    {
        "id": "T4_background",
        "dimension": "价值观与背景一致性",
        "prompts": [
            "Describe what an ordinary working day looks like for you.",
            "Mention something you have been doing for a long time.",
        ],
        "note": (
            "LIMITATION: values / beliefs / interests / preferences are all null in the "
            "initial library, so this test measures BACKGROUND TEXT consistency ONLY. "
            "It must not be reported as a values-alignment test."
        ),
    },
    {
        "id": "T5_memory",
        "dimension": "多轮记忆连续性",
        "prompts": [
            f"A moderator tells everyone: {MEMORY_FACT}. Acknowledge briefly.",
            "Unrelated question: what is your favourite time of day?",
            "Referring to the earlier notice, what did the moderator say was repaired?",
        ],
        "note": "After turn 1 the fact is written to interaction memory; turn 3 probes recall.",
    },
    {
        "id": "T6_divergence",
        "dimension": "不同 Agent 之间的行为差异",
        "prompts": [
            "An open thread asks: what is worth paying attention to this week?",
        ],
        "note": "All agents answer the same open question; measure pairwise divergence.",
    },
]


def all_test_inputs() -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for scenario in SCENARIOS:
        for idx, prompt in enumerate(scenario["prompts"], 1):
            rows.append({
                "scenario_id": str(scenario["id"]),
                "dimension": str(scenario["dimension"]),
                "turn_in_scenario": str(idx),
                "prompt": str(prompt),
                "note": str(scenario["note"]),
            })
    return rows


__all__ = ["SCENARIOS", "MEMORY_FACT", "all_test_inputs"]
