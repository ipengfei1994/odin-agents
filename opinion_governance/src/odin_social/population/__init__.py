"""M02：Persona / Agent Runtime 适配与可插拔 LLM 后端。"""

from .action_normalizer import (
    NormalizedAgentAction,
    assert_no_governance_action,
    normalize_agent_action,
    to_upstream_action_space,
)
from .config import AgentRuntimeConfig, LLMConfig, load_agent_runtime_config
from .llm import (
    DeterministicMockLLM,
    LLMAdapter,
    LLMError,
    OllamaLLMAdapter,
    OpenAICompatLLMAdapter,
    build_llm_adapter,
)
from .persona_adapter import PersonaAdapter, persona_hash
from .runtime_adapter import (
    AgentAdapter,
    MockAgentAdapter,
    UpstreamAgentAdapter,
    build_agent_adapter,
)
from .runtime_manifest import RuntimeManifest, build_runtime_manifest

__all__ = [
    "NormalizedAgentAction",
    "assert_no_governance_action",
    "normalize_agent_action",
    "to_upstream_action_space",
    "AgentRuntimeConfig",
    "LLMConfig",
    "load_agent_runtime_config",
    "LLMAdapter",
    "LLMError",
    "DeterministicMockLLM",
    "OllamaLLMAdapter",
    "OpenAICompatLLMAdapter",
    "build_llm_adapter",
    "PersonaAdapter",
    "persona_hash",
    "AgentAdapter",
    "MockAgentAdapter",
    "UpstreamAgentAdapter",
    "build_agent_adapter",
    "RuntimeManifest",
    "build_runtime_manifest",
]
