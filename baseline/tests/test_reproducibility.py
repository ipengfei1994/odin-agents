# -*- coding: utf-8 -*-
"""可复现性测试（对应验收标准 1 与 4）。

- 固定种子 -> 轨迹逐位一致；换种子 -> 轨迹合理变化（不是恒定输出）
- 配置空间固定为 24+3，config_id 唯一
- 逐次运行结果可写盘并原样读回（数据层不做聚合）
"""
import csv
import json
import math

import numpy as np

from odin_g3 import metrics as M
from odin_g3.config import (MODEL_VERSION, Config, Params, all_configs,
                            grid_configs)
from odin_g3.model import simulate
from odin_g3.runner import ROW_FIELDS, run_row, write_rows


def test_same_seed_same_trajectory():
    p = Params(N=80, steps=20)
    cfg = Config("cross", "random", 0.20, 10)
    a = simulate(cfg, seed=11, p=p)
    b = simulate(cfg, seed=11, p=p)
    assert a.meta["traj_hash"] == b.meta["traj_hash"]
    assert np.array_equal(a.traj, b.traj)


def test_different_seed_changes_trajectory():
    p = Params(N=80, steps=20)
    cfg = Config("cross", "random", 0.20, 10)
    hashes = {simulate(cfg, seed=s, p=p).meta["traj_hash"] for s in range(6)}
    assert len(hashes) == 6


def test_seed_variation_is_meaningful_not_noise():
    """不同种子之间必须有真实的横截面差异（初值 + 网络 + 角色都换）。"""
    p = Params(N=80, steps=20)
    cfg = Config("none", "ba", 0.0, 0)
    ends = [simulate(cfg, seed=s, p=p).series_ord["extreme"][-1] for s in range(8)]
    assert np.std(ends) > 0.0


def test_config_space_is_24_plus_3():
    grid = grid_configs()
    allc = all_configs()
    assert len(grid) == 24
    assert len(allc) == 27
    ids = [c.config_id for c in allc]
    assert len(set(ids)) == len(ids)
    # 24 = 2 模式 × 2 布点 × 3 剂量 × 2 预热
    assert len({(c.mode, c.placement, c.beta_gov, c.tau) for c in grid}) == 24


def test_row_roundtrip_via_csv(tmp_path):
    p = Params(N=60, steps=10)
    rows = [run_row(Config("cross", "random", 0.20, 5), s, p) for s in (0, 1)]
    path = tmp_path / "rows.csv"
    write_rows(rows, path)
    with open(path, encoding="utf-8") as f:
        back = list(csv.DictReader(f))
    assert [r["config_id"] for r in back] == [r["config_id"] for r in rows]
    assert float(back[0]["extreme_final_ord"]) == float(f"{rows[0]['extreme_final_ord']:.6g}")
    assert set(back[0].keys()) == set(ROW_FIELDS)


def test_row_metrics_match_trajectory():
    """结果行里的指标必须能从轨迹重新算出（防止"两套口径"）。"""
    p = Params(N=60, steps=15)
    cfg = Config("cross", "random", 0.10, 5)
    res = simulate(cfg, seed=2, p=p)
    mask = ~(res.is_adv | res.is_gov)
    s = M.series(res.traj, p.tau_ext, p.tau_joint, mask=mask)
    row = run_row(cfg, 2, p)
    assert math.isclose(row["extreme_final_ord"], s["extreme"][-1], rel_tol=1e-9)
    assert math.isclose(row["joint_final_ord"], s["joint"][-1], rel_tol=1e-9)


def test_manifest_is_valid_json(tmp_path):
    from odin_g3.runner import write_config_manifest

    path = write_config_manifest(Params(), all_configs(), tmp_path / "m.json")
    d = json.loads(path.read_text(encoding="utf-8"))
    assert d["model_version"] == MODEL_VERSION
    assert len(d["configs"]) == 27
    assert "tau_joint" in d["params"] and "source_hash" in d
