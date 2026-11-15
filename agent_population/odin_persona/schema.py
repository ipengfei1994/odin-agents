"""ODIN unified Persona schema (odin.persona.v1).

Implements agent_population/PERSONA_SCHEMA.md. Three-layer separation:
this module defines Layer 1 (immutable PersonaRecord) only. Memory, runtime
state and rendered prompts live in ``runtime/`` and are deliberately absent.

Design rule: every non-null leaf field must have a FieldOrigin entry. See
``validate.py`` V1-V3. ``extra="forbid"`` makes the boundary technical rather
than conventional.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Iterator, Literal

from pydantic import BaseModel, ConfigDict

SCHEMA_VERSION = "odin.persona.v1"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Origin(str, Enum):
    OBSERVED = "observed"
    DERIVED = "derived"
    GENERATED = "generated"
    ASSUMED = "assumed"
    UNAVAILABLE = "unavailable"


class FieldOrigin(StrictModel):
    origin: Origin
    source_dataset: str | None = None
    source_record_id: str | None = None
    source_field: str | None = None
    derivation_rule: str | None = None
    inputs: list[str] = []
    model_id: str | None = None
    prompt_id: str | None = None
    prompt_hash: str | None = None
    assumption_id: str | None = None
    note: str | None = None


class BigFive(StrictModel):
    openness: int
    conscientiousness: int
    extraversion: int
    agreeableness: int
    neuroticism: int
    # Constant guard: these are generation conditioning anchors, NOT measurements.
    semantics: Literal["generation_conditioning_anchor"] = "generation_conditioning_anchor"


class Identity(StrictModel):
    name: str | None = None
    username: str | None = None
    age: int | None = None
    age_group: str | None = None
    occupation: str | None = None
    education: str | None = None
    background: str | None = None
    life_experience: str | None = None
    locale: str | None = None


class Personality(StrictModel):
    personality_traits: list[str] | None = None
    big_five: BigFive | None = None
    mbti: str | None = None
    cognitive_style: str | None = None
    emotional_tendency: str | None = None
    decision_style: str | None = None
    context_profiles: dict[str, str] | None = None


class ValuesInterests(StrictModel):
    values: list[str] | None = None
    interests: list[str] | None = None
    beliefs: list[str] | None = None
    preferences: list[str] | None = None


class SocialProfile(StrictModel):
    expression_style: str | None = None
    communication_style: str | None = None
    interaction_style: str | None = None
    social_participation_tendency: float | None = None


class TransformationStep(StrictModel):
    step: str
    inputs: list[str] = []
    output: str | None = None
    reversible: bool = True
    detail: str | None = None


class Confidence(StrictModel):
    source_verified: bool = False
    field_coverage: float = 0.0
    notes: str | None = None


class Provenance(StrictModel):
    source_dataset: str
    source_version: str
    source_record_id: str
    source_license: str
    attribution: str
    generation_method: str
    generator_model: str | None = None
    transformation_history: list[TransformationStep] = []
    field_provenance: dict[str, FieldOrigin] = {}
    confidence: Confidence = Confidence()


class PersonaRecord(StrictModel):
    schema_version: Literal["odin.persona.v1"] = SCHEMA_VERSION
    agent_id: str
    identity: Identity
    personality: Personality
    values_interests: ValuesInterests
    social_profile: SocialProfile
    provenance: Provenance


# --- Boundary constants (PERSONA_SCHEMA.md sections 8.1 - 8.3) -------------

OBSERVED_ONLY_FIELDS: frozenset[str] = frozenset(
    {
        "identity.name",
        "identity.username",
        "identity.age",
        "personality.personality_traits",
        "social_profile.expression_style",
    }
)

RUNTIME_FORBIDDEN_FIELDS: frozenset[str] = frozenset(
    {
        "identity.background",
        "values_interests.values",
        "values_interests.beliefs",
        "values_interests.interests",
        "values_interests.preferences",
        "social_profile.social_participation_tendency",
    }
)

FORBIDDEN_FIELD_TOKENS: tuple[str, ...] = (
    "opinion",
    "stance",
    "edge",
    "adjacency",
    "follow_graph",
    "exposure",
    "impression",
    "governance_action",
    "intervention",
    "polarization",
)

CONTENT_ROOTS: tuple[str, ...] = (
    "identity",
    "personality",
    "values_interests",
    "social_profile",
)


def iter_leaf_paths(obj: dict[str, Any], prefix: str = "") -> Iterator[str]:
    """Yield dot-separated leaf paths. Lists are treated as single leaves."""
    for key, value in obj.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            yield from iter_leaf_paths(value, path)
        else:
            yield path


def get_by_path(obj: dict[str, Any], path: str) -> Any:
    cur: Any = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def content_leaf_paths(persona: PersonaRecord | dict[str, Any]) -> list[str]:
    """All leaf paths in A-D modules (provenance metadata is not covered by V1)."""
    data = persona if isinstance(persona, dict) else persona.model_dump(mode="json")
    out: list[str] = []
    for root in CONTENT_ROOTS:
        value = data.get(root)
        if isinstance(value, dict):
            out.extend(iter_leaf_paths(value, root))
    return sorted(out)


def field_coverage(persona: PersonaRecord | dict[str, Any]) -> float:
    """Fraction of content leaf fields that are not null."""
    data = persona if isinstance(persona, dict) else persona.model_dump(mode="json")
    paths = content_leaf_paths(data)
    if not paths:
        return 0.0
    filled = sum(1 for p in paths if get_by_path(data, p) is not None)
    return round(filled / len(paths), 4)


__all__ = [
    "SCHEMA_VERSION",
    "Origin",
    "FieldOrigin",
    "BigFive",
    "Identity",
    "Personality",
    "ValuesInterests",
    "SocialProfile",
    "TransformationStep",
    "Confidence",
    "Provenance",
    "PersonaRecord",
    "OBSERVED_ONLY_FIELDS",
    "RUNTIME_FORBIDDEN_FIELDS",
    "FORBIDDEN_FIELD_TOKENS",
    "content_leaf_paths",
    "field_coverage",
    "get_by_path",
    "iter_leaf_paths",
]
