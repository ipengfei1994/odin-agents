"""M02：LLM 适配器（本地 Ollama / 外部 OpenAI 兼容模型 / 离线 Mock）。

仅依赖 Python 标准库。换后端不改 Persona、不改上游 Runtime：适配器只需实现
``model_id`` 与 ``generate(messages, **kwargs)``，即可注入上游 AgentRuntime。
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from typing import Any, Callable, Protocol, runtime_checkable

from .config import LLMConfig


@runtime_checkable
class LLMAdapter(Protocol):
    model_id: str

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str: ...


class LLMError(RuntimeError):
    """模型调用失败。"""


Opener = Callable[..., Any]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str],
    timeout: int,
    opener: Opener | None,
) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        raise LLMError(f"模型端点返回 HTTP {exc.code}: {url}") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"无法连接模型端点 {url}: {exc.reason}") from exc
    except OSError as exc:
        raise LLMError(f"模型端点读写失败 {url}: {exc}") from exc

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LLMError(f"模型端点返回的不是合法 JSON: {url}") from exc
    if not isinstance(data, dict):
        raise LLMError(f"模型端点返回值必须是 JSON 对象: {url}")
    return data


class DeterministicMockLLM:
    """离线确定性后端：无需网络与密钥，用于工程测试。"""

    model_id = "deterministic-mock-v1"

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        system = next((m["content"] for m in messages if m.get("role") == "system"), "")
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        digest = _sha256_text(system + "\n---\n" + user)
        name = "mock-agent"
        for line in system.splitlines():
            if line.strip().lower().startswith("name:"):
                name = line.partition(":")[2].strip() or name
                break
        return json.dumps(
            {"type": "post", "content": f"{name}：测试帖子内容（{digest[:8]}）"},
            ensure_ascii=False,
        )


class OllamaLLMAdapter:
    """方案 1：本机 Ollama 已下载模型的原生 ``/api/chat`` 端点。"""

    def __init__(
        self,
        model_id: str | None = None,
        base_url: str | None = None,
        timeout: int = 120,
        options: dict[str, Any] | None = None,
        opener: Opener | None = None,
    ) -> None:
        self.model_id = model_id or os.environ.get("ODIN_LLM_MODEL") or ""
        if not self.model_id:
            raise ValueError("Ollama 后端必须指定 model（填写 ollama list 中实际存在的模型名）")
        self.base_url = (
            base_url or os.environ.get("ODIN_LLM_BASE_URL") or "http://127.0.0.1:11434"
        ).rstrip("/")
        self.timeout = timeout
        self.options = dict(options or {})
        self._opener = opener

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        options = dict(self.options)
        if "temperature" in kwargs:
            options["temperature"] = kwargs["temperature"]
        if "max_tokens" in kwargs:
            options["num_predict"] = kwargs["max_tokens"]
        payload: dict[str, Any] = {
            "model": kwargs.get("model") or self.model_id,
            "messages": messages,
            "stream": False,
        }
        if options:
            payload["options"] = options
        data = _post_json(
            f"{self.base_url}/api/chat",
            payload,
            {"Content-Type": "application/json"},
            self.timeout,
            self._opener,
        )
        try:
            return str(data["message"]["content"])
        except (KeyError, TypeError) as exc:
            raise LLMError("Ollama 响应缺少 message.content") from exc


class OpenAICompatLLMAdapter:
    """方案 2：其他 OpenAI Chat Completions 兼容端点。"""

    def __init__(
        self,
        model_id: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        api_key_env: str | None = "ODIN_LLM_API_KEY",
        timeout: int = 120,
        options: dict[str, Any] | None = None,
        opener: Opener | None = None,
    ) -> None:
        self.model_id = model_id or os.environ.get("ODIN_LLM_MODEL") or "gpt-4o-mini"
        self.base_url = (
            base_url or os.environ.get("ODIN_LLM_BASE_URL") or "https://api.openai.com/v1"
        ).rstrip("/")
        key_env = api_key_env or "ODIN_LLM_API_KEY"
        self.api_key = api_key or os.environ.get(key_env)
        if not self.api_key:
            raise LLMError(f"OpenAI 兼容后端需要环境变量 {key_env} 提供 API key")
        self.timeout = timeout
        self.options = dict(options or {})
        self._opener = opener

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        payload: dict[str, Any] = {
            "model": kwargs.get("model") or self.model_id,
            "messages": messages,
            "temperature": kwargs.get("temperature", self.options.get("temperature", 0.7)),
            "max_tokens": kwargs.get("max_tokens", self.options.get("max_tokens", 512)),
        }
        for key, value in self.options.items():
            if key not in payload:
                payload[key] = value
        data = _post_json(
            f"{self.base_url}/chat/completions",
            payload,
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                "User-Agent": "odin-social/0.1",
            },
            self.timeout,
            self._opener,
        )
        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("OpenAI 兼容响应缺少 choices[0].message.content") from exc


def build_llm_adapter(config: LLMConfig | str | None = None) -> LLMAdapter:
    """按配置 / 环境变量构造 LLM 适配器。"""
    if config is None:
        config = LLMConfig(backend=os.environ.get("ODIN_LLM_BACKEND") or "mock")
    elif isinstance(config, str):
        config = LLMConfig(backend=config)

    if config.backend == "mock":
        return DeterministicMockLLM()
    if config.backend == "ollama":
        return OllamaLLMAdapter(
            model_id=config.model,
            base_url=config.base_url,
            timeout=config.timeout,
            options=config.options,
        )
    if config.backend == "openai_compat":
        return OpenAICompatLLMAdapter(
            model_id=config.model,
            base_url=config.base_url,
            api_key_env=config.api_key_env,
            timeout=config.timeout,
            options=config.options,
        )
    raise LLMError(f"未知 LLM backend: {config.backend}")


__all__ = [
    "LLMAdapter",
    "LLMError",
    "DeterministicMockLLM",
    "OllamaLLMAdapter",
    "OpenAICompatLLMAdapter",
    "build_llm_adapter",
]
