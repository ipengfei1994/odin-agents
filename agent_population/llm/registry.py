"""Backend selection. Changing the LLM never touches Layer 1 Persona records."""

from __future__ import annotations

import os

from .base import LLMAdapter
from .mock import DeterministicMockLLM
from .openai_compat import OpenAICompatLLM

BACKENDS = ("mock", "openai_compat", "openai")


def build_llm_adapter(backend: str | None = None) -> LLMAdapter:
    name = backend or os.environ.get("ODIN_LLM_BACKEND") or "mock"
    if name == "mock":
        return DeterministicMockLLM()
    if name in ("openai_compat", "openai"):
        return OpenAICompatLLM()
    raise ValueError(f"Unknown LLM backend '{name}'. Available: {list(BACKENDS)}")


__all__ = ["BACKENDS", "build_llm_adapter"]
