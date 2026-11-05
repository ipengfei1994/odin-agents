# -*- coding: utf-8 -*-
"""stage1 模型内核：baseline v1 机制 + 三个可关闭的开关 + 中介量埋点。

更新式与 baseline 完全一致（见 stage0/S0-02 §2），只做了三处**结构性**扩展：

1. `order`（顺序）
   - sensitive_only : 全程只治敏感维（= baseline `direct`）
   - related_first  : 先关联维 t<τ，再敏感维（= baseline `cross`）
   - sensitive_first: 先敏感维后关联维（顺序反转对照）
   - related_only   : 全程只治关联维（"只回避、不过桥"对照）
2. `reactance`（抗拒）与 `gate`（信任门）可以**独立**开关，用于 2×2 消融：
   - gate="align"  : baseline 口径 θ_eff = θ + λ_trust·1[|x_i1 − b1| ≤ θ]
   - gate="open"   : θ_eff = θ + λ_trust（等价于恒不触发抗拒）
   - gate="closed" : θ_eff = θ（有预热也不放宽）
3. `rho` 拆成 `rho_init`（初值相关）与 `rho_couple`（耦合系数），默认相等。

**保真约束**：当 order/reactance/gate 取默认、rho_init=rho_couple 时，
同一 seed 的轨迹与 baseline **逐位相同**（`tests/test_baseline_parity.py`）。

埋点（不改变动力学，只读）
--------------------------
aligned     : M1 信任门开放比例 |x_i1| ≤ θ
abs0 / abs1 : 两维平均强度（M2 预降量 = abs0[0] − abs0[τ]）
repel       : M3 抗拒暴露比例（被回推的节点-步占比）
gov_cov     : 治理邻居覆盖率（描述性，解释随机/hub 布点差异）
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from math import sqrt

import numpy as np

from . import metrics as M
from ._baseline import topology as _topo
from .config import Config, Params

__all__ = ["SimResult", "simulate", "assign_roles", "initial_opinions",
           "addressed_dims", "clear_caches"]

_NET_CACHE: dict = {}
_INIT_CACHE: dict = {}


# ---------------------------------------------------------------- 初值与角色


def initial_opinions(p: Params, seed: int) -> np.ndarray:
    """初值生成（与 baseline 同口径；rho -> rho_init）。返回 (N,2)。"""
    rng = np.random.default_rng(np.random.SeedSequence([seed, 1201]))
    n = p.N
    if p.init == "bimodal":
        sign = np.where(rng.random(n) < 0.5, -1.0, 1.0)
        mag = np.clip(rng.normal(p.init_mu, p.init_sigma, n), 0.02, 1.0)
        x0 = sign * mag
    elif p.init == "moderate":
        x0 = np.clip(rng.normal(0.0, p.init_sigma, n), -1.0, 1.0)
    else:
        raise ValueError(f"unknown init: {p.init}")
    noise = rng.normal(0.0, p.init_noise_dim1, n)
    x1 = np.clip(p.rho_init * x0 + sqrt(max(1.0 - p.rho_init ** 2, 0.0)) * noise,
                 -1.0, 1.0)
    return np.column_stack([x0, x1])


def assign_roles(cfg: Config, p: Params, seed: int, net: dict,
                 x_init: np.ndarray) -> dict:
    """分配恶意源与治理节点，并确定各自被钉死的立场（与 baseline 同口径）。"""
    n = p.N
    rng = np.random.default_rng(np.random.SeedSequence([seed, 1202]))

    beta_adv = 0.0 if cfg.mode == "noadv" else p.beta_adv
    n_adv = int(round(beta_adv * n))
    if n_adv > 0:
        adv_nodes = np.sort(rng.choice(n, size=n_adv, replace=False)).astype(np.int32)
    else:
        adv_nodes = np.empty(0, dtype=np.int32)
    is_adv = np.zeros(n, dtype=bool)
    is_adv[adv_nodes] = True
    adv_stance = np.zeros((n, 2))
    if n_adv > 0:
        signs = np.where(x_init[adv_nodes, 0] >= 0, 1.0, -1.0)
        adv_stance[adv_nodes, 0] = signs
        adv_stance[adv_nodes, 1] = signs

    n_gov = int(round(cfg.beta_gov * n))
    cand = np.setdiff1d(np.arange(n, dtype=np.int32), adv_nodes)
    rule = cfg.placement if cfg.placement in ("random", "hub") else "random"
    gov_nodes = _topo.select_placement(net, n_gov, cand, rule, seed)
    is_gov = np.zeros(n, dtype=bool)
    is_gov[gov_nodes] = True

    gov_stance = np.zeros((n, 2))
    if len(gov_nodes):
        if cfg.mode == "placebo":
            gov_stance[gov_nodes] = x_init[gov_nodes]
        else:
            gov_stance[gov_nodes] = 0.0

    return {
        "adv_nodes": adv_nodes, "gov_nodes": gov_nodes,
        "is_adv": is_adv, "is_gov": is_gov,
        "adv_stance": adv_stance, "gov_stance": gov_stance,
        "n_adv": int(len(adv_nodes)), "n_gov": int(len(gov_nodes)),
    }


_ORDER_FNS = {
    "none": lambda t, tau: (),
    "sensitive_only": lambda t, tau: (0,),
    "related_only": lambda t, tau: (1,),
    "related_first": lambda t, tau: (1,) if t < tau else (0,),
    "sensitive_first": lambda t, tau: (0,) if t < tau else (1,),
}


def addressed_dims(cfg: Config, t: int) -> tuple[int, ...]:
    """当期治理目标维（决定治理节点是否被强制纳入邻域）。"""
    return _ORDER_FNS[cfg.order_resolved](t, cfg.tau)


# ---------------------------------------------------------------- 主流程


@dataclass
class SimResult:
    traj: np.ndarray | None
    is_adv: np.ndarray
    is_gov: np.ndarray
    flags_E: np.ndarray
    flags_J: np.ndarray
    series_ord: dict
    series_all: dict
    diag: dict
    cost: dict
    meta: dict


def clear_caches() -> None:
    _NET_CACHE.clear()
    _INIT_CACHE.clear()


def _get_net(p: Params, seed: int, signs: np.ndarray) -> dict:
    key = (p.N, p.network, p.ba_m, p.homophily, seed)
    if key not in _NET_CACHE:
        _NET_CACHE[key] = _topo.build_network(p.N, seed, p.network, p.ba_m,
                                              signs=signs, homophily=p.homophily)
    return _NET_CACHE[key]


def _get_init(p: Params, seed: int) -> np.ndarray:
    key = (p.N, p.init, p.init_mu, p.init_sigma, p.init_noise_dim1, p.rho_init, seed)
    if key not in _INIT_CACHE:
        _INIT_CACHE[key] = initial_opinions(p, seed)
    return _INIT_CACHE[key]


def simulate(cfg: Config, seed: int, p: Params | None = None,
             keep_traj: bool = False) -> SimResult:
    """跑一次干预，返回轨迹（可选）、逐时刻指标、机制埋点与成本账。"""
    p = p or Params()
    steps = cfg.steps_of(p)
    if steps <= 0:
        raise ValueError("steps must be positive")

    x_init = _get_init(p, seed)
    net = _get_net(p, seed, np.sign(x_init[:, 0]))
    roles = assign_roles(cfg, p, seed, net, x_init)

    n = p.N
    src, dst, deg = net["src"], net["dst"], net["deg"]
    is_adv, is_gov = roles["is_adv"], roles["is_gov"]
    adv_stance, gov_stance = roles["adv_stance"], roles["gov_stance"]

    is_adv_src = is_adv[src]
    is_gov_src = is_gov[src]
    role_src = is_adv_src | is_gov_src

    adv_nbr = (np.bincount(dst[is_adv_src], minlength=n).astype(float)
               if roles["n_adv"] else np.zeros(n))
    adv_activate_at = np.full(n, 10 ** 9)
    if roles["n_adv"]:
        k = np.arange(roles["n_adv"])
        off = ((k * p.adv_ramp // max(roles["n_adv"] - 1, 1))
               if p.adv_ramp > 0 else np.zeros_like(k))
        adv_activate_at[roles["adv_nodes"]] = p.adv_start + off
    gov_nbr = (np.bincount(dst[is_gov_src], minlength=n).astype(float)
               if roles["n_gov"] else np.zeros(n))

    def _src_mean(mask_src, stance, dim):
        cnt = np.bincount(dst[mask_src], minlength=n).astype(float)
        num = np.bincount(dst[mask_src], weights=stance[src[mask_src], dim], minlength=n)
        return num / np.maximum(cnt, 1.0), cnt

    u0_mean, _ = _src_mean(is_adv_src, adv_stance, 0)
    u1_mean, _ = _src_mean(is_adv_src, adv_stance, 1)
    b0_mean, _ = _src_mean(is_gov_src, gov_stance, 0)
    b1_mean, _ = _src_mean(is_gov_src, gov_stance, 1)

    ord_mask = ~(is_adv | is_gov)
    n_ord = int(ord_mask.sum())

    traj = np.empty((steps + 1, n, 2)) if keep_traj else None
    x = x_init.copy()
    x[is_adv] = adv_stance[is_adv]
    x[is_gov] = gov_stance[is_gov]

    flags_E = np.empty((steps + 1, n), dtype=bool)
    flags_J = np.empty((steps + 1, n), dtype=bool)
    aligned = np.full(steps + 1, np.nan)
    abs0 = np.full(steps + 1, np.nan)
    abs1 = np.full(steps + 1, np.nan)
    repel_ser = np.full(steps + 1, np.nan)
    gov_cov = np.full(steps + 1, np.nan)

    hasher = hashlib.sha1()

    def _record(t: int, xx: np.ndarray) -> None:
        flags_E[t] = M.extreme_flags(xx, p.tau_ext)
        flags_J[t] = M.joint_flags(xx, p.tau_ext, p.tau_joint)
        # M1 用逐节点 b1（placebo 时治理立场因人而异，不能用标量代替）
        ok = np.abs(xx[:, 1] - b1_mean) <= p.theta
        aligned[t] = (float((ok & ord_mask).sum()) / n_ord) if n_ord else np.nan
        abs0[t] = M.mean_abs(xx, 0, ord_mask)
        abs1[t] = M.mean_abs(xx, 1, ord_mask)
        gov_cov[t] = (float((gov_nbr[ord_mask] > 0).mean()) if n_ord else np.nan)
        hasher.update(np.round(xx, 10).astype(np.float64).tobytes())

    if traj is not None:
        traj[0] = x
    _record(0, x)

    active_steps = 0
    msg_count = 0.0
    sens_steps = 0
    rel_steps = 0
    repel_total = 0
    repel_steps = 0
    deg_gov = float(deg[roles["gov_nodes"]].sum()) if len(roles["gov_nodes"]) else 0.0
    reactance_on = cfg.reactance_on
    gate = cfg.gate

    for t in range(steps):
        gov_active = p.gov_stop < 0 or t < p.gov_stop
        addressed = addressed_dims(cfg, t) if gov_active else ()
        adv_forced = t >= p.adv_start
        if addressed:
            active_steps += 1
            msg_count += deg_gov * len(addressed)
            if 0 in addressed:
                sens_steps += 1
            if 1 in addressed:
                rel_steps += 1

        x_old = x
        delta = np.zeros_like(x)
        pin_gov = is_gov if gov_active else np.zeros(n, dtype=bool)

        repel = None
        r_repel = None
        if reactance_on and (0 in addressed) and roles["n_gov"]:
            s = np.abs(b0_mean - x[:, 0])
            if gate == "open":
                gate_val = np.ones(n)
            elif gate == "closed":
                gate_val = np.zeros(n)
            else:
                gate_val = (np.abs(x[:, 1] - b1_mean) <= p.theta).astype(float)
            theta_eff = p.theta + p.lam_trust * gate_val
            repel = (gov_nbr > 0) & (s > theta_eff) & ord_mask
            r_repel = p.reactance * np.exp(-p.lam_social * gov_nbr)
            repel_steps += 1
            repel_total += int(repel.sum())
            repel_ser[t] = M.safe_div(float(repel.sum()), float(n_ord))

        for d in (0, 1):
            # (a) 有界置信邻居平均：只统计普通节点（角色节点走源通道）
            w = ((np.abs(x[src, d] - x[dst, d]) <= p.eps) & ~role_src).astype(float)
            num = np.bincount(dst, weights=w * x[src, d], minlength=n) + x[:, d]
            den = np.bincount(dst, weights=w, minlength=n) + 1.0
            delta[:, d] = p.alpha * (num / den - x[:, d])

            # (b) 恶意源强制广播（无视置信窗，只打敏感维）
            if adv_forced and roles["n_adv"] and d in p.adv_dims:
                if p.adv_ramp > 0:
                    on_src = is_adv_src & (adv_activate_at[src] <= t)
                    cnt = np.bincount(dst[on_src], minlength=n).astype(float)
                    num_a = np.bincount(dst[on_src],
                                        weights=adv_stance[src[on_src], d], minlength=n)
                    has_adv = cnt > 0
                    u_mean = num_a / np.maximum(cnt, 1.0)
                else:
                    has_adv = adv_nbr > 0
                    u_mean = u0_mean if d == 0 else u1_mean
                delta[has_adv, d] += p.w_src * p.alpha * (u_mean[has_adv] - x[has_adv, d])

            # (c) 治理广播：当期目标维注入；敏感维被抗拒时方向翻转
            if d in addressed and roles["n_gov"]:
                has_gov = gov_nbr > 0
                b_mean = b0_mean if d == 0 else b1_mean
                if d == 0 and repel is not None:
                    gain = np.where(repel, -r_repel / p.alpha, p.w_gov)
                    delta[has_gov, d] += np.broadcast_to(gain, (n,))[has_gov] * p.alpha * (
                        b_mean[has_gov] - x[has_gov, d])
                else:
                    delta[has_gov, d] += p.w_gov * p.alpha * (b_mean[has_gov] - x[has_gov, d])

        x_new = x + delta
        d0 = x_new[:, 0] - x_old[:, 0]
        d1 = x_new[:, 1] - x_old[:, 1]
        x_new[:, 1] += p.kappa * p.rho_couple * d0
        x_new[:, 0] += p.kappa * p.rho_couple * d1
        np.clip(x_new, -1.0, 1.0, out=x_new)
        x_new[is_adv] = adv_stance[is_adv]
        if pin_gov.any():
            x_new[pin_gov] = gov_stance[pin_gov]
        x = x_new
        if traj is not None:
            traj[t + 1] = x
        _record(t + 1, x)

    series_ord = {"extreme": M.path_series(flags_E, ord_mask),
                  "joint": M.path_series(flags_J, ord_mask)}
    series_all = {"extreme": M.path_series(flags_E, None),
                  "joint": M.path_series(flags_J, None)}

    switch = int(min(max(cfg.tau, 0), steps))
    pre_window = switch if switch > 0 else 0
    diag = {
        "aligned": aligned,
        "abs0": abs0,
        "abs1": abs1,
        "repel": repel_ser,
        "gov_cov": gov_cov,
        "aligned_t0": float(aligned[0]) if np.isfinite(aligned[0]) else None,
        "aligned_at_switch": (float(aligned[switch]) if np.isfinite(aligned[switch])
                              else None),
        "pre_reduction": (float(abs0[0] - abs0[pre_window])
                          if np.isfinite(abs0[0]) and np.isfinite(abs0[pre_window])
                          else None),
        "reactance_exposure": (M.safe_div(float(repel_total),
                                          float(repel_steps * n_ord))
                               if repel_steps and n_ord else 0.0),
        "switch_step": switch,
    }
    cost = {
        "n_gov": roles["n_gov"],
        "n_adv": roles["n_adv"],
        "n_ordinary": n_ord,
        "beta_gov": cfg.beta_gov,
        "active_steps": active_steps,
        "sensitive_steps": sens_steps,
        "related_steps": rel_steps,
        "agent_steps": float(roles["n_gov"] * active_steps),
        "msg_count": float(msg_count),
        "degree_sum_gov": deg_gov,
    }
    meta = {
        "config_id": cfg.config_id,
        "seed": int(seed),
        "steps": steps,
        "network_hash": net["hash"],
        "mean_degree": float(deg.mean()),
        "traj_hash": hasher.hexdigest()[:16],
        "model_version": p.to_dict()["model_version"],
        "order": cfg.order_resolved,
        "reactance_on": reactance_on,
        "gate": cfg.gate,
    }
    return SimResult(traj=traj, is_adv=is_adv, is_gov=is_gov,
                     flags_E=flags_E, flags_J=flags_J,
                     series_ord=series_ord, series_all=series_all,
                     diag=diag, cost=cost, meta=meta)
