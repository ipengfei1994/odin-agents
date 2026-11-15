"""OpenAI-compatible HTTP backend using only the standard library.

Environment variables:
    ODIN_LLM_BASE_URL   e.g. https://api.openai.com/v1  (default)
    ODIN_LLM_API_KEY    bearer token (required)
    ODIN_LLM_MODEL      model id (default gpt-4o-mini)
    ODIN_LLM_TIMEOUT    seconds (default 120)

Any provider exposing POST {base}/chat/completions works.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"


class OpenAICompatLLM:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model_id: str | None = None,
        timeout: int | None = None,
    ) -> None:
        self.base_url = (base_url or os.environ.get("ODIN_LLM_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = api_key or os.environ.get("ODIN_LLM_API_KEY")
        self.model_id = model_id or os.environ.get("ODIN_LLM_MODEL") or DEFAULT_MODEL
        self.timeout = int(timeout or os.environ.get("ODIN_LLM_TIMEOUT") or 120)
        if not self.api_key:
            raise ValueError("ODIN_LLM_API_KEY is required for the openai_compat backend")

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        payload: dict[str, Any] = {
            "model": kwargs.get("model") or self.model_id,
            "messages": messages,
            "temperature": kwargs.get("temperature", 0.7),
            "max_tokens": kwargs.get("max_tokens", 512),
        }
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "odin-agent-runtime/0.1",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            result = json.loads(response.read().decode("utf-8"))
        return str(result["choices"][0]["message"]["content"])


__all__ = ["OpenAICompatLLM", "DEFAULT_BASE_URL", "DEFAULT_MODEL"]
