"""LLM adapter contract. Swap implementations without touching Persona or Runtime."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LLMAdapter(Protocol):
    model_id: str

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str: ...


__all__ = ["LLMAdapter"]
