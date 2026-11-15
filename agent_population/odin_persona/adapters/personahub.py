"""Optional adapter for proj-persona/PersonaHub persona.jsonl (D-tier).

Default behaviour of the pipeline does NOT use this adapter: personas are
single free-text sentences, so most schema fields would have to be generated
by an LLM, and the CC BY-NC-SA-4.0 license propagates to derived works.
"""

from __future__ import annotations

from typing import Any

from ..io import sha256_text
from ..rules import RULE_ID_V1, derive_agent_id
from ..schema import Identity, PersonaRecord, Personality, SocialProfile, ValuesInterests
from .base import add_agent_id_origin, build_provenance, content_dict

DATASET_ID = "proj-persona/PersonaHub"
LICENSE = "CC BY-NC-SA-4.0"
GENERATION_METHOD = (
    "Single-sentence personas automatically curated from web data; released data "
    "generated with GPT-4 / Llama-3 / Qwen. Official disclaimer: research purposes "
    "only, AS-IS, subject to generator model terms."
)
ATTRIBUTION = (
    "PersonaHub (Tencent AI Lab), CC BY-NC-SA-4.0; modified: normalized to "
    "odin.persona.v1. ShareAlike propagates to derived persona libraries."
)
WARNING = (
    "NC-SA license propagation + single-sentence persona requires LLM expansion "
    "for most fields. Excluded from the initial library by default (decision D3)."
)


class PersonaHubAdapter:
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
        text = raw.get("persona") or raw.get("text") or raw.get("input")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("PersonaHub record has no persona text")
        text = text.strip()
        record_id = sha256_text(text)[:32]

        identity = Identity(background=text)
        personality = Personality()
        values_interests = ValuesInterests()
        social_profile = SocialProfile()
        content = content_dict(
            identity=identity,
            personality=personality,
            values_interests=values_interests,
            social_profile=social_profile,
        )

        provenance = build_provenance(
            content,
            source_dataset=DATASET_ID,
            source_version=source_version,
            source_record_id=record_id,
            source_license=LICENSE,
            attribution=ATTRIBUTION,
            generation_method=GENERATION_METHOD,
            generator_model=None,
            observed={"identity.background": "persona"},
            derived={},
            notes={
                "identity.name": "Single-sentence persona has no name; not LLM-generated.",
                "identity.background": "Stored verbatim as a persona description, NOT a structured background.",
                "values_interests.beliefs": "Political / health / religious content in the sentence stays background text only.",
            },
            source_verified=source_verified,
            confidence_note=confidence_note or WARNING,
        )
        provenance = add_agent_id_origin(
            provenance, RULE_ID_V1,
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


__all__ = ["PersonaHubAdapter", "DATASET_ID", "LICENSE", "WARNING"]
