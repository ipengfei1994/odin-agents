# -*- coding: utf-8 -*-
"""实验 B 分析：心理抗拒的机制识别（θ × β_gov 相图）。

三条要回答的问题
----------------
1. 治理效果是否随抗拒阈值 θ 系统性变化（H2）？——看 ∂I/∂θ，而不是"最优 θ"。
2. 两条路径的**反噬区域**是否不同？——看 bf 在 (β, θ) 平面上的形状。
3. θ 的效应是否**由抗拒机制承载**？——关掉抗拒后 θ 的斜率应归零（b4）。

方法学限制（必须写进报告）
--------------------------
θ 是**模型内部参数**（意见尺度上的距离阈值），不是人类心理抗拒阈值的测量值。
因此本实验只回答"在这个模型里，抗拒强度如何改变治理效果"，
不回答"真人抗拒阈值是多少"。θ 与 `reactance`（回推强度）的联合敏感性
见 `sensitivity_grid`，两者不可混为一谈。
"""
from __future__ import annotations

import math

import numpy as np

from . import design
from . import stats as S
from .frames import as_float, group_by, rate_with_ci
from .stats import mean_ci

__all__ = ["analyze"]


def _slope(x, y) -> dict:
    x = np.asarray([np.nan if v is None else v for v in x], dtype=float)
    y = np.asarray([np.nan if v is None else v for v in y], dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if x.size < 3 or float(np.ptp(x)) == 0.0:
        return {"slope": float("nan"), "se": float("nan"), "p": float("nan"),
                "n": int(x.size)}
    xm = x - x.mean()
    sxx = float((xm ** 2).sum())
    b = float((xm * (y - y.mean())).sum() / sxx)
    resid = y - (y.mean() + b * xm)
    s2 = float((resid ** 2).sum() / (x.size - 2))
    se = math.sqrt(s2 / sxx) if s2 > 0 else float("nan")
    return {"slope": b, "se": se,
            "p": S.t_sf2(b / se, x.size - 2) if se and math.isfinite(se) else float("nan"),
            "n": int(x.size)}


def _boot_slope(x, y, n_boot: int = 600, seed: int = 0) -> tuple[float, float]:
    x = np.asarray([np.nan if v is None else v for v in x], dtype=float)
    y = np.asarray([np.nan if v is None else v for v in y], dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    n = x.size
    if n < 5:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n_boot):
        i = rng.integers(0, n, n)
        f = _slope(x[i], y[i])
        if math.isfinite(f["slope"]):
            out.append(f["slope"])
    if not out:
        return float("nan"), float("nan")
    return float(np.quantile(out, 0.025)), float(np.quantile(out, 0.975))


def analyze(rows: list[dict]) -> dict:
    tables: dict[str, list[dict]] = {}
    decisions: dict[str, dict] = {}
    rows = [r for r in rows if as_float(r.get("dose")) is not None]
    # 关抗拒对照组不进入 θ 曲线（否则会污染同 (path, lam, dose, theta) 的格子）
    phase = [r for r in rows if r.get("group") != "reactance_off"]

    # ---------------------------------------------------------- B1 曲线
    b1 = []
    for key, rs in sorted(group_by(phase, ("path", "lam_trust", "dose", "theta"))
                          .items(), key=lambda kv: str(kv[0])):
        path, lam, dose, theta = key
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        E = mean_ci([as_float(r["E_final"]) for r in rs])
        bf = rate_with_ci([r.get("bf_any") for r in rs])
        expo = mean_ci([as_float(r.get("reactance_exposure")) for r in rs])
        alig = mean_ci([as_float(r.get("aligned_switch")) for r in rs])
        b1.append({
            "path": path, "lam_trust": lam, "dose": dose, "theta": theta,
            "n": len(rs),
            "E_mean": E["mean"], "E_lo": E["lo"], "E_hi": E["hi"],
            "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
            "bf_rate": bf["p"], "bf_lo": bf["lo"], "bf_hi": bf["hi"],
            "bf_final_rate": rate_with_ci([r.get("bf_final") for r in rs])["p"],
            "bf_transient_rate": rate_with_ci([r.get("bf_transient") for r in rs])["p"],
            "reactance_exposure": expo["mean"],
            "aligned_switch": alig["mean"],
        })
    tables["b1_theta_curves"] = b1

    # ---------------------------------------------------------- B2 相图（改善量）
    b2 = []
    for key, rs in sorted(group_by(phase, ("lam_trust", "dose", "theta")).items(),
                          key=lambda kv: str(kv[0])):
        lam, dose, theta = key
        by_path = group_by(rs, ("path",))
        rec = {"lam_trust": lam, "dose": dose, "theta": theta}
        for path in ("direct", "cross"):
            sub = by_path.get((path,), [])
            rec[f"I_{path}"] = (mean_ci([as_float(r["I_final"]) for r in sub])["mean"]
                                if sub else None)
            rec[f"bf_{path}"] = (rate_with_ci([r.get("bf_any") for r in sub])["p"]
                                 if sub else None)
        if rec["I_direct"] is not None and rec["I_cross"] is not None:
            rec["dI"] = rec["I_cross"] - rec["I_direct"]
        else:
            rec["dI"] = None
        b2.append(rec)
    tables["b2_phase_improvement"] = b2

    # ---------------------------------------------------------- B3 反噬边界
    b3 = []
    for key, rs in sorted(group_by(phase, ("lam_trust", "dose", "theta")).items(),
                          key=lambda kv: str(kv[0])):
        lam, dose, theta = key
        for path in ("direct", "cross"):
            sub = [r for r in rs if r.get("path") == path]
            if not sub:
                continue
            bf = rate_with_ci([r.get("bf_any") for r in sub])
            b3.append({"lam_trust": lam, "dose": dose, "theta": theta,
                       "path": path, "n": len(sub),
                       "bf_rate": bf["p"], "bf_lo": bf["lo"], "bf_hi": bf["hi"],
                       "E_mean": mean_ci([as_float(r["E_final"]) for r in sub])["mean"]})
    tables["b3_backfire_cells"] = b3

    tables["b4_boundaries"] = _boundaries(phase)
    tables["b5_reactance_off_control"] = _reactance_off(rows)

    decisions["H2_theta_slope"] = _h2_slope(phase)
    decisions["H2_interaction"] = _h2_interaction(b1)
    decisions["H2_reactance_off"] = _h2_off(rows)
    decisions["H6_boundary"] = _h6(rows, tables["b4_boundaries"])
    return {"tables": tables, "decisions": decisions}


# ---------------------------------------------------------------- 边界识别


def _boundaries(rows: list[dict]) -> list[dict]:
    """在 (β, θ) 两个方向上分别找"反噬率降到 50%"的位置，并判断是否可识别。

    预注册规则（S1-01 §5.6）：斜率不显著 / 区间宽度 > 0.5 倍扫描范围 ⇒
    "未发现稳定临界阈值"。**不允许**把点估计当结论。
    """
    out = []
    for lam in design.LAM_TRUST:
        for path in ("direct", "cross"):
            sel = [r for r in rows
                   if abs(as_float(r.get("lam_trust"), -1) - lam) < 1e-9
                   and r.get("path") == path]
            if not sel:
                continue
            # 沿 β 方向（固定 θ）
            for theta in design.THETAS:
                sub = [r for r in sel if abs(as_float(r.get("theta"), -1) - theta) < 1e-9]
                rec = _fit_boundary(sub, "dose", lam, path, "beta", fixed=theta)
                if rec:
                    out.append(rec)
            # 沿 θ 方向（固定 β）
            for dose in design.BETAS_B:
                sub = [r for r in sel if abs(as_float(r.get("dose"), -1) - dose) < 1e-9]
                rec = _fit_boundary(sub, "theta", lam, path, "theta", fixed=dose)
                if rec:
                    out.append(rec)
    return out


def _fit_boundary(sub: list[dict], axis: str, lam: float, path: str,
                  name: str, fixed: float) -> dict | None:
    if not sub:
        return None
    xs = [as_float(r.get(axis)) for r in sub]
    ys = [1.0 if r.get("bf_any") else 0.0 for r in sub]
    if any(v is None for v in xs):
        keep = [(a, b) for a, b in zip(xs, ys) if a is not None]
        xs = [a for a, _ in keep]
        ys = [b for _, b in keep]
    if len(ys) < 4:
        return None
    if len(set(ys)) < 2:
        rate = float(np.mean(ys)) if ys else float("nan")
        return {"lam_trust": lam, "path": path, "axis": name, "fixed": fixed,
                "n": len(ys), "bf_rate": rate, "threshold": None,
                "th_lo": None, "th_hi": None, "identified": False,
                "verdict": "无反噬或全反噬（无过渡带，无法定位阈值）"}
    f = S.logit_threshold(xs, ys, n_boot=300)
    return {"lam_trust": lam, "path": path, "axis": name, "fixed": fixed,
            "n": len(ys), "bf_rate": float(np.mean(ys)),
            "slope": f["b"], "p_slope": f["p_slope"],
            "threshold": f["threshold"], "th_lo": f["th_lo"], "th_hi": f["th_hi"],
            "identified": f["identified"], "verdict": f["verdict"]}


# ---------------------------------------------------------------- 判定


def _h2_slope(rows: list[dict]) -> dict:
    """∂I/∂θ：抗越强（θ 越小）效果越差 ⇒ 斜率为正。"""
    out = {}
    for path in ("direct", "cross"):
        sel = [r for r in rows if r.get("path") == path
               and abs(as_float(r.get("lam_trust"), -1) - 0.75) < 1e-9]
        if not sel:
            continue
        xs = [as_float(r["theta"]) for r in sel]
        ys = [as_float(r["I_final"]) for r in sel]
        fit = _slope(xs, ys)
        lo, hi = _boot_slope(xs, ys)
        by_theta = group_by(sel, ("theta",))
        jt = S.jt_trend([[as_float(r["I_final"]) for r in by_theta[t]]
                         for t in sorted(by_theta)])
        out[path] = {"slope": fit["slope"], "se": fit["se"], "p": fit["p"],
                     "lo": lo, "hi": hi, "jt_z": jt["z"], "jt_p": jt["p"],
                     "n": fit["n"]}
    return out


def _h2_interaction(b1: list[dict]) -> dict:
    """两条路径对 θ 的敏感度差（Δslope = slope_direct − slope_cross）。

    预期：direct 明显受 θ 影响（抗拒是它的主要障碍），cross 几乎不受影响。
    """
    out = {}
    for dose in design.BETAS_B:
        sel = [r for r in b1 if abs(as_float(r["lam_trust"]) - 0.75) < 1e-9
               and abs(as_float(r["dose"]) - dose) < 1e-9]
        get = {(r["path"], as_float(r["theta"])): r["I_mean"] for r in sel}
        ths = sorted({as_float(r["theta"]) for r in sel})
        if not ths:
            continue
        s_d = _slope(ths, [get.get(("direct", t), np.nan) for t in ths])
        s_c = _slope(ths, [get.get(("cross", t), np.nan) for t in ths])
        out[f"{dose:g}"] = {"slope_direct": s_d["slope"], "slope_cross": s_c["slope"],
                            "interaction": (s_d["slope"] - s_c["slope"]
                                            if math.isfinite(s_d["slope"])
                                            and math.isfinite(s_c["slope"]) else float("nan"))}
    return out


def _reactance_off(rows: list[dict]) -> list[dict]:
    """B5 表：关掉抗拒后，I 在 θ 上应当是一条平线。"""
    sel = [r for r in rows if r.get("group") == "reactance_off"]
    out = []
    for theta, rs in sorted(group_by(sel, ("theta",)).items(), key=lambda kv: str(kv[0])):
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        out.append({"path": rs[0].get("path"), "theta": theta,
                    "n": len(rs), "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
                    "E_mean": mean_ci([as_float(r["E_final"]) for r in rs])["mean"],
                    "bf_rate": rate_with_ci([r.get("bf_any") for r in rs])["p"]})
    return out


def _h2_off(rows: list[dict]) -> dict:
    """关掉抗拒后 θ 的斜率应≈0（这是 H2 的机制必要条件）。"""
    sel = [r for r in rows if r.get("group") == "reactance_off"]
    if not sel:
        return {"verdict": "无数据"}
    xs = [as_float(r["theta"]) for r in sel]
    ys = [as_float(r["I_final"]) for r in sel]
    fit = _slope(xs, ys)
    spread = float(np.nanmax(ys) - np.nanmin(ys)) if ys else float("nan")
    return {"slope": fit["slope"], "p": fit["p"], "spread": spread,
            "n": fit["n"],
            "verdict": ("θ 的效应由抗拒机制承载" if (math.isfinite(fit["p"])
                                                  and fit["p"] > 0.05)
                        else "关抗拒后 θ 仍有作用（机制归因存疑）")}


def _h6(rows: list[dict], boundaries: list[dict]) -> dict:
    ident = [b for b in boundaries if b.get("identified")]
    return {"n_boundaries_tested": len(boundaries),
            "n_identified": len(ident),
            "identified": ident[:12],
            "verdict": ("存在可识别的反噬边界" if ident
                        else "未发现稳定临界阈值（应报告连续变化）"),
            "rule": "logit 斜率显著 且 阈值 95% CI 宽度 < 0.5×扫描范围 且 落在扫描范围内"}
