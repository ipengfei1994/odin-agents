"""Step 4: optional LLM enrichment.

Default is NullEnricher -- the initial library contains ZERO generated fields.
LLMEnricher is opt-in and only touches an explicit whitelist; every generated
value gets a full generated-origin evidence chain and a transformation step.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .io import sha256_text
from .schema import (
    OBSERVED_ONLY_FIELDS,
    FieldOrigin,
    Origin,
    PersonaRecord,
    TransformationStep,
    get_by_path,
)

PROMPT_ID = "odin.enrich.v1"

ALLOWED_ENRICHMENT_FIELDS: tuple[str, ...] = (
    "identity.education",
    "social_profile.communication_style",
    "social_profile.interaction_style",
)

assert not (set(ALLOWED_ENRICHMENT_FIELDS) & set(OBSERVED_ONLY_FIELDS))


@runtime_checkable
class Enricher(Protocol):
    name: str

    def enrich(self, persona: PersonaRecord, llm: Any | None = None) -> tuple[PersonaRecord, list[TransformationStep]]: ...


class NullEnricher:
    """No-op. Guarantees the exported library has no `generated` fields."""

    name = "null"

    def enrich(self, persona: PersonaRecord, llm: Any | None = None) -> tuple[PersonaRecord, list[TransformationStep]]:
        return persona, []


def _set_path(data: dict[str, Any], path: str, value: Any) -> None:
    cur = data
    parts = path.split(".")
    for part in parts[:-1]:
        cur = cur[part]
    cur[parts[-1]] = value


class LLMEnricher:
    """Opt-in enrichment; never writes identity/observed facts."""

    name = "llm"

    def __init__(self, fields: tuple[str, ...] = ALLOWED_ENRICHMENT_FIELDS) -> None:
        unknown = set(fields) - set(ALLOWED_ENRICHMENT_FIELDS)
        if unknown:
            raise ValueError(f"Fields not allowed for LLM enrichment: {sorted(unknown)}")
        self.fields = fields

    def enrich(self, persona: PersonaRecord, llm: Any | None = None) -> tuple[PersonaRecord, list[TransformationStep]]:
        if llm is None:
            raise ValueError("LLMEnricher requires an LLM adapter")
        data = persona.model_dump(mode="json")
        steps: list[TransformationStep] = []
        model_id = str(getattr(llm, "model_id", "unknown"))

        for path in self.fields:
            if get_by_path(data, path) is not None:
                continue
            origin = data["provenance"]["field_provenance"].get(path, {})
            if origin.get("origin") not in (None, "unavailable"):
                continue
            prompt = (
                f"{PROMPT_ID}|field={path}|"
                f"background={data['identity'].get('background') or ''}|"
                f"traits={data['personality'].get('personality_traits') or []}|"
                f"style={data['social_profile'].get('expression_style') or ''}"
            )
            prompt_hash = sha256_text(prompt)
            messages = [
                {"role": "system", "content": "You complete one optional profile field. Output only the field text, no explanation."},
                {"role": "user", "content": prompt},
            ]
            text = str(llm.generate(messages)).strip()
            if not text:
                continue
            _set_path(data, path, text)
            data["provenance"]["field_provenance"][path] = FieldOrigin(
                origin=Origin.GENERATED,
                inputs=["identity.background", "personality.personality_traits", "social_profile.expression_style"],
                model_id=model_id,
                prompt_id=PROMPT_ID,
                prompt_hash=prompt_hash,
                note="LLM-generated supplement; NOT a dataset fact.",
            ).model_dump(mode="json")
            steps.append(TransformationStep(
                step="llm_enrichment",
                inputs=["identity.background", "personality.personality_traits", "social_profile.expression_style"],
                output=path,
                reversible=False,
                detail=f"model_id={model_id}; prompt_hash={prompt_hash}",
            ))

        if steps:
            data["provenance"]["transformation_history"] = list(
                data["provenance"].get("transformation_history") or []
            ) + [s.model_dump(mode="json") for s in steps]
        return PersonaRecord(**data), steps


__all__ = ["PROMPT_ID", "ALLOWED_ENRICHMENT_FIELDS", "Enricher",
           "NullEnricher", "LLMEnricher"]
