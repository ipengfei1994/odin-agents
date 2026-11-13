"""把 Expand 的逐轮结果转换成 ODIN-Sim 的 ``RunOutput``。

只使用公开协议构造器；轨迹哈希沿用引擎的 ``sha1(traj.tobytes())[:16]`` 口径，
网络哈希沿用 ``sha1(src+dst int32 bytes)[:16]`` 口径，便于与平台结果对齐。
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from .sim_types import make_run_output

__all__ = [
    "build_run_output",
    "compute_network_hash",
    "compute_traj_hash",
    "validate_trajectory",
]


def compute_traj_hash(traj: np.ndarray) -> str:
    return hashlib.sha1(np.ascontiguousarray(traj).tobytes()).hexdigest()[:16]


def compute_network_hash(src: np.ndarray, dst: np.ndarray) -> str:
    h = hashlib.sha1()
    h.update(np.asarray(src, dtype=np.int32).tobytes())
    h.update(np.asarray(dst, dtype=np.int32).tobytes())
    return h.hexdigest()[:16]


def validate_trajectory(traj: np.ndarray) -> None:
    if traj.ndim != 3:
        raise ValueError(f"轨迹必须是 (T, N, D) 三维数组，实际形状 {traj.shape}")
    if traj.shape[0] < 2 or traj.shape[1] < 1 or traj.shape[2] < 1:
        raise ValueError(f"轨迹各维必须非空且 T>=2：{traj.shape}")
    if not np.isfinite(traj).all():
        raise ValueError("轨迹含 NaN/Inf：不得用填充值伪装缺失观测")


def build_run_output(
    *,
    trajectory: Sequence[Sequence[Sequence[float]]],
    is_adv: Sequence[bool],
    is_gov: Sequence[bool],
    series_ord: Mapping[str, Sequence[float]],
    series_all: Mapping[str, Sequence[float]],
    cost: Mapping[str, Any],
    params: Mapping[str, Any],
    meta: Mapping[str, Any],
    model_name: str,
) -> Any:
    traj = np.asarray(trajectory, dtype=float)
    validate_trajectory(traj)
    n_steps = traj.shape[0]

    ord_arrays = {k: np.asarray(v, dtype=float).ravel() for k, v in series_ord.items()}
    all_arrays = {k: np.asarray(v, dtype=float).ravel() for k, v in series_all.items()}
    for key, array in (*ord_arrays.items(), *all_arrays.items()):
        if array.size != n_steps:
            raise ValueError(f"序列 {key} 长度 {array.size} != 步数 {n_steps}")

    payload = dict(meta)
    payload.setdefault("traj_hash", compute_traj_hash(traj))
    payload.setdefault("network_hash", "")
    return make_run_output(
        traj=traj,
        is_adv=np.asarray(is_adv, dtype=bool),
        is_gov=np.asarray(is_gov, dtype=bool),
        series_ord=ord_arrays,
        series_all=all_arrays,
        cost=dict(cost),
        meta=payload,
        model_name=model_name,
        params=dict(params),
    )
