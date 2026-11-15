from pathlib import Path

import pytest
from pydantic import ValidationError

from odin_persona.io import read_records
from odin_persona.rules import derive_agent_id
from odin_persona.schema import (
    BigFive,
    Origin,
    PersonaRecord,
    content_leaf_paths,
    field_coverage,
)
from odin_persona.validate import validate_library

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "data/library/personas.jsonl"


def load_library() -> list[PersonaRecord]:
    return [PersonaRecord(**row) for row in read_records(LIBRARY, fmt="jsonl")]


def test_library_passes_all_hard_gates():
    report = validate_library(load_library())
    assert report.passed
    assert report.record_count == 150
    assert all(c.failures == 0 for c in report.checks if c.code != "V8")
    assert report.stats["generated_field_count"] == 0
    assert report.stats["high_similarity_pairs"] == 0


def test_real_preview_is_from_real_dataset():
    rows = list(read_records(ROOT / "data/library/personas.real_preview.jsonl", fmt="jsonl"))
    assert len(rows) == 25
    assert all(r["provenance"]["source_dataset"] == "marcodsn/SPB-2508" for r in rows)
    assert all(r["provenance"]["confidence"]["source_verified"] is False for r in rows)


def test_demo_library_is_explicitly_labelled():
    rows = list(read_records(LIBRARY, fmt="jsonl"))
    assert all(r["provenance"]["source_dataset"].startswith("INTERNAL_TECHNICAL_DEMO") for r in rows)
    assert all(r["provenance"]["confidence"]["source_verified"] is False for r in rows)
    assert all("NOT derived from any external dataset" in r["provenance"]["generation_method"] for r in rows)


def test_extra_forbid_blocks_opinion_fields():
    data = load_library()[0].model_dump(mode="json")
    data["opinion_vector"] = [0.1, 0.9]
    with pytest.raises(ValidationError):
        PersonaRecord(**data)


def test_persona_record_is_frozen():
    persona = load_library()[0]
    with pytest.raises(ValidationError):
        persona.identity.name = "changed"  # type: ignore[misc]


def test_agent_id_rebuildable():
    for persona in load_library()[:10]:
        expected = derive_agent_id(
            persona.provenance.source_dataset,
            persona.provenance.source_version,
            persona.provenance.source_record_id,
        )
        assert persona.agent_id == expected


def test_v1_rejects_missing_origin():
    data = load_library()[0].model_dump(mode="json")
    data["provenance"]["field_provenance"].pop("identity.name")
    records = [load_library()[1], PersonaRecord(**data)]
    report = validate_library(records)
    assert not report.passed
    assert next(c for c in report.checks if c.code == "V1").failures >= 1


def test_v2_rejects_generated_observed_only_field():
    data = load_library()[0].model_dump(mode="json")
    data["provenance"]["field_provenance"]["identity.name"] = {
        "origin": "generated",
        "model_id": "x", "prompt_id": "y", "prompt_hash": "z",
    }
    report = validate_library([PersonaRecord(**data)])
    assert not report.passed
    assert next(c for c in report.checks if c.code == "V2").failures == 1


def test_v7_rejects_forbidden_boundary_keys():
    data = load_library()[0].model_dump(mode="json")
    data["provenance"]["field_provenance"]["personality.personality_traits"]["note"] = "x"
    # Boundary tokens are checked against keys, not values; extra=forbid already
    # blocks new fields. Verify the check itself flags a nested forbidden key.
    from odin_persona.validate import validate_persona
    data["provenance"]["field_provenance"]["identity.exposure_slot"] = {"origin": "unavailable"}
    errors = validate_persona(PersonaRecord(**data))
    assert errors["V7"]
    assert any("exposure" in m for m in errors["V7"])


def test_big_five_semantics_guard():
    bf = BigFive(openness=0, conscientiousness=20, extraversion=40,
                 agreeableness=60, neuroticism=80)
    assert bf.semantics == "generation_conditioning_anchor"
    with pytest.raises(ValidationError):
        BigFive(openness=0, conscientiousness=20, extraversion=40,
                agreeableness=60, neuroticism=80, semantics="measured")  # type: ignore[arg-type]


def test_field_coverage_between_zero_and_one():
    persona = load_library()[0]
    assert 0.0 < field_coverage(persona) < 0.5
    assert "values_interests.values" in content_leaf_paths(persona)


def test_origin_enum_values():
    assert {o.value for o in Origin} == {
        "observed", "derived", "generated", "assumed", "unavailable"
    }
