"""M02：Agent Runtime 与 LLM 后端配置。

两种模型方案通过 ``llm.backend`` 切换：
1. ``ollama``：本机 Ollama 已下载的本地模型，调用 ``/api/chat``；
2. ``openai_compat``：其他 OpenAI Chat Completions 兼容端点（外部或自建）。

凭证只从环境变量读取，不写入 manifest / S0 快照。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from odin_social.inputs.loader import ConfigLoader

from .action_normalizer import assert_no_governance_action

DEFAULT_AGENT_ACTIONS: tuple[str, ...] = ("create_post", "reply", "like", "follow")


class LLMConfig(BaseModel):
    """可插拔 LLM 后端配置。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    backend: Literal["mock", "ollama", "openai_compat"] = "mock"
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = "ODIN_LLM_API_KEY"
    timeout: int = Field(default=120, ge=1)
    options: dict[str, Any] = Field(default_factory=dict)
    # 上游 Runtime 的提示词模板预设；只传模板 ID，不落盘渲染后的 system prompt。
    prompt_template_id: str = Field(default="odin.agent.v1", min_length=1)


class AgentRuntimeConfig(BaseModel):
    """M02 运行配置：用哪个 Agent 适配器、哪个 LLM 后端。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: str = Field(default="1.0", min_length=1)
    agent_adapter: Literal["mock", "upstream"] = "mock"
    llm: LLMConfig = Field(default_factory=LLMConfig)
    upstream_runtime_path: str | None = None
    db_path: str = "data/intermediate/odin_agents.db"
    action_space: list[str] = Field(default_factory=lambda: list(DEFAULT_AGENT_ACTIONS))

    @field_validator("action_space")
    @classmethod
    def check_action_space(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("action_space 不能为空")
        for name in value:
            assert_no_governance_action(name)
        return value


def load_agent_runtime_config(
    path: str,
    project_root: str | None = None,
) -> AgentRuntimeConfig:
    """从 YAML / JSON 加载 Agent 运行配置。"""
    data = ConfigLoader(base_dir=project_root).load_file(path)
    return AgentRuntimeConfig.model_validate(data)


__all__ = [
    "DEFAULT_AGENT_ACTIONS",
    "LLMConfig",
    "AgentRuntimeConfig",
    "load_agent_runtime_config",
]
