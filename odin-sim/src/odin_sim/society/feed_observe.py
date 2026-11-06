"""信息流上按《实验指标体系 v2》落盘的量。

这里只计算，不改意见。口径锁在 docs/信息流治理_规格.md。
十维单链接簇和话题一维簇分开：门用一维，因为十维距离从第 0 天起就大于 2，读不出「由 1 升向 2」。
"""

from __future__ import annotations

import math

import numpy as np

from .metrics import bimodality_coefficient
from .order_parameters import BC_BIMODAL_ABOVE, cluster_labels, pairwise_correlations

# 建议，待规格锁定。n=1000 时相关系数标准误约 0.032，0.20 约为六倍，跑批前写下，不事后改。
RHO_ALIGN = 0.20
# AgentState.trust 的抽取区间是 0.35–0.75，中点当作拒收线。
TRUST_LINE = 0.50
# Cost_3 建议，待规格锁定。非极端少数一侧的曝光被替换的比例超过此数，当天这个话题不发。
MINORITY_DISPLACE_HOLD = 0.30
NEUTRAL_BAND = 0.05
EXTREME_LINE = 0.6


def cluster_1d(values, threshold):
    """一维单链接。相邻间隙不小于阈值就断开。返回标签，0 是最大簇。"""
    x = np.asarray(values, dtype=float)
    n = int(x.size)
    if n == 0:
        return np.zeros(0, dtype=int)
    order = np.argsort(x, kind="mergesort")
    sorted_x = x[order]
    gaps = np.diff(sorted_x)
    cuts = np.concatenate([[0], np.flatnonzero(gaps >= float(threshold)) + 1, [n]])
    raw = np.empty(n, dtype=int)
    sizes = []
    for cluster_id, (start, end) in enumerate(zip(cuts[:-1], cuts[1:])):
        raw[order[start:end]] = cluster_id
        sizes.append((int(-(end - start)), int(order[start:end].min()), cluster_id))
    sizes.sort()
    remap = {cluster_id: rank for rank, (_, _, cluster_id) in enumerate(sizes)}
    return np.array([remap[item] for item in raw], dtype=int)


def pairwise_abs_distance(values):
    """D = 2/(N(N-1)) · Σ_{i<j} |x_i-x_j|。分歧，不是极化。"""
    x = np.sort(np.asarray(values, dtype=float))
    n = int(x.size)
    if n < 2:
        return None
    idx = np.arange(n, dtype=float)
    total = float(np.sum((2.0 * idx - n + 1.0) * x))
    return 2.0 * total / (n * (n - 1))


def topic_state(column, epsilon):
    labels = cluster_1d(column, epsilon)
    n = int(column.size)
    counts = np.bincount(labels) if n else np.zeros(0, dtype=int)
    k = int(counts.size)
    largest = int(counts[0]) if k else 0
    within = float(column[labels == 0].var()) if largest else None
    between = None
    if k >= 2:
        between = abs(float(column[labels == 0].mean()) - float(column[labels == 1].mean()))
    bc = float(bimodality_coefficient(column))
    return {
        "bc": None if not math.isfinite(bc) else bc,
        "bimodal": bool(math.isfinite(bc) and bc > BC_BIMODAL_ABOVE),
        "k": k,
        "s1": float(largest / n) if n else None,
        "between": between,
        "within_var": within,
        "disagreement": pairwise_abs_distance(column),
        "labels": labels,
    }


def rho_abs_mean(opinions, dim):
    """这一维和其他有方差的维的 |相关系数| 平均。凑不满就返回 None。"""
    x = np.asarray(opinions, dtype=float)
    left = x[:, dim]
    if float(left.std()) < 1e-12:
        return None
    values = []
    for other in range(x.shape[1]):
        if other == dim:
            continue
        right = x[:, other]
        if float(right.std()) < 1e-12:
            continue
        value = float(np.corrcoef(left, right)[0, 1])
        if math.isfinite(value):
            values.append(abs(value))
    if not values:
        return None
    return float(np.mean(values))


def phase_of(bimodal, k, rho_mean):
    """三态。深极化要双峰、至少两簇、并且议题相关越过锁定线。其余能分成共识的才叫共识。"""
    aligned = rho_mean is not None and rho_mean >= RHO_ALIGN
    if bimodal and k >= 2 and aligned:
        return "深极化相", True
    if (not bimodal) and k == 1:
        return "共识相", aligned
    return "临界区", aligned


def consensus_mechanism(phase, content_moves, edges, executed):
    if phase != "共识相":
        return ""
    if executed:
        return "治理帖替换了推荐位，有界信任内的阅读把人收向中间"
    if content_moves == 0 and edges == 0:
        return "没有合格邻居，停在原地，不是有效信息交换"
    if content_moves == 0:
        return "当天有评论边，但没有人走进帖子的 ε，意见停在原地"
    return "有界信任内的帖子和评论交换，不是冻结，也不是事实正确"


def judge_governance_delta(delta, source, posts, trust, current, anchor):
    """信任低于中点时，治理帖在判断层拒收或反向。反向不写入新的动力学公式，只改这一步的方向。"""
    applied = np.array(delta, dtype=float, copy=True)
    rows = []
    if trust is None or source is None:
        return applied, rows
    trust = np.asarray(trust, dtype=float)
    agents, dims = np.nonzero(source >= 0)
    for agent, dim in zip(agents.tolist(), dims.tolist()):
        post = posts[int(source[agent, dim])]
        if not str(post.event_id).startswith("G"):
            continue
        step = float(applied[agent, dim])
        if step == 0.0:
            continue
        toward = (float(anchor[agent, dim]) - float(current[agent, dim])) * step > 0
        if float(trust[agent]) >= TRUST_LINE:
            decision = "accept"
            reason = "trust_at_or_above_0.50"
        elif toward:
            applied[agent, dim] = 0.0
            decision = "reject"
            reason = "trust_below_0.50"
        else:
            applied[agent, dim] = -step
            decision = "reverse"
            reason = "trust_below_0.50_away_from_initial"
        rows.append({
            "agent": int(agent),
            "dim": int(dim),
            "decision": decision,
            "reason": reason,
            "delta_rule": step,
            "delta_applied": float(applied[agent, dim]),
            "trust": float(trust[agent]),
            "event_id": post.event_id,
        })
    return applied, rows


def thermometer_distance(opinions, agent, stance, topic_index):
    """跨侧评论的情感温度计。同侧不进入。没有跨侧样本时返回空，不用心情差填。"""
    opinions = np.asarray(opinions, dtype=float)
    agent = np.asarray(agent, dtype=int)
    stance = np.asarray(stance, dtype=float)
    topic_index = np.asarray(topic_index, dtype=int)
    if agent.size == 0:
        return {"d_aff": None, "warm_pos": None, "warm_neg": None, "cross_n": 0}
    own = opinions[agent, topic_index]
    cross = (own * stance < 0) & (np.abs(own) >= NEUTRAL_BAND) & (np.abs(stance) >= NEUTRAL_BAND)
    if not np.any(cross):
        return {"d_aff": None, "warm_pos": None, "warm_neg": None, "cross_n": 0}
    warmth = 50.0 + 50.0 * np.clip(1.0 - np.abs(own - stance), -1.0, 1.0)
    pos = cross & (own > 0)
    neg = cross & (own < 0)
    warm_pos = float(warmth[pos].mean()) if np.any(pos) else None
    warm_neg = float(warmth[neg].mean()) if np.any(neg) else None
    distance = None
    if warm_pos is not None and warm_neg is not None:
        distance = abs(warm_pos - warm_neg)
    return {
        "d_aff": distance,
        "warm_pos": warm_pos,
        "warm_neg": warm_neg,
        "cross_n": int(cross.sum()),
    }


def camp_modularity(src, dst, labels):
    """先验阵营上的模块度、同配和跨边比例。划分是意见符号，不是 Louvain。"""
    src = np.asarray(src, dtype=int)
    dst = np.asarray(dst, dtype=int)
    labels = np.asarray(labels, dtype=int)
    n_edge = int(src.size)
    if n_edge == 0:
        return {"Q": None, "assortativity": None, "cross_edge_ratio": None}
    same = labels[src] == labels[dst]
    cross = float((~same).mean())
    # 无向模块度用有向边各计一半：Q = (e_ii - a_i^2) 之和。
    communities = [lab for lab in (0, 1, 2) if np.any(labels == lab)]
    two_m = float(n_edge)
    Q = 0.0
    for lab in communities:
        e = float(np.sum((labels[src] == lab) & (labels[dst] == lab))) / two_m
        # 端点各算一次，分母是 2m，得到 a_i。
        a = float(np.sum(labels[src] == lab) + np.sum(labels[dst] == lab)) / (2.0 * two_m)
        Q += e - a * a
    # 同配：两端标签的 Pearson。标签方差为 0 时留空。
    left = labels[src].astype(float)
    right = labels[dst].astype(float)
    assort = None
    if float(left.std()) > 1e-12 and float(right.std()) > 1e-12:
        assort = float(np.corrcoef(left, right)[0, 1])
    return {"Q": float(Q), "assortativity": assort, "cross_edge_ratio": cross}


def pagerank_star(src, dst, n, iterations=20):
    """星形有向图上的 PageRank。边是评论者指向该帖当天第一条评论的人。"""
    if n == 0 or src.size == 0:
        return None
    out_deg = np.bincount(src, minlength=n).astype(float)
    rank = np.full(n, 1.0 / n)
    teleport = 0.85
    for _ in range(iterations):
        incoming = np.zeros(n, dtype=float)
        weight = np.zeros(src.size, dtype=float)
        positive = out_deg[src] > 0
        weight[positive] = rank[src[positive]] / out_deg[src[positive]]
        np.add.at(incoming, dst, weight)
        dangling = float(rank[out_deg == 0].sum())
        rank = (1.0 - teleport) / n + teleport * (incoming + dangling / n)
    return float(rank.max())


def rankdata(values):
    x = np.asarray(values, dtype=float)
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(x.size, dtype=float)
    sorted_x = x[order]
    start = 0
    while start < x.size:
        end = start
        while end + 1 < x.size and sorted_x[end + 1] == sorted_x[start]:
            end += 1
        ranks[order[start:end + 1]] = 0.5 * (start + end) + 1.0
        start = end + 1
    return ranks


def mannwhitney(left, right):
    """双侧 Mann-Whitney U，正态近似，含结校正。样本太少时返回空。"""
    a = np.asarray(left, dtype=float)
    b = np.asarray(right, dtype=float)
    n, m = int(a.size), int(b.size)
    if n < 3 or m < 3:
        return {"U": None, "p": None}
    ranks = rankdata(np.concatenate([a, b]))
    rank_sum = float(ranks[:n].sum())
    U = rank_sum - n * (n + 1) / 2.0
    pooled = np.concatenate([a, b])
    _, counts = np.unique(pooled, return_counts=True)
    tie = float(np.sum(counts ** 3 - counts))
    total = n + m
    sigma2 = n * m / 12.0 * ((total + 1) - tie / (total * (total - 1)))
    if sigma2 <= 0:
        return {"U": float(U), "p": None}
    z = (U - n * m / 2.0) / math.sqrt(sigma2)
    p = math.erfc(abs(z) / math.sqrt(2.0))
    return {"U": float(U), "p": float(p)}


def benjamini_hochberg(p_values):
    p = np.asarray(p_values, dtype=float)
    valid = np.isfinite(p)
    adjusted = np.full(p.shape, np.nan)
    if not np.any(valid):
        return adjusted
    order = np.argsort(p[valid])
    raw = p[valid][order]
    m = int(raw.size)
    running = 1.0
    out = np.empty(m, dtype=float)
    for index in range(m - 1, -1, -1):
        running = min(running, raw[index] * m / (index + 1))
        out[index] = running
    adjusted[np.flatnonzero(valid)[order]] = np.clip(out, 0.0, 1.0)
    return adjusted


def cohens_d(left, right):
    a = np.asarray(left, dtype=float)
    b = np.asarray(right, dtype=float)
    if a.size < 2 or b.size < 2:
        return {"d": None, "low": None, "high": None}
    pooled = ((a.size - 1) * a.var(ddof=1) + (b.size - 1) * b.var(ddof=1)) / (a.size + b.size - 2)
    if pooled <= 1e-18:
        return {"d": None, "low": None, "high": None}
    d = float((a.mean() - b.mean()) / math.sqrt(pooled))
    se = math.sqrt((a.size + b.size) / (a.size * b.size) + d * d / (2 * (a.size + b.size)))
    return {"d": d, "low": d - 1.96 * se, "high": d + 1.96 * se}


def bf01_bic(left, right):
    """BIC 近似的 BF01。不是 JZS 贝叶斯因子。用来给「无差异」一个数，并标明是近似。"""
    a = np.asarray(left, dtype=float)
    b = np.asarray(right, dtype=float)
    n = int(a.size + b.size)
    if n < 4:
        return None
    grand = float(np.concatenate([a, b]).mean())
    rss0 = float(np.sum((a - grand) ** 2) + np.sum((b - grand) ** 2))
    rss1 = float(np.sum((a - a.mean()) ** 2) + np.sum((b - b.mean()) ** 2))
    rss0 = max(rss0, 1e-18)
    rss1 = max(rss1, 1e-18)
    bic0 = n * math.log(rss0 / n) + 1 * math.log(n)
    bic1 = n * math.log(rss1 / n) + 2 * math.log(n)
    return float(math.exp((bic1 - bic0) / 2.0))


def population_order(opinions, epsilon):
    labels = cluster_labels(np.asarray(opinions, dtype=float), epsilon)
    n = int(labels.size)
    k = int(len(set(labels.tolist()))) if n else 0
    s1 = float(np.sum(labels == 0) / n) if n else None
    return {"k": k, "s1": s1, "labels": labels, "rho": pairwise_correlations(opinions, [str(i) for i in range(opinions.shape[1])])}
