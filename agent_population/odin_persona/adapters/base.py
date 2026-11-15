"""Adapter contract and provenance construction.

The single most important helper here is ``build_provenance``: it refuses to
produce a record if any non-null content field lacks an explicit origin. This
is what prevents LLM-generated text from silently masquerading as dataset fact.
"""

from __future__ import annotations

from typing import Any, Iterable, Protocol, runtime_checkable

from ..rules import DERIVATION_RULES
from ..schema import (
    Confidence,
    FieldOrigin,
    Origin,
    Provenance,
    TransformationStep,
    content_leaf_paths,
    field_coverage,
    get_by_path,
)


@runtime_checkable
class DatasetAdapter(Protocol):
    dataset_id: str
    source_license: str
    generation_method: str

    def normalize(self, raw: dict[str, Any], source_version: str, **kwargs: Any) -> Any: ...


def build_provenance(
    content: dict[str, Any],
    *,
    source_dataset: str,
    source_version: str,
    source_record_id: str,
    source_license: str,
    attribution: str,
    generation_method: str,
    generator_model: str | None,
    observed: dict[str, str],
    derived: dict[str, tuple[str, list[str]]],
    notes: dict[str, str] | None = None,
    transformations: list[TransformationStep] | None = None,
    source_verified: bool = False,
    confidence_note: str | None = None,
) -> Provenance:
    """Create a fully populated Provenance with field-level origins.

    observed: leaf path -> source field name
    derived:  leaf path -> (registered rule id, input paths)
    Any non-null leaf not listed in either mapping raises ValueError.
    Remaining leaves get origin=unavailable and MUST be null.
    """
    notes = notes or {}
    paths = content_leaf_paths(content)
    path_set = set(paths)

    for path in list(observed) + list(derived):
        if path not in path_set:
            raise ValueError(f"Provenance maps unknown leaf path: {path}")

    origins: dict[str, FieldOrigin] = {}
    for path in paths:
        value = get_by_path(content, path)
        if path in observed:
            if value is None:
                raise ValueError(f"{path} marked observed but value is null")
            origins[path] = FieldOrigin(
                origin=Origin.OBSERVED,
                source_dataset=source_dataset,
                source_record_id=source_record_id,
                source_field=observed[path],
            )
        elif path in derived:
            rule_id, inputs = derived[path]
            if rule_id not in DERIVATION_RULES:
                raise ValueError(f"Unregistered derivation rule: {rule_id}")
            if value is None:
                raise ValueError(f"{path} marked derived but value is null")
            origins[path] = FieldOrigin(origin=Origin.DERIVED, derivation_rule=rule_id, inputs=inputs)
        else:
            if value is not None:
                raise ValueError(
                    f"{path} has a non-null value but no origin. "
                    "Refusing to export an untraceable field."
                )
            origins[path] = FieldOrigin(
                origin=Origin.UNAVAILABLE,
                note=notes.get(path, "No corresponding source field; deliberately left null"),
            )

    return Provenance(
        source_dataset=source_dataset,
        source_version=source_version,
        source_record_id=source_record_id,
        source_license=source_license,
        attribution=attribution,
        generation_method=generation_method,
        generator_model=generator_model,
        transformation_history=transformations or [],
        field_provenance=origins,
        confidence=Confidence(
            source_verified=source_verified,
            field_coverage=field_coverage(content),
            notes=confidence_note,
        ),
    )


def content_dict(*, identity: Any, personality: Any, values_interests: Any, social_profile: Any) -> dict[str, Any]:
    """Build the A-D content dict in model_dump(mode='json') form."""
    return {
        "identity": identity.model_dump(mode="json"),
        "personality": personality.model_dump(mode="json"),
        "values_interests": values_interests.model_dump(mode="json"),
        "social_profile": social_profile.model_dump(mode="json"),
    }


def add_agent_id_origin(provenance: Provenance, rule_id: str, inputs: list[str]) -> Provenance:
    """Attach the derived origin for agent_id (top-level, outside A-D modules)."""
    data = provenance.model_dump(mode="json")
    data["field_provenance"]["agent_id"] = {
        "origin": Origin.DERIVED.value,
        "derivation_rule": rule_id,
        "inputs": inputs,
    }
    return Provenance(**data)


def iter_batches(records: Iterable[Any], size: int) -> Iterable[list[Any]]:
    batch: list[Any] = []
    for record in records:
        batch.append(record)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


__all__ = ["DatasetAdapter", "build_provenance", "content_dict", "add_agent_id_origin", "iter_batches"]
