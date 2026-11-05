# -*- coding: utf-8 -*-
"""stage1 指标层：baseline 口径 + 时间/机制中介量。

口径纪律
--------
- `extreme` / `joint` / `backfire` / `first_cross` **直接复用** baseline，
  本模块只做 re-export，不重写（保证与阶段 0 同一把尺子）。
- 新增量全部标注为 stage1 新增，并在 `S1-01` 说明书里登记：
    auc           轨迹平均（速度与终点一起看）
    first_below   首次 ≤ 阈值的时间（右删失返回 None）
    rmst          受限平均时间（删失下唯一可估的"平均时间"）
    aligned_share 信任门中介量 M1
    mean_abs      维度平均强度（用于定义预降量 M2）
"""
from __future__ import annotations

import numpy as np

from ._baseline import metrics as _B

__all__ = [
    # --- baseline 口径（re-export）
    "extreme_flags", "joint_flags", "rate", "series", "backfire", "first_cross",
    # --- stage1 新增
    "flags", "path_series", "auc", "first_below", "rmst", "aligned_share",
    "mean_abs", "share_of_steps", "safe_div",
]

extreme_flags = _B.extreme_flags
joint_flags = _B.joint_flags
rate = _B.rate
series = _B.series
backfire = _B.backfire
first_cross = _B.first_cross


# ---------------------------------------------------------------- 基础


def safe_div(num: float, den: float) -> float:
    return float(num) / float(den) if den else float("nan")


def flags(traj: np.ndarray, tau_ext: float, tau_joint: float) -> tuple[np.ndarray, np.ndarray]:
    """(T+1, N) 的布尔标志矩阵（E 与 J）。

    traj : (T+1, N, 2)。返回 Bool 数组，便于对任意节点子集重新取分母
    （配对时处理组与对照组必须用同一批节点，见 S0-03 §1）。
    """
    n_t = len(traj)
    e = np.empty((n_t, traj.shape[1]), dtype=bool)
    j = np.empty_like(e)
    for t in range(n_t):
        e[t] = extreme_flags(traj[t], tau_ext)
        j[t] = joint_flags(traj[t], tau_ext, tau_joint)
    return e, j


def path_series(flags_mat: np.ndarray, mask: np.ndarray | None = None) -> np.ndarray:
    """把 (T+1, N) 标志矩阵压成 (T+1,) 的占比序列。"""
    if mask is None:
        return flags_mat.mean(axis=1).astype(float)
    n = int(np.sum(mask))
    if n == 0:
        return np.full(flags_mat.shape[0], np.nan)
    return flags_mat[:, mask].sum(axis=1).astype(float) / n


# ---------------------------------------------------------------- 时间类


def auc(arr) -> float:
    """序列的算术平均（步长 1，等价于梯形 AUC / 窗口长度）。"""
    a = np.asarray(arr, dtype=float)
    a = a[np.isfinite(a)]
    return float(a.mean()) if a.size else float("nan")


def first_below(arr, thr: float) -> int | None:
    """首次 ≤ thr 的步；未出现返回 None（右删失，不得记成 T 或负数）。"""
    a = np.asarray(arr, dtype=float)
    idx = np.flatnonzero(a <= thr)
    return int(idx[0]) if len(idx) else None


def rmst(times, horizon: int) -> dict:
    """受限平均时间（Restricted Mean Survival Time）。

    times  : 每个种子的首次达标步（None = 删失）
    返回   : mean / censored_rate / n
    为什么不用"未达标者的均值"：那只在删失与达标机制无关时才无偏，
    而这里"没达标"恰恰是治理有效的表现，直接丢掉会系统性低估时间。
    """
    ts = list(times)
    n = len(ts)
    if n == 0:
        return {"n": 0, "mean": float("nan"), "censored_rate": float("nan")}
    vals = [min(int(t), horizon) if t is not None else float(horizon) for t in ts]
    cens = sum(1 for t in ts if t is None) / n
    return {"n": n, "mean": float(np.mean(vals)), "censored_rate": float(cens)}


# ---------------------------------------------------------------- 机制中介量


def aligned_share(x: np.ndarray, b1: float, theta: float,
                  mask: np.ndarray | None = None) -> float:
    """M1：信任门开放比例 = share{|x_i1 − b1| ≤ θ}。

    这是 baseline 里 `theta_eff = theta + lam_trust·1[aligned]` 的指示变量本身，
    因此它不是一个新构造的代理，而是模型内部机制的直接读数。
    """
    ok = np.abs(x[:, 1] - b1) <= theta
    if mask is not None:
        ok = ok & mask
        n = int(mask.sum())
        return safe_div(float(ok.sum()), n)
    return float(ok.mean()) if len(ok) else float("nan")


def mean_abs(x: np.ndarray, dim: int, mask: np.ndarray | None = None) -> float:
    """指定维度上的平均强度 mean|x_i,dim|（用于预降量 M2）。"""
    v = np.abs(x[:, dim])
    if mask is not None:
        v = v[mask]
    return float(v.mean()) if v.size else float("nan")


def share_of_steps(flags_mat: np.ndarray, mask: np.ndarray | None = None) -> float:
    """节点-步层面的占比（用于 M3 抗拒暴露：被回推的节点-步 / 全部节点-步）。"""
    if flags_mat.size == 0:
        return float("nan")
    if mask is None:
        return float(flags_mat.mean())
    n = int(mask.sum())
    if n == 0:
        return float("nan")
    return safe_div(float(flags_mat[:, mask].sum()), float(n * flags_mat.shape[0]))
