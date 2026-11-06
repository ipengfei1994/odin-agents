"""评论补额、评论率追逐和计算层的缩小步。"""

import numpy as np

from odin_sim.society.feed_run import (
    CHASE_MIN_VIEWS,
    COMMENT_CAP_BONUS,
    COMMENT_RATE,
    EPSILON,
    FeedPost,
    TOPICS,
    _chase_sequels,
    build_feed_plan,
    comment_urge,
    humanize_delta,
    run_feed_opinions,
    _plan_from_rows,
)


def _post(index, topic, stance, day=1, parent_index=-1, parent_id=""):
    return FeedPost(
        f"E{index}", day, topic, "题", "正文", topic, stance, parent_id, parent_index,
    )


def test_human_step_is_smaller_and_resists_leaving_the_start():
    current = np.zeros((1, 2))
    anchor = np.zeros((1, 2))
    delta = np.array([[0.20, 0.0]])
    scaled = humanize_delta(delta, current, anchor, np.array([0.50]))
    assert abs(float(scaled[0, 0])) < 0.20
    assert scaled[0, 0] > 0
    pulled = humanize_delta(
        np.array([[-0.10, 0.0]]),
        np.array([[0.20, 0.0]]),
        np.array([[0.0, 0.0]]),
        np.array([0.50]),
    )
    left = humanize_delta(
        np.array([[0.10, 0.0]]),
        np.array([[0.20, 0.0]]),
        np.array([[0.0, 0.0]]),
        np.array([0.50]),
    )
    assert abs(float(pulled[0, 0])) > abs(float(left[0, 0]))
    assert humanize_delta(delta, current, anchor, None)[0, 0] == np.float64(0.20)


def test_speaking_urge_peaks_near_the_post_and_drops_past_epsilon():
    close = comment_urge(EPSILON / 2, 0, 0.6, 0.6, 0.0)
    far = comment_urge(EPSILON + 0.1, 0, 0.6, 0.6, 0.0)
    same = comment_urge(0.0, 0, 0.6, 0.6, 0.0)
    assert close > same > far


def test_sequel_inherits_the_parent_with_the_higher_comment_ratio():
    posts = [
        _post(0, "综艺", 0.40, day=1),
        _post(1, "综艺", -0.20, day=1),
        _post(2, "综艺", 0.05, day=2, parent_index=0, parent_id="E0"),
    ]
    exposure = np.array([100.0, 100.0, 0.0])
    comments = np.array([10.0, 70.0, 0.0])
    rows = _chase_sequels(posts, np.array([0.40, -0.20, 0.05]), exposure, comments, 2)
    assert len(rows) == 1
    assert rows[0]["parent_id"] == "E1"
    assert rows[0]["retargeted"]
    assert posts[2].parent_index == 1
    assert posts[2].stance < 0.05
    assert posts[2].stance > -0.20
    assert rows[0]["comment_view_ratio"] == 0.70
    quiet = _chase_sequels(
        [_post(0, "综艺", 0.1, day=1), _post(1, "综艺", 0.0, day=2, parent_index=0, parent_id="E0")],
        np.array([0.1, 0.0]),
        np.array([CHASE_MIN_VIEWS - 1, 0.0]),
        np.array([5.0, 0.0]),
        2,
    )
    assert quiet == []


def test_extra_comments_stop_at_six_and_raise_the_rate():
    posts = [_post(index, TOPICS[index % 10], 0.05, day=1) for index in range(12)]
    prefs = [(TOPICS[:6], TOPICS[6:8], TOPICS[8:])]
    traits = np.array([[0.8, 0.4, 0.8, 0.10]])
    initial = np.zeros((1, 10))
    plan = build_feed_plan(
        posts, prefs, np.random.default_rng(0), days=1,
        traits=traits, initial_opinions=initial,
    )
    assert int(plan.view_comment.sum()) <= int(plan.view_day.size)
    assert plan.extra_comments <= COMMENT_CAP_BONUS
    bare = build_feed_plan(posts, prefs, np.random.default_rng(0), days=1)
    assert plan.extra_comments >= 0
    assert int(plan.view_comment.sum()) >= int(bare.view_comment.sum())
    assert abs(float(bare.view_comment.mean()) - COMMENT_RATE) < 0.25 or bare.view_day.size < 30


def test_open_person_can_still_cross_the_cognitive_threshold():
    current = np.zeros((1, 1))
    delta = np.array([[0.21]])
    scaled = humanize_delta(delta, current, current, np.array([0.92]))
    assert float(scaled[0, 0]) > 0.15
    held = humanize_delta(delta, current, current, np.array([0.55]))
    assert float(held[0, 0]) < float(scaled[0, 0])


def test_human_reception_does_not_finish_a_one_step_jump():
    posts = [_post(0, "综艺", 0.20)]
    views = [(1, 0, 1, 0, 0, True, False)]
    plan = _plan_from_rows(np.ones(1, dtype=int), [], views)
    start = np.zeros((1, 10))
    plain = run_feed_opinions(
        start, start, plan, posts, cognitive=False, days=1, reception=np.array([0.50]),
    )
    assert 0 < plain["traj"][1, 0, 0] < 0.20
    assert plain["debate_rounds"] == [0]
