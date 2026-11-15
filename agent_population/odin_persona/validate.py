"""Step 5: validation V1-V9 (PERSONA_SCHEMA.md section 9).

Hard gates: V1-V7, V9. V8 (population diversity) is advisory because its
threshold is only a suggested value until locked in the experiment spec.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable

from .dedup import DEFAULT_SIMILARITY_THRESHOLD, jaccard, persona_signature
from .rules import DERIVATION_RULES, age_bucket, derive_agent_id
from .schema import (
    FORBIDDEN_FIELD_TOKENS,
    OBSERVED_ONLY_FIELDS,
    PersonaRecord,
    content_leaf_paths,
    field_coverage,
    get_by_path,
)

CHECK_CODES = ("V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9")
HARD_GATES = ("V1", "V2", "V3", "V4", "V5", "V6", "V7", "V9")


@dataclass
class CheckResult:
    code: str
    passed: bool
    failures: int = 0
    messages: list[str] = field(default_factory=list)
    note: str | None = None


@dataclass
class ValidationReport:
    passed: bool
    record_count: int
    checks: list[CheckResult]
    stats: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "record_count": self.record_count,
            "checks": [asdict(c) for c in self.checks],
            "stats": self.stats,
        }


def _all_keys(obj: Any) -> Iterable[str]:
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield str(key)
            yield from _all_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from _all_keys(item)


def validate_persona(persona: PersonaRecord) -> dict[str, list[str]]:
    """Return per-check error messages for one record."""
    errors: dict[str, list[str]] = {code: [] for code in CHECK_CODES}
    data = persona.model_dump(mode="json")
    origins: dict[str, dict[str, Any]] = data["provenance"]["field_provenance"]
    paths = content_leaf_paths(data)
    aid = data["agent_id"]

    # V1 traceability completeness
    missing = sorted(set(paths) - set(origins))
    extra = sorted(set(origins) - set(paths) - {"agent_id"})
    if missing:
        errors["V1"].append(f"{aid}: missing field_provenance for {missing}")
    if extra:
        errors["V1"].append(f"{aid}: unknown provenance paths {extra}")
    for path in paths:
        value = get_by_path(data, path)
        origin = origins.get(path, {}).get("origin")
        if value is None and origin not in (None, "unavailable"):
            errors["V1"].append(f"{aid}: {path} is null but origin={origin}")
        if value is not None and origin == "unavailable":
            errors["V1"].append(f"{aid}: {path} has a value but origin=unavailable")
        if value is not None and origin is None:
            errors["V1"].append(f"{aid}: {path} has a value but no origin")

    # V2 observed-only fields must never be generated/assumed
    for path in OBSERVED_ONLY_FIELDS:
        origin = origins.get(path, {}).get("origin")
        if origin in ("generated", "assumed"):
            errors["V2"].append(f"{aid}: {path} must not be {origin}")

    # V3 evidence completeness
    for path, entry in origins.items():
        origin = entry.get("origin")
        if origin == "observed":
            if not all(entry.get(k) for k in ("source_dataset", "source_record_id", "source_field")):
                errors["V3"].append(f"{aid}: {path} observed evidence incomplete")
        elif origin == "derived":
            if entry.get("derivation_rule") not in DERIVATION_RULES:
                errors["V3"].append(f"{aid}: {path} has unregistered derivation rule")
        elif origin == "generated":
            if not all(entry.get(k) for k in ("model_id", "prompt_id", "prompt_hash")):
                errors["V3"].append(f"{aid}: {path} generated evidence incomplete")
        elif origin == "assumed":
            if not entry.get("assumption_id"):
                errors["V3"].append(f"{aid}: {path} missing assumption_id")
        elif origin not in ("unavailable", None):
            errors["V3"].append(f"{aid}: {path} has unknown origin {origin}")

    # V4 single-source constraint
    prov = data["provenance"]
    if not prov.get("source_dataset") or not prov.get("source_record_id") or not prov.get("source_version"):
        errors["V4"].append(f"{aid}: incomplete primary source identity")

    # V5 internal consistency
    age = data["identity"].get("age")
    group = data["identity"].get("age_group")
    if age is not None and group != age_bucket(int(age)):
        errors["V5"].append(f"{aid}: age_group {group} inconsistent with age {age}")
    big_five = data["personality"].get("big_five")
    if big_five:
        allowed = {0, 20, 40, 60, 80, 100}
        for key in ("openness", "conscientiousness", "extraversion", "agreeableness", "neuroticism"):
            if big_five.get(key) not in allowed:
                errors["V5"].append(f"{aid}: big_five.{key}={big_five.get(key)} outside allowed grid")
        if big_five.get("semantics") != "generation_conditioning_anchor":
            errors["V5"].append(f"{aid}: BigFive semantics guard missing")
    profiles = data["personality"].get("context_profiles")
    if profiles is not None and len(profiles) != 13:
        errors["V5"].append(f"{aid}: context_profiles has {len(profiles)} blocks, expected 13")

    # V6 license compliance
    if not prov.get("source_license") or not prov.get("attribution"):
        errors["V6"].append(f"{aid}: source_license / attribution missing")

    # V7 boundary: no opinion / network / governance fields
    for key in _all_keys(data):
        low = key.lower()
        for token in FORBIDDEN_FIELD_TOKENS:
            if token in low:
                errors["V7"].append(f"{aid}: forbidden field token '{token}' in key '{key}'")
                break

    # V9 rebuildability
    expected_id = derive_agent_id(
        prov.get("source_dataset", ""),
        prov.get("source_version", ""),
        prov.get("source_record_id", ""),
    )
    if expected_id != data["agent_id"]:
        errors["V9"].append(f"{aid}: agent_id not rebuildable from id_v1")
    for path, entry in origins.items():
        if entry.get("origin") == "derived" and entry.get("derivation_rule") == "age_bucket_v1":
            if get_by_path(data, path) != age_bucket(age):
                errors["V9"].append(f"{aid}: {path} not reproducible")

    return errors


def validate_library(
    personas: list[PersonaRecord],
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
) -> ValidationReport:
    aggregated: dict[str, list[str]] = {code: [] for code in CHECK_CODES}
    for persona in personas:
        for code, messages in validate_persona(persona).items():
            aggregated[code].extend(messages)

    # V8 population diversity (advisory)
    ids = [p.agent_id for p in personas]
    duplicates = len(ids) - len(set(ids))
    if duplicates:
        aggregated["V8"].append(f"{duplicates} duplicate agent_id values")
    signatures = [persona_signature(p) for p in personas]
    high_pairs = 0
    max_sim = 0.0
    for i in range(len(signatures)):
        for j in range(i + 1, len(signatures)):
            sim = jaccard(signatures[i], signatures[j])
            max_sim = max(max_sim, sim)
            if sim >= similarity_threshold:
                high_pairs += 1

    checks: list[CheckResult] = []
    for code in CHECK_CODES:
        messages = aggregated[code]
        advisory = code not in HARD_GATES
        checks.append(CheckResult(
            code=code,
            passed=True if advisory else not messages,
            failures=len(messages),
            messages=messages[:20],
            note=(
                "Advisory only: diversity threshold is a suggested value and must be "
                "locked in the spec before use as an acceptance line."
                if advisory else None
            ),
        ))

    passed = all(c.passed for c in checks if c.code in HARD_GATES)
    coverages = [field_coverage(p) for p in personas]
    stats = {
        "record_count": len(personas),
        "hard_gates": list(HARD_GATES),
        "advisory_gates": ["V8"],
        "high_similarity_pairs": high_pairs,
        "max_pair_similarity": round(max_sim, 4),
        "similarity_threshold": similarity_threshold,
        "mean_field_coverage": round(sum(coverages) / len(coverages), 4) if coverages else 0.0,
        "source_datasets": sorted({p.provenance.source_dataset for p in personas}),
        "source_verified_records": sum(1 for p in personas if p.provenance.confidence.source_verified),
        "generated_field_count": sum(
            1 for p in personas
            for entry in p.provenance.field_provenance.values()
            if entry.origin.value == "generated"
        ),
    }
    return ValidationReport(passed=passed, record_count=len(personas), checks=checks, stats=stats)


__all__ = ["CHECK_CODES", "HARD_GATES", "CheckResult", "ValidationReport",
           "validate_persona", "validate_library"]
