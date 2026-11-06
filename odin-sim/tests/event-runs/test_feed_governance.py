"""组合门：双峰但簇数或议题相关不够时不发；通过时替换已有推荐位，不增加打开条数。"""

from pathlib import Path

import numpy as np

from odin_sim.society.feed_governance import plan_feed_governance
from odin_sim.society.feed_observe import topic_state
from odin_sim.society.feed_run import (
    TOPICS,
    FeedPost,
    _plan_from_rows,
    load_feed_world,
    run_feed_opinions,
)

ROOT = Path(__file__).resolve().parents[3]
EVENTS = ROOT / "data" / "events.csv"
PREFS = ROOT / "data" / "person_topic_pref.csv"
PEOPLE = ROOT / "data" / "person_model.csv"


def _two_camps(positive=0.8, negative=-0.8, n_pos=400, n=500, correlate=True):
    opinions = np.zeros((n, 10))
    opinions[:n_pos, 0] = positive
    opinions[n_pos:, 0] = negative
    if correlate:
        opinions[:, 1] = opinions[:, 0]
    return opinions


def _call(opinions, rows, posts, *, trust=None, seed=0):
    plan = _plan_from_rows(np.full(opinions.shape[0], 1, dtype=int), [], rows)
    return run_feed_opinions(
        opinions, opinions if trust is None else opinions.copy(), plan, posts,
        cognitive=False, days=1, governance=True, trust=trust,
        gov_rng=np.random.default_rng(seed),
    )


def test_bimodal_but_one_cluster_does_not_post():
    opinions = np.zeros((400, 10))
    opinions[:200, 0] = 0.85
    opinions[200:, 0] = 0.70
    opinions[:, 1] = opinions[:, 0]
    state = topic_state(opinions[:, 0], 0.22)
    assert state["bimodal"]
    assert state["k"] == 1
    rows = [(1, agent, 1, 0, 0, True, False) for agent in range(opinions.shape[0])]
    posts = [FeedPost("E0", 1, "综艺", "题", "文", "综艺", 0.0, "", -1)]
    outcome = _call(opinions, rows, posts)
    assert outcome["governance_rows"][0].stage == "observe"
    assert outcome["governance_rows"][0].executed is False
    assert np.allclose(outcome["traj"][1, :, 0], opinions[:, 0])


def test_bimodal_and_two_clusters_without_alignment_does_not_post():
    opinions = _two_camps(correlate=False)
    rows = [(1, agent, 1, 0, 0, True, False) for agent in range(opinions.shape[0])]
    posts = [FeedPost("E0", 1, "综艺", "题", "文", "综艺", 0.9, "", -1)]
    outcome = _call(opinions, rows, posts)
    decision = outcome["governance_rows"][0]
    assert decision.k >= 2
    assert decision.bc > 5 / 9
    assert decision.aligned is False
    assert decision.executed is False


def test_event_gate_replaces_a_slot_and_does_not_grow_the_plan():
    opinions = _two_camps()
    posts = [FeedPost("E0", 1, "综艺", "题", "文", "综艺", 0.0, "", -1)]
    rows = [(1, agent, 1, 0, 0, True, False) for agent in range(opinions.shape[0])]
    plan = _plan_from_rows(np.full(opinions.shape[0], 1, dtype=int), [], rows)
    before = plan.view_post.copy()
    before_n = int(plan.view_day.size)
    outcome = run_feed_opinions(
        opinions, opinions, plan, posts, cognitive=False, days=1, governance=True,
        gov_rng=np.random.default_rng(1),
    )
    assert np.array_equal(plan.view_post, before)
    assert int(plan.view_day.size) == before_n
    assert int(outcome["used_post"].size) == before_n
    assert int(np.sum(outcome["used_post"] != before)) > 0
    decision = next(item for item in outcome["governance_rows"] if getattr(item, "executed", False))
    assert decision.stage == "event"
    assert decision.offered < before_n
    moved = np.abs(outcome["traj"][1, :, 0] - opinions[:, 0]) > 1e-8
    assert moved.any()
    assert np.all(np.abs(outcome["traj"][1, moved, 0]) < np.abs(opinions[moved, 0]))


def test_cost_gate_holds_when_minority_posts_would_be_displaced():
    opinions = _two_camps()
    posts = [FeedPost("E0", 1, "综艺", "题", "文", "综艺", -0.3, "", -1)]
    rows = [(1, agent, 1, 0, 0, True, False) for agent in range(opinions.shape[0])]
    outcome = _call(opinions, rows, posts, seed=2)
    decision = outcome["governance_rows"][0]
    assert decision.stage == "hold"
    assert decision.executed is False
    assert decision.cost3_ratio > 0.30
    assert np.allclose(outcome["traj"][1], opinions)


def test_low_trust_reverses_a_step_away_from_the_initial_opinion():
    opinions = _two_camps()
    initial = opinions.copy()
    posts = [FeedPost("E0", 1, "综艺", "题", "文", "综艺", 0.95, "", -1)]
    rows = [(1, agent, 1, 0, 0, True, False) for agent in range(opinions.shape[0])]
    plan = _plan_from_rows(np.full(opinions.shape[0], 1, dtype=int), [], rows)
    trust = np.full(opinions.shape[0], 0.2)
    outcome = run_feed_opinions(
        opinions, initial, plan, posts, cognitive=False, days=1, governance=True,
        trust=trust, gov_rng=np.random.default_rng(3),
    )
    reversed_rows = [row for row in outcome["gov_judgments"] if row["decision"] == "reverse"]
    assert reversed_rows
    agents = [row["agent"] for row in reversed_rows if row["dim"] == 0]
    assert agents
    assert np.all(np.abs(outcome["traj"][1, agents, 0]) > np.abs(opinions[agents, 0]))


def test_governed_world_uses_the_same_opens_as_the_plain_world():
    left = load_feed_world(PEOPLE, EVENTS, PREFS, 1, specialize=True)
    right = load_feed_world(PEOPLE, EVENTS, PREFS, 1, specialize=True)
    assert np.array_equal(left["plan"].view_post, right["plan"].view_post)
    assert np.array_equal(left["plan"].view_agent, right["plan"].view_agent)
    assert int(left["plan"].view_day.size) == 122000


def test_direct_call_exposes_the_rho_gap():
    opinions = _two_camps(correlate=False)
    posts = [FeedPost("E0", 1, "综艺", "题", "文", "综艺", 0.9, "", -1)]
    decisions, made = plan_feed_governance(
        opinions, 1, 0.22, TOPICS, prev_topic=[],
        day_agent=np.arange(opinions.shape[0]),
        day_order=np.ones(opinions.shape[0], dtype=int),
        day_post=np.zeros(opinions.shape[0], dtype=int),
        day_comment=np.zeros(opinions.shape[0], dtype=bool),
        posts=posts,
        gov_rng=np.random.default_rng(4),
    )
    assert made == []
    assert decisions[0].reason.startswith("双峰且已有至少两簇")
