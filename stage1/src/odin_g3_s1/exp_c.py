# -*- coding: utf-8 -*-
"""实验 C 分析：跨维机制消融（H1m，全阶段最关键的一组）。

可加分解（本文件的核心口径）
----------------------------
记 I_X 为组 X 的改善量（相对同种子无治理），A=直桥、B=完整跨维、I=有预热但闸门关：

    TE  = I_B − I_A        总效应（跨维相对直桥的净优势）
    NIE = I_B − I_I        闸门通道（"先关联维对齐 → 敏感维不被抗拒"）
    CDE = I_I − I_A        闸门之外的通道（预降、暴露时序、覆盖）
    TE  = NIE + CDE        ← 恒等式，可直接核对

2×2 交互（协同 vs 可替代）：

              κ=0.8        κ=0
    gate 开     B            D
    gate 关     I            K
    DiD = (I_B − I_I) − (I_D − I_K)
        > 0 ⇒ 两根支柱互补（缺一不可）
        ≈ 0 ⇒ 两根支柱可替代（各自单独就够）

**这不是形式化的自然间接效应**：闸门没有被随机分配，NIE 是"干预中介变量"
的类比估计。因此报告必须同时给出 DiD（对交互的检验）与必要性/充分性两组
对照，不允许只报一个漂亮的百分比。
"""
from __future__ import annotations

import numpy as np

from . import design
from . import stats as S
from .frames import as_float, group_by, index, rate_with_ci
from .stats import mean_ci

__all__ = ["analyze"]

DOSE = 0.20
MARGIN_CDE = 0.05      # "闸门之外的通道可忽略"的等价边界（预注册）


def _cid(group: str, placement: str = "random") -> str:
    return design.c_cell_id(group, DOSE, placement)


def _decomp(idx: dict, terms_neg: list[tuple[str, float]],
            field: str = "I_final") -> dict:
    seeds_ok, vals = S.lincomb(idx, terms_neg, field)
    if len(vals) < 2:
        return {"n": len(vals), "diff": float("nan"), "lo": float("nan"),
                "hi": float("nan"), "dz": float("nan"), "win": float("nan"),
                "_vals": np.asarray([]), "_seeds": []}
    eff = S.paired_effect(vals, np.zeros_like(vals))
    return {"n": eff["n"], "diff": eff["diff"], "lo": eff["lo"], "hi": eff["hi"],
            "dz": eff["dz"], "win": eff["win_rate"], "p_t": eff["p_t"],
            "_vals": vals, "_seeds": seeds_ok}


def _ratio_ci(num: np.ndarray, den: np.ndarray, n_boot: int = 2000,
              seed: int = 0) -> tuple[float, float]:
    n = min(len(num), len(den))
    num, den = num[:n], den[:n]
    if n < 3:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n_boot):
        i = rng.integers(0, n, n)
        d = float(den[i].mean())
        if abs(d) > 1e-9:
            out.append(float(num[i].mean()) / d)
    if len(out) < 10:
        return float("nan"), float("nan")
    return float(np.quantile(out, 0.025)), float(np.quantile(out, 0.975))


def analyze(rows: list[dict]) -> dict:
    idx = index(rows)
    tables: dict[str, list[dict]] = {}
    decisions: dict[str, dict] = {}

    # ---------------------------------------------------------- C1 组间水平
    c1 = []
    for key, rs in sorted(group_by(rows, ("group", "dose", "placement")).items(),
                          key=lambda kv: str(kv[0])):
        group, dose, placement = key
        if group == "N":
            continue
        E = mean_ci([as_float(r["E_final"]) for r in rs])
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        bf = rate_with_ci([r.get("bf_any") for r in rs])
        c1.append({
            "group": group, "dose": dose, "placement": placement, "n": len(rs),
            "E_mean": E["mean"], "E_lo": E["lo"], "E_hi": E["hi"],
            "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
            "bf_rate": bf["p"], "bf_lo": bf["lo"], "bf_hi": bf["hi"],
            "aligned_switch": mean_ci([as_float(r.get("aligned_switch")) for r in rs])["mean"],
            "pre_reduction": mean_ci([as_float(r.get("pre_reduction")) for r in rs])["mean"],
            "reactance_exposure": mean_ci([as_float(r.get("reactance_exposure"))
                                           for r in rs])["mean"],
            "gov_cov": mean_ci([as_float(r.get("gov_cov_mean")) for r in rs])["mean"],
        })
    tables["c1_groups"] = c1

    # ---------------------------------------------------------- C2 对比
    contrast_defs = [
        ("TE", "总效应 B−A", [( _cid("B"), 1.0), (_cid("A"), -1.0)]),
        ("NIE_gate", "闸门通道 B−I", [(_cid("B"), 1.0), (_cid("I"), -1.0)]),
        ("CDE", "闸门之外 I−A", [(_cid("I"), 1.0), (_cid("A"), -1.0)]),
        ("coupling", "耦合通道 I−K", [(_cid("I"), 1.0), (_cid("K"), -1.0)]),
        ("residual", "剩余通道 K−A", [(_cid("K"), 1.0), (_cid("A"), -1.0)]),
        ("no_reactance_gain", "关抗拒的增益 C−B", [(_cid("C"), 1.0), (_cid("B"), -1.0)]),
        ("order_reversal", "顺序反转 F−B", [(_cid("F"), 1.0), (_cid("B"), -1.0)]),
        ("avoidance_only", "只回避 G−A", [(_cid("G"), 1.0), (_cid("A"), -1.0)]),
        ("sufficiency", "直桥+无抗拒 H−A", [(_cid("H"), 1.0), (_cid("A"), -1.0)]),
        ("direct_gate", "直桥的偶然开闸 J−A", [(_cid("J"), 1.0), (_cid("A"), -1.0)]),
    ]
    c2 = []
    cache: dict[str, dict] = {}
    for name, desc, terms in contrast_defs:
        cids = [c for c, _ in terms]
        if any(c not in idx for c in cids):
            continue
        rec = _decomp(idx, terms)
        cache[name] = rec
        c2.append({
            "contrast": name, "desc": desc, "n": rec["n"],
            "diff": rec["diff"], "lo": rec["lo"], "hi": rec["hi"],
            "dz": rec["dz"], "win": rec["win"],
        })
    tables["c2_contrasts"] = c2

    # ---------------------------------------------------------- C3 分解（含恒等式核对）
    c3 = []
    if {"TE", "NIE_gate", "CDE"} <= set(cache):
        te, nie, cde = cache["TE"], cache["NIE_gate"], cache["CDE"]
        share = float(nie["diff"] / te["diff"]) if abs(te["diff"]) > 1e-9 else float("nan")
        lo, hi = _ratio_ci(nie["_vals"], te["_vals"])
        c3.append({"quantity": "TE", "value": te["diff"], "lo": te["lo"], "hi": te["hi"]})
        c3.append({"quantity": "NIE_gate", "value": nie["diff"],
                   "lo": nie["lo"], "hi": nie["hi"]})
        c3.append({"quantity": "CDE", "value": cde["diff"],
                   "lo": cde["lo"], "hi": cde["hi"]})
        c3.append({"quantity": "identity_check",
                   "value": float(nie["diff"] + cde["diff"] - te["diff"]),
                   "lo": None, "hi": None})
        c3.append({"quantity": "share_NIE_over_TE", "value": share,
                   "lo": lo, "hi": hi})
    tables["c3_decomposition"] = c3

    # ---------------------------------------------------------- C4 2×2 交互
    c4 = []
    if all(_cid(g) in idx for g in ("B", "D", "I", "K")):
        did = _decomp(idx, [(_cid("B"), 1.0), (_cid("I"), -1.0),
                            (_cid("D"), -1.0), (_cid("K"), 1.0)])
        c4.append({"quantity": "DiD_gate_x_coupling", "value": did["diff"],
                   "lo": did["lo"], "hi": did["hi"], "dz": did["dz"],
                   "n": did["n"], "win": did["win"],
                   "cells": "B−I−(D−K)"})
        # 单支柱效应（供报告里的 2×2 表直接引用）
        for name, terms, desc in (
            ("gate_effect_k08", [(_cid("B"), 1.0), (_cid("I"), -1.0)], "κ=0.8 时的闸门效应"),
            ("gate_effect_k00", [(_cid("D"), 1.0), (_cid("K"), -1.0)], "κ=0 时的闸门效应"),
            ("coupling_effect_gate_on", [(_cid("B"), 1.0), (_cid("D"), -1.0)],
             "闸门开时的耦合效应"),
            ("coupling_effect_gate_off", [(_cid("I"), 1.0), (_cid("K"), -1.0)],
             "闸门关时的耦合效应"),
        ):
            r = _decomp(idx, terms)
            c4.append({"quantity": name, "value": r["diff"], "lo": r["lo"],
                       "hi": r["hi"], "dz": r["dz"], "n": r["n"], "win": r["win"],
                       "cells": desc})
    tables["c4_interaction"] = c4

    # ---------------------------------------------------------- C5 hub 复核
    c5 = []
    for group in ("A", "B", "I"):
        cid = design.c_cell_id(group, DOSE, "hub")
        if cid in idx:
            rs = list(idx[cid].values())
            I = mean_ci([as_float(r["I_final"]) for r in rs])
            c5.append({"group": group, "placement": "hub", "n": len(rs),
                       "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
                       "E_mean": mean_ci([as_float(r["E_final"]) for r in rs])["mean"]})
    tables["c5_hub_replication"] = c5

    decisions["H1m_necessity"] = _necessity(cache)
    decisions["H1m_sufficiency"] = _sufficiency(cache)
    decisions["H1m_synergy"] = _synergy(tables["c4_interaction"])
    decisions["order"] = _order(cache)
    decisions["avoidance"] = _avoidance(cache)
    return {"tables": tables, "decisions": decisions}


# ---------------------------------------------------------------- 判定细则


def _necessity(cache: dict) -> dict:
    if not {"TE", "NIE_gate", "CDE"} <= set(cache):
        return {"verdict": "无数据"}
    te, nie, cde = cache["TE"], cache["NIE_gate"], cache["CDE"]
    vals = np.asarray(cde.get("_vals", []), dtype=float)
    eq = S.tost(vals, np.zeros_like(vals), MARGIN_CDE) if vals.size >= 3 else {
        "p_tost": float("nan"), "equivalent": None}
    cde_small = bool(eq.get("equivalent")) if eq.get("equivalent") is not None else bool(
        cde["lo"] is not None and cde["lo"] > -MARGIN_CDE and cde["hi"] < MARGIN_CDE)
    ok = bool(te["lo"] is not None and te["lo"] > 0
              and nie["lo"] is not None and nie["lo"] > 0 and cde_small)
    return {"TE": te["diff"], "NIE": nie["diff"], "CDE": cde["diff"],
            "cde_equivalent_zero": cde_small, "p_tost": eq.get("p_tost"),
            "margin": MARGIN_CDE,
            "verdict": ("机制必要性成立（优势几乎全部经由闸门）" if ok
                        else "机制必要性不成立（闸门之外仍有实质通道）")}


def _sufficiency(cache: dict) -> dict:
    """充分性：把抗拒直接关掉（直桥 + 无抗拒），能复现多少跨维优势。"""
    if not {"TE", "sufficiency"} <= set(cache):
        return {"verdict": "无数据"}
    te, suf = cache["TE"], cache["sufficiency"]
    frac = float(suf["diff"] / te["diff"]) if abs(te["diff"]) > 1e-9 else float("nan")
    ok = suf["lo"] is not None and suf["lo"] > 0 and frac >= 0.5
    return {"TE": te["diff"], "sufficiency_gain": suf["diff"], "frac": frac,
            "verdict": ("抗拒是主要障碍（关掉即可复现 ≥50% 的优势）" if ok
                        else "抗拒不是唯一障碍（关掉仍复现不足 50%）")}


def _synergy(c4: list[dict]) -> dict:
    for r in c4:
        if r["quantity"] == "DiD_gate_x_coupling":
            ok = r["lo"] is not None and r["lo"] > 0
            return {**r, "verdict": ("两根支柱互补（缺一不可）" if ok
                                     else "两根支柱可替代或不独立")}
    return {"verdict": "无数据"}


def _brief(r: dict) -> dict:
    return {k: v for k, v in r.items() if not k.startswith("_")}


def _order(cache: dict) -> dict:
    r = cache.get("order_reversal")
    if not r:
        return {"verdict": "无数据"}
    ok = r["hi"] is not None and r["hi"] < 0
    return {**_brief(r), "verdict": ("顺序重要：先温和后敏感更优" if ok
                                     else "顺序不重要或反向更优")}


def _avoidance(cache: dict) -> dict:
    r = cache.get("avoidance_only")
    if not r:
        return {"verdict": "无数据"}
    return {**_brief(r),
            "verdict": ("只回避也有部分效果（需与完整机制比较）" if r["lo"] > 0
                        else "只回避无效果：优势必须来自桥接时序")}
