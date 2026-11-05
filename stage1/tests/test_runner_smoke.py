# -*- coding: utf-8 -*-
"""运行器冒烟测试（小规模）：行结构、口径恒等式、可复现性。

这些断言对应报告"出数前逐条打勾"的清单：
    I = E_ctrl − E_treat、joint ≤ extreme、bf 为布尔、traj_hash 同种子稳定、
    配对分母一致（同一批普通节点）。
"""
from __future__ import annotations

import numpy as np
import pytest

from odin_g3_s1 import design, report, runner
from odin_g3_s1.config import Config, Params


def _p(**kw) -> Params:
    base = dict(N=60, homophily=0.85, ba_m=3, steps=30)
    base.update(kw)
    return Params(**base)


def _cells():
    a = design.Cell("A", "A-direct-b100-t08-random-eqW",
                    Config("direct", "random", 0.10, 8), dose=0.10)
    b = design.Cell("A", "A-cross-b100-t08-random-eqW",
                    Config("cross", "random", 0.10, 8), dose=0.10)
    n = design.Cell("A", "A-none-b000-t00-ba-eqW",
                    Config("none", "ba", 0.0, 0), dose=0.0)
    return [a, b, n]


@pytest.mark.slow
def test_run_row_contract():
    p = _p()
    cache: dict = {}
    for cell in _cells():
        row, series = runner.run_row(cell, seed=31, p=p, ctrl_cache=cache,
                                    seed_set="pilot")
        for k in runner.ROW_FIELDS:
            assert k in row, f"缺列 {k}"
        assert 0.0 <= row["E_final"] <= 1.0
        assert 0.0 <= row["J_final"] <= row["E_final"] + 1e-12
        assert row["I_final"] == pytest.approx(row["E_ctrl_final"] - row["E_final"])
        assert isinstance(row["bf_any"], bool)
        assert row["bf_any"] == (row["bf_final"] or row["bf_transient"])
        assert row["n_ordinary"] == p.N - row["n_adv"] - row["n_gov"]
        if series:
            assert len(series) == row["steps"] + 1


def test_pairing_shares_network_and_seed():
    """同 seed 的 direct/cross 必须共用同一张网与同一批恶意源。"""
    p = _p()
    cache: dict = {}
    a, b, _ = _cells()
    ra, _ = runner.run_row(a, seed=17, p=p, ctrl_cache=cache)
    rb, _ = runner.run_row(b, seed=17, p=p, ctrl_cache=cache)
    assert ra["network_hash"] == rb["network_hash"]
    assert ra["n_adv"] == rb["n_adv"]
    assert ra["n_gov"] == rb["n_gov"]


def test_same_seed_same_trajectory_hash():
    p = _p()
    cell = _cells()[1]
    r1, _ = runner.run_row(cell, seed=5, p=p, ctrl_cache={})
    r2, _ = runner.run_row(cell, seed=5, p=p, ctrl_cache={})
    assert r1["traj_hash"] == r2["traj_hash"]


def test_none_row_has_zero_effect():
    p = _p()
    n = _cells()[2]
    row, _ = runner.run_row(n, seed=3, p=p, ctrl_cache={})
    assert row["I_final"] == pytest.approx(0.0)
    assert row["I_auc"] == pytest.approx(0.0)
    assert row["bf_any"] is False


@pytest.mark.slow
def test_run_cells_writes_files(tmp_path):
    """完整走一遍落盘（含日志），确认文件与表头。"""
    out = tmp_path / "data" / "smoke.csv"
    runner.run_cells(_cells(), _p(), "pilot", out, tag="smoke",
                     progress=False, log_dir=tmp_path / "logs")
    assert out.is_file()
    assert (tmp_path / "logs").is_dir()
    header = out.read_text(encoding="utf-8").splitlines()[0]
    assert header.split(",") == runner.ROW_FIELDS
    assert len(out.read_text(encoding="utf-8").splitlines()) == 1 + 3 * 5


def test_write_tables_roundtrip(tmp_path):
    tables = {"demo": [{"a": 1, "b": float("nan")}, {"a": 2, "b": 0.5}]}
    paths = report.write_tables("X", tables, outdir=tmp_path)
    assert paths and paths[0].is_file()
    text = paths[0].read_text(encoding="utf-8")
    assert "a,b" in text.splitlines()[0]
