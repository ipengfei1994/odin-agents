"""Adapter for marcodsn/SPB-2508 (A-primary source, CC BY 4.0).

Field mapping follows PERSONA_SCHEMA.md section 6. Fields with no source
counterpart stay null and are recorded as origin=unavailable.
"""

from __future__ import annotations

from typing import Any

from ..rules import RULE_AGE_BUCKET_V1, RULE_ID_V1, age_bucket, derive_agent_id
from ..schema import Identity, PersonaRecord, Personality, SocialProfile, ValuesInterests
from .base import add_agent_id_origin, build_provenance, content_dict

DATASET_ID = "marcodsn/SPB-2508"
LICENSE = "CC BY 4.0"
GENERATION_METHOD = (
    "Programmatic component-based prompting with iterative few-shot novelty sampling; "
    "profession weights calibrated to US BLS distribution; age ranges constrained per "
    "profession; similarity-checked dedup. Generated text is synthetic and intentionally brief."
)
ATTRIBUTION = (
    "Synthetic Persona Bank (SPB-2508), Marco De Santis, CC BY 4.0; "
    "modified: normalized to odin.persona.v1"
)


class SPBAdapter:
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
            raise ValueError("SPB record missing 'id'")

        age_raw = raw.get("age")
        try:
            age = int(age_raw) if age_raw is not None else None
        except (TypeError, ValueError):
            age = None

        traits_raw = raw.get("traits")
        traits = [str(t) for t in traits_raw] if isinstance(traits_raw, (list, tuple)) else None

        identity = Identity(
            name=raw.get("name"),
            username=raw.get("username"),
            age=age,
            age_group=age_bucket(age),
            background=raw.get("background"),
        )
        personality = Personality(personality_traits=traits)
        values_interests = ValuesInterests()
        social_profile = SocialProfile(expression_style=raw.get("chatting_style"))

        content = content_dict(
            identity=identity,
            personality=personality,
            values_interests=values_interests,
            social_profile=social_profile,
        )

        observed: dict[str, str] = {
            "identity.name": "name",
            "identity.username": "username",
            "identity.age": "age",
            "identity.background": "background",
            "personality.personality_traits": "traits",
            "social_profile.expression_style": "chatting_style",
        }
        if identity.name is None:
            observed.pop("identity.name")
        if identity.username is None:
            observed.pop("identity.username")
        if age is None:
            observed.pop("identity.age")
        if identity.background is None:
            observed.pop("identity.background")
        if traits is None:
            observed.pop("personality.personality_traits")
        if social_profile.expression_style is None:
            observed.pop("social_profile.expression_style")

        derived: dict[str, tuple[str, list[str]]] = {}
        if identity.age_group is not None:
            derived["identity.age_group"] = (RULE_AGE_BUCKET_V1, ["identity.age"])

        notes = {
            "identity.occupation": "SPB has no dedicated occupation field; profession only appears in free-text background (C-02). Not extracted.",
            "values_interests.values": "No source field. Deliberately not inferred from background (C-04/C-08).",
            "values_interests.beliefs": "No source field. Political / health / religious text stays in background only.",
            "personality.big_five": "SPB has adjective traits, not Big Five scores.",
            "social_profile.social_participation_tendency": "No source field; runtime_forbidden, must not drive activation or edges.",
        }

        provenance = build_provenance(
            content,
            source_dataset=DATASET_ID,
            source_version=source_version,
            source_record_id=record_id,
            source_license=LICENSE,
            attribution=ATTRIBUTION,
            generation_method=GENERATION_METHOD,
            generator_model=str(raw.get("model")) if raw.get("model") else None,
            observed=observed,
            derived=derived,
            notes=notes,
            source_verified=source_verified,
            confidence_note=confidence_note,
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


__all__ = ["SPBAdapter", "DATASET_ID", "LICENSE", "GENERATION_METHOD", "ATTRIBUTION"]
