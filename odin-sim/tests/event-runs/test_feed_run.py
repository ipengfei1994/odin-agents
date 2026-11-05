"""二十天信息流：帖子立场进更新，每个人都看过帖子。"""
from collections import Counter
from pathlib import Path

import numpy as np

from odin_sim.society.event_run import apply_friedkin
from odin_sim.society.feed_run import (
    CLICK_RATE,
    COMMENT_RATE,
    FeedPost,
    assign_daily_views,
    build_feed_plan,
    content_delta,
    emotion_after_feed,
    load_feed_posts,
    load_topic_prefs,
    narrow_focus,
    peer_delta,
    run_feed_opinions,
    _plan_from_rows,
)

ROOT = Path(__file__).resolve().parents[3]
EVENTS = ROOT / "data" / "events.csv"
PREFS = ROOT / "data" / "person_topic_pref.csv"
PEOPLE = ROOT / "data" / "person_model.csv"


def _post(index, topic, stance, day=1):
    return FeedPost(f"E{index}", day, topic, "题", "正文", topic, stance, "", -1)


def _plan(views, pushes=None, daily=None):
    n = 1 + max(row[1] for row in views)
    if daily is None:
        daily = np.ones(n, dtype=int)
    return _plan_from_rows(daily, pushes or [], views)


def test_daily_view_quotas_match_the_twenty_day_totals():
    assigned = assign_daily_views(1000, np.random.default_rng(0))
    assert int((assigned == 18).sum()) == 50
    assert int((assigned == 8).sum()) == 250
    assert int((assigned == 6).sum()) == 300
    assert int((assigned == 4).sum()) == 300
    assert int((assigned == 2).sum()) == 100


def test_last_close_post_moves_opinion_and_a_far_post_does_not():
    posts = [_post(0, "综艺", 0.10), _post(1, "综艺", 0.20), _post(2, "综艺", 0.90)]
    opinions = np.zeros((1, 5))
    delta = content_delta(
        opinions,
        np.array([0, 0, 0]),
        np.array([1, 2, 3]),
        np.array([0, 1, 2]),
        posts,
        0.22,
    )
    assert delta[0, 0] == np.float64(0.20)
    assert np.all(delta[0, 1:] == 0)
    mixed, rows = apply_friedkin(opinions, opinions, delta, 0.5, 0.15)
    assert rows[0][2] == np.float64(0.20)
    assert mixed[0, 0] == np.float64(0.10)


def test_two_commenters_meet_and_then_stop():
    opinions = np.array([[0.0, 0.0], [0.10, 0.0]])
    groups = [(np.array([0, 1]), 0)]
    first = peer_delta(opinions, groups, 0.22)
    assert first[0, 0] == np.float64(0.05)
    assert first[1, 0] == np.float64(-0.05)
    moved = opinions + first
    assert np.allclose(peer_delta(moved, groups, 0.22), 0.0)
    far = np.array([[0.0, 0.0], [0.90, 0.0]])
    assert np.allclose(peer_delta(far, groups, 0.22), 0.0)


def test_feed_run_keeps_the_post_effect_when_cognition_is_on():
    posts = [_post(0, "综艺", 0.20)]
    views = [
        (1, 0, 1, 0, 0, True, False),
        (1, 1, 1, 0, 0, True, False),
    ]
    plan = _plan(views)
    start = np.zeros((2, 5))
    plain = run_feed_opinions(start, start, plan, posts, cognitive=False, days=1)
    gated = run_feed_opinions(start, start, plan, posts, cognitive=True, days=1)
    assert np.allclose(plain["traj"][1, :, 0], 0.20)
    assert np.allclose(gated["traj"][1, :, 0], 0.10)
    assert gated["judgments"] == 2
    assert plain["judgments"] == 0


def test_emotion_moves_with_the_bucket_and_not_with_opinion():
    views = [
        (1, 0, 1, 0, 0, True, False),
        (1, 0, 2, 1, 0, True, False),
    ]
    plan = _plan(views)
    updated = emotion_after_feed(np.zeros(1), plan)
    assert updated[0] == np.float64(0.04)


def test_cross_post_moves_both_topics_when_each_is_close():
    posts = [FeedPost("E", 1, "综艺", "题", "文", "综艺", 0.2, "", -1, "追星")]
    opinions = np.zeros((1, 10))
    opinions[0, 1] = 0.5
    delta = content_delta(
        opinions, np.array([0]), np.array([1]), np.array([0]), posts, 0.22,
    )
    assert delta[0, 0] == np.float64(0.2)
    assert delta[0, 1] == np.float64(0.0)


def test_catalog_parents_are_earlier_days_and_everyone_finishes_the_feed():
    posts = load_feed_posts(EVENTS)
    assert len(posts) == 600
    assert {post.day for post in posts} == set(range(1, 21))
    assert sum(1 for post in posts if post.secondary_topic) >= 400
    sequels = [post for post in posts if post.parent_index >= 0]
    assert len(sequels) == 190
    assert all(posts[post.parent_index].day < post.day for post in sequels)
    with PEOPLE.open(encoding="utf-8-sig") as handle:
        agent_ids = [line.split(",", 1)[0] for line in handle.read().splitlines()[1:]]
    prefs = load_topic_prefs(PREFS, agent_ids)
    plan = build_feed_plan(posts, prefs, np.random.default_rng(1))
    seen = {}
    for agent, post in zip(plan.view_agent.tolist(), plan.view_post.tolist()):
        seen.setdefault(agent, set()).add(int(post))
    totals = Counter(len(posts_seen) for posts_seen in seen.values())
    assert totals[360] == 50
    assert totals[160] == 250
    assert totals[120] == 300
    assert totals[80] == 300
    assert totals[40] == 100
    assert len(seen) == 1000
    day1 = plan.push_day == 1
    # 第 1 天不关注的话题只有 6 条，凑不满 9 条。
    assert float((plan.push_bucket[day1] == 1).mean()) < 0.30
    later = plan.push_day > 1
    shares = [float((plan.push_bucket[later] == code).mean()) for code in (0, 1, 2)]
    assert shares[0] > shares[1] > shares[2]
    assert float(plan.view_clicked.mean()) > CLICK_RATE
    comment_rate = float(plan.view_comment.mean())
    assert abs(comment_rate - COMMENT_RATE) < 0.03


def test_narrow_focus_keeps_two_liked_and_can_follow_a_chosen_topic():
    liked = ("农业", "追星", "综艺", "科技", "体育", "生活")
    neutral = ("教育", "健康")
    disliked = ("财经", "出行")
    original = (liked, neutral, disliked)
    empty = narrow_focus(original, {})
    assert empty[0] == frozenset({"农业", "追星"})
    assert empty[2] == frozenset(disliked)
    assert len(empty[0] | empty[1] | empty[2]) == 10
    counts = {topic: 0 for topic in ("综艺", "追星", "生活", "科技", "农业", "体育", "教育", "健康", "财经", "出行")}
    counts["财经"] = 8
    counts["出行"] = 5
    counts["综艺"] = 1
    chosen = narrow_focus(original, counts)
    assert chosen[0] == frozenset({"财经", "出行"})
    assert "财经" not in chosen[2] and "出行" not in chosen[2]
    assert len(chosen[0]) == 2 and len(chosen[2]) == 2


def test_specialized_attention_starts_broad_and_keeps_the_same_view_totals():
    posts = load_feed_posts(EVENTS)
    with PEOPLE.open(encoding="utf-8-sig") as handle:
        agent_ids = [line.split(",", 1)[0] for line in handle.read().splitlines()[1:41]]
    prefs = load_topic_prefs(PREFS, agent_ids)
    broad = build_feed_plan(posts, prefs, np.random.default_rng(3))
    focused = build_feed_plan(posts, prefs, np.random.default_rng(3), specialize=True)
    assert np.array_equal(np.bincount(broad.view_agent), np.bincount(focused.view_agent))
    assert np.array_equal(broad.daily_views, focused.daily_views)

    def width(plan, day):
        return [text.count("|") + 1 for row_day, _agent, text in plan.focus_rows if row_day == day]

    assert set(width(broad, 1)) == {6}
    assert set(width(broad, 20)) == {6}
    assert set(width(focused, 1)) == {6}
    assert set(width(focused, 2)) == {2}
    assert set(width(focused, 20)) == {2}
