# -*- coding: utf-8 -*-
"""指标层测试：新增量用手算值钉死，baseline 口径的 re-export 必须真的同一函数。"""
from __future__ import annotations

import numpy as np
import pytest

from odin_g3_s1 import metrics as M
from odin_g3_s1._baseline import metrics as B


def test_baseline_reexports_are_the_same_objects():
    assert M.extreme_flags is B.extreme_flags
    assert M.joint_flags is B.joint_flags
    assert M.backfire is B.backfire
    assert M.first_cross is B.first_cross


def test_auc_is_mean_of_series():
    assert M.auc([0.0, 0.5, 1.0]) == pytest.approx(0.5)
    assert M.auc([0.2]) == pytest.approx(0.2)


def test_auc_ignores_nan():
    assert M.auc([0.2, np.nan, 0.4]) == pytest.approx(0.3)


def test_first_below_boundary_and_censoring():
    s = [0.9, 0.8, 0.5, 0.49, 0.4]
    assert M.first_below(s, 0.5) == 2          # 闭区间：0.5 算达标
    assert M.first_below(s, 0.1) is None       # 右删失
    assert M.first_below([0.2], 0.5) == 0


def test_rmst_handles_censoring():
    out = M.rmst([10, None, 40], horizon=60)
    assert out["n"] == 3
    assert out["mean"] == pytest.approx((10 + 60 + 40) / 3)
    assert out["censored_rate"] == pytest.approx(1 / 3)


def test_aligned_share_hand_computed():
    x = np.array([[0.0, 0.10], [0.0, -0.30], [0.0, 0.25], [0.0, 0.90]])
    mask = np.array([True, True, True, False])
    assert M.aligned_share(x, 0.0, 0.25, mask) == pytest.approx(2 / 3)
    assert M.aligned_share(x, 0.0, 0.25, None) == pytest.approx(0.5)


def test_mean_abs_hand_computed():
    x = np.array([[0.5, -0.2], [-0.5, 0.2]])
    assert M.mean_abs(x, 0) == pytest.approx(0.5)
    assert M.mean_abs(x, 1) == pytest.approx(0.2)
    assert M.mean_abs(x, 0, np.array([True, False])) == pytest.approx(0.5)


def test_path_series_and_flags_shape():
    traj = np.zeros((3, 4, 2))
    traj[1, :, 0] = 0.7
    traj[2, :, 0] = 0.7
    traj[2, :, 1] = 0.7
    fe, fj = M.flags(traj, tau_ext=0.6, tau_joint=np.sqrt(2) * 0.6)
    assert fe.shape == (3, 4) and fj.shape == (3, 4)
    E = M.path_series(fe)
    assert E[1] == pytest.approx(1.0) and E[0] == pytest.approx(0.0)
    # joint 要求两维同向且模长 >= sqrt2 * 0.6
    assert M.path_series(fj)[2] == pytest.approx(1.0)


def test_joint_never_exceeds_extreme():
    rng = np.random.default_rng(0)
    traj = rng.uniform(-1, 1, size=(20, 50, 2))
    fe, fj = M.flags(traj, 0.6, np.sqrt(2) * 0.6)
    assert np.all(fj.sum(axis=1) <= fe.sum(axis=1))


def test_share_of_steps_hand_computed():
    m = np.array([[True, False], [False, False]])
    assert M.share_of_steps(m) == pytest.approx(0.25)
    assert M.share_of_steps(m, np.array([True, False])) == pytest.approx(0.5)
