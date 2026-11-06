"""二十天信息流上的四组实验。

每天发出 30 条帖子，话题从五个加到十个。大约三分之二的帖子同时牵动两个话题。
每天给每人推 30 条，本人当天最多打开 18 条。
同一个话题当天只被帖子拉动一次：按打开顺序，取离得够近的最后一条。
交叉帖会在两个话题上各看一次。评论过同一条帖子的人再争论，然后才到下一天。
实验二只在「看帖子」走得超过阈值的那一步上，用 Friedkin–Johnsen 混进最初意见。
争论本身不再套这层，否则大步会被来回拉住，这一天停不下来。
实验三、实验四在同一份打开记录上按组合门替换推荐位。治理不改公式，也不另加一条曝光。

不调用语言模型。喜好来自 person_topic_pref.csv，不从职业推。
专一化时，这张表只用于第 1 天。之后喜欢收到此人打开最多的两个话题，每天打开的条数不变。

这一轮在规则层加了三件事。评论在原来的抽签之外，每人每天最多再补 6 条。
后续帖追逐前作的评论率：观看够多、评论相对观看也多的原帖，第二天的改写贴就改挂到它上面，立场也往它靠。
计算层不再一次跳到帖子或同伴均值：开放的人多走一点，尽责、看重传统的人留一手，离开最初意见时再收一截，争论只来回几轮。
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
from .feed_governance import plan_feed_governance
from .feed_observe import judge_governance_delta
from .loader import open_streams

TOPICS = (
    "综艺", "追星", "生活", "科技", "农业",
    "体育", "教育", "健康", "财经", "出行",
)
DAYS = 20
PUSH_SIZE = 30
CLICK_RATE = 0.70
COMMENT_RATE = 0.35
# 在 35% 抽签之外，每人每天最多再评论 6 条已经打开、但没抽中的帖子。
COMMENT_CAP_BONUS = 6
URGE_FLOOR = 0.55
# 前作至少被看过这么多次，评论率才用来决定后续帖，避免个位数观看把比例抬爆。
CHASE_MIN_VIEWS = 20
# 旧权重只加 log(1+前作观看)。这里把评论量和评论率再乘上更大的系数。
CHASE_WEIGHT = 6.0
EMO_STEP = 0.02
DEBATE_ROUNDS = 100
# 计算层出场时，争论不再磨到几乎不动。人通常来回几句就离开帖子。
HUMAN_DEBATE_ROUNDS = 4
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
    extra_comments: int = 0
    chase_rows: list | None = None
    resolved_posts: list | None = None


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


def _post_weight(post, exposure, parent_views, parent_comments, day):
    """当天新帖更显眼。旧帖按被看过的次数加重。

    后续帖再按前作的观看加重。前作评论多、而且评论人数相对观看人数也高时，
    再乘上 CHASE_WEIGHT，比只看观看次数更倾向把这条改写推出去。
    """
    weight = math.log1p(float(exposure))
    weight += 2.0 if post.day == day else 0.15
    if post.parent_index >= 0:
        views = float(parent_views)
        comments = float(parent_comments)
        ratio = comments / views if views > 0 else 0.0
        weight += math.log1p(views)
        weight += CHASE_WEIGHT * math.log1p(comments) * (0.35 + ratio)
    return weight


def reception_from_residents(residents):
    """计算层愿意走多少。开放度把步子放大，尽责和传统价值观把步子留住。

    返回值大约在 0.55 到 0.92。1 表示照单全收，这一层不取到 1。
    """
    values = []
    for resident in residents:
        openness = float(resident.persona.big5["O"])
        conscientious = float(resident.persona.big5["C"])
        tradition = float(resident.persona.values["tradition"])
        value = 0.62 + 0.28 * openness - 0.12 * conscientious - 0.60 * (tradition - 0.10)
        values.append(float(np.clip(value, 0.55, 0.92)))
    return np.asarray(values, dtype=float)


def comment_urge(gap, bucket, openness, extraversion, social_proof=0.0):
    """想不想把多出来的那几条评论用在这条帖子上。

    离帖子不远不近时最想说话。已经离过 ε 的帖子默认滑过去。
    喜欢的话题更想说，不喜欢的少说一点。外向和开放的人更常开口。
    前作或这条帖子已经有较高的评论率时，再加一截从众。
    """
    distance = abs(float(gap))
    if distance >= EPSILON:
        near = 0.08
    else:
        unit = distance / EPSILON
        near = 0.20 + 0.90 * (4.0 * unit * (1.0 - unit))
    bucket_term = (0.15, 0.0, -0.12)[int(bucket)]
    return (
        near
        + bucket_term
        + 0.25 * float(openness)
        + 0.20 * float(extraversion)
        + 0.40 * float(social_proof)
    )


def humanize_delta(delta, current, anchor, reception):
    """计算层不一次跳到提议。

    离开最初意见的步子再乘 0.90，靠近最初意见的步子略少打折，但不超过提议的 0.96。
    提议已经接近 ε 时再犹豫一截。开放的人仍可能走出大于 0.15 的步，留给认知层。
    谨慎的人自己就停在 0.15 以下。reception 为空时原样返回，方便旧的机械测试。
    """
    if reception is None:
        return delta
    applied = np.array(delta, dtype=float, copy=True)
    scale = np.asarray(reception, dtype=float)
    if scale.ndim == 1:
        scale = scale[:, None]
    toward = applied * (np.asarray(anchor, dtype=float) - np.asarray(current, dtype=float)) > 0
    factor = np.where(toward, np.minimum(scale * 1.08, 0.96), scale * 0.90)
    gap = np.abs(applied)
    hesitate = 1.0 - 0.08 * np.clip(gap / EPSILON, 0.0, 1.0)
    return applied * factor * hesitate


def _catalog_stance(posts):
    return np.asarray([post.stance for post in posts], dtype=float)


def _chase_sequels(working, catalog_stance, exposure, comments, day):
    """把当天的改写贴挂到同话题里评论率最高的前作上，并把立场往那条原帖拉。

    评分是（评论人数 / 观看人数）× log(1+评论人数)。观看不足的帖子不参加，
    避免一两个人把比例拉满。没有够格的前作时，改写贴保持稿子里的父帖和立场。
    """
    rows = []
    if day < 2:
        return rows
    previous = {topic: [] for topic in TOPICS}
    for index, post in enumerate(working):
        if post.day < day:
            previous[post.topic].append(index)
    for index, post in enumerate(working):
        if post.day != day or post.parent_index < 0:
            continue
        best = None
        best_score = 0.0
        for candidate in previous[post.topic]:
            views = float(exposure[candidate])
            if views < CHASE_MIN_VIEWS:
                continue
            noted = float(comments[candidate])
            ratio = noted / views
            score = ratio * math.log1p(noted)
            if score > best_score:
                best_score = score
                best = (candidate, views, noted, ratio, score)
        if best is None:
            continue
        parent_index, views, noted, ratio, score = best
        parent = working[parent_index]
        inherit = min(0.85, 0.35 + 1.15 * ratio)
        stance = (1.0 - inherit) * float(catalog_stance[index]) + inherit * float(parent.stance)
        stance = float(np.clip(stance, -1.0, 1.0))
        working[index] = FeedPost(
            event_id=post.event_id,
            day=post.day,
            module=post.module,
            title=post.title,
            body=post.body,
            topic=post.topic,
            stance=stance,
            parent_id=parent.event_id,
            parent_index=parent_index,
            secondary_topic=post.secondary_topic,
        )
        rows.append({
            "day": int(day),
            "event_id": post.event_id,
            "topic": post.topic,
            "catalog_parent": post.parent_id,
            "parent_id": parent.event_id,
            "catalog_stance": float(catalog_stance[index]),
            "parent_stance": float(parent.stance),
            "stance": stance,
            "inherit": float(inherit),
            "parent_views": int(views),
            "parent_comments": int(noted),
            "comment_view_ratio": float(ratio),
            "score": float(score),
            "retargeted": parent.event_id != post.parent_id,
        })
    return rows


def _ratio(views, noted):
    if float(views) < CHASE_MIN_VIEWS:
        return 0.0
    return float(noted) / float(views)


def _social_proof(post, index, exposure, comments):
    """这条帖子自己的评论率，和它前作的评论率，取更高的那个。观看太少时当作 0。"""
    own = _ratio(exposure[index], comments[index])
    parent = _ratio(exposure[post.parent_index], comments[post.parent_index]) if post.parent_index >= 0 else 0.0
    return max(own, parent)


def _assemble_feed(rng, posts, by_topic, available, seen, pref, exposure, comments, day):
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
                parent_views = exposure[post.parent_index] if post.parent_index >= 0 else 0.0
                parent_comments = comments[post.parent_index] if post.parent_index >= 0 else 0.0
                candidates.append(index)
                weights.append(_post_weight(post, exposure[index], parent_views, parent_comments, day))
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


def build_feed_plan(posts, prefs, rng, days=DAYS, specialize=False, traits=None, initial_opinions=None):
    """先排好推送、点击和评论。四组实验共用这一份，不再重新抽。

    specialize 为真时，第 1 天仍用表里的喜好。当天看完之后，喜欢收到此人打开最多的两个话题。
    每人每天打开的条数不变。

    每天开始前，改写贴按前一天为止的评论率改挂父帖。traits 给了的时候，
    每人在 35% 抽签之后还可以按想说的程度再补最多 6 条评论。补评论用初始意见，
    不用仿真中途的意见，这样四组的评论名单仍然相同。
    """
    n_agents = len(prefs)
    daily = assign_daily_views(n_agents, rng)
    working = list(posts)
    catalog_stance = _catalog_stance(posts)
    by_topic = {topic: [] for topic in TOPICS}
    for index, post in enumerate(working):
        by_topic[post.topic].append(index)
    available_on = {
        day: [index for index, post in enumerate(working) if post.day <= day]
        for day in range(1, days + 1)
    }
    seen = [set() for _ in range(n_agents)]
    exposure = np.zeros(len(working), dtype=float)
    comment_counts = np.zeros(len(working), dtype=float)
    current = list(prefs)
    opened = [dict.fromkeys(TOPICS, 0) for _ in range(n_agents)]
    focus_rows = []
    push_rows = []
    view_rows = []
    chase_rows = []
    extra_comments = 0
    use_traits = traits is not None and initial_opinions is not None
    for day in range(1, days + 1):
        chase_rows.extend(_chase_sequels(working, catalog_stance, exposure, comment_counts, day))
        available = set(available_on[day])
        watched_today = []
        commented_today = []
        for agent, pref in enumerate(current):
            focus_rows.append((day, agent, "|".join(sorted(pref[0], key=TOPIC_INDEX.__getitem__))))
            feed = _assemble_feed(
                rng, working, by_topic, available, seen[agent], pref, exposure, comment_counts, day,
            )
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
            chosen = watched[:quota]
            flags = [bool(rng.random() < COMMENT_RATE) for _item in chosen]
            if use_traits:
                spare = []
                for order, ((post_index, bucket), flag) in enumerate(zip(chosen, flags), start=1):
                    if flag:
                        continue
                    post = working[post_index]
                    gap = float(initial_opinions[agent, TOPIC_INDEX[post.topic]]) - float(post.stance)
                    urge = comment_urge(
                        gap,
                        bucket,
                        traits[agent, 0],
                        traits[agent, 2],
                        _social_proof(post, post_index, exposure, comment_counts),
                    )
                    spare.append((urge, order, post_index))
                spare.sort(key=lambda item: (-item[0], item[1]))
                added = 0
                for urge, order, _post_index in spare:
                    if added >= COMMENT_CAP_BONUS or urge < URGE_FLOOR:
                        break
                    flags[order - 1] = True
                    added += 1
                extra_comments += added
            for order, ((post_index, bucket), comment) in enumerate(zip(chosen, flags), start=1):
                view_rows.append((
                    day, agent, order, int(post_index), int(bucket), click_by_post[post_index], comment,
                ))
                seen[agent].add(post_index)
                watched_today.append(post_index)
                opened[agent][working[post_index].topic] += 1
                if comment:
                    commented_today.append(post_index)
        for post_index in watched_today:
            exposure[post_index] += 1.0
        for post_index in commented_today:
            comment_counts[post_index] += 1.0
        if specialize:
            current = [narrow_focus(prefs[agent], opened[agent]) for agent in range(n_agents)]
    plan = _plan_from_rows(daily, push_rows, view_rows)
    plan.focus_rows = focus_rows
    plan.extra_comments = int(extra_comments)
    plan.chase_rows = chase_rows
    plan.resolved_posts = working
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


def content_delta(opinions, day_agent, day_order, day_post, posts, epsilon, source=None):
    """每个话题只走一步：按打开顺序，取当天离得够近的最后一条帖子。"""
    start = np.asarray(opinions, dtype=float)
    latest_order = {}
    latest_stance = {}
    latest_post = {}
    order = np.argsort(day_order, kind="mergesort")
    for index in order:
        agent = int(day_agent[index])
        post_index = int(day_post[index])
        post = posts[post_index]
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
                latest_post[key] = post_index
    delta = np.zeros_like(start)
    if source is not None:
        source[:] = -1
    for (agent, dim), stance in latest_stance.items():
        delta[agent, dim] = stance - float(start[agent, dim])
        if source is not None:
            source[agent, dim] = latest_post[(agent, dim)]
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
                      epsilon=EPSILON, days=DAYS, detail=False, governance=False, reception=None,
                      trust=None, gov_rng=None, gov_seed=0):
    current = np.array(opinions, dtype=float, copy=True)
    anchor = np.asarray(initial, dtype=float)
    posts = list(posts)
    traj = np.empty((days + 1, current.shape[0], current.shape[1]), dtype=float)
    traj[0] = current
    judgments = []
    gov_judgments = []
    judgment_count = 0
    edge_count = 0
    edge_rows = [] if detail else None
    content_moves = 0
    content_moves_day = []
    edges_day = []
    debate_rounds = []
    governance_rows = []
    used_post = np.array(plan.view_post, copy=True)
    prev_topic = []
    if gov_rng is None:
        gov_rng = np.random.default_rng(int(gov_seed))
    round_cap = HUMAN_DEBATE_ROUNDS if reception is not None else DEBATE_ROUNDS
    for day in range(1, days + 1):
        picked = plan.view_day == day
        base = np.flatnonzero(picked)
        agents = np.array(plan.view_agent[picked], copy=True)
        orders = np.array(plan.view_order[picked], copy=True)
        post_ids = np.array(plan.view_post[picked], copy=True)
        if governance:
            decisions, gov_posts = plan_feed_governance(
                current, day, epsilon, TOPICS,
                prev_topic=prev_topic,
                day_agent=agents,
                day_order=orders,
                day_post=post_ids,
                day_comment=plan.view_comment[picked],
                posts=posts,
                gov_rng=gov_rng,
            )
            prev_topic = [{"k": item.k, "s1": item.s1} for item in decisions]
            for decision in decisions:
                governance_rows.append(decision)
            for item in gov_posts:
                posts.append(FeedPost(
                    f"G{day}-{item.topic}-{item.order}",
                    day,
                    item.topic,
                    "治理帖",
                    "把更极端的看法往中间带一截",
                    item.topic,
                    item.stance,
                    "",
                    -1,
                ))
                post_index = len(posts) - 1
                governance_rows.append(item)
                post_ids[item.slot_index] = post_index
        if base.size:
            used_post[base] = post_ids
        source = np.full(current.shape, -1, dtype=int)
        delta = content_delta(current, agents, orders, post_ids, posts, epsilon, source)
        if governance and trust is not None:
            delta, gov_rows = judge_governance_delta(delta, source, posts, trust, current, anchor)
            for row in gov_rows:
                row["day"] = day
                gov_judgments.append(row)
        delta = humanize_delta(delta, current, anchor, reception)
        moved = int(np.count_nonzero(delta))
        content_moves += moved
        content_moves_day.append(moved)
        if cognitive:
            delta, rows = apply_friedkin(current, anchor, delta, lam, tau)
            judgment_count += len(rows)
            if detail:
                judgments.extend((day, "read", 0, agent, dim, rule, applied) for agent, dim, rule, applied in rows)
        current = np.clip(current + delta, -1.0, 1.0)
        groups = _comment_groups(agents, post_ids, plan.view_comment[picked], posts)
        counted, _pairs = _edge_count(current, groups, epsilon, False)
        edge_count += counted
        edges_day.append(counted)
        peer_groups = [(members, dim) for members, dim, _post in groups]
        used_rounds = 0
        for _round in range(1, round_cap + 1):
            delta = peer_delta(current, peer_groups, epsilon)
            delta = humanize_delta(delta, current, anchor, reception)
            max_abs = float(np.max(np.abs(delta))) if delta.size else 0.0
            if max_abs < DEBATE_TOL:
                break
            used_rounds = _round
            # 争论不再套认知层。每一轮都把大步拉回最初意见时，同伴下一轮又把人拉开，争论停不住。
            # 计算层只把这一步缩小，并限制轮数，不用最初意见把固定点拽住。
            current = np.clip(current + delta, -1.0, 1.0)
        debate_rounds.append(used_rounds)
        traj[day] = current
    return {
        "traj": traj,
        "judgments": judgment_count,
        "judgment_rows": judgments if detail else None,
        "gov_judgments": gov_judgments,
        "edges": edge_count,
        "edges_day": edges_day,
        "edge_rows": edge_rows,
        "content_moves": content_moves,
        "content_moves_day": content_moves_day,
        "debate_rounds": debate_rounds,
        "governance_rows": governance_rows,
        "used_post": used_post,
        "posts_out": posts,
    }


def trait_table(residents):
    """列顺序是开放、尽责、外向、传统价值观。评论意愿读开放和外向，接受比例读开放、尽责和传统。"""
    return np.asarray([
        [
            resident.persona.big5["O"],
            resident.persona.big5["C"],
            resident.persona.big5["E"],
            resident.persona.values["tradition"],
        ]
        for resident in residents
    ], dtype=float)


def load_feed_world(data_path, events_path, prefs_path, seed, *, days=DAYS, specialize=False, human=True):
    """装好居民、帖子和推送。实验一到实验四共用这一份，换更新规则不再重抽。

    human 为真时启用评论补额和计算层接受比例。改写贴的父帖追逐在两种情况下都做。
    返回的 posts 是追逐之后的版本。
    """
    posts = load_feed_posts(events_path)
    residents, cfg = prepare_residents(data_path, seed, steps=days, topics=TOPICS)
    prefs = load_topic_prefs(prefs_path, [resident.agent_id for resident in residents])
    opinions = np.stack([resident.state.opinions for resident in residents])
    initial = np.stack([resident.state.opinions_init for resident in residents])
    traits = trait_table(residents) if human else None
    reception = reception_from_residents(residents) if human else None
    rng = open_streams(seed)["dynamics"]
    plan = build_feed_plan(
        posts, prefs, rng, days=days, specialize=specialize,
        traits=traits, initial_opinions=initial if human else None,
    )
    resolved = plan.resolved_posts if plan.resolved_posts is not None else posts
    emotion0 = np.array([resident.state.emotion for resident in residents], dtype=float)
    emotion1 = emotion_after_feed(emotion0, plan)
    trust = np.array([resident.state.trust for resident in residents], dtype=float)
    return {
        "residents": residents,
        "posts": resolved,
        "catalog": posts,
        "plan": plan,
        "cfg": cfg,
        "opinions": opinions,
        "initial": initial,
        "traits": traits,
        "reception": reception,
        "emotion0": emotion0,
        "emotion1": emotion1,
        "trust": trust,
        "seed": int(seed),
    }


def _run_pair(world, *, detail, days, governance):
    shared = dict(
        cognitive=False,
        detail=detail,
        days=days,
        governance=governance,
        reception=world["reception"],
        trust=world.get("trust"),
        gov_seed=50_000 + int(world.get("seed", 0)),
    )
    plain = run_feed_opinions(world["opinions"], world["initial"], world["plan"], world["posts"], **shared)
    shared["cognitive"] = True
    gated = run_feed_opinions(world["opinions"], world["initial"], world["plan"], world["posts"], **shared)
    packed = dict(world)
    packed["plain"] = plain
    packed["gated"] = gated
    return packed


def run_feed_seed(data_path, events_path, prefs_path, seed, *, detail=False, days=DAYS, specialize=False, human=True):
    world = load_feed_world(
        data_path, events_path, prefs_path, seed, days=days, specialize=specialize, human=human,
    )
    return _run_pair(world, detail=detail, days=days, governance=False)


def run_governed_seed(data_path, events_path, prefs_path, seed, *, detail=False, days=DAYS, specialize=True, human=True):
    """实验三沿实验一的更新，实验四沿实验二的更新，两份都追加治理帖。"""
    world = load_feed_world(
        data_path, events_path, prefs_path, seed, days=days, specialize=specialize, human=human,
    )
    return _run_pair(world, detail=detail, days=days, governance=True)
