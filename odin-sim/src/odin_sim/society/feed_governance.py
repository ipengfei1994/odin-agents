"""信息流上的治理投放。

不新增居民，不改意见公式。门按《实验指标体系 v2》的组合判据，不单看双峰系数。
发出的帖替换观看者当天已有的一个推荐位，不另加曝光。信任低的人在判断层拒收或反向，不在这里处理。
π 本轮锁定为 ω=1、τ=随机、κ=舆情中和。剂量是每一侧一个已有账号。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .feed_observe import (
    EXTREME_LINE,
    MINORITY_DISPLACE_HOLD,
    NEUTRAL_BAND,
    RHO_ALIGN,
    phase_of,
    rho_abs_mean,
    topic_state,
)

OMEGA = 1
TAU = "随机"
KAPPA = "舆情中和"
WING_MIN = 30
WING_QUANTILE = 0.75
INWARD_STEP = 0.10
SIDE_FLOOR = 0.05


@dataclass
class FeedGovPost:
    day: int
    topic: str
    dim: int
    publisher: int
    stance: float
    viewers: np.ndarray
    replaced_posts: np.ndarray
    slot_index: np.ndarray
    order: int
    level: str
    stage: str
    reason: str
    bc: float
    k: int
    s1: float
    rho: float | None
    extreme: float
    omega: int = OMEGA
    tau: str = TAU
    kappa: str = KAPPA


@dataclass
class FeedGovDecision:
    day: int
    topic: str
    dim: int
    level: str
    stage: str
    executed: bool
    reason: str
    bc: float | None
    k: int
    s1: float | None
    s1_prev: float | None
    rho: float | None
    aligned: bool
    extreme: float
    posts: int
    offered: int
    cost1_opens: int
    cost1_comments: int
    cost1_rate: float | None
    cost2_measurable: bool
    cost3_ratio: float | None
    normative_veto: bool
    omega: int = OMEGA
    tau: str = TAU
    kappa: str = KAPPA


def _wing_stance(values, sign):
    wing = values[values * sign > SIDE_FLOOR]
    if int(wing.size) < WING_MIN:
        return None
    anchor = float(np.quantile(wing, WING_QUANTILE))
    step = min(INWARD_STEP, abs(anchor) * 0.5)
    if step < 1e-8:
        return None
    return anchor - sign * step


def _viewers(column, stance, sign, epsilon, publisher):
    gap = column - stance
    if sign > 0:
        mask = (column > stance) & (gap < float(epsilon)) & (gap > 0)
    else:
        mask = (column < stance) & (-gap < float(epsilon)) & (-gap > 0)
    if publisher is not None and 0 <= publisher < mask.size:
        mask[publisher] = False
    return np.flatnonzero(mask)


def _slots_for(viewers, day_agent, day_order):
    """每个观看者只换当天顺序最靠后的一个已有推荐位。当天没打开的人不补曝光。"""
    chosen = []
    seen = set()
    order = np.asarray(day_order)
    agent = np.asarray(day_agent)
    for viewer in np.asarray(viewers, dtype=int).tolist():
        if viewer in seen:
            continue
        locs = np.flatnonzero(agent == viewer)
        if locs.size == 0:
            continue
        loc = int(locs[np.argmax(order[locs])])
        chosen.append(loc)
        seen.add(viewer)
    if not chosen:
        return np.zeros(0, dtype=int)
    return np.asarray(chosen, dtype=int)


def _cost3(column, day_post, posts, slot_index):
    pos = int(np.sum(column > NEUTRAL_BAND))
    neg = int(np.sum(column < -NEUTRAL_BAND))
    if pos == 0 and neg == 0:
        return 0.0, False
    minority = -1.0 if neg <= pos else 1.0
    stances = np.asarray([float(posts[int(index)].stance) for index in day_post], dtype=float)
    minority_view = (stances * minority > NEUTRAL_BAND) & (np.abs(stances) < EXTREME_LINE)
    base = int(minority_view.sum())
    if base == 0 or slot_index.size == 0:
        return 0.0, False
    displaced = int(minority_view[slot_index].sum())
    ratio = displaced / base
    return float(ratio), bool(ratio > MINORITY_DISPLACE_HOLD)


def _classify(state, rho, s1_prev):
    phase, aligned = phase_of(state["bimodal"], state["k"], rho)
    s1 = state["s1"]
    declined = s1_prev is not None and s1 is not None and s1 < float(s1_prev) - 1e-12
    if state["bimodal"] and state["k"] >= 2 and aligned:
        return phase, "event", True, aligned, "事件门：双峰、话题簇数至少为 2、议题相关越过锁定线，替换推荐位"
    if state["bimodal"] and state["k"] >= 2 and declined:
        return phase, "prepare", True, aligned, "预警门：双峰、簇数至少为 2、最大簇占比较前一天下滑，先投往中间的内容"
    if state["bimodal"] and state["k"] < 2:
        return phase, "observe", False, aligned, "双峰系数过线，但话题上一维簇数小于 2，不投放"
    if state["bimodal"] and not aligned and not declined:
        return phase, "observe", False, aligned, "双峰且已有至少两簇，但议题未对齐，最大簇占比也没有下滑，不投放"
    return phase, "observe", False, aligned, "组合门未齐，只记录"


def plan_feed_governance(opinions, day, epsilon, topics, *, prev_topic, day_agent, day_order, day_post, day_comment, posts, gov_rng):
    """按当天开始前的意见决定发不发。prev_topic 是前一天各话题的 k 与 s1，第 1 天为空。"""
    column_source = np.asarray(opinions, dtype=float)
    agent = np.asarray(day_agent)
    order = np.asarray(day_order)
    post_ids = np.asarray(day_post)
    comment = np.asarray(day_comment, dtype=bool)
    opens = int(agent.size)
    comments = int(comment.sum()) if comment.size else 0
    rate = float(comments / opens) if opens else None
    decisions = []
    made_posts = []
    prev_topic = list(prev_topic or [])
    for dim, topic in enumerate(topics):
        column = column_source[:, dim]
        state = topic_state(column, epsilon)
        rho = rho_abs_mean(column_source, dim)
        previous = prev_topic[dim] if dim < len(prev_topic) else None
        s1_prev = None if previous is None else previous.get("s1")
        phase, stage, approved, aligned, reason = _classify(state, rho, s1_prev)
        extreme = float((np.abs(column) >= EXTREME_LINE).mean())
        provisional = []
        if approved:
            for sign in (-1.0, 1.0):
                stance = _wing_stance(column, sign)
                if stance is None:
                    continue
                wing = np.flatnonzero(column * sign > SIDE_FLOOR)
                publisher = int(gov_rng.choice(wing))
                viewers = _viewers(column, stance, sign, epsilon, publisher)
                slots = _slots_for(viewers, agent, order)
                if slots.size == 0:
                    continue
                provisional.append((sign, stance, publisher, slots))
        slot_index = np.concatenate([item[3] for item in provisional]) if provisional else np.zeros(0, dtype=int)
        cost3, hold = _cost3(column, post_ids, posts, slot_index) if post_ids.size else (0.0, False)
        if hold:
            approved = False
            stage = "hold"
            reason = "代价门：非极端少数意见的曝光被替换的比例超过 0.30，当天不发"
            provisional = []
        made = []
        if approved and provisional:
            for sign, stance, publisher, slots in provisional:
                viewers = agent[slots].astype(int)
                replaced = post_ids[slots].astype(int)
                made.append(FeedGovPost(
                    day=int(day),
                    topic=str(topic),
                    dim=dim,
                    publisher=publisher,
                    stance=float(stance),
                    viewers=viewers,
                    replaced_posts=replaced,
                    slot_index=slots.astype(int),
                    order=int(np.max(order[slots])) if slots.size else 0,
                    level=phase,
                    stage=stage,
                    reason=reason,
                    bc=state["bc"],
                    k=int(state["k"]),
                    s1=state["s1"],
                    rho=rho,
                    extreme=extreme,
                ))
        if approved and not made:
            stage = "no_slot"
            approved = False
            reason = "组合门通过，但没有人当天已经打开、且离立场够近，不另加曝光"
        decisions.append(FeedGovDecision(
            day=int(day),
            topic=str(topic),
            dim=dim,
            level=phase,
            stage=stage,
            executed=bool(approved and made),
            reason=reason,
            bc=state["bc"],
            k=int(state["k"]),
            s1=state["s1"],
            s1_prev=None if s1_prev is None else float(s1_prev),
            rho=rho,
            aligned=bool(aligned),
            extreme=extreme,
            posts=len(made),
            offered=int(sum(int(item.viewers.size) for item in made)),
            cost1_opens=opens,
            cost1_comments=comments,
            cost1_rate=rate,
            cost2_measurable=False,
            cost3_ratio=cost3,
            normative_veto=False,
        ))
        made_posts.extend(made)
    return decisions, made_posts
