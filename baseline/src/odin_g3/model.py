# -*- coding: utf-8 -*-
"""baseline v1 模型内核：多维有界置信 HK + 恶意源强制广播 + 治理 agent。

更新式（同步更新，见协议 §2.2）：

    对每个普通节点 i、每个维度 d：
        S_i,d(t) = {i} ∪ {j∈N(i), j∉roles : |x_jd(t)-x_id(t)| <= eps}
                     ∪ {j∈N(i)∩Adv 且恶意源激活}
                     ∪ {j∈N(i)∩Gov 且该维为当期治理目标维}
        m_id(t) = mean_{j∈S_i,d} x_jd(t)
        Δ_id(t) = alpha * (m_id(t) - x_id(t))
        若 d==0 且治理启用且 i 有治理邻居：
            s_i = |b_i0 - x_i0|,  θ_eff,i = theta + lam_trust * (1 - |x_i1 - b_i1| / 2)
            若 s_i > θ_eff,i ：Δ_i0 -= r_i * (b_i0 - x_i0),  r_i = reactance*exp(-lam_social * g_i)
    跨维耦合：
        Δ_i1 += kappa*rho*Δ_i0_raw,   Δ_i0 += kappa*rho*Δ_i1_raw
    截断到 [-1,1]；恶意源/治理节点保持钉死值。

机制开关：beta_gov=0 且 mode 非 placebo 时，模型严格退化为"HK + 恶意源"；
beta_adv=0 且 beta_gov=0 时严格退化为纯多维 HK（tests/test_mechanisms.py 覆盖）。
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from math import sqrt

import numpy as np

from . import metrics as M
from .config import Config, Params
from .topology import build_network, select_placement

__all__ = ["SimResult", "simulate", "assign_roles", "initial_opinions"]

_NET_CACHE: dict = {}
_INIT_CACHE: dict = {}


# ---------------------------------------------------------------- 初值与角色


def initial_opinions(p: Params, seed: int) -> np.ndarray:
    """初值生成（口径见协议 §2.5）。返回 (N,2)。"""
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
    x1 = np.clip(p.rho * x0 + sqrt(max(1.0 - p.rho ** 2, 0.0)) * noise, -1.0, 1.0)
    return np.column_stack([x0, x1])


def assign_roles(cfg: Config, p: Params, seed: int, net: dict,
                 x_init: np.ndarray) -> dict:
    """分配恶意源与治理节点，并确定各自被钉死的立场。"""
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
        # amplify bot：立场固定为自身初始倾向所在极端（放大既有倾向，不做跨立场说服）
        signs = np.where(x_init[adv_nodes, 0] >= 0, 1.0, -1.0)
        adv_stance[adv_nodes, 0] = signs
        adv_stance[adv_nodes, 1] = signs

    n_gov = int(round(cfg.beta_gov * n))
    cand = np.setdiff1d(np.arange(n, dtype=np.int32), adv_nodes)
    rule = cfg.placement if cfg.placement in ("random", "hub") else "random"
    gov_nodes = select_placement(net, n_gov, cand, rule, seed)
    is_gov = np.zeros(n, dtype=bool)
    is_gov[gov_nodes] = True

    gov_stance = np.zeros((n, 2))
    if len(gov_nodes):
        if cfg.mode == "placebo":
            # 附和/随机话术对照：治理节点冻结在自身初始立场，不含跨维回拉意图
            gov_stance[gov_nodes] = x_init[gov_nodes]
        else:
            gov_stance[gov_nodes] = 0.0  # 跨维/单维桥接的居中立场

    return {
        "adv_nodes": adv_nodes,
        "gov_nodes": gov_nodes,
        "is_adv": is_adv,
        "is_gov": is_gov,
        "adv_stance": adv_stance,
        "gov_stance": gov_stance,
        "n_adv": int(len(adv_nodes)),
        "n_gov": int(len(gov_nodes)),
    }


def _addressed_dims(cfg: Config, t: int) -> tuple[int, ...]:
    """治理当期目标维（决定治理节点是否被强制纳入邻域）。"""
    if cfg.mode in ("none", "noadv"):
        return ()
    if cfg.mode == "direct":
        return (0,)
    if cfg.mode == "cross":
        return (1,) if t < cfg.tau else (0,)
    if cfg.mode == "placebo":
        return (0,)
    raise ValueError(f"unknown mode: {cfg.mode}")


# ---------------------------------------------------------------- 主流程


@dataclass
class SimResult:
    traj: np.ndarray
    is_adv: np.ndarray
    is_gov: np.ndarray
    series_ord: dict
    series_all: dict
    cost: dict
    meta: dict


def _get_net(p: Params, seed: int, signs: np.ndarray) -> dict:
    key = (p.N, p.network, p.ba_m, p.homophily, seed)
    if key not in _NET_CACHE:
        _NET_CACHE[key] = build_network(p.N, seed, p.network, p.ba_m,
                                        signs=signs, homophily=p.homophily)
    return _NET_CACHE[key]


def _get_init(p: Params, seed: int) -> np.ndarray:
    key = (p.N, p.init, p.init_mu, p.init_sigma, p.init_noise_dim1, p.rho, seed)
    if key not in _INIT_CACHE:
        _INIT_CACHE[key] = initial_opinions(p, seed)
    return _INIT_CACHE[key]


def simulate(cfg: Config, seed: int, p: Params | None = None) -> SimResult:
    p = p or Params()
    x_init = _get_init(p, seed)
    net = _get_net(p, seed, np.sign(x_init[:, 0]))
    roles = assign_roles(cfg, p, seed, net, x_init)

    n = p.N
    src, dst, deg = net["src"], net["dst"], net["deg"]
    is_adv, is_gov = roles["is_adv"], roles["is_gov"]
    adv_stance, gov_stance = roles["adv_stance"], roles["gov_stance"]

    is_adv_src = is_adv[src]
    is_gov_src = is_gov[src]
    role_src = is_adv_src | is_gov_src      # 角色节点不进入邻居平均，只走"源广播"通道

    adv_nbr = np.bincount(dst[is_adv_src], minlength=n).astype(float) if roles["n_adv"] else np.zeros(n)
    # 分批激活：第 k 个恶意源在 adv_start + floor(k*adv_ramp/n_adv) 步开始广播
    adv_activate_at = np.full(n, 10 ** 9)
    if roles["n_adv"]:
        k = np.arange(roles["n_adv"])
        off = (k * p.adv_ramp // max(roles["n_adv"] - 1, 1)) if p.adv_ramp > 0 else np.zeros_like(k)
        adv_activate_at[roles["adv_nodes"]] = p.adv_start + off
    gov_nbr = np.bincount(dst[is_gov_src], minlength=n).astype(float) if roles["n_gov"] else np.zeros(n)

    def _src_mean(mask_src, stance, dim):
        cnt = np.bincount(dst[mask_src], minlength=n).astype(float)
        num = np.bincount(dst[mask_src], weights=stance[src[mask_src], dim], minlength=n)
        return num / np.maximum(cnt, 1.0), cnt

    u0_mean, _ = _src_mean(is_adv_src, adv_stance, 0)
    u1_mean, _ = _src_mean(is_adv_src, adv_stance, 1)
    b0_mean, _ = _src_mean(is_gov_src, gov_stance, 0)
    b1_mean, _ = _src_mean(is_gov_src, gov_stance, 1)

    ord_mask = ~(is_adv | is_gov)
    traj = np.empty((p.steps + 1, n, 2))
    x = x_init.copy()
    x[is_adv] = adv_stance[is_adv]
    x[is_gov] = gov_stance[is_gov]
    traj[0] = x

    active_steps = 0
    msg_count = 0.0
    deg_gov = float(deg[roles["gov_nodes"]].sum()) if len(roles["gov_nodes"]) else 0.0
    reactance_on = cfg.mode in ("direct", "cross")

    for t in range(p.steps):
        gov_active = p.gov_stop < 0 or t < p.gov_stop
        addressed = _addressed_dims(cfg, t) if gov_active else ()
        adv_forced = t >= p.adv_start
        if addressed:
            active_steps += 1
            msg_count += deg_gov * len(addressed)   # 每期每维一次话术广播

        x_old = x
        delta = np.zeros_like(x)
        pin_gov = is_gov if gov_active else np.zeros(n, dtype=bool)

        # 心理抗拒：仅在敏感维、且治理当期指向敏感维时判定。
        # 信任门：关联维上已与治理立场对齐 -> 抗拒阈值放宽 lam_trust（跨维分步的机制前提）
        # 未被抗拒 -> 治理源注入 +w_gov*alpha；被抗拒 -> 方向翻转，强度 reactance
        repel = None
        if reactance_on and (0 in addressed) and roles["n_gov"]:
            s = np.abs(b0_mean - x[:, 0])
            aligned = (np.abs(x[:, 1] - b1_mean) <= p.theta).astype(float)
            theta_eff = p.theta + p.lam_trust * aligned
            repel = (gov_nbr > 0) & (s > theta_eff) & ord_mask
            r = p.reactance * np.exp(-p.lam_social * gov_nbr)

        for d in (0, 1):
            # (a) 有界置信邻居平均：只统计普通节点（角色节点走源通道）
            w = ((np.abs(x[src, d] - x[dst, d]) <= p.eps) & ~role_src).astype(float)
            num = np.bincount(dst, weights=w * x[src, d], minlength=n) + x[:, d]
            den = np.bincount(dst, weights=w, minlength=n) + 1.0
            delta[:, d] = p.alpha * (num / den - x[:, d])

            # (b) 恶意源强制广播：无视置信窗，直接对邻居注入（不与邻居平均稀释）。
            # adv_dims 默认只打敏感维：amplify bot 的目标是争议议题，不经营关联维
            if adv_forced and roles["n_adv"] and d in p.adv_dims:
                if p.adv_ramp > 0:
                    on_src = is_adv_src & (adv_activate_at[src] <= t)
                    cnt = np.bincount(dst[on_src], minlength=n).astype(float)
                    num = np.bincount(dst[on_src], weights=adv_stance[src[on_src], d],
                                      minlength=n)
                    has_adv = cnt > 0
                    u_mean = num / np.maximum(cnt, 1.0)
                else:
                    has_adv = adv_nbr > 0
                    u_mean = u0_mean if d == 0 else u1_mean
                delta[has_adv, d] += p.w_src * p.alpha * (u_mean[has_adv] - x[has_adv, d])

            # (c) 治理广播：当期目标维注入；敏感维上被抗拒时方向翻转
            if d in addressed and roles["n_gov"]:
                has_gov = gov_nbr > 0
                b_mean = b0_mean if d == 0 else b1_mean
                if d == 0 and repel is not None:
                    r = p.reactance * np.exp(-p.lam_social * gov_nbr)
                    gain = np.where(repel, -r / p.alpha, p.w_gov)
                    delta[has_gov, d] += np.broadcast_to(gain, (n,))[has_gov] * p.alpha * (
                        b_mean[has_gov] - x[has_gov, d])
                else:
                    delta[has_gov, d] += p.w_gov * p.alpha * (b_mean[has_gov] - x[has_gov, d])

        x_new = x + delta
        d0 = x_new[:, 0] - x_old[:, 0]
        d1 = x_new[:, 1] - x_old[:, 1]
        x_new[:, 1] += p.kappa * p.rho * d0
        x_new[:, 0] += p.kappa * p.rho * d1
        np.clip(x_new, -1.0, 1.0, out=x_new)
        x_new[is_adv] = adv_stance[is_adv]
        if pin_gov.any():
            x_new[pin_gov] = gov_stance[pin_gov]
        x = x_new
        traj[t + 1] = x

    series_ord = M.series(traj, p.tau_ext, p.tau_joint, mask=ord_mask)
    series_all = M.series(traj, p.tau_ext, p.tau_joint, mask=None)
    cost = {
        "n_gov": roles["n_gov"],
        "n_adv": roles["n_adv"],
        "beta_gov": cfg.beta_gov,
        "active_steps": active_steps,
        "agent_steps": float(roles["n_gov"] * active_steps),
        "msg_count": float(msg_count),
        "n_ordinary": int(ord_mask.sum()),
    }
    meta = {
        "config_id": cfg.config_id,
        "seed": seed,
        "network_hash": net["hash"],
        "mean_degree": float(deg.mean()),
        "traj_hash": _hash(traj),
        "model_version": p.to_dict()["model_version"],
    }
    return SimResult(traj=traj, is_adv=is_adv, is_gov=is_gov,
                     series_ord=series_ord, series_all=series_all,
                     cost=cost, meta=meta)


def _hash(traj: np.ndarray) -> str:
    h = hashlib.sha1()
    h.update(np.round(traj, 10).astype(np.float64).tobytes())
    return h.hexdigest()[:16]
