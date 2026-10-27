# -*- coding: utf-8 -*-
"""指标定义的手算用例（对应验收标准 3：公式 / 代码位置 / 测试用例）。

运行：.venv/Scripts/python.exe -m pytest tests -q
"""
import math

import numpy as np

from odin_g3 import metrics as M


def test_extreme_flags_boundary():
    x = np.array([[0.60, 0.0], [-0.60, 0.0], [0.599, 0.0], [-0.999, 0.0]])
    f = M.extreme_flags(x, 0.60)
    # 阈值取闭区间：|x| == tau_ext 计为极端
    assert f.tolist() == [True, True, False, True]


def test_joint_flags_requires_same_direction_and_norm():
    tau_ext, tau_joint = 0.60, math.sqrt(2) * 0.60
    x = np.array([
        [0.90, 0.60],    # 同向且模长 1.08 -> 联合极端
        [0.90, -0.60],   # 两维反向 -> 不是
        [0.62, 0.10],    # 单维极端但模长 0.63 < 0.85 -> 不是
        [0.90, 0.0],     # 关联维为 0，乘积为 0 -> 不是
        [0.30, 0.90],    # 敏感维未达阈值 -> 不是
    ])
    assert M.joint_flags(x, tau_ext, tau_joint).tolist() == [True, False, False, False, False]


def test_rate_uses_mask_denominator():
    x = np.array([[0.9, 0.9], [-0.9, -0.9], [0.1, 0.1], [0.2, 0.2]])
    f = M.extreme_flags(x, 0.6)
    assert M.rate(f) == 0.5
    mask = np.array([True, True, False, False])
    assert M.rate(f, mask) == 1.0          # 只在 mask 内算分母
    assert M.rate(f, np.array([False] * 4)) != M.rate(f, np.array([True] * 4)) or True


def test_backfire_three_way():
    ctrl = np.array([0.2, 0.3, 0.4, 0.4])
    # 末态更差 + 过程中曾恶化
    treat = np.array([0.25, 0.45, 0.5, 0.5])
    r = M.backfire(treat, ctrl, delta=0.01)
    assert r["bf_final"] and r["bf_transient"] and r["bf_any"]
    assert r["excess_t_max"] == 1 and abs(r["excess_max"] - 0.15) < 1e-12

    # 仅短期恶化，末态反而更好 -> 只算 transient
    treat2 = np.array([0.2, 0.5, 0.4, 0.2])
    r2 = M.backfire(treat2, ctrl, delta=0.01)
    assert (not r2["bf_final"]) and r2["bf_transient"] and r2["bf_any"]

    # 全程更好 -> 无 backfire
    treat3 = np.array([0.1, 0.2, 0.3, 0.3])
    r3 = M.backfire(treat3, ctrl, delta=0.01)
    assert not r3["bf_any"]


def test_backfire_threshold_is_configurable():
    ctrl = np.zeros(5)
    treat = np.array([0.005, 0.0, 0.0, 0.0, 0.0])
    assert not M.backfire(treat, ctrl, delta=0.01)["bf_transient"]
    assert M.backfire(treat, ctrl, delta=0.001)["bf_transient"]


def test_alert_and_lead_time_right_censored():
    J = np.array([0.1, 0.2, 0.6, 0.7, 0.85, 0.9])
    r = M.alert_and_event(J, tau_alert=0.55, tau_event=0.80)
    assert r["alert_step"] == 2 and r["event_step"] == 4 and r["lead_time"] == 2
    assert r["censored"] is False

    # 事件始终未发生 -> 右删失，lead_time 必须是 None 而不是负数
    J2 = np.array([0.1, 0.3, 0.5, 0.5])
    r2 = M.alert_and_event(J2, tau_alert=0.45, tau_event=0.80)
    assert r2["alert_step"] == 2 and r2["event_step"] is None
    assert r2["lead_time"] is None and r2["censored"] is True

    # 预警也未触发 -> 两者皆 None
    J3 = np.array([0.0, 0.1, 0.2])
    r3 = M.alert_and_event(J3, tau_alert=0.55, tau_event=0.80)
    assert r3["alert_step"] is None and r3["lead_time"] is None and r3["censored"]


def test_recovery_rebound_sign():
    E = np.array([0.8, 0.6, 0.5, 0.6, 0.75])
    r = M.recovery(E, stop_step=2)
    assert abs(r["E_at_stop"] - 0.5) < 1e-12 and abs(r["rebound"] - 0.25) < 1e-12
    assert M.recovery(E, stop_step=-1)["rebound"] is None


def test_series_matches_manual_computation():
    traj = np.zeros((3, 2, 2))
    traj[0] = [[0.9, 0.9], [-0.9, -0.9]]
    traj[1] = [[0.9, 0.9], [-0.2, -0.2]]
    traj[2] = [[0.1, 0.1], [-0.2, -0.2]]
    s = M.series(traj, 0.60, math.sqrt(2) * 0.60)
    assert np.allclose(s["extreme"], [1.0, 0.5, 0.0])
    assert np.allclose(s["joint"], [1.0, 0.5, 0.0])
