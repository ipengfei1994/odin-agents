"""Sprint 2：M02 / M03 / M04 的独立验收。"""

from __future__ import annotations

from pathlib import Path

import pytest

from odin_social.contracts import EdgeType
from odin_social.initialization import (
    build_s0,
    build_s0_from_experiment,
    initialize_opinions,
)
from odin_social.inputs import load_experiment
from odin_social.network import (
    NetworkEvent,
    apply_network_events,
    create_network_snapshot,
)
from odin_social.population import (
    AgentRuntimeConfig,
    MockAgentAdapter,
    PersonaAdapter,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT_ROOT / "configs/experiments/exp_demo.yaml"
UPSTREAM_PATH = PROJECT_ROOT.parent / "设计/agent_population"


def _resolved():
    return load_experiment(CONFIG, PROJECT_ROOT)


def test_persona_adapter_is_read_only_and_hashes_match_manifest() -> None:
    resolved = _resolved()
    adapter = PersonaAdapter(resolved.loaded_experiment.persona_manifest, PROJECT_ROOT)

    assert len(adapter.agent_ids()) == 3
    assert adapter.verify_unchanged()
    with pytest.raises(TypeError):
        adapter.load_persona(adapter.agent_ids()[0])["identity"]["name"] = "changed"


def test_mock_adapter_keeps_persona_hash_across_turns() -> None:
    resolved = _resolved()
    persona = PersonaAdapter(resolved.loaded_experiment.persona_manifest, PROJECT_ROOT)
    adapter = MockAgentAdapter(persona.agent_refs())
    agent_id = adapter.agent_ids()[0]

    first = adapter.act(agent_id, {"prompt": "第一轮", "scenario_id": "S1"})
    adapter.observe_interaction(agent_id, adapter.agent_ids()[1], "一条互动")
    second = adapter.act(agent_id, {"prompt": "第二轮", "scenario_id": "S1"})

    assert first.action_type is not None and first.action_type.value == "create_post"
    assert first.content == "测试帖子内容"
    assert first.persona_hash == persona.persona_hash(agent_id)
    assert second.persona_hash == first.persona_hash
    assert first.prompt_hash != second.prompt_hash
    assert adapter.verify_persona_hashes()
    assert len(adapter.get_actions(agent_id)) == 2


def test_initial_opinions_are_deterministic_and_in_schema_range() -> None:
    resolved = _resolved()
    loaded = resolved.loaded_experiment
    agent_ids = [f"a{i}" for i in range(12)]

    first, summary = initialize_opinions(
        agent_ids,
        loaded.issue_spec.issue_id,
        loaded.dimension_schema,
        loaded.initial_opinion,
        202,
    )
    second, _ = initialize_opinions(
        agent_ids,
        loaded.issue_spec.issue_id,
        loaded.dimension_schema,
        loaded.initial_opinion,
        202,
    )
    values = [state.values["economy"] for state in first]

    assert [state.values for state in first] == [state.values for state in second]
    assert all(-1.0 <= value <= 1.0 for value in values)
    assert summary["seed"] == 202


def test_network_snapshot_is_deterministic() -> None:
    resolved = _resolved()
    loaded = resolved.loaded_experiment
    agent_ids = [f"a{i}" for i in range(12)]

    first = create_network_snapshot(agent_ids, loaded.network_config, 101)
    second = create_network_snapshot(agent_ids, loaded.network_config, 101)

    assert first == second
    assert first.node_ids == sorted(agent_ids)
    assert all(edge.source_id != edge.target_id for edge in first.edges)
    assert all(edge.edge_type == EdgeType.FOLLOW for edge in first.edges)
    assert first.stats.node_count == 12
    assert first.stats.directed is True


def test_non_follow_events_never_create_permanent_follow_edges() -> None:
    resolved = _resolved()
    snapshot = create_network_snapshot(
        ["a1", "a2"], resolved.loaded_experiment.network_config, 7
    )

    exposure = NetworkEvent(
        event_type="add", edge_type=EdgeType.EXPOSURE, source_id="a1", target_id="a2"
    )
    assert apply_network_events(snapshot.edges, [exposure]) == snapshot.edges

    add_follow = NetworkEvent(
        event_type="add", edge_type=EdgeType.FOLLOW, source_id="a1", target_id="a2"
    )
    with_edge = apply_network_events(snapshot.edges, [add_follow])
    assert any(
        edge.source_id == "a1" and edge.target_id == "a2" for edge in with_edge
    )

    remove_follow = NetworkEvent(
        event_type="remove", edge_type=EdgeType.FOLLOW, source_id="a1", target_id="a2"
    )
    without_edge = apply_network_events(with_edge, [remove_follow])
    assert not any(
        edge.source_id == "a1" and edge.target_id == "a2" for edge in without_edge
    )


def test_s0_can_be_saved_and_loaded(tmp_path: Path) -> None:
    output = tmp_path / "s0.json"
    result = build_s0_from_experiment(
        CONFIG,
        PROJECT_ROOT,
        runtime_config_path=PROJECT_ROOT / "configs/agents/agent_runtime.mock.yaml",
        output_path=output,
    )

    loaded = type(result.bundle).load_json(output)

    assert loaded == result.bundle
    assert loaded.state.round == 0
    assert len(loaded.opinions) == len(loaded.initial_agents) == 3
    assert loaded.network_snapshot.node_ids == [
        ref.agent_id for ref in loaded.runtime_manifest.agents
    ]
    assert loaded.runtime_manifest.persona_hash_verified is True
    assert (tmp_path / "s0_network.json").is_file()


@pytest.mark.skipif(not UPSTREAM_PATH.is_dir(), reason="未提供上游 AgentRuntime")
def test_upstream_runtime_keeps_persona_hash_after_action(tmp_path: Path) -> None:
    resolved = _resolved()
    config = AgentRuntimeConfig(
        agent_adapter="upstream",
        upstream_runtime_path=str(UPSTREAM_PATH),
        db_path=str(tmp_path / "runtime.db"),
    )
    result = build_s0(resolved.loaded_experiment, PROJECT_ROOT, config)
    adapter = result.agent_adapter
    agent_id = adapter.agent_ids()[0]

    action = adapter.act(agent_id, {"prompt": "请介绍自己", "scenario_id": "S1"})

    assert action.persona_hash == adapter.load_persona_hash(agent_id)
    assert action.prompt_hash and action.model_id
    assert adapter.verify_persona_hashes()
    adapter.close()
