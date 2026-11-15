"""Pluggable dataset adapters. Add a new source by implementing DatasetAdapter
and registering it in ADAPTERS; no pipeline changes are required.
"""

from __future__ import annotations

from .base import DatasetAdapter, build_provenance
from .personahub import PersonaHubAdapter
from .psyagent import PsyAgentAdapter
from .spb import SPBAdapter

ADAPTERS: dict[str, type] = {
    "spb": SPBAdapter,
    "psyagent": PsyAgentAdapter,
    "personahub": PersonaHubAdapter,
}


def get_adapter(name: str) -> DatasetAdapter:
    try:
        return ADAPTERS[name]()  # type: ignore[return-value]
    except KeyError as exc:
        raise ValueError(f"Unknown adapter '{name}'. Available: {sorted(ADAPTERS)}") from exc


__all__ = ["ADAPTERS", "get_adapter", "DatasetAdapter", "build_provenance",
           "SPBAdapter", "PsyAgentAdapter", "PersonaHubAdapter"]
