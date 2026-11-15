"""Registered deterministic derivation rules (PERSONA_SCHEMA.md section 7).

Every `derived` FieldOrigin must reference one of these rule IDs. Rules are
pure functions so V9 (byte-identical rebuild) can be checked deterministically.
"""

from __future__ import annotations

import hashlib
from typing import Any

RULE_ID_V1 = "id_v1"
RULE_AGE_BUCKET_V1 = "age_bucket_v1"
RULE_PSYAGENT_JOIN_V1 = "psyagent_background_join_v1"
RULE_OCCUPATION_EXTRACT_V1 = "occupation_extract_v1"  # registered, not enabled
RULE_SCHEMA_CONSTANT_V1 = "schema_constant_v1"

AGE_BUCKETS: tuple[tuple[int, int, str], ...] = (
    (18, 24, "18-24"),
    (25, 34, "25-34"),
    (35, 44, "35-44"),
    (45, 54, "45-54"),
    (55, 64, "55-64"),
    (65, 120, "65+"),
)

PSYAGENT_JOIN_BLOCKS: tuple[str, ...] = (
    "Educational Trajectory",
    "Life Experience",
    "Socioeconomic Context",
    "Cultural Capital",
)


def derive_agent_id(source_dataset: str, source_version: str, source_record_id: str) -> str:
    """id_v1: deterministic, rebuildable agent identifier."""
    payload = f"{source_dataset}::{source_version}::{source_record_id}".encode("utf-8")
    return "odin-" + hashlib.sha256(payload).hexdigest()[:16]


def age_bucket(age: int | None) -> str | None:
    """age_bucket_v1. Out-of-range ages yield None (caller records a note)."""
    if age is None:
        return None
    for low, high, label in AGE_BUCKETS:
        if low <= age <= high:
            return label
    return None


def join_psyagent_background(outputs: list[dict[str, Any]]) -> tuple[str, dict[str, str]]:
    """psyagent_background_join_v1.

    Returns (background, context_profiles). All 13 original blocks are kept
    verbatim in context_profiles (observed); empty blocks are never imputed.
    """
    profiles: dict[str, str] = {}
    for block in outputs or []:
        if isinstance(block, dict) and "name" in block:
            profiles[str(block["name"])] = str(block.get("content", ""))
    parts = [profiles.get(name, "").strip() for name in PSYAGENT_JOIN_BLOCKS]
    background = "\n\n".join(p for p in parts if p)
    return background, profiles


DERIVATION_RULES: dict[str, str] = {
    RULE_ID_V1: "sha256(dataset::version::record_id)[:16] with 'odin-' prefix",
    RULE_AGE_BUCKET_V1: "fixed age bands 18-24/25-34/35-44/45-54/55-64/65+",
    RULE_PSYAGENT_JOIN_V1: "join 4 named PsyAgent output blocks with blank line; keep all 13 verbatim",
    RULE_OCCUPATION_EXTRACT_V1: "REGISTERED BUT DISABLED - requires a locked dictionary and human spot check",
    RULE_SCHEMA_CONSTANT_V1: "constant value fixed by the schema (e.g. BigFive.semantics guard)",
}

__all__ = [
    "RULE_ID_V1",
    "RULE_AGE_BUCKET_V1",
    "RULE_PSYAGENT_JOIN_V1",
    "RULE_OCCUPATION_EXTRACT_V1",
    "RULE_SCHEMA_CONSTANT_V1",
    "PSYAGENT_JOIN_BLOCKS",
    "DERIVATION_RULES",
    "derive_agent_id",
    "age_bucket",
    "join_psyagent_background",
]
