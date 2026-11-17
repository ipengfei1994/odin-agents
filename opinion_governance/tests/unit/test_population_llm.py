"""M02：两种模型后端与动作边界的单元测试。"""

from __future__ import annotations

import json

import pytest

from odin_social.population.action_normalizer import assert_no_governance_action
from odin_social.population.config import LLMConfig
from odin_social.population.llm import (
    OllamaLLMAdapter,
    OpenAICompatLLMAdapter,
    build_llm_adapter,
)


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _make_opener(captured: list[dict], payload: dict):
    def opener(request, timeout=None):
        captured.append(
            {
                "url": request.full_url,
                "headers": dict(request.headers),
                "body": json.loads(request.data.decode("utf-8")),
                "timeout": timeout,
            }
        )
        return FakeResponse(payload)

    return opener


def test_ollama_backend_uses_local_api_chat() -> None:
    captured: list[dict] = []
    opener = _make_opener(captured, {"message": {"content": "本地模型回复"}})
    adapter = OllamaLLMAdapter(
        model_id="local-test-model:v1",
        base_url="http://127.0.0.1:11434",
        timeout=30,
        opener=opener,
    )

    text = adapter.generate([{"role": "user", "content": "你好"}], temperature=0.2, max_tokens=64)

    assert text == "本地模型回复"
    assert captured[0]["url"] == "http://127.0.0.1:11434/api/chat"
    assert captured[0]["body"]["model"] == "local-test-model:v1"
    assert captured[0]["body"]["stream"] is False
    assert captured[0]["body"]["options"]["temperature"] == 0.2
    assert captured[0]["body"]["options"]["num_predict"] == 64
    assert captured[0]["timeout"] == 30


def test_openai_compat_backend_sends_bearer_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ODIN_LLM_API_KEY", "test-key")
    captured: list[dict] = []
    opener = _make_opener(
        captured, {"choices": [{"message": {"content": "外部模型回复"}}]}
    )
    adapter = OpenAICompatLLMAdapter(
        model_id="gpt-4o-mini",
        base_url="https://api.openai.com/v1/",
        opener=opener,
    )

    text = adapter.generate([{"role": "user", "content": "你好"}])

    assert text == "外部模型回复"
    assert captured[0]["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured[0]["headers"].get("Authorization") == "Bearer test-key"
    assert captured[0]["body"]["model"] == "gpt-4o-mini"


def test_build_llm_adapter_selects_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ODIN_LLM_MODEL", "llama3.1")
    adapter = build_llm_adapter(LLMConfig(backend="ollama", base_url="http://localhost:11434"))
    assert isinstance(adapter, OllamaLLMAdapter)
    assert adapter.model_id == "llama3.1"

    monkeypatch.delenv("ODIN_LLM_MODEL", raising=False)
    with pytest.raises(ValueError):
        build_llm_adapter(LLMConfig(backend="ollama", model=""))


def test_governance_actions_are_rejected() -> None:
    for name in ("governance_post", "set_opinion", "network_intervention", "boost"):
        with pytest.raises(ValueError):
            assert_no_governance_action(name)
