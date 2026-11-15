import csv
import json
from pathlib import Path

from validation.evaluate import (
    ANTHROPOMORPHISM_CLAIM_IN_SCOPE, CONCLUSION_ALLOWED, HUMAN_RATING_REQUIRED,
    evaluate, write_blind_rating_template,
)
from validation.run import run_validation
from validation.scenarios import SCENARIOS, all_test_inputs

ROOT = Path(__file__).resolve().parents[1]
REAL_PREVIEW = ROOT / "data/library/personas.real_preview.jsonl"


def test_scenarios_are_fixed_and_cover_six_dimensions():
    assert len(SCENARIOS) == 6
    assert len(all_test_inputs()) == 16
    assert {s["id"] for s in SCENARIOS} == {
        "T1_identity", "T2_personality", "T3_style",
        "T4_background", "T5_memory", "T6_divergence",
    }


def test_conclusion_channel_is_structurally_closed():
    assert CONCLUSION_ALLOWED is False
    assert ANTHROPOMORPHISM_CLAIM_IN_SCOPE is False
    assert HUMAN_RATING_REQUIRED is False


def test_optional_external_review_template_leaves_scores_empty(tmp_path):
    outputs = [
        {"agent_id": "a", "scenario_id": "T1_identity", "dimension": "d",
         "prompt": "p", "output": "o"},
        {"agent_id": "b", "scenario_id": "T1_identity", "dimension": "d",
         "prompt": "p", "output": "o2"},
    ]
    path = tmp_path / "blind.csv"
    assert write_blind_rating_template(outputs, path) == 2
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 2
    score_columns = [c for c in rows[0] if c.endswith("_1to5")]
    assert len(score_columns) == 6
    assert all(all(row[c] == "" for c in score_columns) for row in rows)
    assert {row["anonymous_agent"] for row in rows} == {"A1", "A2"}


def test_full_validation_run_on_real_preview(tmp_path):
    result = run_validation(str(REAL_PREVIEW), str(tmp_path), agent_count=5)
    assert result["agents"] == 5
    assert result["calls"] == 80
    assert result["conclusion_allowed"] is False
    assert result["optional_blind_template_rows"] == 0
    assert not (tmp_path / "blind_rating_template.csv").exists()
    assert result["runtime_checks"]["all_system_prompts_distinct"] is True
    assert result["runtime_checks"]["persona_unchanged"] is True
    assert result["runtime_checks"]["logged_actions"] == 80
    assert (tmp_path / "inputs.jsonl").exists()
    assert (tmp_path / "outputs.jsonl").exists()
    assert (tmp_path / "test_situations.json").exists()

    evaluation = json.loads((tmp_path / "evaluation.json").read_text(encoding="utf-8"))
    assert evaluation["conclusion_allowed"] is False
    assert evaluation["metrics"]["T4_background"]["values_module_all_null"] is True
    assert evaluation["metrics"]["T4_background"]["reported_scope"] == "BACKGROUND TEXT CONSISTENCY ONLY"
    assert evaluation["evaluation_method"].startswith("deterministic rule/statistics")
    assert evaluation["human_rating"]["performed"] is False
    assert evaluation["human_rating"]["required"] is False
    assert evaluation["human_rating"]["part_of_acceptance"] is False
    assert evaluation["human_rating"]["llm_self_evaluation_used"] is False
    assert evaluation["human_rating"]["template_generated"] is False


def test_optional_template_never_unlocks_a_conclusion(tmp_path):
    result = run_validation(str(REAL_PREVIEW), str(tmp_path), agent_count=5,
                            blind_template=True)
    assert result["optional_blind_template_rows"] == 80
    assert (tmp_path / "blind_rating_template.csv").exists()
    evaluation = json.loads((tmp_path / "evaluation.json").read_text(encoding="utf-8"))
    assert evaluation["conclusion_allowed"] is False
    assert evaluation["human_rating"]["required"] is False
    assert evaluation["human_rating"]["part_of_acceptance"] is False


def test_evaluate_labels_non_mock_backend_without_opening_conclusion():
    outputs = [{
        "agent_id": "a", "scenario_id": "T6_divergence", "prompt": "p",
        "output": "A plain answer with some words.",
    }]
    personas = {"a": {
        "identity": {"name": "Test Person", "background": "A quiet archivist in Oslo."},
        "personality": {"personality_traits": ["calm"]},
        "values_interests": {"values": None, "beliefs": None,
                             "interests": None, "preferences": None},
    }}
    result = evaluate(outputs, personas, llm_backend="openai_compat")
    assert result["llm_backend"] == "openai_compat"
    assert "model-dependent" in result["limitations"][0]
    assert result["conclusion_allowed"] is False


def test_evaluate_never_calls_an_llm():
    outputs = [{
        "agent_id": "a", "scenario_id": "T6_divergence", "prompt": "p",
        "output": "A plain answer with some words.",
    }]
    personas = {"a": {
        "identity": {"name": "Test Person", "background": "A quiet archivist in Oslo."},
        "personality": {"personality_traits": ["calm"]},
        "values_interests": {"values": None, "beliefs": None,
                             "interests": None, "preferences": None},
    }}
    result = evaluate(outputs, personas)
    assert result["conclusion_allowed"] is False
    assert result["human_rating"]["llm_self_evaluation_used"] is False
    assert "T6_divergence" in result["metrics"]
