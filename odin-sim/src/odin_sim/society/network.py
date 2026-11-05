"""稀疏社会网络。

边是无向的。关系类型按写入顺序保留先到的那一种：identity，然后 region，然后 bridge。
这份 person_model 没有家庭编号，identity_tag 又与 occupation 相同，所以第一版不发明家庭，
也不再单开一条职业边。身份社区、同地区和跨地区桥是结构假设，不使用意见来连边。

``ba`` / ``ws`` / ``sbm`` / ``er`` / ``ring`` 是不含身份信息的结构基线，边记为 baseline
（sbm 的块内边记为 identity，块间边记为 bridge，块就是 identity_tag）。
随机数序列由调用方传入的 Generator 决定，本模块内部不再另取种子。
"""

from collections import deque

import numpy as np

KINDS = ("layered", "ba", "ws", "sbm", "er", "ring")
RELATION_IDENTITY = "identity"
RELATION_REGION = "region"
RELATION_BRIDGE = "bridge"
RELATION_BASELINE = "baseline"


class SocialGraph:
    def __init__(self, agent_ids, src, dst, weight, relation, stats):
        self.agent_ids = list(agent_ids)
        self.src = np.asarray(src, dtype=np.int64)
        self.dst = np.asarray(dst, dtype=np.int64)
        self.weight = np.asarray(weight, dtype=float)
        self.relation = np.asarray(relation)
        self.stats = dict(stats)
        if not (self.src.shape == self.dst.shape == self.weight.shape == self.relation.shape):
            raise ValueError("边数组长度不一致")
        if self.src.size and (np.any(self.src == self.dst) or np.any(self.src > self.dst)):
            raise ValueError("无向边必须满足 src < dst，且不能有自环")

    @property
    def n(self):
        return len(self.agent_ids)

    def directed(self):
        """动力学使用的双向边。每条无向边出现两次。"""
        if self.src.size == 0:
            empty_i = np.zeros(0, dtype=np.int64)
            empty_w = np.zeros(0, dtype=float)
            return empty_i, empty_i.copy(), empty_w
        return (
            np.concatenate([self.src, self.dst]),
            np.concatenate([self.dst, self.src]),
            np.concatenate([self.weight, self.weight]),
        )


def _pack(agent_ids, edges, labels):
    if edges:
        edges = sorted(edges, key=lambda item: (item[0], item[1], item[2]))
        src = np.array([e[0] for e in edges], dtype=np.int64)
        dst = np.array([e[1] for e in edges], dtype=np.int64)
        relation = np.array([e[2] for e in edges])
        weight = np.array([e[3] for e in edges], dtype=float)
    else:
        src = np.zeros(0, dtype=np.int64)
        dst = np.zeros(0, dtype=np.int64)
        relation = np.array([])
        weight = np.zeros(0, dtype=float)
    stats = _stats(len(agent_ids), src, dst, relation, labels)
    return SocialGraph(agent_ids, src, dst, weight, relation, stats)


def _stats(n, src, dst, relation, labels):
    labels = np.asarray(labels)
    degree = np.bincount(np.concatenate([src, dst]), minlength=n) if n else np.zeros(0)
    counts = {name: int(np.sum(relation == name)) for name in (
        RELATION_IDENTITY, RELATION_REGION, RELATION_BRIDGE, RELATION_BASELINE)}
    cross = 0
    if src.size:
        cross = int(np.sum(labels[src] != labels[dst]))
    components = _components(n, src, dst)
    largest = max(components, key=len) if components else []
    path_length, path_sources = _mean_path_length(n, src, dst, largest)
    return {
        "n_nodes": int(n),
        "n_edges": int(src.size),
        "mean_degree": float(degree.mean()) if n else 0.0,
        "min_degree": int(degree.min()) if n else 0,
        "max_degree": int(degree.max()) if n else 0,
        "relation_counts": counts,
        "cross_edge_ratio": float(cross / src.size) if src.size else 0.0,
        "modularity": _modularity(n, src, dst, labels),
        "n_components": len(components),
        "largest_component_fraction": float(len(largest) / n) if n else 0.0,
        "mean_path_length": path_length,
        "path_length_sources": path_sources,
    }


def _components(n, src, dst):
    adj = [[] for _ in range(n)]
    for i, j in zip(src.tolist(), dst.tolist()):
        adj[i].append(j)
        adj[j].append(i)
    seen = np.zeros(n, dtype=bool)
    groups = []
    for start in range(n):
        if seen[start]:
            continue
        group = []
        queue = deque([start])
        seen[start] = True
        while queue:
            node = queue.popleft()
            group.append(node)
            for nxt in adj[node]:
                if not seen[nxt]:
                    seen[nxt] = True
                    queue.append(nxt)
        groups.append(group)
    return groups


def _mean_path_length(n, src, dst, largest):
    """最大连通片上的平均最短路。

    片不超过 250 个节点时对每个起点都做搜索。更大的片改从节点编号里等距抽取 40 个起点，
    避免 1000 人的全对最短路拖住每次实验。返回（平均长度, 起点数）。
    """
    size = len(largest)
    if size <= 1:
        return 0.0, 0
    ordered = sorted(largest)
    index = -np.ones(n, dtype=int)
    for local, node in enumerate(ordered):
        index[node] = local
    adj = [[] for _ in range(size)]
    for i, j in zip(src.tolist(), dst.tolist()):
        if index[i] >= 0 and index[j] >= 0:
            adj[index[i]].append(index[j])
            adj[index[j]].append(index[i])
    if size <= 250:
        sources = list(range(size))
    else:
        sources = sorted(set(np.linspace(0, size - 1, 40).astype(int).tolist()))
    total = 0
    counted = 0
    for start in sources:
        dist = [-1] * size
        dist[start] = 0
        queue = deque([start])
        while queue:
            node = queue.popleft()
            for nxt in adj[node]:
                if dist[nxt] < 0:
                    dist[nxt] = dist[node] + 1
                    total += dist[nxt]
                    counted += 1
                    queue.append(nxt)
        if any(item < 0 for item in dist):
            raise RuntimeError("最大连通片内部不连通，网络统计有误")
    return float(total / counted), len(sources)


def _modularity(n, src, dst, labels):
    """身份标签划分上的 Newman 模块度。没有边时为 0。"""
    m = int(src.size)
    if m == 0 or n == 0:
        return 0.0
    degree = np.bincount(np.concatenate([src, dst]), minlength=n).astype(float)
    codes = {label: i for i, label in enumerate(dict.fromkeys(labels.tolist()))}
    community = np.array([codes[label] for label in labels], dtype=int)
    inside = {}
    strength = {}
    for node, comm in enumerate(community):
        strength[comm] = strength.get(comm, 0.0) + degree[node]
    for i, j in zip(src.tolist(), dst.tolist()):
        if community[i] == community[j]:
            comm = int(community[i])
            inside[comm] = inside.get(comm, 0.0) + 1.0
    two_m = 2.0 * m
    score = 0.0
    for comm, deg_sum in strength.items():
        score += inside.get(comm, 0.0) / m - (deg_sum / two_m) ** 2
    return float(score)


def _add(seen, edges, i, j, relation, weight):
    if i == j:
        return False
    a, b = (i, j) if i < j else (j, i)
    if (a, b) in seen:
        return False
    seen.add((a, b))
    edges.append((a, b, relation, float(weight)))
    return True


def _choice(rng, candidates, k):
    if k <= 0 or len(candidates) == 0:
        return []
    take = min(k, len(candidates))
    picked = rng.choice(np.asarray(candidates, dtype=np.int64), size=take, replace=False)
    return [int(v) for v in np.atleast_1d(picked)]


def _layered(residents, cfg, rng):
    n = len(residents)
    identity = [r.persona.identity_tag for r in residents]
    region = [r.persona.region for r in residents]
    by_identity = {}
    by_region = {}
    for index, (tag, area) in enumerate(zip(identity, region)):
        by_identity.setdefault(tag, []).append(index)
        by_region.setdefault(area, []).append(index)
    seen, edges = set(), []
    for index in range(n):
        pool = [j for j in by_identity[identity[index]] if j != index]
        for other in _choice(rng, pool, int(cfg["k_identity"])):
            _add(seen, edges, index, other, RELATION_IDENTITY, cfg["weight_identity"])
    for index in range(n):
        pool = [j for j in by_region[region[index]] if j != index and identity[j] != identity[index]]
        for other in _choice(rng, pool, int(cfg["k_region"])):
            _add(seen, edges, index, other, RELATION_REGION, cfg["weight_region"])
    everyone = np.arange(n)
    for index in range(n):
        pool = everyone[np.array(region) != region[index]]
        for other in _choice(rng, pool, int(cfg["k_bridge"])):
            _add(seen, edges, index, other, RELATION_BRIDGE, cfg["weight_bridge"])
    return edges


def _ba_pairs(n, m, rng):
    if m < 1 or n <= m:
        raise ValueError(f"ba 需要 n > m ≥ 1，收到 n={n}, m={m}")
    m0 = m + 1
    adj = [set() for _ in range(n)]
    for i in range(m0):
        for j in range(i + 1, m0):
            adj[i].add(j)
            adj[j].add(i)
    repeated = []
    for node in range(m0):
        repeated.extend([node] * len(adj[node]))
    for node in range(m0, n):
        chosen = set()
        guard = 0
        while len(chosen) < m:
            guard += 1
            if guard > m * 1000:
                raise RuntimeError(f"BA 在节点 {node} 上采样失败")
            cand = int(repeated[int(rng.integers(0, len(repeated)))])
            if cand != node:
                chosen.add(cand)
        for tgt in sorted(chosen):
            adj[node].add(tgt)
            adj[tgt].add(node)
            repeated.append(tgt)
        repeated.extend([node] * m)
    return adj


def _ring_adj(n, m):
    if m < 1 or n <= 2 * m:
        raise ValueError(f"ring / ws 需要 n > 2m ≥ 2，收到 n={n}, m={m}")
    adj = [set() for _ in range(n)]
    for i in range(n):
        for k in range(1, m + 1):
            j = (i + k) % n
            adj[i].add(j)
            adj[j].add(i)
    return adj


def _ws_pairs(n, m, beta, rng):
    adj = _ring_adj(n, m)
    if beta < 0 or beta > 1:
        raise ValueError(f"ws_beta 必须在 [0, 1]，收到 {beta}")
    if beta == 0:
        return adj
    for i in range(n):
        for k in range(1, m + 1):
            j = (i + k) % n
            if rng.random() >= beta or j not in adj[i]:
                continue
            for _ in range(20):
                cand = int(rng.integers(0, n))
                if cand != i and cand not in adj[i]:
                    adj[i].remove(j)
                    adj[j].remove(i)
                    adj[i].add(cand)
                    adj[cand].add(i)
                    break
    return adj


def _pairs_from_adj(adj, relation, weight):
    edges = []
    for i, nbrs in enumerate(adj):
        for j in nbrs:
            if i < j:
                edges.append((i, j, relation, weight))
    return edges


def _bernoulli_edges(n, labels, pin, pout, rng, within, between):
    if not 0 <= pout <= 1 or not 0 <= pin <= 1:
        raise ValueError(f"连边概率必须在 [0, 1]，收到 pin={pin}, pout={pout}")
    iu, ju = np.triu_indices(n, k=1)
    same = labels[iu] == labels[ju]
    prob = np.where(same, pin, pout)
    keep = rng.random(iu.shape[0]) < prob
    relation = np.where(same, within, between)
    return [
        (int(i), int(j), str(rel), 1.0)
        for i, j, rel in zip(iu[keep], ju[keep], relation[keep])
    ]


def _sbm_probs(n, labels, mean_degree, ratio):
    if mean_degree <= 0:
        raise ValueError("mean_degree 必须为正")
    if ratio < 0:
        raise ValueError("sbm_ratio 不能为负")
    _, counts = np.unique(labels, return_counts=True)
    avg_in = float(np.mean(counts - 1))
    avg_out = (n - 1) - avg_in
    denom = avg_in + ratio * avg_out
    if denom <= 0:
        raise ValueError("sbm 的块大小无法给出正的连边概率")
    pin = min(1.0, mean_degree / denom)
    pout = min(1.0, ratio * pin)
    return pin, pout


def build_network(residents, cfg, rng):
    kind = cfg["kind"]
    if kind not in KINDS:
        raise ValueError(f"network.kind 必须是 {KINDS} 之一，收到 {kind!r}")
    n = len(residents)
    labels = np.array([r.persona.identity_tag for r in residents])
    ids = [r.agent_id for r in residents]
    m = int(cfg["m"])
    if kind == "layered":
        edges = _layered(residents, cfg, rng)
    elif kind == "ba":
        edges = _pairs_from_adj(_ba_pairs(n, m, rng), RELATION_BASELINE, 1.0)
    elif kind == "ring":
        edges = _pairs_from_adj(_ring_adj(n, m), RELATION_BASELINE, 1.0)
    elif kind == "ws":
        edges = _pairs_from_adj(_ws_pairs(n, m, float(cfg["ws_beta"]), rng), RELATION_BASELINE, 1.0)
    elif kind == "er":
        prob = min(1.0, float(cfg["mean_degree"]) / max(n - 1, 1))
        edges = _bernoulli_edges(
            n, labels, prob, prob, rng, RELATION_BASELINE, RELATION_BASELINE
        )
    else:
        pin, pout = _sbm_probs(n, labels, float(cfg["mean_degree"]), float(cfg["sbm_ratio"]))
        edges = _bernoulli_edges(n, labels, pin, pout, rng, RELATION_IDENTITY, RELATION_BRIDGE)
    return _pack(ids, edges, labels)
