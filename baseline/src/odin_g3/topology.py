# -*- coding: utf-8 -*-
"""网络生成与布点规则（纯 numpy 实现，不依赖 networkx）。

设计取舍
--------
不复用 networkx 的原因：BA 生成的随机数消耗方式在不同 networkx 版本间有过变化，
跨机器复现需要把整条依赖链钉子钉死。这里用 numpy 的 PCG64 自行实现，
只需锁定 numpy 主版本即可保证同一 seed 得到同一张图（图结构哈希写入运行日志）。
"""
from __future__ import annotations

import numpy as np

__all__ = ["build_network", "select_placement", "network_hash"]


def build_network(n: int, seed: int, kind: str = "ba", m: int = 3,
                  signs: np.ndarray | None = None, homophily: float = 0.0) -> dict:
    """生成无向网络，返回 COO 形式的双向边表。

    参数
    ----
    signs     : 每个节点的初始立场符号（用于同配重连）；None 表示不做同配
    homophily : 跨立场边被重连为同立场边的概率（0 = 无同配，1 = 完全同配）

    返回
    ----
    dict(src, dst, deg, n_edges, hash, cross_edge_ratio)
    """
    rng = np.random.default_rng(np.random.SeedSequence([seed, 1101]))

    if kind == "ba":
        m0 = m + 1
        adj = [set() for _ in range(n)]
        for i in range(m0):
            for j in range(i + 1, m0):
                adj[i].add(j)
                adj[j].add(i)
        repeated: list[int] = []
        for node in range(m0):
            repeated.extend([node] * len(adj[node]))
        for node in range(m0, n):
            chosen: set[int] = set()
            while len(chosen) < m:
                cand = repeated[int(rng.integers(0, len(repeated)))]
                if cand != node:
                    chosen.add(cand)
            for tgt in sorted(chosen):
                adj[node].add(tgt)
                adj[tgt].add(node)
            repeated.extend(sorted(chosen))
            repeated.extend([node] * m)
    elif kind == "er":  # 敏感性检查用：Erdős–Rényi，平均度 2m
        p = 2.0 * m / max(n - 1, 1)
        adj = [set() for _ in range(n)]
        for i in range(n):
            for j in range(i + 1, n):
                if rng.random() < p:
                    adj[i].add(j)
                    adj[j].add(i)
    elif kind == "ring":  # 规则网络对照（每个节点连 2m 个近邻）
        adj = [set() for _ in range(n)]
        for i in range(n):
            for k in range(1, m + 1):
                j = (i + k) % n
                adj[i].add(j)
                adj[j].add(i)
    else:
        raise ValueError(f"unknown network kind: {kind}")

    cross_ratio = float("nan")
    if signs is not None and homophily > 0.0:
        adj, cross_ratio = _rewire_homophily(adj, np.asarray(signs), homophily, rng)
    else:
        cross_ratio = _cross_ratio(adj, np.asarray(signs) if signs is not None else None)

    src: list[int] = []
    dst: list[int] = []
    for i in range(n):
        for j in sorted(adj[i]):
            src.append(i)
            dst.append(j)
    src_a = np.asarray(src, dtype=np.int32)
    dst_a = np.asarray(dst, dtype=np.int32)
    deg = np.bincount(src_a, minlength=n).astype(np.int32)
    net = {"src": src_a, "dst": dst_a, "deg": deg, "n_edges": int(len(src_a) // 2),
           "cross_edge_ratio": cross_ratio}
    net["hash"] = network_hash(net)
    return net


def _cross_ratio(adj, signs) -> float:
    if signs is None:
        return float("nan")
    tot = cross = 0
    for i in range(len(adj)):
        for j in adj[i]:
            if j > i:
                tot += 1
                if signs[i] != signs[j]:
                    cross += 1
    return float(cross / tot) if tot else float("nan")


def _rewire_homophily(adj, signs, homophily: float, rng) -> tuple[list, float]:
    """按概率把跨立场边重连为同立场边（保持度序列大致不变）。

    这是对"回声室"这一本课题前提的最小建模：不引入新的动力学参数，
    只在网络层上抑制跨立场接触。重连后统计残余跨立场边占比写入日志。
    """
    by_sign = {1.0: np.flatnonzero(signs > 0), -1.0: np.flatnonzero(signs <= 0)}
    for i in range(len(adj)):
        for j in list(adj[i]):
            if j <= i:
                continue
            if signs[i] == signs[j]:
                continue
            if rng.random() >= homophily:
                continue
            pool = by_sign[1.0 if signs[i] > 0 else -1.0]
            for _ in range(20):
                k = int(pool[int(rng.integers(0, len(pool)))])
                if k == i or k in adj[i]:
                    continue
                adj[i].discard(j)
                adj[j].discard(i)
                adj[i].add(k)
                adj[k].add(i)
                break
    return adj, _cross_ratio(adj, signs)


def network_hash(net: dict) -> str:
    import hashlib

    h = hashlib.sha1()
    h.update(net["src"].tobytes())
    h.update(net["dst"].tobytes())
    return h.hexdigest()[:16]


def select_placement(net: dict, n_select: int, candidates: np.ndarray,
                     rule: str, seed: int) -> np.ndarray:
    """从 candidates 中挑出 n_select 个治理节点（布点规则）。

    rule = "hub"    : 按度数降序取前 n（同度按 node id 升序，确定性）
    rule = "random" : 在 candidates 上无放回均匀抽样
    """
    if n_select <= 0:
        return np.empty(0, dtype=np.int32)
    cand = np.asarray(candidates, dtype=np.int32)
    if n_select >= len(cand):
        return np.sort(cand)
    if rule == "hub":
        deg = net["deg"][cand]
        order = np.lexsort((cand, -deg))  # 主键 -deg，次键 id
        return np.sort(cand[order[:n_select]])
    if rule == "random":
        rng = np.random.default_rng(np.random.SeedSequence([seed, 1203]))
        picked = rng.choice(cand, size=n_select, replace=False)
        return np.sort(picked.astype(np.int32))
    raise ValueError(f"unknown placement rule: {rule}")
