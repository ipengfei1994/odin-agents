# -*- coding: utf-8 -*-
"""预算账本测试：三种"同等预算"口径必须各自守住它宣称的那个等号。

这是 H5 的前提：如果账本本身算错了，"cross 的优势不是来自投入量"这句话
就没有依据。
"""
from __future__ import annotations

import pytest

from odin_g3_s1.design import budget_plan


BETAS = (0.05, 0.10, 0.20, 0.25)


@pytest.mark.parametrize("beta", BETAS)
def test_equal_window_has_equal_messages(beta):
    d = budget_plan("direct", beta, "equal_window")
    c = budget_plan("cross", beta, "equal_window")
    assert d["steps"] == c["steps"]
    assert d["beta_eff"] == c["beta_eff"]
    assert d["msg_units"] == c["msg_units"]
    # 敏感维暴露不相等：cross 少 tau 步（这正是"若 cross 仍更好，则不可能是投放量效应"）
    assert c["sensitive_steps"] == d["sensitive_steps"] - 60


@pytest.mark.parametrize("beta", BETAS)
def test_equal_sensitive_has_equal_sensitive_steps(beta):
    d = budget_plan("direct", beta, "equal_sensitive")
    c = budget_plan("cross", beta, "equal_sensitive")
    assert d["sensitive_steps"] == c["sensitive_steps"] == 150
    assert c["steps"] == d["steps"] + 60
    assert c["msg_units"] > d["msg_units"]


@pytest.mark.parametrize("beta", BETAS)
def test_equal_messages_equalises_both(beta):
    d = budget_plan("direct", beta, "equal_messages")
    c = budget_plan("cross", beta, "equal_messages")
    assert d["sensitive_steps"] == c["sensitive_steps"] == 150
    rel = abs(c["msg_units"] - d["msg_units"]) / d["msg_units"]
    assert rel < 0.02, f"话术条数相对差 {rel:.3f} 过大（四舍五入导致 n_gov 取整）"
    assert c["beta_eff"] < d["beta_eff"]


def test_message_dose_is_monotone_in_beta():
    plans = [budget_plan("cross", b, "equal_sensitive") for b in BETAS]
    msgs = [p["msg_units"] for p in plans]
    assert msgs == sorted(msgs)


def test_unknown_budget_rejected():
    with pytest.raises(ValueError):
        budget_plan("cross", 0.2, "same_money")


def test_direct_is_budget_invariant_to_tau():
    """direct 的账本不应随 τ 变化（它根本不切换）。"""
    a = budget_plan("direct", 0.2, "equal_window", tau=30)
    b = budget_plan("direct", 0.2, "equal_window", tau=90)
    assert a == b
