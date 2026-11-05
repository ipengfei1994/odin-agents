# -*- coding: utf-8 -*-
"""新开关的结构性测试：每个开关关掉时，模型必须退化为预期的对照模型。

这些用例对应 S1-01 §4 的每一组消融：
    - cross τ=0 必须 == direct（顺序在切换点前不起作用）
    - reactance=off ⇒ θ 完全无关（θ 的作用必须由抗拒承载）
    - gate=closed ⇒ λ_trust 完全无关（闸门关掉后放宽量无处可用）
    - related_only ⇒ 敏感维从未被治理 ⇒ 抗拒开关无关
    - kappa=0 & rho_couple 无关
"""
from __future__ import annotations

import numpy as np
import pytest

from odin_g3_s1.config import Config, Params, MODE_TO_ORDER
from odin_g3_s1.model import addressed_dims, initial_opinions, simulate


def _p(**kw) -> Params:
    base = dict(N=60, homophily=0.85, ba_m=3, steps=24, beta_adv=0.15)
    base.update(kw)
    return Params(**base)


def test_order_mapping_is_explicit():
    assert MODE_TO_ORDER["direct"] == "sensitive_only"
    assert MODE_TO_ORDER["cross"] == "related_first"
    assert MODE_TO_ORDER["reverse"] == "sensitive_first"
    assert MODE_TO_ORDER["related_only"] == "related_only"
    assert MODE_TO_ORDER["none"] == "none"


def test_addressed_dims_schedule():
    cfg = Config("cross", "random", 0.2, 10)
    assert addressed_dims(cfg, 0) == (1,)
    assert addressed_dims(cfg, 9) == (1,)
    assert addressed_dims(cfg, 10) == (0,)
    rev = Config("reverse", "random", 0.2, 10)
    assert addressed_dims(rev, 0) == (0,)
    assert addressed_dims(rev, 10) == (1,)


def test_cross_with_tau_zero_equals_direct():
    """τ=0 时 cross 全程治理敏感维 -> 必须与 direct 逐位相同。"""
    p = _p()
    a = simulate(Config("direct", "random", 0.20, 0), 7, p)
    b = simulate(Config("cross", "random", 0.20, 0), 7, p)
    assert a.meta["traj_hash"] == b.meta["traj_hash"]


def test_reactance_off_makes_theta_irrelevant():
    p1 = _p(theta=0.05)
    p2 = _p(theta=0.60)
    cfg = Config("direct", "random", 0.20, 0, reactance="off")
    assert (simulate(cfg, 4, p1).meta["traj_hash"]
            == simulate(cfg, 4, p2).meta["traj_hash"])


def test_theta_matters_when_reactance_on():
    cfg = Config("direct", "random", 0.20, 0)
    a = simulate(cfg, 4, _p(theta=0.05))
    b = simulate(cfg, 4, _p(theta=0.60))
    assert a.meta["traj_hash"] != b.meta["traj_hash"]


def test_gate_closed_makes_lam_trust_irrelevant():
    c1 = Config("cross", "random", 0.20, 8, gate="closed")
    p1 = _p(lam_trust=0.0)
    p2 = _p(lam_trust=0.75)
    assert (simulate(c1, 6, p1).meta["traj_hash"]
            == simulate(c1, 6, p2).meta["traj_hash"])


def test_gate_open_and_reactance_off_equivalent_for_sensitive_only():
    """gate=open 令 θ_eff 覆盖全域 -> 与"关掉抗拒"在敏感维上等价。"""
    a = simulate(Config("direct", "random", 0.20, 0, gate="open"), 5, _p())
    b = simulate(Config("direct", "random", 0.20, 0, reactance="off"), 5, _p())
    assert a.meta["traj_hash"] == b.meta["traj_hash"]


def test_related_only_ignores_reactance_switch():
    """全程只治理关联维：敏感维从未被治理 -> 抗拒开关不可能起作用。"""
    p = _p()
    a = simulate(Config("related_only", "random", 0.20, 0, reactance="on"), 8, p)
    b = simulate(Config("related_only", "random", 0.20, 0, reactance="off"), 8, p)
    assert a.meta["traj_hash"] == b.meta["traj_hash"]
    assert a.cost["sensitive_steps"] == 0
    assert a.cost["related_steps"] == p.steps


def test_kappa_zero_kills_coupling():
    """κ=0 时两维独立：改 rho_couple 不得影响轨迹。"""
    cfg = Config("cross", "random", 0.20, 8)
    p1 = _p(kappa=0.0, rho_couple=0.0)
    p2 = _p(kappa=0.0, rho_couple=0.9)
    assert (simulate(cfg, 3, p1).meta["traj_hash"]
            == simulate(cfg, 3, p2).meta["traj_hash"])


def test_rho_init_only_affects_initial_state():
    p1 = _p(rho_init=0.2, rho_couple=0.6)
    p2 = _p(rho_init=0.9, rho_couple=0.6)
    assert not np.array_equal(initial_opinions(p1, 2), initial_opinions(p2, 2))
    p3 = _p(rho_init=0.2, rho_couple=0.1)
    assert np.array_equal(initial_opinions(p1, 2), initial_opinions(p3, 2))


def test_steps_override_respected():
    cfg = Config("cross", "random", 0.20, 5, steps_override=17)
    res = simulate(cfg, 1, _p(steps=100), keep_traj=True)
    assert res.traj.shape[0] == 18
    assert res.meta["steps"] == 17


def test_diagnostics_lengths_and_ranges():
    p = _p()
    res = simulate(Config("cross", "random", 0.20, 8), 9, p)
    for key in ("aligned", "abs0", "abs1", "repel", "gov_cov"):
        assert len(res.diag[key]) == p.steps + 1
    assert 0.0 <= res.diag["aligned_t0"] <= 1.0
    assert res.diag["aligned_at_switch"] is not None
    assert 0.0 <= res.diag["reactance_exposure"] <= 1.0
    assert res.cost["sensitive_steps"] + res.cost["related_steps"] == p.steps


def test_direct_has_zero_reactance_exposure_when_all_aligned():
    """gate=open 时不该有任何回推（θ_eff 覆盖全域）。"""
    res = simulate(Config("direct", "random", 0.20, 0, gate="open"), 9, _p())
    assert res.diag["reactance_exposure"] == pytest.approx(0.0, abs=1e-12)


def test_invalid_config_rejected():
    with pytest.raises(ValueError):
        Config("cross", "random", 0.20, 0, gate="maybe")
    with pytest.raises(ValueError):
        Config("nope", "random", 0.20, 0)
    with pytest.raises(ValueError):
        Config("cross", "random", 1.5, 0)
