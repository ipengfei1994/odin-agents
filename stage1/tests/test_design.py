# -*- coding: utf-8 -*-
"""设计层测试：id 唯一、种子隔离、配对可寻址、预算与覆盖真被应用。

这类测试防的是"分析层找不到对照 cell"这种静默失败：
`exp_a` 里所有配对都靠 `design.a_cell_id()` 生成 id，
只要有一条路径造出的 id 不匹配，配对就会静默变成"无数据"。
"""
from __future__ import annotations

import pytest

from odin_g3_s1 import design
from odin_g3_s1.config import Config, Params


@pytest.mark.parametrize("exp", ["A", "A2", "B", "C", "D"])
def test_cell_ids_unique(exp):
    ids = design.unique_ids(exp)
    assert len(ids) == len(set(ids))
    assert len(ids) > 0


def test_seeds_do_not_overlap_stage0():
    ov = design.seed_overlap_report()
    assert all(not v for v in ov.values()), ov
    # 各集合之间也不能重叠（除 pilot 外都应互斥）
    sets = {k: set(design.seeds(k)) for k in design.SEED_SETS}
    names = list(sets)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            assert not (sets[names[i]] & sets[names[j]]), (names[i], names[j])


def test_exp_a_cell_count_and_pairing():
    cells = design.a_cells()
    assert len(cells) == 41
    by_id = {c.cid: c for c in cells}
    for dose in design.DOSES:
        for placement in ("random", "hub"):
            for budget in ("equal_window", "equal_sensitive", "equal_messages"):
                t = design.a_cell_id("cross", dose, placement, budget)
                c = design.a_cell_id("direct", dose, placement, budget)
                if placement == "hub" and budget != "equal_window":
                    continue
                assert t in by_id and c in by_id, (t, c)
                # 同一 budget 下两路径的对照口径必须可配对
                assert by_id[t].cfg.budget == by_id[c].cfg.budget


def test_equal_messages_reduces_cross_dose():
    cells = {c.cid: c for c in design.a_cells()}
    cross = cells[design.a_cell_id("cross", 0.20, "random", "equal_messages")]
    direct = cells[design.a_cell_id("direct", 0.20, "random", "equal_messages")]
    assert cross.cfg.beta_gov < direct.cfg.beta_gov
    assert cross.cfg.steps_override > direct.cfg.steps_override
    assert cross.dose == pytest.approx(0.20)


def test_cell_params_apply_overrides():
    cells = {c.cid: c for c in design.c_cells()}
    d = cells[design.c_cell_id("D", 0.20)]
    k = cells[design.c_cell_id("K", 0.20)]
    assert d.params().kappa == pytest.approx(0.0)
    assert k.params().kappa == pytest.approx(0.0)
    assert cells[design.c_cell_id("B", 0.20)].params().kappa == pytest.approx(0.8)


def test_c_groups_cover_required_ablation():
    groups = {c.group for c in design.c_cells()}
    assert {"A", "B", "C", "D", "E", "F", "G", "H", "I"} <= groups
    # N 是锚，不是消融组
    assert "N" in groups


def test_reactance_and_gate_flags_resolved():
    cells = {c.cid: c for c in design.c_cells()}
    assert cells[design.c_cell_id("C", 0.20)].cfg.reactance_on is False
    assert cells[design.c_cell_id("I", 0.20)].cfg.gate == "closed"
    assert cells[design.c_cell_id("H", 0.20)].cfg.reactance_on is False


def test_b_grid_covers_theta_beta():
    cells = design.b_cells()
    thetas = {c.params().theta for c in cells}
    assert set(design.THETAS) <= thetas
    assert any(c.group == "reactance_off" for c in cells)


def test_d_grid_covers_rho_kappa():
    ids = design.unique_ids("D")
    assert any("D1-cross-r0.0-k0.0" == i for i in ids)
    assert any("D1-cross-r1.0-k1.0" == i for i in ids)
    assert any(i.startswith("D2-") for i in ids)


def test_series_cells_exist_in_design():
    known = set(design.unique_ids("A")) | set(design.unique_ids("C"))
    assert design.series_cells() <= known


def test_estimate_runs_positive_and_consistent():
    est = design.estimate_runs("A")
    assert est["runs"] >= est["n_cells"]
    assert est["est_seconds"] > 0


def test_config_id_encodes_flags():
    c = Config("cross", "random", 0.10, 30, reactance="off", gate="closed")
    cid = c.config_id
    assert "r" in cid and "g" in cid
    assert c.order_resolved == "related_first"


def test_direct_ignores_tau_in_budget():
    a = design.budget_plan("direct", 0.2, "equal_window", tau=10)
    b = design.budget_plan("direct", 0.2, "equal_window", tau=90)
    assert a["steps"] == b["steps"] == 150
