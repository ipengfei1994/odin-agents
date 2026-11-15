"""Adapter for zmengal0116/PsyAgent HF Release 1.0 (B-secondary source).

IMPORTANT: PsyAgent is kept as an INDEPENDENT agent group. Its records are
never field-merged with SPB records. Big Five scores are generation
conditioning anchors, not psychometric measurements.
"""

from __future__ import annotations

from typing import Any

from ..rules import (
    RULE_ID_V1,
    RULE_PSYAGENT_JOIN_V1,
    RULE_SCHEMA_CONSTANT_V1,
    derive_agent_id,
    join_psyagent_background,
)
from ..schema import BigFive, Identity, PersonaRecord, Personality, SocialProfile, ValuesInterests
from .base import add_agent_id_origin, build_provenance, content_dict

DATASET_ID = "zmengal0116/PsyAgent"
LICENSE = "CC BY 4.0"
GENERATION_METHOD = (
    "LLM-generated synthetic persona conditioned on a full 6-level Big Five grid "
    "(0/20/40/60/80/100), five seeds per combination. Scores are conditioning "
    "anchors, NOT psychometric measurements of any individual."
)
ATTRIBUTION = (
    "PsyAgent Synthetic Persona Dataset, Zibin Meng and Kani Chen, CC BY 4.0; "
    "modified: normalized to odin.persona.v1"
)
BIG5_KEYS = ("openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism")


class PsyAgentAdapter:
    dataset_id = DATASET_ID
    source_license = LICENSE
    generation_method = GENERATION_METHOD

    def normalize(
        self,
        raw: dict[str, Any],
        source_version: str,
        *,
        source_verified: bool = False,
        confidence_note: str | None = None,
    ) -> PersonaRecord:
        record_id = str(raw.get("id") or "").strip()
        if not record_id:
            raise ValueError("PsyAgent record missing 'id'")

        outputs = raw.get("outputs") or []
        background, profiles = join_psyagent_background(outputs)

        big_five = BigFive(
            openness=int(raw.get("openness", 0)),
            conscientiousness=int(raw.get("conscientiousness", 0)),
            extraversion=int(raw.get("extraversion", 0)),
            agreeableness=int(raw.get("agreeableness", 0)),
            neuroticism=int(raw.get("neuroticism", 0)),
        )

        # Design decision (more conservative than the schema draft): keep all
        # 13 blocks verbatim in context_profiles instead of duplicating one of
        # them into life_experience.
        identity = Identity(background=background or None)
        personality = Personality(big_five=big_five, context_profiles=profiles or None)
        values_interests = ValuesInterests()
        social_profile = SocialProfile()

        content = content_dict(
            identity=identity,
            personality=personality,
            values_interests=values_interests,
            social_profile=social_profile,
        )

        observed: dict[str, str] = {
            "personality.context_profiles": "outputs",
        }
        for key in BIG5_KEYS:
            observed[f"personality.big_five.{key}"] = key

        # 'semantics' is a schema guard constant, not a source field.
        derived: dict[str, tuple[str, list[str]]] = {
            "personality.big_five.semantics": (RULE_SCHEMA_CONSTANT_V1, []),
        }
        if identity.background is not None:
            derived["identity.background"] = (RULE_PSYAGENT_JOIN_V1, ["outputs"])

        notes = {
            "identity.name": "PsyAgent has no name field; deliberately not LLM-generated.",
            "identity.age": "PsyAgent has no age field; deliberately not LLM-generated.",
            "social_profile.expression_style": "No style field in source; deliberately not LLM-generated.",
            "values_interests.beliefs": "13 context blocks remain background text only; not converted to belief labels.",
        }

        provenance = build_provenance(
            content,
            source_dataset=DATASET_ID,
            source_version=source_version,
            source_record_id=record_id,
            source_license=LICENSE,
            attribution=ATTRIBUTION,
            generation_method=GENERATION_METHOD,
            generator_model=str(raw.get("generator_model")) if raw.get("generator_model") else None,
            observed=observed,
            derived=derived,
            notes=notes,
            source_verified=source_verified,
            confidence_note=confidence_note or "Big Five = conditioning anchor only (C-03)",
        )
        provenance = add_agent_id_origin(
            provenance,
            RULE_ID_V1,
            ["provenance.source_dataset", "provenance.source_version", "provenance.source_record_id"],
        )

        return PersonaRecord(
            agent_id=derive_agent_id(DATASET_ID, source_version, record_id),
            identity=identity,
            personality=personality,
            values_interests=values_interests,
            social_profile=social_profile,
            provenance=provenance,
        )


__all__ = ["PsyAgentAdapter", "DATASET_ID", "LICENSE", "GENERATION_METHOD", "ATTRIBUTION"]
