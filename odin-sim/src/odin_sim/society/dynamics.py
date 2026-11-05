"""可配置维度的规则意见更新。

三种模型共用同一步长，差别只在“谁进入平均、有没有抗拒、有没有维度耦合”：

- ``degroot``：所有邻居都吸引，没有抗拒，没有耦合。
- ``hk``：只被意见向量距离小于自身 epsilon 的邻居吸引。
- ``extended``：每个维度各自做有界信任；超过抗拒阈值的维度被推开；
  吸引项再经过耦合矩阵。耦合矩阵对角线必须为 0。

更新是同步的：所有人用本步开始时的意见计算增量。增量先乘 ``(1 - stubbornness)``，
再加上噪声，然后限制单步幅度并截断到 [-1, 1]。这里的 DeGroot / HK 是小步增量，
不是一次跳到邻居均值，否则和扩展模型的步长不可比。
"""

import numpy as np

MODELS = ("degroot", "hk", "extended")


def coupling_matrix(cfg):
    n_dims = int(cfg["dynamics"]["n_dims"])
    matrix = np.asarray(cfg["dynamics"]["coupling"], dtype=float)
    if matrix.shape != (n_dims, n_dims):
        raise ValueError(
            f"coupling 的形状是 {matrix.shape}，但 n_dims={n_dims}。"
            "改变维度时要同时给出同尺寸的耦合矩阵。"
        )
    if np.any(np.abs(np.diag(matrix)) > 1e-12):
        raise ValueError("耦合矩阵对角线必须为 0，该维度自身的变化已经在吸引项里")
    return matrix


def _aggregate(n, n_dims, src, diff, weight, mask, alpha):
    weighted = weight[:, None] * mask
    num = np.zeros((n, n_dims))
    den = np.zeros((n, n_dims))
    np.add.at(num, src, weighted * diff)
    np.add.at(den, src, weighted)
    return np.where(den > 0.0, alpha * num / np.maximum(den, 1e-12), 0.0)


def _repulsion(n, n_dims, src, diff, weight, mask, strength):
    weighted = weight[:, None] * mask
    num = np.zeros((n, n_dims))
    den = np.zeros((n, n_dims))
    np.add.at(num, src, weighted * (-strength * np.sign(diff)))
    np.add.at(den, src, weighted)
    return np.where(den > 0.0, num / np.maximum(den, 1e-12), 0.0)


def propose_delta(opinions, graph, epsilon, stubbornness, cfg, rng):
    """返回每个人、每个维度的未截断增量，形状与 opinions 相同。"""
    model = cfg["dynamics"]["model"]
    if model not in MODELS:
        raise ValueError(f"dynamics.model 必须是 {MODELS} 之一，收到 {model!r}")
    x = np.asarray(opinions, dtype=float)
    n, n_dims = x.shape
    if int(cfg["dynamics"]["n_dims"]) != n_dims:
        raise ValueError("意见维度与 dynamics.n_dims 不一致")
    src, dst, weight = graph.directed()
    alpha = float(cfg["dynamics"]["alpha"])
    if src.size == 0:
        attraction = np.zeros_like(x)
        repulsion = np.zeros_like(x)
    else:
        diff = x[dst] - x[src]
        if model == "degroot":
            mask = np.ones(diff.shape, dtype=bool)
            attraction = _aggregate(n, n_dims, src, diff, weight, mask, alpha)
            repulsion = np.zeros_like(x)
        elif model == "hk":
            dist = np.linalg.norm(diff, axis=1)
            mask = np.broadcast_to((dist < epsilon[src])[:, None], diff.shape)
            attraction = _aggregate(n, n_dims, src, diff, weight, mask, alpha)
            repulsion = np.zeros_like(x)
        else:
            mask = np.abs(diff) < epsilon[src][:, None]
            attraction = _aggregate(n, n_dims, src, diff, weight, mask, alpha)
            far = np.abs(diff) > float(cfg["dynamics"]["reactance_threshold"])
            repulsion = _repulsion(
                n, n_dims, src, diff, weight, far, float(cfg["dynamics"]["reactance_strength"])
            )
    coupled = attraction @ coupling_matrix(cfg).T if model == "extended" else np.zeros_like(x)
    delta = (attraction + repulsion + coupled) * (1.0 - np.asarray(stubbornness, dtype=float))[:, None]
    noise = float(cfg["dynamics"]["noise"])
    if noise > 0.0:
        delta = delta + rng.normal(0.0, noise, size=delta.shape)
    return delta


def apply_delta(opinions, delta, max_delta):
    """限制单步幅度并截断到 [-1, 1]。返回新意见，以及每个人是否被限制过。"""
    proposal = np.asarray(opinions, dtype=float) + np.asarray(delta, dtype=float)
    limited = np.clip(proposal, opinions - max_delta, opinions + max_delta)
    bounded = np.clip(limited, -1.0, 1.0)
    capped = np.any(np.abs(bounded - proposal) > 1e-8, axis=1)
    return bounded, capped
