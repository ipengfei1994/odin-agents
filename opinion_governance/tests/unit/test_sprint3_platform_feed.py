"""Sprint 3：M05 / M06 的独立验收与联调。"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from odin_social.contracts import (
    ActionType,
    ContentType,
    EdgeType,
    NetworkEdge,
    PlatformAction,
    SourceType,
)
from odin_social.feed import (
    ExposureLog,
    build_feed,
    create_exposures,
    generate_candidates,
    verify_feed_exposure_alignment,
)
from odin_social.inputs import load_experiment
from odin_social.inputs.config_models import FeedConfig, PlatformConfig
from odin_social.network import apply_network_events
from odin_social.platform import (
    Comment,
    EventStatus,
    PlatformActionExecutor,
    PlatformEventStore,
    PlatformState,
    Post,
    QuotePost,
    Repost,
)
from odin_social.population import MockAgentAdapter, PersonaAdapter

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG = PROJECT_ROOT / "configs/experiments/exp_demo.yaml"


def _loaded():
    return load_experiment(CONFIG, PROJECT_ROOT).loaded_experiment


def test_content_objects_link_parents_and_originals() -> None:
    post = Post(content_id="p1", author_id="a1", text="主帖", round=0)
    comment = Comment(
        content_id="c1", author_id="a2", text="回复", parent_id="p1", round=0
    )
    repost = Repost(
        content_id="r1",
        author_id="a2",
        text="转发",
        parent_id="p1",
        original_content_id="p1",
    )
    quote = QuotePost(
        content_id="q1",
        author_id="a3",
        text="引用",
        parent_id="p1",
        original_content_id="p1",
    )

    assert [item.content_type for item in (post, comment, repost, quote)] == [
        ContentType.POST,
        ContentType.COMMENT,
        ContentType.REPOST,
        ContentType.QUOTE,
    ]
    assert comment.parent_id == "p1"
    assert repost.original_content_id == quote.original_content_id == "p1"
    with pytest.raises(ValidationError):
        Comment(content_id="bad", author_id="a1", text="缺少父内容")


def test_executor_creates_contents_and_keeps_action_separate_from_event() -> None:
    loaded = _loaded()
    state = PlatformState()
    log = PlatformEventStore()
    executor = PlatformActionExecutor(
        loaded.platform_config,
        experiment_id="exp",
        run_id="r1",
        state=state,
        event_store=log,
        known_agent_ids=["a1", "a2"],
    )

    posted = executor.execute(
        PlatformAction(actor_id="a1", action_type=ActionType.CREATE_POST, content="帖子一"),
        round=0,
        issue_id="issue-1",
    )
    replied = executor.execute(
        PlatformAction(
            actor_id="a2",
            action_type=ActionType.REPLY,
            target_id=posted.content.content_id,
            content="回复一",
        ),
        round=0,
    )
    liked = executor.execute(
        PlatformAction(
            actor_id="a2",
            action_type=ActionType.LIKE,
            target_id=posted.content.content_id,
        ),
        round=0,
    )
    duplicate = executor.execute(
        PlatformAction(
            actor_id="a2",
            action_type=ActionType.LIKE,
            target_id=posted.content.content_id,
        ),
        round=1,
    )

    assert posted.event.status == EventStatus.EXECUTED
    assert posted.content.issue_id == "issue-1"
    assert replied.content.parent_id == posted.content.content_id
    assert replied.event.content_id == posted.content.content_id
    assert replied.event.created_content_id == replied.content.content_id
    assert liked.event.content_id == posted.content.content_id
    assert state.has_liked("a2", posted.content.content_id)
    assert duplicate.event.status == EventStatus.REJECTED
    assert "重复动作" in (duplicate.event.reason or "")
    assert len({event.event_id for event in log.events}) == len(log.events)
    assert log.original_action(posted.event.source_action_id) == posted.action
    assert log.original_action(posted.event.source_action_id) is not posted.action
    assert all(event.round is not None for event in log.events)


def test_executor_rejects_invalid_targets_whitelist_and_round_limit() -> None:
    config = PlatformConfig(
        schema_version="1.0",
        max_actions_per_round=1,
        allowed_action_types=["create_post", "reply", "like"],
    )
    executor = PlatformActionExecutor(config, known_agent_ids=["a1", "a2"])

    unknown_content = executor.execute(
        PlatformAction(
            actor_id="a2", action_type=ActionType.REPLY, target_id="missing", content="x"
        ),
        round=0,
    )
    assert unknown_content.event.status == EventStatus.REJECTED
    assert "内容不存在" in (unknown_content.event.reason or "")

    executor.execute(
        PlatformAction(actor_id="a1", action_type=ActionType.CREATE_POST, content="第一条"),
        round=0,
    )
    over_limit = executor.execute(
        PlatformAction(actor_id="a1", action_type=ActionType.CREATE_POST, content="第二条"),
        round=0,
    )
    assert over_limit.event.status == EventStatus.REJECTED
    assert "上限" in (over_limit.event.reason or "")

    strict = PlatformActionExecutor(
        PlatformConfig(
            schema_version="1.0",
            max_actions_per_round=1,
            allowed_action_types=["create_post"],
        ),
        known_agent_ids=["a1"],
    )
    whitelisted = strict.execute(
        PlatformAction(actor_id="a1", action_type=ActionType.LIKE, target_id="p1"),
        round=1,
    )
    assert whitelisted.event.status == EventStatus.REJECTED
    assert "白名单" in (whitelisted.event.reason or "")


def test_follow_events_do_not_mutate_existing_follow_graph() -> None:
    config = PlatformConfig(
        schema_version="1.0",
        max_actions_per_round=3,
        allowed_action_types=["follow", "unfollow"],
    )
    edges = [NetworkEdge(source_id="a1", target_id="a2", edge_type=EdgeType.FOLLOW)]
    executor = PlatformActionExecutor(
        config,
        known_agent_ids=["a1", "a2"],
        follow_edges=edges,
    )

    duplicate = executor.execute(
        PlatformAction(actor_id="a1", action_type=ActionType.FOLLOW, target_id="a2"),
        round=0,
    )
    unfollow = executor.execute(
        PlatformAction(actor_id="a1", action_type=ActionType.UNFOLLOW, target_id="a2"),
        round=0,
    )

    assert duplicate.event.status == EventStatus.REJECTED
    assert unfollow.event.status == EventStatus.EXECUTED
    assert unfollow.event.follow_event is not None
    assert unfollow.event.follow_event.event_type == "remove"
    assert unfollow.event.follow_event.edge_type == EdgeType.FOLLOW
    assert unfollow.event.content_id is None
    assert edges == [NetworkEdge(source_id="a1", target_id="a2", edge_type=EdgeType.FOLLOW)]
    assert apply_network_events(edges, [unfollow.event.follow_event]) == []


def test_platform_state_and_event_log_roundtrip(tmp_path: Path) -> None:
    loaded = _loaded()
    state = PlatformState()
    log = PlatformEventStore()
    executor = PlatformActionExecutor(
        loaded.platform_config,
        experiment_id="exp",
        run_id="r1",
        arm_id="control",
        state=state,
        event_store=log,
        known_agent_ids=["a1"],
    )
    executor.execute(
        PlatformAction(actor_id="a1", action_type=ActionType.CREATE_POST, content="可持久化"),
        round=0,
    )
    state_path = tmp_path / "platform_state.json"
    log_path = tmp_path / "platform_events.json"
    state.save_json(state_path)
    log.save_json(log_path)

    assert PlatformState.load_json(state_path) == state
    assert PlatformEventStore.load_json(log_path) == log


def test_following_candidates_and_intervention_toggle() -> None:
    contents = [
        Post(content_id="p1", author_id="a2", text="关注对象内容", sequence=0),
        Post(content_id="p2", author_id="a3", text="非关注内容", sequence=1),
        Post(content_id="p3", author_id="a1", text="自己的内容", sequence=2),
    ]
    edges = [NetworkEdge(source_id="a1", target_id="a2", edge_type=EdgeType.FOLLOW)]

    candidates = generate_candidates(
        "a1",
        contents=contents,
        follow_edges=edges,
        extra_content_ids=["p2", "p3", "missing"],
        intervention_id="iv-1",
    )
    disabled = generate_candidates(
        "a1",
        contents=contents,
        follow_edges=edges,
        extra_content_ids=["p2"],
        intervention_enabled=False,
    )

    assert [item.content_id for item in candidates] == ["p1", "p2"]
    assert candidates[0].source_type == SourceType.FOLLOW_FEED
    assert candidates[0].intervention_id is None
    assert candidates[1].source_type == SourceType.INTERVENTION
    assert candidates[1].intervention_id == "iv-1"
    assert [item.content_id for item in disabled] == ["p1"]


def test_feed_ranking_is_chronological_and_reproducible() -> None:
    config = FeedConfig(
        schema_version="1.0", candidate_pool_size=10, feed_size=2, ranking="chronological"
    )
    contents = [
        Post(content_id="p3", author_id="a2", text="三", sequence=2),
        Post(content_id="p1", author_id="a2", text="一", sequence=0),
        Post(content_id="p2", author_id="a2", text="二", sequence=1),
    ]
    edges = [NetworkEdge(source_id="a1", target_id="a2", edge_type=EdgeType.FOLLOW)]
    kwargs = dict(
        contents=contents,
        follow_edges=edges,
        config=config,
        seed=42,
        round=3,
    )

    first = build_feed("a1", **kwargs)
    second = build_feed("a1", **kwargs)

    assert first == second
    assert [item.content_id for item in first.items] == ["p1", "p2"]
    assert [item.sequence for item in first.items] == [0, 1]

    sampled = build_feed(
        "a1",
        **{
            **kwargs,
            "config": FeedConfig(
                schema_version="1.0",
                candidate_pool_size=2,
                feed_size=2,
                ranking="chronological",
            ),
        },
    )
    assert sampled == build_feed(
        "a1",
        **{
            **kwargs,
            "config": FeedConfig(
                schema_version="1.0",
                candidate_pool_size=2,
                feed_size=2,
                ranking="chronological",
            ),
        },
    )
    with pytest.raises(ValueError):
        build_feed(
            "a1",
            **{
                **kwargs,
                "config": FeedConfig(
                    schema_version="1.0", candidate_pool_size=5, ranking="unknown"
                ),
            },
        )


def test_exposures_match_feed_items_one_to_one(tmp_path: Path) -> None:
    loaded = _loaded()
    config = FeedConfig(
        schema_version="1.0", candidate_pool_size=10, feed_size=2, ranking="chronological"
    )
    contents = [
        Post(content_id="p1", author_id="a2", text="一", sequence=0),
        Post(content_id="p2", author_id="a2", text="二", sequence=1),
        Post(content_id="p3", author_id="a2", text="三", sequence=2),
    ]
    edges = [NetworkEdge(source_id="a1", target_id="a2", edge_type=EdgeType.FOLLOW)]
    feed = build_feed(
        "a1",
        contents=contents,
        follow_edges=edges,
        config=config,
        seed=7,
        round=2,
    )
    exposures = create_exposures(
        feed, experiment_id="exp", run_id="r1", arm_id="control"
    )

    report = verify_feed_exposure_alignment([feed], exposures)
    assert report.is_consistent
    assert report.expected_count == report.actual_count == len(feed.items) == 2
    assert [record.rank_in_feed for record in exposures] == [1, 2]
    assert all(record.was_opened is None and not record.was_interacted for record in exposures)
    assert all(record.author_id == "a2" for record in exposures)

    log = ExposureLog()
    log.add(exposures)
    log_path = tmp_path / "exposures.json"
    log.save_json(log_path)
    assert ExposureLog.load_json(log_path) == log
    assert log.summary(round=2)["exposure_count"] == 2

    missing = verify_feed_exposure_alignment([feed], exposures[:-1])
    assert not missing.is_consistent and len(missing.missing) == 1
    extra = verify_feed_exposure_alignment([feed], exposures + exposures[:1])
    assert not extra.is_consistent and extra.mismatches


def test_mock_agent_sees_feed_and_platform_executes_its_action() -> None:
    loaded = _loaded()
    persona = PersonaAdapter(loaded.persona_manifest, PROJECT_ROOT)
    adapter = MockAgentAdapter(persona.agent_refs())
    viewer, author = adapter.agent_ids()[:2]

    state = PlatformState()
    log = PlatformEventStore()
    executor = PlatformActionExecutor(
        loaded.platform_config,
        experiment_id=loaded.experiment_config.experiment_id,
        run_id="r1",
        arm_id="control",
        state=state,
        event_store=log,
        known_agent_ids=adapter.agent_ids(),
    )
    seeded = executor.execute(
        PlatformAction(actor_id=author, action_type=ActionType.CREATE_POST, content="初始帖子"),
        round=0,
        issue_id=loaded.issue_spec.issue_id,
    )
    feed = build_feed(
        viewer,
        contents=state.contents,
        follow_edges=[
            NetworkEdge(source_id=viewer, target_id=author, edge_type=EdgeType.FOLLOW)
        ],
        config=loaded.feed_config,
        seed=loaded.experiment_config.seed_bundle.feed_sampling,
        round=0,
    )
    assert [item.content_id for item in feed.items] == [seeded.content.content_id]

    context = {
        "prompt": "第 1 轮",
        "scenario_id": "S1",
        "feed": [{"content_id": item.content_id} for item in feed.items],
    }
    action = adapter.act(viewer, context)
    assert action.action_type == ActionType.CREATE_POST
    executed = executor.execute(
        action.to_platform_action(), round=1, issue_id=loaded.issue_spec.issue_id
    )

    assert executed.event.status == EventStatus.EXECUTED
    assert executed.content.author_id == viewer
    assert executed.content.round == 1
    assert any(event.actor_id == viewer for event in log.by_round(1))
    assert adapter.verify_persona_hashes()
    assert verify_feed_exposure_alignment(
        [feed],
        create_exposures(feed, experiment_id=loaded.experiment_config.experiment_id),
    ).is_consistent
