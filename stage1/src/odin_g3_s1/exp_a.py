# -*- coding: utf-8 -*-
"""实验 A 分析：direct vs cross 的严格配对比较（H1 / H4 / H5）。

输入 = `data/A_*.csv` 的逐次行；输出 = 表 + 预注册判据的判定。
所有效应都用**同种子配对改善量** I = E_control − E_treat（正 = 更好）。

主要用法
--------
    from odin_g3_s1 import exp_a
    from odin_g3_s1.frames import load_rows
    rows = load_rows("data/A_discovery.csv")
    res = exp_a.analyze(rows)
"""
from __future__ import annotations

from . import design
from . import stats as S
from .frames import as_float, group_by, index, pairs, rate_with_ci
from .stats import mean_ci

__all__ = ["analyze", "BUDGETS", "PRIMARY_DOSE"]

BUDGETS = ("equal_window", "equal_sensitive", "equal_messages")
PLACEMENTS = ("random", "hub")
PRIMARY_DOSE = 0.20


def _summarize(rows: list[dict], keys: tuple) -> list[dict]:
    out = []
    for key, rs in sorted(group_by(rows, keys).items(), key=lambda kv: str(kv[0])):
        E = mean_ci([as_float(r["E_final"]) for r in rs])
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        Ia = mean_ci([as_float(r["I_auc"]) for r in rs])
        bf = rate_with_ci([r.get("bf_any") for r in rs])
        bff = rate_with_ci([r.get("bf_final") for r in rs])
        bft = rate_with_ci([r.get("bf_transient") for r in rs])
        rec = dict(zip(keys, key))
        rec.update({
            "n": len(rs),
            "beta_gov": rs[0].get("beta_gov"),
            "E_mean": E["mean"], "E_lo": E["lo"], "E_hi": E["hi"],
            "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
            "I_auc_mean": Ia["mean"],
            "bf_rate": bf["p"], "bf_lo": bf["lo"], "bf_hi": bf["hi"],
            "bf_final_rate": bff["p"], "bf_transient_rate": bft["p"],
        })
        out.append(rec)
    return out


def _contrast(idx: dict, t_id: str, c_id: str, field: str = "I_final") -> dict:
    seeds_ok, t, c = pairs(idx, t_id, c_id, field)
    eff = S.paired_effect(t, c)
    return {"treat": t_id, "ctrl": c_id, "n": eff["n"],
            "dI": eff["diff"], "dI_lo": eff["lo"], "dI_hi": eff["hi"],
            "dz": eff["dz"], "win": eff["win_rate"],
            "p_t": eff["p_t"], "p_sign": eff["p_sign"],
            "boot_lo": eff["boot_lo"], "boot_hi": eff["boot_hi"],
            "_seeds": seeds_ok}


def analyze(rows: list[dict]) -> dict:
    # A2（τ 扫描）的 cell 与 A 共用 dose=0.20 的格子，必须先分开，
    # 否则 A1/A2/A3 的剂量—反应会把不同 τ 混进同一格。
    rows_all = rows
    if any(r.get("exp") == "A2" for r in rows):
        rows = [r for r in rows if r.get("exp") == "A"]
    idx = index(rows)
    tables: dict[str, list[dict]] = {}
    decisions: dict[str, dict] = {}

    # ---------------------------------------------------------- 表 A1
    tables["a1_dose_response"] = _summarize(
        rows, ("path", "placement", "budget", "dose"))

    # ---------------------------------------------------------- 表 A2（配对）
    a2: list[dict] = []
    for budget in BUDGETS:
        for placement in PLACEMENTS:
            family = []
            for dose in design.DOSES:
                t_id = design.a_cell_id("cross", dose, placement, budget)
                c_id = design.a_cell_id("direct", dose, placement, budget)
                if t_id not in idx or c_id not in idx:
                    continue
                rec = _contrast(idx, t_id, c_id, "I_final")
                if rec["n"] < 2:
                    continue
                # 同剂量下的原始 E 差（负 = cross 更极端度更低）
                seeds_ok = rec["_seeds"]
                dE = []
                for s in seeds_ok:
                    a = as_float(idx[t_id][s].get("E_final"))
                    b = as_float(idx[c_id][s].get("E_final"))
                    if a is not None and b is not None:
                        dE.append(a - b)
                mE = mean_ci(dE)
                rec.update({"dose": dose, "placement": placement, "budget": budget,
                            "dE": mE["mean"], "dE_lo": mE["lo"], "dE_hi": mE["hi"]})
                rec.pop("_seeds", None)
                family.append(rec)
            if family:
                adj = S.holm([r["p_t"] for r in family])
                for r, p in zip(family, adj):
                    r["p_holm"] = p
                    r["verdict"] = _h1_verdict(r)
                a2.extend(family)
    tables["a2_paired_cross_vs_direct"] = a2

    # ---------------------------------------------------------- 表 A3（预算账本）
    a3 = []
    for key, rs in sorted(group_by(rows, ("path", "budget", "dose")).items(),
                          key=lambda kv: str(kv[0])):
        path, budget, dose = key
        if path == "none":
            continue
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        a3.append({
            "path": path, "budget": budget, "dose": dose, "n": len(rs),
            "beta_gov": rs[0].get("beta_gov"),
            "steps": rs[0].get("steps"),
            "msg_count": rs[0].get("msg_count"),
            "sensitive_steps": rs[0].get("sensitive_steps"),
            "related_steps": rs[0].get("related_steps"),
            "agent_steps": rs[0].get("agent_steps"),
            "E_mean": mean_ci([as_float(r["E_final"]) for r in rs])["mean"],
            "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
        })
    tables["a3_budget_ledger"] = a3

    # ---------------------------------------------------------- 表 A4（τ 扫描）
    idx_all = index(rows_all)
    a4 = []
    tau_ids = []
    for tau in design.TAUS:
        cid = (design.a_cell_id("cross", PRIMARY_DOSE, "random", design.PRIMARY_BUDGET)
               if tau == design.TAU_BASE else f"A2-cross-t{tau:02d}-b200-random-eqW")
        if cid in idx_all:
            tau_ids.append((tau, cid))
    for tau, cid in tau_ids:
        rs = list(idx_all[cid].values())
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        bf = rate_with_ci([r.get("bf_any") for r in rs])
        a4.append({"tau": tau, "cell_id": cid, "n": len(rs),
                   "E_mean": mean_ci([as_float(r["E_final"]) for r in rs])["mean"],
                   "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
                   "bf_rate": bf["p"]})
    tables["a4_tau_scan"] = a4

    # ---------------------------------------------------------- 表 A5（逐种子，主 cell）
    t_id = design.a_cell_id("cross", PRIMARY_DOSE, "random", design.PRIMARY_BUDGET)
    c_id = design.a_cell_id("direct", PRIMARY_DOSE, "random", design.PRIMARY_BUDGET)
    a5 = []
    if t_id in idx and c_id in idx:
        for s in sorted(set(idx[t_id]) & set(idx[c_id])):
            rc, rd = idx[t_id][s], idx[c_id][s]
            a5.append({
                "seed": s,
                "E_direct": as_float(rd["E_final"]), "E_cross": as_float(rc["E_final"]),
                "I_direct": as_float(rd["I_final"]), "I_cross": as_float(rc["I_final"]),
                "dI": as_float(rc["I_final"]) - as_float(rd["I_final"]),
                "aligned_switch_cross": as_float(rc.get("aligned_switch")),
                "pre_reduction_cross": as_float(rc.get("pre_reduction")),
                "reactance_exposure_direct": as_float(rd.get("reactance_exposure")),
            })
    tables["a5_primary_seeds"] = a5

    # ---------------------------------------------------------- 判定
    decisions["H1_primary"] = _h1_primary(a2)
    decisions["H1_doses"] = _by_dose(a2, "random", design.PRIMARY_BUDGET)
    decisions["H5_budget"] = _h5_budget(a2)
    decisions["H4_dose_shape"] = _h4_shape(rows)
    decisions["placement"] = _placement(a2)
    return {"tables": tables, "decisions": decisions}


# ---------------------------------------------------------------- 判定细则


def _h1_verdict(rec: dict) -> str:
    """单条配对对比的判定（预注册规则见 S1-01 §5.2）。"""
    lo, hi = rec["dI_lo"], rec["dI_hi"]
    if lo is None or hi is None:
        return "不判定"
    if lo > 0.0 and rec["dz"] >= 0.8:
        return "cross 更优（强）"
    if lo > 0.0:
        return "cross 更优（中）"
    if hi < 0.0:
        return "cross 更差"
    return "未检出差异"


def _h1_primary(a2: list[dict]) -> dict:
    for r in a2:
        if (abs(r["dose"] - PRIMARY_DOSE) < 1e-9 and r["placement"] == "random"
                and r["budget"] == design.PRIMARY_BUDGET):
            return {"dI": r["dI"], "lo": r["dI_lo"], "hi": r["dI_hi"],
                    "dz": r["dz"], "win": r["win"], "n": r["n"],
                    "verdict": r["verdict"],
                    "rule": "ΔI = I_cross − I_direct > 0（配对 t 区间下界 > 0）"}
    return {"verdict": "无数据"}


def _by_dose(a2: list[dict], placement: str, budget: str) -> list[dict]:
    return [{"dose": r["dose"], "dI": r["dI"], "lo": r["dI_lo"], "hi": r["dI_hi"],
             "verdict": r["verdict"]}
            for r in a2 if r["placement"] == placement and r["budget"] == budget]


def _h5_budget(a2: list[dict]) -> dict:
    """预算三账本稳健性：跨账本同向才算"不是投入量差异"。"""
    by_budget: dict[str, dict] = {}
    for b in BUDGETS:
        sel = [r for r in a2 if r["budget"] == b and r["placement"] == "random"
               and abs(r["dose"] - PRIMARY_DOSE) < 1e-9]
        if sel:
            by_budget[b] = {"dI": sel[0]["dI"], "lo": sel[0]["dI_lo"],
                            "hi": sel[0]["dI_hi"]}
    n_pos = sum(1 for v in by_budget.values()
                if v["lo"] is not None and v["lo"] > 0)
    return {"by_budget": by_budget, "n_ledgers_positive": n_pos,
            "verdict": ("预算稳健" if n_pos >= 2 else "依赖投入量口径")}


def _h4_shape(rows: list[dict]) -> dict:
    """剂量—效果形状：单调趋势 + 拐点 + 单调解释力。"""
    sel = [r for r in rows if r.get("path") == "cross"
           and r.get("placement") == "random"
           and r.get("budget") == design.PRIMARY_BUDGET]
    if len(sel) < 20:
        return {"verdict": "无数据"}
    by_dose = group_by(sel, ("dose",))
    doses = sorted(by_dose)
    groups = [[as_float(r["I_final"]) for r in by_dose[d]] for d in doses]
    jt = S.jt_trend(groups)
    xs = [as_float(r["dose"]) for r in sel]
    ys = [as_float(r["I_final"]) for r in sel]
    iso = S.isotonic_r2(xs, ys, increasing=True)
    knot = S.knot_bootstrap(xs, ys, n_boot=200)
    return {"jt_z": jt["z"], "jt_p": jt["p"], "r2_iso": iso["r2_iso"],
            "knot": knot["knot"], "knot_lo": knot["k_lo"], "knot_hi": knot["k_hi"],
            "knot_verdict": knot["verdict"],
            "slope_left": knot["slope_left"], "slope_right": knot["slope_right"],
            "note": "r2_iso 高 = 单调；拐点不可识别时只报「单调递增/递减 + 平台」，不造拐点"}


def _placement(a2: list[dict]) -> dict:
    out = {}
    for placement in PLACEMENTS:
        sel = [r for r in a2 if r["placement"] == placement
               and r["budget"] == design.PRIMARY_BUDGET
               and abs(r["dose"] - PRIMARY_DOSE) < 1e-9]
        if sel:
            out[placement] = {"dI": sel[0]["dI"], "lo": sel[0]["dI_lo"],
                              "hi": sel[0]["dI_hi"]}
    return out
