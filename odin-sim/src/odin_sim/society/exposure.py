"""关注关系上的随机暴露，以及只审查大步的数值认知层。

关注：同一 ``identity_tag`` 的人连在一起。这是潜在关系，不是每步都会发生影响。
参与：每一条有向关注上抽一个均匀随机数，小于该组的暴露概率才把对方意见送给观看者。
概率按组大小设定，使期望入度等于 4，对应 Piao 的初始平均度。组太小时概率截断到 1。

更新用有界信任截断，步长走到暴露邻居的等权均值，不把自己再平均进去。
没有落入 ε 的暴露邻居时，这一步停在原地。这样单步改变量可以达到 ε。
经典 HK 若把自己算进均值，ε=0.22 时单步最多约 0.11，大步审查不会被触发。

认知层只在某一维的改变量绝对值大于 τ 时出场，不写新的意见数字：
远离初始立场的大步压到 τ，朝向初始立场的大步保留。
这是 Friedkin–Johnsen 的初始锚定，只用在大步上。HK 原文的 ε 只截断、不产生反向运动，
所以这里不把大步改成排斥。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .loader import load_person_model, open_streams

TARGET_IN_DEGREE = 4

# 一次少量试跑里，每个人的参与轮次按这个份额分配。
# 低于 3 的份额只含 1 和 2；0 是单独的剩余份额，避免和「小于 3」叠在一起。
ROUND_MIX = (
    ("3_5", 0.40, (3, 4, 5)),
    ("below_3", 0.20, (1, 2)),
    ("6_9", 0.05, (6, 7, 8, 9)),
    ("zero", 0.35, (0,)),
)


@dataclass(frozen=True)
class LargeChangeJudgment:
    agent_index: int
    step: int
    dim: int
    delta_rule: float
    delta_applied: float
    decision: str
    reason: str


@dataclass
class ExposureRun:
    residents: list
    traj: np.ndarray
    care_src: np.ndarray
    care_dst: np.ndarray
    care_concern: np.ndarray
    exposure: list
    judgments: list
    n_cognitive_calls: int
    seed: int
    cfg: dict
    graph: object
    round_budgets: np.ndarray | None = None


def care_edges(residents):
    """同一关注标签上的无向对。返回 (src, dst, concern)，src < dst。"""
    groups = {}
    for index, resident in enumerate(residents):
        groups.setdefault(resident.persona.identity_tag, []).append(index)
    src, dst, concern = [], [], []
    for tag, members in groups.items():
        for left in range(len(members)):
            for right in range(left + 1, len(members)):
                a, b = members[left], members[right]
                src.append(a)
                dst.append(b)
                concern.append(tag)
    return (
        np.asarray(src, dtype=np.int64),
        np.asarray(dst, dtype=np.int64),
        np.asarray(concern),
    )


def exposure_probability(group_size, target_in_degree=TARGET_IN_DEGREE):
    others = int(group_size) - 1
    if others <= 0:
        return 0.0
    return float(min(1.0, target_in_degree / others))


def assign_round_budgets(n_agents, rng, mix=ROUND_MIX):
    """按份额给每个人一个参与轮次。份额用最大余额法取整，档内轮流取值。"""
    n_agents = int(n_agents)
    if n_agents < 0:
        raise ValueError("人数不能为负")
    shares = np.array([float(item[1]) for item in mix], dtype=float)
    if shares.size == 0 or abs(float(shares.sum()) - 1.0) > 1e-9:
        raise ValueError("轮次份额必须加总为 1")
    expected = shares * n_agents
    counts = np.floor(expected).astype(int)
    leftover = n_agents - int(counts.sum())
    fractional = expected - counts
    order = sorted(range(len(mix)), key=lambda index: (-float(fractional[index]), index))
    for index in order[:leftover]:
        counts[index] += 1
    values = []
    for count, item in zip(counts.tolist(), mix):
        choices = tuple(item[2])
        for offset in range(int(count)):
            values.append(int(choices[offset % len(choices)]))
    budgets = np.empty(n_agents, dtype=int)
    if n_agents:
        budgets[rng.permutation(n_agents)] = np.asarray(values, dtype=int)
    return budgets


def _recommend(others, probability, rng):
    """在同一关注组里抽推荐对象。轮次已经排定，组里有人时至少送出一条。"""
    chosen = []
    for source in others:
        draw = float(rng.random())
        if draw < probability:
            chosen.append((source, draw))
    if not chosen and others:
        draw = float(rng.random())
        source = others[int(rng.integers(0, len(others)))]
        chosen.append((source, draw))
    return chosen


def review_large_delta(delta, opinion, initial, tau):
    """大步审查。未超过 τ 的维不产生判断。"""
    applied = np.array(delta, dtype=float, copy=True)
    rows = []
    for dim, change in enumerate(applied):
        if abs(float(change)) <= tau:
            continue
        before = abs(float(opinion[dim]) - float(initial[dim]))
        after = abs(float(opinion[dim]) + float(change) - float(initial[dim]))
        if after > before + 1e-12:
            applied[dim] = float(np.sign(change)) * tau
            decision = "shrink"
            reason = "大步远离初始立场，压到 tau"
        else:
            decision = "accept"
            reason = "大步朝向初始立场，保留"
        rows.append((dim, float(change), float(applied[dim]), decision, reason))
    return applied, rows


def propose_exposure_delta(opinions, incoming, epsilon):
    """走到本步暴露且落在 ε 内的邻居均值。没有这样的邻居时增量为 0。"""
    x = np.asarray(opinions, dtype=float)
    delta = np.zeros_like(x)
    for index, sources in enumerate(incoming):
        if not sources:
            continue
        chosen = [
            source for source in sources
            if np.linalg.norm(x[source] - x[index]) < float(epsilon[index])
        ]
        if not chosen:
            continue
        delta[index] = x[chosen].mean(axis=0) - x[index]
    return delta


def run_exposure(residents, cfg, seed, *, gate):
    """跑锁定的关注—暴露实验。``gate`` 为真时启用大步审查。"""
    rng = open_streams(seed)["dynamics"]
    opinions = np.stack([resident.state.opinions for resident in residents]).copy()
    initial = np.stack([resident.state.opinions_init for resident in residents]).copy()
    epsilon = np.array([resident.behavior.epsilon for resident in residents], dtype=float)
    steps = int(cfg["experiment"]["steps"])
    alpha = float(cfg["dynamics"]["alpha"])
    stubbornness = np.array([resident.behavior.stubbornness for resident in residents], dtype=float)
    tau = float(cfg["cognitive_gate"]["tau_large"])
    target = int(cfg["exposure"]["target_in_degree"])
    src, dst, concern = care_edges(residents)
    members = {}
    for index, resident in enumerate(residents):
        members.setdefault(resident.persona.identity_tag, []).append(index)
    probability = {
        tag: exposure_probability(len(group), target) for tag, group in members.items()
    }
    tags = [resident.persona.identity_tag for resident in residents]
    round_mix = cfg["exposure"].get("round_mix")
    budgets = None
    scheduled = None
    if round_mix:
        budgets = assign_round_budgets(opinions.shape[0], rng, round_mix)
        if int(budgets.max(initial=0)) > steps:
            raise ValueError(
                f"参与轮次最高 {int(budgets.max())}，实验只有 {steps} 步，放不下"
            )
        scheduled = [[] for _ in range(steps)]
        for index, budget in enumerate(budgets.tolist()):
            if budget <= 0:
                continue
            for chosen in rng.choice(steps, size=int(budget), replace=False):
                scheduled[int(chosen)].append(index)

    traj = np.empty((steps + 1, opinions.shape[0], opinions.shape[1]), dtype=float)
    traj[0] = opinions
    exposure_rows = []
    judgments = []
    calls = 0
    for step in range(steps):
        incoming = [[] for _ in range(opinions.shape[0])]
        if scheduled is None:
            for edge, tag in enumerate(concern.tolist()):
                probability_now = probability[tag]
                viewer_draw = float(rng.random())
                source_draw = float(rng.random())
                left, right = int(src[edge]), int(dst[edge])
                left_sees_right = viewer_draw < probability_now
                right_sees_left = source_draw < probability_now
                exposure_rows.append((step, left, right, viewer_draw, int(left_sees_right), tag))
                exposure_rows.append((step, right, left, source_draw, int(right_sees_left), tag))
                if left_sees_right:
                    incoming[left].append(right)
                if right_sees_left:
                    incoming[right].append(left)
        else:
            for viewer in scheduled[step]:
                tag = tags[viewer]
                others = [source for source in members[tag] if source != viewer]
                for source, draw in _recommend(others, probability[tag], rng):
                    incoming[viewer].append(source)
                    exposure_rows.append((step, viewer, source, draw, 1, tag))
        delta = propose_exposure_delta(opinions, incoming, epsilon)
        delta = delta * alpha * (1.0 - stubbornness)[:, None]
        if gate:
            for index in range(opinions.shape[0]):
                reviewed, rows = review_large_delta(delta[index], opinions[index], initial[index], tau)
                if rows:
                    calls += 1
                    delta[index] = reviewed
                    for dim, rule, applied, decision, reason in rows:
                        judgments.append(LargeChangeJudgment(
                            index, step, dim, rule, applied, decision, reason,
                        ))
        opinions = np.clip(opinions + delta, -1.0, 1.0)
        traj[step + 1] = opinions
    for index, resident in enumerate(residents):
        resident.state.opinions = traj[-1, index].copy()
    return ExposureRun(
        residents=residents,
        traj=traj,
        care_src=src,
        care_dst=dst,
        care_concern=concern,
        exposure=exposure_rows,
        judgments=judgments,
        n_cognitive_calls=calls,
        seed=int(seed),
        cfg=cfg,
        graph=_CareGraph(src, dst),
        round_budgets=budgets,
    )


class _CareGraph:
    """给导出函数一个与静态图相同的 src/dst 接口。"""

    def __init__(self, src, dst):
        self.src = src
        self.dst = dst
        self.weight = np.ones(src.shape[0], dtype=float)
        self.relation = np.asarray(["concern"] * int(src.shape[0]))


def load_and_run(spec, seed, data_path, steps=None, gate=None):
    from .experiment_export import overrides_from_spec
    from .simulation import load_society_config

    overrides = overrides_from_spec(spec, **{"data.path": str(data_path)})
    if steps is not None:
        overrides["experiment.steps"] = int(steps)
    cfg = load_society_config(overrides=overrides)
    cfg["exposure"] = {
        "target_in_degree": int(spec["target_in_degree"]),
        "round_mix": spec.get("round_mix"),
    }
    cfg["cognitive_gate"] = {
        "enabled": bool(spec["large_change_gate"]) if gate is None else bool(gate),
        "tau_large": float(spec["tau_large"]),
    }
    residents = load_person_model(data_path, cfg, seed)
    return run_exposure(residents, cfg, seed, gate=cfg["cognitive_gate"]["enabled"])
