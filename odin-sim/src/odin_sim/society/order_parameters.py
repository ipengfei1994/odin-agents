"""两个无治理实验共用的序参量。

口径来自本次锁定，不把文献里的别的极化公式混进来：

- M₁ BC：各意见维的双峰系数。大于 5/9 记为双峰。
- M₂ K、M₃ S₁：意见向量的单链接聚类。实验里的距离阈值等于当次 ε，
  因为 HK 中距离小于 ε 的人仍可能互相影响。K=1 读作共识，K=2 读作极化，更大读作碎片。
- M₄ D_aff：两个最大簇的自身情绪均值之差的绝对值。Levy 与 Hruschka 的温度计
  量的是对不同意者的感受；这里没有那道题，所以不用意见距离代替。簇数小于 2 时留空。
- M₅ ρ_obs：agent 之间、两个议题维的 Pearson 相关，对应议题对齐。某维没有方差时留空。

Piao 的离散偏离度 P_pol 不在这里计算。本引擎的意见是 [-1, 1] 上的实数，没有整数档 k。
"""

from __future__ import annotations

import numpy as np

from .metrics import bimodality_coefficient

CLUSTER_DISTANCE = 0.3
BC_BIMODAL_ABOVE = 5.0 / 9.0


def cluster_labels(opinions, threshold=CLUSTER_DISTANCE):
    """单链接聚类。返回 0..K-1，0 是最大簇，其次按人数、再按最小下标。"""
    x = np.asarray(opinions, dtype=float)
    n = int(x.shape[0])
    parent = np.arange(n)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if ra < rb:
            parent[rb] = ra
        else:
            parent[ra] = rb

    for i in range(n):
        if i + 1 >= n:
            break
        dist = np.linalg.norm(x[i + 1:] - x[i], axis=1)
        for offset in np.flatnonzero(dist < threshold):
            union(i, i + 1 + int(offset))
    roots = np.array([find(i) for i in range(n)]) if n else np.zeros(0, dtype=int)
    order = []
    seen = set()
    for root in roots.tolist():
        if root in seen:
            continue
        seen.add(root)
        members = np.flatnonzero(roots == root)
        order.append((int(-members.size), int(members.min()), int(root)))
    order.sort()
    remap = {root: rank for rank, (_, _, root) in enumerate(order)}
    return np.array([remap[root] for root in roots], dtype=int)


def reading_of_k(k):
    if k == 1:
        return "共识"
    if k == 2:
        return "极化"
    if k > 2:
        return "碎片"
    return ""


def affective_distance(emotion, labels):
    """两个最大簇的自身情绪差。不足两簇时返回 None。"""
    labels = np.asarray(labels)
    present = [lab for lab in (0, 1) if np.any(labels == lab)]
    if len(present) < 2:
        return None
    emotion = np.asarray(emotion, dtype=float)
    left = float(emotion[labels == 0].mean())
    right = float(emotion[labels == 1].mean())
    return abs(left - right)


def pairwise_correlations(opinions, dim_names):
    """每对议题一个相关系数。无方差的维不产出数字。"""
    x = np.asarray(opinions, dtype=float)
    names = list(dim_names)
    rows = []
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            left = x[:, i]
            right = x[:, j]
            if left.size < 2 or float(left.std()) < 1e-12 or float(right.std()) < 1e-12:
                rho = None
            else:
                rho = float(np.corrcoef(left, right)[0, 1])
                if not np.isfinite(rho):
                    rho = None
            rows.append((names[i], names[j], rho))
    return rows


def step_order_parameters(opinions, emotion, dim_names, threshold=CLUSTER_DISTANCE):
    x = np.asarray(opinions, dtype=float)
    labels = cluster_labels(x, threshold)
    n = int(x.shape[0])
    k = int(len(set(labels.tolist()))) if n else 0
    largest = int(np.sum(labels == 0)) if n else 0
    bcs = []
    for dim in range(x.shape[1]):
        bc = bimodality_coefficient(x[:, dim])
        bcs.append({
            "dim": dim_names[dim],
            "bc": None if not np.isfinite(bc) else float(bc),
            "bimodal": bool(np.isfinite(bc) and bc > BC_BIMODAL_ABOVE),
        })
    return {
        "bc": bcs,
        "k": k,
        "reading": reading_of_k(k),
        "s1": float(largest / n) if n else None,
        "d_aff": affective_distance(emotion, labels),
        "rho": pairwise_correlations(x, dim_names),
        "labels": labels,
    }
