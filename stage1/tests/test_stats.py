# -*- coding: utf-8 -*-
"""统计工具箱测试：每个函数都用可手算的例子钉死。

重点不是"跑通"，而是**口径正确**：区间是否配对、p 值是否对应单/双侧、
等价检验的 margin 方向、Holm 是否单调、RMST 是否把删失当 T。
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from odin_g3_s1 import stats as S


def test_t_distribution_known_values():
    # t=2.228, df=10 -> 双侧 0.05
    assert S.t_sf2(2.228, 10) == pytest.approx(0.05, abs=2e-3)
    assert S.t_sf2(0.0, 10) == pytest.approx(1.0)
    # 单侧 p 应该是双侧的一半
    assert S.t_sf(2.228, 10) == pytest.approx(0.025, abs=2e-3)


def test_paired_effect_hand_computed():
    treat = np.array([0.5, 0.4, 0.6, 0.7])
    ctrl = np.array([0.2, 0.2, 0.3, 0.3])
    r = S.paired_effect(treat, ctrl, n_boot=200)
    assert r["n"] == 4
    assert r["diff"] == pytest.approx(0.30)
    assert r["win_rate"] == pytest.approx(1.0)
    assert r["lo"] < r["diff"] < r["hi"]
    d = treat - ctrl
    assert r["dz"] == pytest.approx(d.mean() / d.std(ddof=1))


def test_paired_effect_drops_nan_pairs():
    treat = np.array([1.0, np.nan, 0.5])
    ctrl = np.array([0.0, 0.0, 0.0])
    assert S.paired_effect(treat, ctrl)["n"] == 2


def test_sign_flip_is_exact_for_small_n():
    # 4 个全正差值：p = 2/16 = 0.125（精确枚举）
    assert S.sign_flip_p(np.array([1.0, 1.0, 1.0, 1.0])) == pytest.approx(2 / 16)
    # 全 0 差值：p = 1
    assert S.sign_flip_p(np.zeros(4)) == pytest.approx(1.0)


def test_tost_equivalence_decision():
    rng = np.random.default_rng(0)
    tight = rng.normal(0.0, 0.02, 40)
    loose = rng.normal(0.30, 0.05, 40)
    assert S.tost(tight, np.zeros_like(tight), margin=0.10)["equivalent"] is True
    assert S.tost(loose, np.zeros_like(loose), margin=0.10)["equivalent"] is False


def test_tost_margin_direction():
    """均值 +0.12、margin=0.10 -> 不能判等价（这正是"优势没消失"）。"""
    d = np.array([0.12, 0.11, 0.13, 0.12, 0.10, 0.13])
    assert S.tost(d, np.zeros_like(d), margin=0.10)["equivalent"] is False
    assert S.tost(d, np.zeros_like(d), margin=0.20)["equivalent"] is True


def test_holm_is_monotone_and_bounded():
    adj = S.holm([0.01, 0.04, 0.03, 0.20])
    assert all(0.0 <= a <= 1.0 for a in adj)
    assert adj[0] == pytest.approx(0.04)
    assert adj[3] == pytest.approx(0.20)


def test_bh_basic():
    adj = S.bh([0.01, 0.02, 0.03, 0.04])
    assert adj[0] <= adj[-1]
    assert adj[0] == pytest.approx(0.04)


def test_pava_monotone_and_shape():
    y = np.array([1.0, 3.0, 2.0, 4.0])
    fit = S.pava(y)
    assert np.all(np.diff(fit) >= -1e-12)
    # 违反区（3,2）被池化为 2.5
    assert fit[1] == pytest.approx(2.5, abs=1e-9)


def test_isotonic_r2_extremes():
    x = np.arange(10, dtype=float)
    assert S.isotonic_r2(x, 2.0 * x)["r2_iso"] == pytest.approx(1.0)
    # 完全反向（递减）序列在"非降"约束下只能拟合为常数 -> R2_iso = 0
    assert S.isotonic_r2(x, -2.0 * x)["r2_iso"] == pytest.approx(0.0, abs=1e-9)


def test_jt_trend_detects_monotone():
    rng = np.random.default_rng(2)
    groups = [rng.normal(mu, 0.2, 30) for mu in (0.0, 0.3, 0.6, 0.9)]
    out = S.jt_trend(groups)
    assert out["z"] > 5
    assert out["p"] < 1e-6


def test_jt_trend_flat_data_has_no_trend():
    rng = np.random.default_rng(3)
    groups = [rng.normal(0.0, 1.0, 40) for _ in range(4)]
    assert abs(S.jt_trend(groups)["z"]) < 3


def test_logit_recovers_threshold():
    rng = np.random.default_rng(4)
    x = rng.uniform(0.0, 1.0, 600)
    p = 1.0 / (1.0 + np.exp(20.0 * (x - 0.4)))
    y = (rng.random(600) < p).astype(float)
    fit = S.logit_fit(x, y)
    assert fit["b"] < 0
    assert fit["threshold"] == pytest.approx(0.4, abs=0.05)


def test_logit_threshold_requires_slope():
    rng = np.random.default_rng(5)
    x = rng.uniform(0, 1, 200)
    y = (rng.random(200) < 0.5).astype(float)      # 与 x 无关
    out = S.logit_threshold(x, y, n_boot=50)
    assert out["identified"] is False
    assert out["verdict"] == "未发现稳定临界阈值"


def test_piecewise_recovers_knot():
    x = np.linspace(0, 1, 101)
    y = np.where(x < 0.6, 1.0 * x, 1.0 * 0.6 - 0.5 * (x - 0.6))
    fit = S.piecewise_fit(x, y)
    assert fit["knot"] == pytest.approx(0.6, abs=0.06)
    assert fit["slope_left"] > 0 > fit["slope_right"]


def test_rmst_pair_treats_censoring_as_horizon():
    treat = [10, None, 20]      # 达标 / 删失(按 T=60 计) / 达标
    ctrl = [30, 40, 50]
    out = S.rmst_pair(treat, ctrl, horizon=60)
    # 逐对 d = ctrl − treat：30−10=20，40−60=−20，50−20=30 -> 均值 10（正 = 处理更快）
    assert out["diff"] == pytest.approx((20 - 20 + 30) / 3)
    assert out["censored_treat"] == pytest.approx(1 / 3)


def test_lincomb_uses_common_seeds():
    idx = {
        "B": {1: {"v": 2.0}, 2: {"v": 3.0}},
        "A": {1: {"v": 0.5}, 2: {"v": 1.0}, 3: {"v": 9.0}},
    }
    seeds, vals = S.lincomb(idx, [("B", 1.0), ("A", -1.0)], "v")
    assert seeds == [1, 2]
    assert list(vals) == pytest.approx([1.5, 2.0])


def test_grade_evidence_levels():
    assert S.grade_evidence(0.2, 0.1, 0.3, reproduced=True, n_ledgers=2)["grade"] == "强"
    assert S.grade_evidence(0.2, 0.1, 0.3, reproduced=False, n_ledgers=1)["grade"] == "中"
    assert S.grade_evidence(0.02, -0.1, 0.2)["grade"] == "弱"
    assert S.grade_evidence(float("nan"), None, None)["grade"] == "不判定"
    assert S.grade_evidence(0.01, -0.01, 0.03, margin=0.05,
                            reproduced=True, n_ledgers=2)["grade"] == "强"
