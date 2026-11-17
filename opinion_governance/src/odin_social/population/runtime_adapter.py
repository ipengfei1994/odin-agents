"""M02：Agent Runtime 适配器。

- ``MockAgentAdapter``：固定脚本、无网络，供 Sprint 2 / 下游模块联调；
- ``UpstreamAgentAdapter``：把本工程的 LLM 适配器注入上游 AgentRuntime，
  不修改上游仓库代码，也不让治理动作进入普通 Agent 的 action_space。
"""

from __future__ import annotations

import copy
import importlib
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from odin_social.contracts import ActionType, AgentRef
from odin_social.inputs.manifest import canonical_json, sha256_text

from .action_normalizer import (
    NormalizedAgentAction,
    assert_no_governance_action,
    normalize_agent_action,
    to_upstream_action_space,
)
from .config import AgentRuntimeConfig
from .llm import LLMAdapter, build_llm_adapter

MOCK_SCRIPT = {"action_type": "create_post", "content": "测试帖子内容"}


@runtime_checkable
class AgentAdapter(Protocol):
    backend_name: str
    llm_backend: str
    model_id: str
    allowed_action_types: tuple[str, ...]

    def agent_ids(self) -> list[str]: ...

    def load_persona_hash(self, agent_id: str) -> str: ...

    def act(
        self,
        agent_id: str,
        context: dict[str, Any],
        action_space: list[str] | None = None,
    ) -> NormalizedAgentAction: ...

    def observe_interaction(self, agent_id: str, other_agent_id: str, content: str) -> None: ...

    def get_actions(self, agent_id: str | None = None) -> list[dict[str, Any]]: ...

    def verify_persona_hashes(self) -> bool: ...

    def close(self) -> None: ...


def _canonical_action_space(action_space: list[str] | tuple[str, ...]) -> list[str]:
    result: list[str] = []
    for name in action_space:
        assert_no_governance_action(name)
        result.append(ActionType(name).value)
    if not result:
        raise ValueError("action_space 不能为空")
    return result


class MockAgentAdapter:
    """按固定脚本返回动作的离线适配器，不依赖上游 Runtime。"""

    def __init__(
        self,
        agent_refs: list[AgentRef],
        *,
        action_space: list[str] | tuple[str, ...] = ("create_post", "reply", "like", "follow"),
        script: dict[str, str] | None = None,
    ) -> None:
        self.backend_name = "mock"
        self.llm_backend = "mock"
        self.model_id = "deterministic-mock-v1"
        self.allowed_action_types = tuple(_canonical_action_space(action_space))
        self._refs = {ref.agent_id: ref for ref in agent_refs}
        self._script = dict(script or MOCK_SCRIPT)
        assert_no_governance_action(str(self._script.get("action_type", "post")))
        self._turns: dict[str, int] = defaultdict(int)
        self._memories: dict[str, list[str]] = defaultdict(list)
        self._actions: list[dict[str, Any]] = []

    def agent_ids(self) -> list[str]:
        return sorted(self._refs)

    def load_persona_hash(self, agent_id: str) -> str:
        return self._ref(agent_id).persona_hash

    def _ref(self, agent_id: str) -> AgentRef:
        try:
            return self._refs[agent_id]
        except KeyError as exc:
            raise KeyError(f"未知 agent_id: {agent_id}") from exc

    def act(
        self,
        agent_id: str,
        context: dict[str, Any],
        action_space: list[str] | None = None,
    ) -> NormalizedAgentAction:
        ref = self._ref(agent_id)
        space = _canonical_action_space(action_space or self.allowed_action_types)
        self._turns[agent_id] += 1
        turn = self._turns[agent_id]
        payload = copy.deepcopy(context)

        prompt_hash = sha256_text(
            canonical_json(
                {
                    "agent_id": agent_id,
                    "persona_hash": ref.persona_hash,
                    "turn": turn,
                    "context": payload,
                    "script_id": "mock-agent-v1",
                }
            )
        )
        action_type = self._script.get("action_type", "post")
        chosen_type = action_type if action_type in space else "none"
        snapshot = {
            "turn": turn,
            "context": payload,
            "memories": list(self._memories[agent_id]),
            "script_id": "mock-agent-v1",
            "action_space": space,
        }
        normalized = NormalizedAgentAction(
            agent_id=agent_id,
            turn=turn,
            raw_action_type=str(chosen_type),
            action_type=ActionType(chosen_type) if chosen_type != "none" else None,
            content=str(self._script.get("content", "")),
            model_id=self.model_id,
            prompt_hash=prompt_hash,
            persona_hash=ref.persona_hash,
            context_snapshot=snapshot,
        )
        self._actions.append(normalized.model_dump(mode="json"))
        self._memories[agent_id].append(f"T{turn}: {normalized.content[:160]}")
        return normalized

    def observe_interaction(self, agent_id: str, other_agent_id: str, content: str) -> None:
        self._ref(agent_id)
        self._memories[agent_id].append(
            f"Interaction with {other_agent_id}: {content[:200]}"
        )

    def get_actions(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        if agent_id is None:
            return copy.deepcopy(self._actions)
        return [copy.deepcopy(row) for row in self._actions if row["agent_id"] == agent_id]

    def verify_persona_hashes(self) -> bool:
        return all(
            row["persona_hash"] == self._refs[row["agent_id"]].persona_hash
            for row in self._actions
        )

    def close(self) -> None:
        return None


class UpstreamAgentAdapter:
    """注入本工程 LLM 适配器的上游 AgentRuntime 包装。"""

    def __init__(
        self,
        agent_refs: list[AgentRef],
        *,
        library_path: str | Path,
        runtime_path: str | Path,
        llm: LLMAdapter,
        db_path: str | Path,
        action_space: list[str] | tuple[str, ...],
        llm_backend: str | None = None,
        prompt_template_id: str = "odin.agent.v1",
    ) -> None:
        self.backend_name = "upstream"
        self.llm_backend = llm_backend or type(llm).__name__
        self.model_id = llm.model_id
        self.allowed_action_types = tuple(_canonical_action_space(action_space))
        self._refs = {ref.agent_id: ref for ref in agent_refs}

        runtime_dir = Path(runtime_path).resolve()
        if not runtime_dir.is_dir():
            raise FileNotFoundError(f"上游 AgentRuntime 目录不存在: {runtime_dir}")
        if str(runtime_dir) not in sys.path:
            sys.path.insert(0, str(runtime_dir))
        importlib.invalidate_caches()
        runtime_agent = importlib.import_module("runtime.agent")
        runtime_config = importlib.import_module("runtime.config")

        db = Path(db_path)
        db.parent.mkdir(parents=True, exist_ok=True)
        config = runtime_config.RuntimeConfig(
            prompt_template_id=prompt_template_id,
            db_path=str(db.resolve()),
            model_id=llm.model_id,
            action_space=to_upstream_action_space(self.allowed_action_types),
            decoding_params=dict(getattr(llm, "options", {}) or {}),
        )
        self._runtime = runtime_agent.AgentRuntime(
            str(Path(library_path).resolve()), config=config, llm=llm
        )
        runtime_ids = set(self._runtime.agent_ids())
        if runtime_ids != set(self._refs):
            raise ValueError(
                "上游 Runtime 的 Agent 集合与 manifest 不一致: "
                f"runtime={sorted(runtime_ids)}, manifest={sorted(self._refs)}"
            )

    def agent_ids(self) -> list[str]:
        return list(self._runtime.agent_ids())

    def load_persona_hash(self, agent_id: str) -> str:
        try:
            return self._refs[agent_id].persona_hash
        except KeyError as exc:
            raise KeyError(f"未知 agent_id: {agent_id}") from exc

    def act(
        self,
        agent_id: str,
        context: dict[str, Any],
        action_space: list[str] | None = None,
    ) -> NormalizedAgentAction:
        space = _canonical_action_space(action_space or self.allowed_action_types)
        action = self._runtime.act(
            agent_id,
            copy.deepcopy(context),
            action_space=to_upstream_action_space(space),
        )
        normalized = normalize_agent_action(action)
        expected = self.load_persona_hash(agent_id)
        if normalized.persona_hash.lower() != expected.lower():
            raise ValueError(f"agent {agent_id} 的 Persona 哈希在运行时发生变化")
        return normalized

    def observe_interaction(self, agent_id: str, other_agent_id: str, content: str) -> None:
        self.load_persona_hash(agent_id)
        self._runtime.observe_interaction(agent_id, other_agent_id, content)

    def get_actions(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        return list(self._runtime.get_actions(agent_id))

    def verify_persona_hashes(self) -> bool:
        for agent_id in self.agent_ids():
            expected = self.load_persona_hash(agent_id)
            if not self._runtime.assert_persona_unchanged(agent_id):
                return False
            for row in self._runtime.get_actions(agent_id):
                if str(row.get("persona_sha256", "")).lower() != expected.lower():
                    return False
        return True

    def close(self) -> None:
        self._runtime.close()


def _resolve_base(path: str | Path, project_root: str | Path | None) -> Path:
    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    if project_root is None:
        return candidate.resolve()
    return (Path(project_root).resolve() / candidate).resolve()


def build_agent_adapter(
    agent_refs: list[AgentRef],
    config: AgentRuntimeConfig,
    project_root: str | Path | None,
    library_path: str | Path,
    *,
    llm: LLMAdapter | None = None,
) -> AgentAdapter:
    """按配置构造 Agent 适配器。"""
    if config.agent_adapter == "mock":
        return MockAgentAdapter(agent_refs, action_space=config.action_space)

    runtime_path = config.upstream_runtime_path or os.environ.get("ODIN_UPSTREAM_RUNTIME_PATH")
    if not runtime_path:
        raise ValueError(
            "使用 upstream Agent 适配器时必须配置 upstream_runtime_path "
            "（或设置 ODIN_UPSTREAM_RUNTIME_PATH）"
        )
    return UpstreamAgentAdapter(
        agent_refs,
        library_path=library_path,
        runtime_path=_resolve_base(runtime_path, project_root),
        llm=llm or build_llm_adapter(config.llm),
        db_path=_resolve_base(config.db_path, project_root),
        action_space=config.action_space,
        llm_backend=config.llm.backend,
        prompt_template_id=config.llm.prompt_template_id,
    )


__all__ = [
    "AgentAdapter",
    "MockAgentAdapter",
    "UpstreamAgentAdapter",
    "build_agent_adapter",
]
