"""群体描述统计。

这些数回答的不是同一个问题，不能互相替代：

- ``disagreement``：大家离全体均值有多远（分歧）。
- ``community_separation``：身份社区质心之间的距离，减去社区内部到质心的平均距离。
- ``extreme_rate``：至少有一个维度绝对值达到阈值的人数比例。
- ``joint_rate``：意见向量均方根达到阈值的人数比例。
- ``bimodality``：单个维度分布的双峰系数，均匀分布大约是 5/9。
- ``neighbor_opinion_corr``：边上两端意见的相关，描述局部趋同。
"""

import numpy as np


def extreme_rate(opinions, threshold):
    return float((np.max(np.abs(opinions), axis=1) >= threshold).mean())


def joint_rate(opinions, threshold):
    rms = np.sqrt(np.mean(np.asarray(opinions, dtype=float) ** 2, axis=1))
    return float((rms >= threshold).mean())


def disagreement(opinions):
    centered = np.asarray(opinions, dtype=float)
    centered = centered - centered.mean(axis=0)
    return float(np.linalg.norm(centered, axis=1).mean())


def bimodality_coefficient(values):
    """双峰系数。方差接近 0 时返回 0。样本少于 4 时返回 nan。"""
    x = np.asarray(values, dtype=float)
    n = int(x.size)
    if n < 4:
        return float("nan")
    mu = x.mean()
    m2 = float(np.mean((x - mu) ** 2))
    if m2 < 1e-12:
        return 0.0
    m3 = float(np.mean((x - mu) ** 3))
    m4 = float(np.mean((x - mu) ** 4))
    skew = m3 / m2 ** 1.5
    excess = m4 / m2 ** 2 - 3.0
    denom = excess + 3.0 * (n - 1) ** 2 / ((n - 2) * (n - 3))
    if denom <= 1e-12:
        return float("nan")
    return float((skew ** 2 + 1.0) / denom)


def community_separation(opinions, labels):
    x = np.asarray(opinions, dtype=float)
    labels = np.asarray(labels)
    names = list(dict.fromkeys(labels.tolist()))
    centroids = []
    within = []
    for name in names:
        block = x[labels == name]
        center = block.mean(axis=0)
        centroids.append(center)
        within.append(float(np.linalg.norm(block - center, axis=1).mean()))
    centroids = np.stack(centroids)
    if len(names) < 2:
        between = 0.0
    else:
        diff = centroids[:, None, :] - centroids[None, :, :]
        dist = np.linalg.norm(diff, axis=-1)
        iu = np.triu_indices(len(names), k=1)
        between = float(dist[iu].mean())
    within_mean = float(np.mean(within))
    return {
        "between_community": between,
        "within_community": within_mean,
        "community_separation": between - within_mean,
        "n_communities": len(names),
    }


def neighbor_opinion_corr(opinions, src, dst):
    x = np.asarray(opinions, dtype=float)
    src = np.asarray(src)
    dst = np.asarray(dst)
    if src.size < 3:
        return 0.0
    cors = []
    for dim in range(x.shape[1]):
        left = x[src, dim]
        right = x[dst, dim]
        if left.std() < 1e-8 or right.std() < 1e-8:
            continue
        cors.append(float(np.corrcoef(left, right)[0, 1]))
    finite = [c for c in cors if np.isfinite(c)]
    return float(np.mean(finite)) if finite else 0.0


def mean_abs_dim_corr(opinions):
    x = np.asarray(opinions, dtype=float)
    if x.shape[1] < 2 or x.shape[0] < 3:
        return 0.0
    if np.any(x.std(axis=0) < 1e-8):
        # 常数维度没有相关系数。去掉之后再算，避免整表变成 nan。
        keep = x.std(axis=0) >= 1e-8
        x = x[:, keep]
        if x.shape[1] < 2:
            return 0.0
    corr = np.corrcoef(x, rowvar=False)
    mask = ~np.eye(corr.shape[0], dtype=bool)
    values = np.abs(corr[mask])
    values = values[np.isfinite(values)]
    return float(values.mean()) if values.size else 0.0


def trajectory_series(traj, labels, src, dst, cfg):
    """每一步一条标量。第 0 行是初始状态。"""
    traj = np.asarray(traj, dtype=float)
    steps, _, n_dims = traj.shape
    thr_ext = float(cfg["metrics"]["extreme_threshold"])
    thr_joint = float(cfg["metrics"]["joint_threshold"])
    series = {
        "extreme": np.empty(steps),
        "joint": np.empty(steps),
        "disagreement": np.empty(steps),
        "community_separation": np.empty(steps),
        "within_community": np.empty(steps),
        "between_community": np.empty(steps),
        "neighbor_opinion_corr": np.empty(steps),
        "mean_var": np.empty(steps),
        "abs_dim_corr": np.empty(steps),
        "bc_max": np.empty(steps),
    }
    for dim in range(n_dims):
        series[f"mean_d{dim}"] = traj[:, :, dim].mean(axis=1)
        series[f"var_d{dim}"] = traj[:, :, dim].var(axis=1)
    for t in range(steps):
        snap = traj[t]
        groups = community_separation(snap, labels)
        bc = [bimodality_coefficient(snap[:, dim]) for dim in range(n_dims)]
        finite_bc = [v for v in bc if np.isfinite(v)]
        series["extreme"][t] = extreme_rate(snap, thr_ext)
        series["joint"][t] = joint_rate(snap, thr_joint)
        series["disagreement"][t] = disagreement(snap)
        series["community_separation"][t] = groups["community_separation"]
        series["within_community"][t] = groups["within_community"]
        series["between_community"][t] = groups["between_community"]
        series["neighbor_opinion_corr"][t] = neighbor_opinion_corr(snap, src, dst)
        series["mean_var"][t] = float(snap.var(axis=0).mean())
        series["abs_dim_corr"][t] = mean_abs_dim_corr(snap)
        series["bc_max"][t] = float(max(finite_bc)) if finite_bc else float("nan")
    jumped = np.abs(np.diff(traj, axis=0)).mean(axis=(1, 2))
    series["mean_abs_delta"] = np.concatenate([np.zeros(1), jumped])
    return series
