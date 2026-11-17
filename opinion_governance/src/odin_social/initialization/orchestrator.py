"""Sprint 2 装配入口：M02 + M03 + M04 -> 可保存的 S0。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from odin_social.inputs import (
    InputManifest,
    LoadedExperiment,
    canonical_json,
    load_experiment,
    sha256_text,
)
from odin_social.network import NetworkSnapshot, create_network_snapshot
from odin_social.population import (
    AgentAdapter,
    AgentRuntimeConfig,
    DeterministicMockLLM,
    LLMAdapter,
    PersonaAdapter,
    build_agent_adapter,
    build_llm_adapter,
    build_runtime_manifest,
    load_agent_runtime_config,
)

from .agent_initializer import build_initial_agent_states
from .models import InitializationManifest
from .opinion_initializer import initialize_opinions
from .snapshot import S0Bundle
from .state_initializer import build_initial_social_state


@dataclass
class S0BuildResult:
    """一次 S0 构建产物及可继续使用的适配器。"""

    bundle: S0Bundle
    loaded: LoadedExperiment
    input_manifest: InputManifest
    persona_adapter: PersonaAdapter
    agent_adapter: AgentAdapter
    llm: LLMAdapter


def _resolve(project_root: str | Path | None, path: str) -> Path:
    candidate = Path(path).expanduser()
    if candidate.is_absolute() or project_root is None:
        return candidate.resolve()
    return (Path(project_root).resolve() / candidate).resolve()


def build_s0(
    loaded: LoadedExperiment,
    project_root: str | Path | None,
    runtime_config: AgentRuntimeConfig | None = None,
    *,
    output_path: str | Path | None = None,
    input_manifest: InputManifest | None = None,
) -> S0BuildResult:
    """按 M01 配置生成 S0：Persona / Agent、初始意见、follow 网络。"""
    runtime_config = runtime_config or AgentRuntimeConfig()
    persona_adapter = PersonaAdapter(loaded.persona_manifest, project_root)
    agent_refs = persona_adapter.agent_refs()

    if runtime_config.agent_adapter == "upstream":
        llm: LLMAdapter = build_llm_adapter(runtime_config.llm)
    else:
        llm = DeterministicMockLLM()
    agent_adapter = build_agent_adapter(
        agent_refs,
        runtime_config,
        project_root,
        persona_adapter.library_path,
        llm=llm,
    )

    seeds = loaded.experiment_config.seed_bundle
    network_snapshot: NetworkSnapshot = create_network_snapshot(
        [ref.agent_id for ref in agent_refs],
        loaded.network_config,
        seeds.network,
        round=0,
    )
    opinions, opinion_summary = initialize_opinions(
        [ref.agent_id for ref in agent_refs],
        loaded.issue_spec.issue_id,
        loaded.dimension_schema,
        loaded.initial_opinion,
        seeds.opinion_init,
    )
    initial_agents = build_initial_agent_states(
        loaded.experiment_config.experiment_id, agent_refs, opinions
    )
    state = build_initial_social_state(
        loaded.experiment_config.experiment_id, opinions, network_snapshot
    )

    runtime_manifest = build_runtime_manifest(persona_adapter, agent_adapter)
    if not runtime_manifest.persona_hash_verified:
        raise ValueError("Persona 哈希校验失败，不能生成 S0")

    init_manifest = InitializationManifest(
        method="sprint2/persona+opinion+network.v1",
        opinion_distribution=opinion_summary["distribution"],
        dimension_schema_id=loaded.dimension_schema.schema_id,
        issue_id=loaded.issue_spec.issue_id,
        seeds={
            "network": seeds.network,
            "opinion_init": seeds.opinion_init,
        },
        parameters={
            "opinion": {
                "distribution": loaded.initial_opinion.distribution,
                "parameters": dict(loaded.initial_opinion.parameters),
            },
            "network": {
                "graph_type": loaded.network_config.graph_type,
                "parameters": dict(loaded.network_config.parameters),
            },
            "agent_adapter": runtime_config.agent_adapter,
            "llm_backend": runtime_config.llm.backend,
            "model": runtime_config.llm.model,
            "prompt_template_id": runtime_config.llm.prompt_template_id,
        },
        parameters_hash=opinion_summary["parameters_hash"],
        persona_library_sha256=persona_adapter.library_sha256,
        network_snapshot_id=network_snapshot.snapshot_id,
    )

    bundle = S0Bundle(
        experiment_id=loaded.experiment_config.experiment_id,
        state=state,
        opinions=opinions,
        initial_agents=initial_agents,
        network_snapshot=network_snapshot,
        runtime_manifest=runtime_manifest,
        initialization_manifest=init_manifest,
    )
    if output_path is not None:
        bundle.save_json(_resolve(project_root, str(output_path)))
        network_snapshot.save_json(
            _resolve(project_root, str(output_path)).with_name(
                f"{Path(output_path).stem}_network.json"
            )
        )

    return S0BuildResult(
        bundle=bundle,
        loaded=loaded,
        input_manifest=input_manifest or InputManifest(
            experiment_id=loaded.experiment_config.experiment_id,
            project_root=str(project_root).replace("\\", "/") if project_root else "",
            files=[],
            config_hash=sha256_text(
                canonical_json(loaded.experiment_config.model_dump(mode="json"))
            ),
        ),
        persona_adapter=persona_adapter,
        agent_adapter=agent_adapter,
        llm=llm,
    )


def build_s0_from_experiment(
    root_config_path: str | Path,
    project_root: str | Path | None = None,
    *,
    runtime_config_path: str | Path | None = None,
    output_path: str | Path | None = None,
) -> S0BuildResult:
    """从 M01 根配置出发构建 S0。"""
    root = Path(root_config_path).resolve()
    resolved_root = Path(project_root).resolve() if project_root else root.parents[2]
    resolved = load_experiment(root, resolved_root)
    runtime_config = (
        load_agent_runtime_config(str(runtime_config_path), str(resolved_root))
        if runtime_config_path is not None
        else AgentRuntimeConfig()
    )
    return build_s0(
        resolved.loaded_experiment,
        resolved_root,
        runtime_config,
        output_path=output_path,
        input_manifest=resolved.manifest,
    )


__all__ = ["S0BuildResult", "build_s0", "build_s0_from_experiment"]
