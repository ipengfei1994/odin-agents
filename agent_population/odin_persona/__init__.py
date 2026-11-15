"""ODIN Agent Population -- persona schema, generation pipeline and validation.

Layer 1 only. Agent runtime lives in the sibling ``runtime`` package.
"""

from .schema import (
    SCHEMA_VERSION,
    Confidence,
    FieldOrigin,
    Origin,
    PersonaRecord,
    Provenance,
)

__version__ = "0.1.0"
__schema_version__ = SCHEMA_VERSION

__all__ = [
    "SCHEMA_VERSION",
    "PersonaRecord",
    "Provenance",
    "FieldOrigin",
    "Confidence",
    "Origin",
]
