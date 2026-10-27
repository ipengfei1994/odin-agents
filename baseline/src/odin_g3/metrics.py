# -*- coding: utf-8 -*-
"""指标定义（baseline v1 的唯一实现位置）。

与协议 stage0/S0-02 §3 一一对应；每个函数都在 tests/test_metrics.py 中有
手算用例。任何指标口径变更必须同时改这三处。

记号
----
x_i(t) = (x_i0, x_i1) ∈ [-1, 1]^2      dim0 敏感维，dim1 关联维
E(t)  = extreme 占比（单维极端）        |x_i0| >= tau_ext
J(t)  = joint 占比（多维联合极端）      |x_i0| >= tau_ext 且 dim0·dim1 > 0 且 ||x_i|| >= tau_joint
"""
from __future__ import annotations

import numpy as np

__all__ = [
    "extreme_flags",
    "joint_flags",
    "rate",
    "series",
    "backfire",
    "first_cross",
    "alert_and_event",
    "recovery",
]


def extreme_flags(x: np.ndarray, tau_ext: float) -> np.ndarray:
    """单维极端：敏感维绝对值达到阈值。"""
    return np.abs(x[:, 0]) >= tau_ext


def joint_flags(x: np.ndarray, tau_ext: float, tau_joint: float) -> np.ndarray:
    """联合极端：敏感维极端 且 两维同向 且 模长达到联合阈值。"""
    same_dir = x[:, 0] * x[:, 1] > 0.0
    norm_ok = np.linalg.norm(x, axis=1) >= tau_joint
    return extreme_flags(x, tau_ext) & same_dir & norm_ok


def rate(flags: np.ndarray, mask: np.ndarray | None = None) -> float:
    """标志位占比；mask 为空时在全体上计算。"""
    if mask is None:
        return float(np.mean(flags)) if len(flags) else float("nan")
    n = int(mask.sum())
    if n == 0:
        return float("nan")
    return float(np.sum(flags & mask) / n)


def series(traj: np.ndarray, tau_ext: float, tau_joint: float,
           mask: np.ndarray | None = None) -> dict:
    """逐时间步指标序列。

    traj : (T+1, N, 2)
    """
    E = np.empty(len(traj))
    J = np.empty(len(traj))
    for t in range(len(traj)):
        E[t] = rate(extreme_flags(traj[t], tau_ext), mask)
        J[t] = rate(joint_flags(traj[t], tau_ext, tau_joint), mask)
    return {"extreme": E, "joint": J}


def backfire(E_treat: np.ndarray, E_ctrl: np.ndarray, delta: float) -> dict:
    """反噬判定（必须与同种子无治理对照配对）。

    bf_final     : 末态极端占比高于对照（"最终效果不好"）
    bf_transient : 轨迹上逐点超额曾达到 delta（"干预过程中造成短期恶化"）
    bf_any       : 两者之一
    """
    n = min(len(E_treat), len(E_ctrl))
    diff = E_treat[:n] - E_ctrl[:n]
    i_max = int(np.argmax(diff))
    return {
        "bf_final": bool(diff[n - 1] > 0.0),
        "bf_transient": bool(float(diff[i_max]) >= delta),
        "bf_any": bool(diff[n - 1] > 0.0 or float(diff[i_max]) >= delta),
        "excess_max": float(diff[i_max]),
        "excess_final": float(diff[n - 1]),
        "excess_t_max": i_max,
    }


def first_cross(series_arr: np.ndarray, thr: float) -> int | None:
    """序列首次达到阈值的步；未达到返回 None（右删失，不得当作负数处理）。"""
    idx = np.flatnonzero(np.asarray(series_arr) >= thr)
    return int(idx[0]) if len(idx) else None


def alert_and_event(J: np.ndarray, tau_alert: float, tau_event: float) -> dict:
    """预警步、事件步与提前量。

    lead_time = event_step - alert_step；事件未发生时 lead_time 为 None 且
    censored=True（右删失），不得用负数或末步代替。
    """
    a = first_cross(J, tau_alert)
    e = first_cross(J, tau_event)
    censored = e is None
    lead = None if (a is None or e is None) else int(e - a)
    return {
        "alert_step": a,
        "event_step": e,
        "lead_time": lead,
        "censored": bool(censored),
    }


def recovery(E: np.ndarray, stop_step: int) -> dict:
    """停投后风险指标变化（需要 gov_stop 场景）。

    rebound = E_end - E_stop；正值表示停投后风险回升（治理不持久）。
    """
    if stop_step is None or stop_step < 0 or stop_step >= len(E):
        return {"rebound": None, "E_at_stop": None, "E_end": None}
    return {
        "rebound": float(E[-1] - E[stop_step]),
        "E_at_stop": float(E[stop_step]),
        "E_end": float(E[-1]),
    }
