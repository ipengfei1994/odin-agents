# -*- coding: utf-8 -*-
"""保真测试：stage1 内核在"默认开关"下必须与 baseline 逐位一致。

为什么这条测试最重要
--------------------
阶段 1 新增了 order / reactance / gate / rho 拆分四个结构改动。
只要默认配置下轨迹不同，"cross 比 direct 好 0.26" 这句话就不再与阶段 0 可比。
因此这里比的是**逐位相等**（np.array_equal），不接受 allclose。
"""
from __future__ import annotations

import numpy as np
import pytest

from odin_g3_s1._baseline import config as bc
from odin_g3_s1.config import Config, Params
from odin_g3_s1.model import initial_opinions, simulate


def _p(**kw) -> Params:
    base = dict(N=60, homophily=0.15, ba_m=3, steps=24)
    base.update(kw)
    return Params(**base)


def _baseline(p: Params):
    import odin_g3.model as bm

    return bm, bc.Params(**p.to_baseline_kwargs())


CASES = [
    ("none", "ba", 0.0, 0),
    ("noadv", "ba", 0.0, 0),
    ("placebo", "random", 0.20, 0),
    ("direct", "random", 0.20, 0),
    ("direct", "hub", 0.10, 0),
    ("cross", "random", 0.20, 10),
    ("cross", "hub", 0.05, 6),
]


@pytest.mark.parametrize("mode,placement,beta,tau", CASES)
def test_trajectory_bit_identical(mode, placement, beta, tau):
    p = _p()
    bm, bp = _baseline(p)
    a = simulate(Config(mode, placement, beta, tau), seed=13, p=p, keep_traj=True)
    # baseline 的 simulate 没有 keep_traj 开关：它总是落轨迹
    b = bm.simulate(bc.Config(mode, placement, beta, tau), seed=13, p=bp)
    assert np.array_equal(a.traj, b.traj), f"{mode}/{placement} 轨迹不一致"
    assert a.meta["traj_hash"] == b.meta["traj_hash"]


def test_initial_opinions_match_baseline():
    p = _p(rho_init=0.42, rho_couple=0.42)
    bm, bp = _baseline(p)
    assert np.array_equal(initial_opinions(p, 5), bm.initial_opinions(bp, 5))


def test_role_assignment_matches_baseline():
    """同一 seed 下，两实现的恶意源集合、治理节点集合与钉死立场必须完全相同。"""
    p = _p()
    bm, bp = _baseline(p)
    cfg_mine = Config("cross", "random", 0.20, 8)
    cfg_base = bc.Config("cross", "random", 0.20, 8)
    x = initial_opinions(p, 3)
    from odin_g3_s1.model import _get_net, assign_roles

    net = _get_net(p, 3, np.sign(x[:, 0]))
    mine = assign_roles(cfg_mine, p, 3, net, x)
    other = bm.assign_roles(cfg_base, bp, 3, net, x)
    assert np.array_equal(mine["adv_nodes"], other["adv_nodes"])
    assert np.array_equal(mine["gov_nodes"], other["gov_nodes"])
    assert np.array_equal(mine["adv_stance"], other["adv_stance"])
    assert np.array_equal(mine["gov_stance"], other["gov_stance"])


def test_rho_split_matches_single_rho_when_equal():
    """rho_init=rho_couple 时，stage1 的耦合行为 == baseline 的单一 rho。"""
    p = _p(rho_init=0.35, rho_couple=0.35)
    bm, bp = _baseline(p)
    a = simulate(Config("cross", "random", 0.20, 8), seed=21, p=p, keep_traj=True)
    b = bm.simulate(bc.Config("cross", "random", 0.20, 8), seed=21, p=bp)
    assert np.array_equal(a.traj, b.traj)
