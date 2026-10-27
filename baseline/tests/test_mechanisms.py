# -*- coding: utf-8 -*-
"""机制单元测试与退化对照（对应验收标准 2）。

核心检查：**关掉某个机制时，模型必须退化为预期的对照模型**，而不是"把某个
参数设为 0 但结构仍在"。每个测试都注明了退化目标。
"""
import math

import numpy as np
import pytest

from odin_g3.config import Config, Params
from odin_g3.model import initial_opinions, simulate

BASE = dict(N=60, homophily=0.0, ba_m=3, steps=30)


def _params(**kw):
    d = dict(BASE)
    d.update(kw)
    return Params(**d)


def _no_roles(**kw):
    """没有任何角色节点（无敌意源、无治理）的参数集。"""
    d = dict(BASE)
    d.update(beta_adv=0.0)
    d.update(kw)
    return Params(**d)


def _ref_hk(x0, eps, alpha, steps, nbrs):
    """逐节点逐维的朴素 HK 参考实现（同一张图、无角色、无耦合、无抗拒）。"""
    x = x0.copy()
    n = len(x)
    for _ in range(steps):
        new = x.copy()
        for i in range(n):
            for d in range(2):
                cand = [i] + [j for j in nbrs[i] if abs(x[j, d] - x[i, d]) <= eps]
                new[i, d] = x[i, d] + alpha * (np.mean(x[cand, d]) - x[i, d])
        x = new
    return x


def _nbrs_of(p, seed):
    from odin_g3.model import _get_init, _get_net

    net = _get_net(p, seed, np.sign(_get_init(p, seed)[:, 0]))
    out = [[] for _ in range(p.N)]
    for a, b in zip(net["src"].tolist(), net["dst"].tolist()):
        out[a].append(b)
    return out


def test_degenerates_to_plain_hk():
    """关掉恶意源/治理/耦合/同配 -> 必须逐位等于纯多维 HK。"""
    p = _no_roles(kappa=0.0)
    cfg = Config("none", "ba", 0.0, 0)
    res = simulate(cfg, seed=7, p=p)
    x0 = initial_opinions(p, 7)
    ref = _ref_hk(x0, p.eps, p.alpha, p.steps, _nbrs_of(p, 7))
    assert np.allclose(res.traj[-1], ref, atol=1e-12)


def test_governance_off_equals_control_config():
    """beta_gov=0 的治理配置必须与 none 配置完全一致（验收标准 2）。"""
    p = _params()
    a = simulate(Config("none", "ba", 0.0, 0), seed=3, p=p)
    b = simulate(Config("cross", "random", 0.0, 60), seed=3, p=p)
    c = simulate(Config("direct", "hub", 0.0, 30), seed=3, p=p)
    assert a.meta["traj_hash"] == b.meta["traj_hash"] == c.meta["traj_hash"]


def test_full_window_becomes_neighbourhood_mean():
    """eps 覆盖所有邻居 + alpha=1 -> 一步后每个节点等于其闭邻域均值。"""
    p = _no_roles(eps=5.0, kappa=0.0, alpha=1.0, steps=1)
    res = simulate(Config("none", "ba", 0.0, 0), seed=1, p=p)
    nbrs = _nbrs_of(p, 1)
    ref = _ref_hk(initial_opinions(p, 1), 5.0, 1.0, 1, nbrs)
    assert np.allclose(res.traj[-1], ref, atol=1e-12)


def test_forced_broadcast_ignores_confidence_window():
    """eps=0：普通邻居之间完全不互相影响，只有恶意源的强制广播能传播。"""
    from odin_g3.model import _get_init, _get_net

    p = _params(eps=0.0, kappa=0.0, w_src=1.0, steps=10)
    res = simulate(Config("none", "ba", 0.0, 0), seed=5, p=p)
    net = _get_net(p, 5, np.sign(_get_init(p, 5)[:, 0]))
    adv = np.flatnonzero(res.is_adv)
    reach = set(np.asarray(net["dst"][np.isin(net["src"], adv)]).tolist())
    moved = np.abs(res.traj[-1] - res.traj[0]).max(axis=1)
    assert moved.max() > 0.0                       # 有传播
    assert np.allclose(moved[adv], 0.0)            # 源自身被钉死、不移动
    # 没有任何一步除"源的直接邻居"以外的节点发生移动
    outside = [i for i in range(p.N) if i not in reach and i not in set(adv.tolist())]
    assert np.allclose(moved[outside], 0.0)


def test_adversary_not_affected_by_peer_average():
    """恶意源是外部源：不出现在邻居平均里，其意见恒等于钉死立场。"""
    p = _params()
    res = simulate(Config("none", "ba", 0.0, 0), seed=2, p=p)
    adv = res.is_adv
    assert np.allclose(res.traj[:, adv, 0], res.traj[0, adv, 0][None, :])
    assert np.allclose(np.abs(res.traj[0, adv, 0]), 1.0)


def test_reactance_direction():
    """θ=0 时敏感维必然触发抗拒；θ 很大时恒为吸引。

    预期：抗拒使初始极端个体的 |x0| 不下降（甚至上升），吸引使其下降。
    """
    base = Config("direct", "random", 0.20, 0)
    p_repel = _params(theta=0.0)
    p_pull = _params(theta=10.0)      # θ 大于任何可能距离 -> 永不触发
    r_repel = simulate(base, seed=4, p=p_repel)
    r_pull = simulate(base, seed=4, p=p_pull)
    assert r_pull.series_ord["extreme"][-1] < r_repel.series_ord["extreme"][-1]


def test_cross_dimension_switch_timing():
    """cross 在 t < tau 时不得触碰敏感维：只治理关联维。"""
    p = _params(steps=40, kappa=0.0)
    cfg = Config("cross", "random", 0.20, 10)
    res = simulate(cfg, seed=6, p=p)
    ordm = ~(res.is_adv | res.is_gov)
    x0 = initial_opinions(p, 6)
    # 前 10 步敏感维只受邻居平均影响（无治理注入），与 direct 的同种子上限比较：
    direct = simulate(Config("direct", "random", 0.20, 10), seed=6, p=p)
    d_move = np.abs(res.traj[9, ordm, 0] - x0[ordm, 0]).mean()
    g_move = np.abs(direct.traj[9, ordm, 0] - x0[ordm, 0]).mean()
    assert d_move < g_move


def test_coupling_transfers_between_dimensions():
    """kappa=0 时维度独立；kappa>0 时一维的位移会带动另一维同向漂移。"""
    p0 = _params(steps=60, kappa=0.0)
    p1 = _params(steps=60, kappa=0.8)
    cfg = Config("cross", "random", 0.20, 20)
    r0 = simulate(cfg, seed=8, p=p0)
    r1 = simulate(cfg, seed=8, p=p1)
    ordm = ~(r0.is_adv | r0.is_gov)
    x0 = initial_opinions(p0, 8)
    # 关联维在预热门内被拉向 0；有耦合时敏感维跟着移动更多
    moved0 = np.abs(r0.traj[19, ordm, 0] - x0[ordm, 0]).mean()
    moved1 = np.abs(r1.traj[19, ordm, 0] - x0[ordm, 0]).mean()
    assert moved1 > moved0


def test_placebo_has_no_bridging_intent():
    """placebo 的治理节点立场 = 自身初值（附和），不是居中立场。"""
    p = _params(steps=10)
    res = simulate(Config("placebo", "random", 0.20, 0), seed=9, p=p)
    x0 = initial_opinions(p, 9)
    gov = res.is_gov
    assert np.allclose(res.traj[0, gov], x0[gov])
    assert np.abs(res.traj[0, gov, 0]).mean() > 0.3


def test_metrics_population_excludes_role_nodes():
    """主口径在普通节点上计算：分母不含被钉死的恶意源与治理节点。"""
    p = _params(steps=5)
    res = simulate(Config("cross", "random", 0.20, 2), seed=10, p=p)
    assert res.cost["n_ordinary"] == p.N - res.cost["n_adv"] - res.cost["n_gov"]
    assert res.cost["n_ordinary"] < p.N
