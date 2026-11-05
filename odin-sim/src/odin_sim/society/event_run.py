"""两档实验：只在共同关注同一件还在进行的事件时相连。

实验一只做有界信任。实验二在走得远的话题上，用 Friedkin–Johnsen
把最初意见混进数值层的提议。不调用语言模型，也不做治理。
"""

from __future__ import annotations

import csv
from dataclasses import dataclass

import numpy as np

from .exposure import ROUND_MIX, assign_round_budgets
from .loader import load_person_model, open_streams
from .simulation import load_society_config

TOPICS = ("综艺", "追星", "生活", "科技", "农业")
EPSILON = 0.22
TAU_LARGE = 0.15
LAMBDA_FJ = 0.5
STEPS = 40


@dataclass(frozen=True)
class EventPost:
    event_id: str
    module: str
    title: str
    body: str
    start_step: int
    end_step: int
    topic: str
    stance: float


def load_events(path):
    posts = []
    with open(path, newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            posts.append(EventPost(
                event_id=row["event_id"].strip(),
                module=row["module"].strip(),
                title=row["title"].strip(),
                body=row["body"].strip(),
                start_step=int(row["start_step"]),
                end_step=int(row["end_step"]),
                topic=row["topic"].strip(),
                stance=float(row["stance"]),
            ))
    unknown = [post.topic for post in posts if post.topic not in TOPICS]
    if unknown:
        raise ValueError(f"事件话题不在 {TOPICS} 里：{unknown}")
    return posts


def live_events(posts, step):
    return [index for index, post in enumerate(posts) if post.start_step <= step <= post.end_step]


def schedule_follows(n_agents, steps, posts, rng):
    """每人有限次关注。每一步只抽一件当时还在进行的事。"""
    budgets = assign_round_budgets(n_agents, rng, ROUND_MIX)
    available = []
    for step in range(steps):
        current = live_events(posts, step)
        if current:
            available.append(step)
    follows = [[] for _ in range(steps)]
    for agent, budget in enumerate(budgets.tolist()):
        if budget <= 0 or not available:
            continue
        take = min(int(budget), len(available))
        chosen = rng.choice(np.asarray(available), size=take, replace=False)
        for step in np.asarray(chosen).tolist():
            options = live_events(posts, int(step))
            event_index = options[int(rng.integers(0, len(options)))]
            follows[int(step)].append((agent, event_index))
    return budgets, follows


def propose_topic_delta(opinions, groups, epsilon):
    """同一件事上的人，只在该话题上走向距离小于 ε 的同伴均值。"""
    x = np.asarray(opinions, dtype=float)
    delta = np.zeros_like(x)
    for members, dim in groups:
        if len(members) < 2:
            continue
        column = x[members, dim]
        for local, agent in enumerate(members):
            distance = np.abs(column - column[local])
            others = np.flatnonzero((distance < float(epsilon)) & (np.arange(len(members)) != local))
            if others.size == 0:
                continue
            delta[agent, dim] = float(column[others].mean() - column[local])
    return delta


def apply_friedkin(opinions, initial, delta, lam, tau):
    """走得远的维改成 λ×最初意见 + (1−λ)×数值层提议。"""
    applied = np.array(delta, dtype=float, copy=True)
    rows = []
    proposed = np.asarray(opinions, dtype=float) + applied
    anchor = np.asarray(initial, dtype=float)
    for agent in range(applied.shape[0]):
        for dim in range(applied.shape[1]):
            change = float(applied[agent, dim])
            if abs(change) <= tau:
                continue
            mixed = float(lam) * float(anchor[agent, dim]) + (1.0 - float(lam)) * float(proposed[agent, dim])
            applied[agent, dim] = mixed - float(opinions[agent, dim])
            rows.append((agent, dim, change, float(applied[agent, dim])))
    return applied, rows


def groups_at(follows_at_step, posts):
    buckets = {}
    for agent, event_index in follows_at_step:
        buckets.setdefault(event_index, []).append(agent)
    groups = []
    for event_index, members in buckets.items():
        dim = TOPICS.index(posts[event_index].topic)
        groups.append((event_index, members, dim))
    return groups


def run_event_experiment(residents, posts, follows, *, cognitive, lam=LAMBDA_FJ, tau=TAU_LARGE, steps=STEPS):
    opinions = np.stack([resident.state.opinions for resident in residents]).copy()
    initial = np.stack([resident.state.opinions_init for resident in residents]).copy()
    epsilon = float(residents[0].behavior.epsilon)
    traj = np.empty((steps + 1, opinions.shape[0], opinions.shape[1]), dtype=float)
    traj[0] = opinions
    edge_rows = []
    follow_rows = []
    judgments = []
    for step in range(steps):
        groups = groups_at(follows[step], posts)
        for event_index, members, _dim in groups:
            ordered = sorted(set(members))
            for left in range(len(ordered)):
                for right in range(left + 1, len(ordered)):
                    edge_rows.append((step, ordered[left], ordered[right], posts[event_index].event_id))
        for agent, event_index in follows[step]:
            follow_rows.append((step, agent, posts[event_index].event_id))
        delta = propose_topic_delta(opinions, [(members, dim) for _, members, dim in groups], epsilon)
        if cognitive:
            delta, rows = apply_friedkin(opinions, initial, delta, lam, tau)
            for agent, dim, rule, applied in rows:
                judgments.append((step, agent, dim, rule, applied))
        opinions = np.clip(opinions + delta, -1.0, 1.0)
        traj[step + 1] = opinions
    return traj, edge_rows, follow_rows, judgments


def prepare_residents(data_path, seed, steps=STEPS, topics=None):
    names = tuple(topics) if topics is not None else TOPICS
    coupling = [[0.0] * len(names) for _ in names]
    overrides = {
        "data.path": str(data_path),
        "experiment.steps": int(steps),
        "opinion_init.profile": "centered",
        "dynamics.n_dims": len(names),
        "dynamics.dim_names": list(names),
        "dynamics.model": "hk",
        "dynamics.epsilon": EPSILON,
        "dynamics.noise": 0.0,
        "dynamics.max_delta": 1.0,
        "dynamics.alpha": 1.0,
        "dynamics.coupling": coupling,
        "dynamics.trait_influence.enabled": False,
        "dynamics.trait_influence.base_stubbornness": 0.0,
        "cognitive.backend": "none",
        "governance.enabled": False,
        "information.items": [],
        "network.kind": "ws",
    }
    cfg = load_society_config(overrides=overrides)
    residents = load_person_model(data_path, cfg, seed)
    return residents, cfg


def run_seed(data_path, events_path, seed, steps=STEPS):
    """同一关注日程上跑实验一和实验二。"""
    posts = load_events(events_path)
    residents, cfg = prepare_residents(data_path, seed, steps)
    rng = open_streams(seed)["dynamics"]
    budgets, follows = schedule_follows(len(residents), steps, posts, rng)
    plain = run_event_experiment(residents, posts, follows, cognitive=False, steps=steps)
    gated = run_event_experiment(residents, posts, follows, cognitive=True, steps=steps)
    return {
        "residents": residents,
        "posts": posts,
        "budgets": budgets,
        "follows": follows,
        "cfg": cfg,
        "plain": plain,
        "gated": gated,
    }
