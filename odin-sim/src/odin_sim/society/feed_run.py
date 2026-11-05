"""二十天信息流上的两档实验。

每天发出 30 条帖子，话题从五个加到十个。大约三分之二的帖子同时牵动两个话题。
每天给每人推 30 条，本人当天最多打开 18 条。
同一个话题当天只被帖子拉动一次：按打开顺序，取离得够近的最后一条。
交叉帖会在两个话题上各看一次。评论过同一条帖子的人再按有界信任争论到几乎不动，然后才到下一天。
实验二只在「看帖子」走得超过阈值的那一步上，用 Friedkin–Johnsen 混进最初意见。
争论本身不再套这层，否则大步会被来回拉住，这一天停不下来。

不调用语言模型，也不做治理。喜好来自 person_topic_pref.csv，不从职业推。
专一化时，这张表只用于第 1 天。之后喜欢收到此人打开最多的两个话题，每天打开的条数不变。
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass

import numpy as np

from .event_run import (
    EPSILON,
    LAMBDA_FJ,
    TAU_LARGE,
    apply_friedkin,
    prepare_residents,
)
from .loader import open_streams

TOPICS = (
    "综艺", "追星", "生活", "科技", "农业",
    "体育", "教育", "健康", "财经", "出行",
)
DAYS = 20
PUSH_SIZE = 30
CLICK_RATE = 0.70
COMMENT_RATE = 0.35
EMO_STEP = 0.02
DEBATE_ROUNDS = 100
DEBATE_TOL = 1e-3
# 在原来每天 6、4、3、2、1 条上放大。最上档放到 18。每天实际发出 30 条。
# 20 天不重复看的话，分别是 360、160、120、80、40 条。
VIEW_SPEC = (
    (18, 0.05),
    (8, 0.25),
    (6, 0.30),
    (4, 0.30),
    (2, 0.10),
)
PUSH_QUOTA = (("liked", 0, 18), ("neutral", 1, 9), ("disliked", 2, 3))
FOCUS_SIZE = 2
TOPIC_INDEX = {name: index for index, name in enumerate(TOPICS)}


@dataclass(frozen=True)
class FeedPost:
    event_id: str
    day: int
    module: str
    title: str
    body: str
    topic: str
    stance: float
    parent_id: str
    parent_index: int
    secondary_topic: str = ""


@dataclass
class FeedPlan:
    daily_views: np.ndarray
    push_day: np.ndarray
    push_agent: np.ndarray
    push_slot: np.ndarray
    push_post: np.ndarray
    push_bucket: np.ndarray
    push_clicked: np.ndarray
    focus_rows: list
    view_day: np.ndarray
    view_agent: np.ndarray
    view_order: np.ndarray
    view_post: np.ndarray
    view_bucket: np.ndarray
    view_clicked: np.ndarray
    view_comment: np.ndarray


def load_feed_posts(path):
    raw = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            raw.append({
                "event_id": row["event_id"].strip(),
                "day": int(row["day"]),
                "module": row["module"].strip(),
                "title": row["title"].strip(),
                "body": row["body"].strip(),
                "topic": row["topic"].strip(),
                "stance": float(row["stance"]),
                "parent_id": (row.get("parent_id") or "").strip(),
                "secondary_topic": (row.get("secondary_topic") or "").strip(),
            })
    ids = {item["event_id"]: index for index, item in enumerate(raw)}
    posts = []
    for item in raw:
        parent_id = item["parent_id"]
        if item["topic"] not in TOPIC_INDEX:
            raise ValueError(f"事件话题不在 {TOPICS} 里：{item['topic']}")
        secondary = item["secondary_topic"]
        if secondary and (secondary not in TOPIC_INDEX or secondary == item["topic"]):
            raise ValueError(f"{item['event_id']} 的交叉话题不对：{secondary}")
        if parent_id and parent_id not in ids:
            raise ValueError(f"{item['event_id']} 的 parent_id 找不到：{parent_id}")
        posts.append(FeedPost(
            event_id=item["event_id"],
            day=item["day"],
            module=item["module"],
            title=item["title"],
            body=item["body"],
            topic=item["topic"],
            stance=item["stance"],
            parent_id=parent_id,
            parent_index=ids[parent_id] if parent_id else -1,
            secondary_topic=secondary,
        ))
    return posts


def load_topic_prefs(path, agent_ids):
    found = {}
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            liked = tuple(part.strip() for part in row["liked"].split("|") if part.strip())
            neutral = tuple(part.strip() for part in row["neutral"].split("|") if part.strip())
            disliked = tuple(part.strip() for part in row["disliked"].split("|") if part.strip())
            found[row["agent_id"].strip()] = (liked, neutral, disliked)
    prefs = []
    for agent_id in agent_ids:
        if agent_id not in found:
            raise ValueError(f"{agent_id} 没有话题喜好")
        liked, neutral, disliked = found[agent_id]
        named = set(liked) | set(neutral) | set(disliked)
        if len(liked) != 6 or len(neutral) != 2 or len(disliked) != 2 or named != set(TOPICS):
            raise ValueError(f"{agent_id} 的话题喜好不是 6 喜欢、2 不关注、2 不喜欢")
        prefs.append((liked, neutral, disliked))
    return prefs


def assign_daily_views(n_agents, rng):
    """按份额取整，余数补给小数部分最大的档，再打乱。"""
    raw = [share * n_agents for _count, share in VIEW_SPEC]
    floors = [int(math.floor(value)) for value in raw]
    leftover = int(n_agents - sum(floors))
    order = sorted(range(len(VIEW_SPEC)), key=lambda index: raw[index] - floors[index], reverse=True)
    counts = floors[:]
    for extra in range(leftover):
        counts[order[extra % len(VIEW_SPEC)]] += 1
    values = []
    for (count, _share), times in zip(VIEW_SPEC, counts):
        values.extend([count] * times)
    assigned = np.asarray(values, dtype=int)
    rng.shuffle(assigned)
    return assigned


def _bucket_code(topic, liked, neutral, disliked):
    if topic in liked:
        return 0
    if topic in neutral:
        return 1
    return 2


def _weighted_sample(rng, items, weights, k):
    pool = list(items)
    weight = np.asarray(weights, dtype=float)
    if k >= len(pool):
        rng.shuffle(pool)
        return pool
    chosen = []
    for _ in range(k):
        total = float(weight.sum())
        if total <= 0 or not np.isfinite(total):
            index = int(rng.integers(0, len(pool)))
        else:
            index = int(rng.choice(len(pool), p=weight / total))
        chosen.append(pool.pop(index))
        weight = np.delete(weight, index)
    return chosen


def _post_weight(post, exposure, parent_exposure, day):
    weight = math.log1p(float(exposure))
    weight += 2.0 if post.day == day else 0.15
    if post.parent_index >= 0:
        weight += math.log1p(float(parent_exposure))
    return weight


def _assemble_feed(rng, posts, by_topic, available, seen, pref, exposure, day):
    liked, neutral, disliked = pref
    topics = {"liked": liked, "neutral": neutral, "disliked": disliked}
    used = set()
    chosen = []
    for name, code, quota in PUSH_QUOTA:
        candidates = []
        weights = []
        for topic in sorted(topics[name], key=TOPIC_INDEX.__getitem__):
            for index in by_topic[topic]:
                if index not in available or index in seen or index in used:
                    continue
                post = posts[index]
                parent_exposure = exposure[post.parent_index] if post.parent_index >= 0 else 0.0
                candidates.append(index)
                weights.append(_post_weight(post, exposure[index], parent_exposure, day))
        for index in _weighted_sample(rng, candidates, weights, quota):
            used.add(index)
            chosen.append((index, code))
    if len(chosen) < PUSH_SIZE:
        rest = [index for index in sorted(available) if index not in seen and index not in used]
        rng.shuffle(rest)
        for index in rest:
            if len(chosen) >= PUSH_SIZE:
                break
            chosen.append((index, _bucket_code(posts[index].topic, liked, neutral, disliked)))
    rng.shuffle(chosen)
    return chosen[:PUSH_SIZE]


def narrow_focus(original, counts, width=FOCUS_SIZE):
    """按已经打开的条数，把喜欢收到最多的两个话题。条数一样时，沿用此人第 1 天自己的顺序。"""
    liked0, neutral0, disliked0 = original
    liked_order = tuple(liked0)
    neutral_order = tuple(neutral0)
    disliked_order = tuple(disliked0)
    order = {
        topic: index
        for index, topic in enumerate(liked_order + neutral_order + disliked_order)
    }
    ranked = sorted(TOPICS, key=lambda topic: (-int(counts.get(topic, 0)), order[topic]))
    chosen = [topic for topic in ranked if counts.get(topic, 0) > 0][:width]
    for topic in liked_order:
        if len(chosen) >= width:
            break
        if topic not in chosen:
            chosen.append(topic)
    liked = set(chosen)
    neutral_set = set(neutral_order)
    disliked = set(disliked_order) - liked
    rest = [topic for topic in TOPICS if topic not in liked and topic not in disliked]
    rest.sort(key=lambda topic: (
        int(counts.get(topic, 0)),
        0 if topic in neutral_set else 1,
        order[topic],
    ))
    while len(disliked) < 2 and rest:
        disliked.add(rest.pop(0))
    neutral = frozenset(topic for topic in TOPICS if topic not in liked and topic not in disliked)
    return frozenset(liked), neutral, frozenset(disliked)


def build_feed_plan(posts, prefs, rng, days=DAYS, specialize=False):
    """先排好推送、点击和评论。两档实验共用这一份，不再重新抽。

    specialize 为真时，第 1 天仍用表里的喜好。当天看完之后，喜欢收到此人打开最多的两个话题。
    每人每天打开的条数不变。
    """
    n_agents = len(prefs)
    daily = assign_daily_views(n_agents, rng)
    by_topic = {topic: [] for topic in TOPICS}
    for index, post in enumerate(posts):
        by_topic[post.topic].append(index)
    available_on = {
        day: [index for index, post in enumerate(posts) if post.day <= day]
        for day in range(1, days + 1)
    }
    seen = [set() for _ in range(n_agents)]
    exposure = np.zeros(len(posts), dtype=float)
    current = list(prefs)
    opened = [dict.fromkeys(TOPICS, 0) for _ in range(n_agents)]
    focus_rows = []
    push_rows = []
    view_rows = []
    for day in range(1, days + 1):
        available = set(available_on[day])
        watched_today = []
        for agent, pref in enumerate(current):
            focus_rows.append((day, agent, "|".join(sorted(pref[0], key=TOPIC_INDEX.__getitem__))))
            feed = _assemble_feed(rng, posts, by_topic, available, seen[agent], pref, exposure, day)
            clicked = rng.random(len(feed)) < CLICK_RATE if feed else np.zeros(0, dtype=bool)
            for slot, ((post_index, bucket), click) in enumerate(zip(feed, clicked)):
                push_rows.append((day, agent, slot, int(post_index), int(bucket), bool(click)))
            watched = [feed[index] for index in range(len(feed)) if clicked[index]]
            quota = int(daily[agent])
            if len(watched) < quota:
                for index in range(len(feed)):
                    if not clicked[index]:
                        watched.append(feed[index])
                    if len(watched) >= quota:
                        break
            click_by_post = {
                post_index: bool(click) for (post_index, _bucket), click in zip(feed, clicked)
            }
            for order, (post_index, bucket) in enumerate(watched[:quota], start=1):
                comment = bool(rng.random() < COMMENT_RATE)
                view_rows.append((
                    day, agent, order, int(post_index), int(bucket), click_by_post[post_index], comment,
                ))
                seen[agent].add(post_index)
                watched_today.append(post_index)
                opened[agent][posts[post_index].topic] += 1
        for post_index in watched_today:
            exposure[post_index] += 1.0
        if specialize:
            current = [narrow_focus(prefs[agent], opened[agent]) for agent in range(n_agents)]
    plan = _plan_from_rows(daily, push_rows, view_rows)
    plan.focus_rows = focus_rows
    return plan


def _plan_from_rows(daily, push_rows, view_rows):
    def columns(rows, width):
        if not rows:
            return [np.zeros(0, dtype=int) for _ in range(width)]
        data = list(zip(*rows))
        return [np.asarray(column) for column in data]

    push = columns(push_rows, 6)
    view = columns(view_rows, 7)
    return FeedPlan(
        daily_views=np.asarray(daily, dtype=int),
        push_day=push[0].astype(int),
        push_agent=push[1].astype(int),
        push_slot=push[2].astype(int),
        push_post=push[3].astype(int),
        push_bucket=push[4].astype(int),
        push_clicked=push[5].astype(bool),
        view_day=view[0].astype(int),
        view_agent=view[1].astype(int),
        view_order=view[2].astype(int),
        view_post=view[3].astype(int),
        view_bucket=view[4].astype(int),
        view_clicked=view[5].astype(bool),
        view_comment=view[6].astype(bool),
        focus_rows=[],
    )


def emotion_after_feed(emotion, plan):
    """喜欢的帖子让心情上升，不喜欢的下降，不关注的不动。不进意见公式。"""
    updated = np.array(emotion, dtype=float, copy=True)
    liked = plan.view_bucket == 0
    disliked = plan.view_bucket == 2
    np.add.at(updated, plan.view_agent[liked], EMO_STEP)
    np.add.at(updated, plan.view_agent[disliked], -EMO_STEP)
    return np.clip(updated, -1.0, 1.0)


def content_delta(opinions, day_agent, day_order, day_post, posts, epsilon):
    """每个话题只走一步：按打开顺序，取当天离得够近的最后一条帖子。"""
    start = np.asarray(opinions, dtype=float)
    latest_order = {}
    latest_stance = {}
    order = np.argsort(day_order, kind="mergesort")
    for index in order:
        agent = int(day_agent[index])
        post = posts[int(day_post[index])]
        dims = [TOPIC_INDEX[post.topic]]
        if post.secondary_topic:
            dims.append(TOPIC_INDEX[post.secondary_topic])
        seq = int(day_order[index])
        for dim in dims:
            if abs(post.stance - float(start[agent, dim])) >= float(epsilon):
                continue
            key = (agent, dim)
            if seq >= latest_order.get(key, -1):
                latest_order[key] = seq
                latest_stance[key] = float(post.stance)
    delta = np.zeros_like(start)
    for (agent, dim), stance in latest_stance.items():
        delta[agent, dim] = stance - float(start[agent, dim])
    return delta


def peer_delta(opinions, groups, epsilon):
    """评论同一条帖子的人，把距离小于 ε 的同伴和自己一起平均。

    反复争论时如果再不把自己算进去，两个人会互相换位，停不下来。
    帖子的立场已经在看的那一步写过，这里不再加一次。
    """
    acc = np.zeros_like(opinions, dtype=float)
    count = np.zeros(opinions.shape, dtype=np.int32)
    for members, dim in groups:
        if len(members) < 2:
            continue
        position = opinions[members, dim]
        gap = np.abs(position[:, None] - position[None, :])
        mask = gap < float(epsilon)
        neighbors = mask.sum(axis=1)
        valid = neighbors > 1
        if not np.any(valid):
            continue
        peer_sum = mask.astype(float) @ position
        chosen = members[valid]
        acc[chosen, dim] += peer_sum[valid] / neighbors[valid] - position[valid]
        count[chosen, dim] += 1
    delta = np.zeros_like(opinions, dtype=float)
    hit = count > 0
    delta[hit] = acc[hit] / count[hit]
    return delta


def _comment_groups(agent, post, comment, posts):
    buckets = {}
    for index in np.flatnonzero(comment):
        post_index = int(post[index])
        buckets.setdefault(post_index, []).append(int(agent[index]))
    groups = []
    for post_index in sorted(buckets):
        members = buckets[post_index]
        unique = np.unique(np.asarray(members, dtype=int))
        if unique.size < 2:
            continue
        post = posts[post_index]
        dims = [TOPIC_INDEX[post.topic]]
        if post.secondary_topic:
            dims.append(TOPIC_INDEX[post.secondary_topic])
        for dim in dims:
            groups.append((unique, dim, post_index))
    return groups


def _edge_count(opinions, groups, epsilon, collect):
    """同一条帖子上，两个话题各算一次邻居，边只记一对人一次。"""
    pairs = {}
    for members, dim, post_index in groups:
        position = opinions[members, dim]
        gap = np.abs(position[:, None] - position[None, :])
        left, right = np.triu_indices(len(members), k=1)
        close = gap[left, right] < float(epsilon)
        bucket = pairs.setdefault(post_index, set())
        for a, b in zip(left[close], right[close]):
            bucket.add((int(members[a]), int(members[b])))
    total = sum(len(found) for found in pairs.values())
    rows = []
    if collect:
        for post_index, found in pairs.items():
            for left, right in found:
                rows.append((left, right, post_index))
    return total, rows if collect else None


def run_feed_opinions(opinions, initial, plan, posts, *, cognitive, lam=LAMBDA_FJ, tau=TAU_LARGE,
                      epsilon=EPSILON, days=DAYS, detail=False):
    current = np.array(opinions, dtype=float, copy=True)
    anchor = np.asarray(initial, dtype=float)
    traj = np.empty((days + 1, current.shape[0], current.shape[1]), dtype=float)
    traj[0] = current
    judgments = []
    judgment_count = 0
    edge_count = 0
    edge_rows = [] if detail else None
    content_moves = 0
    debate_rounds = []
    for day in range(1, days + 1):
        picked = plan.view_day == day
        delta = content_delta(
            current, plan.view_agent[picked], plan.view_order[picked], plan.view_post[picked], posts, epsilon,
        )
        content_moves += int(np.count_nonzero(delta))
        if cognitive:
            delta, rows = apply_friedkin(current, anchor, delta, lam, tau)
            judgment_count += len(rows)
            if detail:
                judgments.extend((day, "read", 0, agent, dim, rule, applied) for agent, dim, rule, applied in rows)
        current = np.clip(current + delta, -1.0, 1.0)
        groups = _comment_groups(plan.view_agent[picked], plan.view_post[picked], plan.view_comment[picked], posts)
        counted, _pairs = _edge_count(current, groups, epsilon, False)
        edge_count += counted
        peer_groups = [(members, dim) for members, dim, _post in groups]
        used_rounds = 0
        for _round in range(1, DEBATE_ROUNDS + 1):
            delta = peer_delta(current, peer_groups, epsilon)
            max_abs = float(np.max(np.abs(delta))) if delta.size else 0.0
            if max_abs < DEBATE_TOL:
                break
            used_rounds = _round
            # 争论不再套认知层。每一轮都把大步拉回最初意见时，同伴下一轮又把人拉开，争论停不住。
            current = np.clip(current + delta, -1.0, 1.0)
        debate_rounds.append(used_rounds)
        traj[day] = current
    return {
        "traj": traj,
        "judgments": judgment_count,
        "judgment_rows": judgments if detail else None,
        "edges": edge_count,
        "edge_rows": edge_rows,
        "content_moves": content_moves,
        "debate_rounds": debate_rounds,
    }


def run_feed_seed(data_path, events_path, prefs_path, seed, *, detail=False, days=DAYS, specialize=False):
    posts = load_feed_posts(events_path)
    residents, cfg = prepare_residents(data_path, seed, steps=days, topics=TOPICS)
    prefs = load_topic_prefs(prefs_path, [resident.agent_id for resident in residents])
    rng = open_streams(seed)["dynamics"]
    plan = build_feed_plan(posts, prefs, rng, days=days, specialize=specialize)
    opinions = np.stack([resident.state.opinions for resident in residents])
    initial = np.stack([resident.state.opinions_init for resident in residents])
    emotion0 = np.array([resident.state.emotion for resident in residents], dtype=float)
    emotion1 = emotion_after_feed(emotion0, plan)
    plain = run_feed_opinions(opinions, initial, plan, posts, cognitive=False, detail=detail, days=days)
    gated = run_feed_opinions(opinions, initial, plan, posts, cognitive=True, detail=detail, days=days)
    return {
        "residents": residents,
        "posts": posts,
        "plan": plan,
        "cfg": cfg,
        "emotion0": emotion0,
        "emotion1": emotion1,
        "plain": plain,
        "gated": gated,
    }
