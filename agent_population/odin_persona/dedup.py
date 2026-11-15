"""Step 3: near-duplicate detection on background + expression style.

Token-set Jaccard is deliberately simple and auditable. The threshold is a
SUGGESTED value that must be locked in the experiment spec before use as an
acceptance line (project convention: never present a threshold as validated).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Suggested only; lock in spec before treating as an acceptance threshold.
DEFAULT_SIMILARITY_THRESHOLD = 0.85

_TOKEN = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]")


def tokenize(text: str | None) -> set[str]:
    if not text:
        return set()
    return set(_TOKEN.findall(text.lower()))


def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 0.0
    return len(a & b) / len(union)


def persona_signature(persona: Any) -> set[str]:
    """Only background + expression_style enter the similarity comparison."""
    data = persona if isinstance(persona, dict) else persona.model_dump(mode="json")
    identity = data.get("identity") or {}
    social = data.get("social_profile") or {}
    return tokenize(str(identity.get("background") or "")) | tokenize(
        str(social.get("expression_style") or "")
    )


@dataclass
class DedupReport:
    total: int
    kept: int
    removed: int
    threshold: float
    max_pair_similarity: float
    removed_examples: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "kept": self.kept,
            "removed": self.removed,
            "threshold": self.threshold,
            "threshold_status": "suggested; must be locked in spec before acceptance use",
            "max_pair_similarity": round(self.max_pair_similarity, 4),
            "removed_examples": self.removed_examples[:10],
        }


def deduplicate(personas: list[Any], threshold: float = DEFAULT_SIMILARITY_THRESHOLD) -> tuple[list[Any], DedupReport]:
    """Greedy near-duplicate removal; deterministic given input order."""
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    kept: list[Any] = []
    kept_sigs: list[set[str]] = []
    signatures = [persona_signature(p) for p in personas]
    max_sim = 0.0
    removed_examples: list[dict[str, Any]] = []

    for persona, sig in zip(personas, signatures):
        duplicate_of: int | None = None
        best = 0.0
        for idx, other in enumerate(kept_sigs):
            sim = jaccard(sig, other)
            max_sim = max(max_sim, sim)
            if sim >= threshold and sim >= best:
                best = sim
                duplicate_of = idx
        if duplicate_of is not None:
            data = persona if isinstance(persona, dict) else persona.model_dump(mode="json")
            kept_data = kept[duplicate_of] if isinstance(kept[duplicate_of], dict) else kept[duplicate_of].model_dump(mode="json")
            removed_examples.append({
                "removed_agent_id": data.get("agent_id"),
                "duplicate_of": kept_data.get("agent_id"),
                "similarity": round(best, 4),
            })
            continue
        kept.append(persona)
        kept_sigs.append(sig)

    report = DedupReport(
        total=len(personas),
        kept=len(kept),
        removed=len(personas) - len(kept),
        threshold=threshold,
        max_pair_similarity=max_sim,
        removed_examples=removed_examples,
    )
    return kept, report


__all__ = ["DEFAULT_SIMILARITY_THRESHOLD", "tokenize", "jaccard",
           "persona_signature", "DedupReport", "deduplicate"]
