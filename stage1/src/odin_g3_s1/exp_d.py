# -*- coding: utf-8 -*-
"""实验 D 分析：ρ × κ 的跨维优势边界（H3）。

两个必须分开的问题
------------------
1. **耦合强度 κ**：跨维优势是否必须依赖"一维带动另一维"？
   κ=0 时，预热仍能把关联维拉回中心、闸门仍会打开，但敏感维拿不到任何预降，
   且这段时间里恶意源还在推它 → 若 ΔI(κ=0) ≈ 0，则"桥"必须有两根支柱。
2. **议题相关性 ρ**：baseline 把 ρ 同时用在"初值相关"与"耦合系数"上，
   两者含义完全不同。本阶段把 ρ 拆成 `rho_init` 与 `rho_couple`：
     rho_couple 只决定"关联维的位移能否带动敏感维"（转移通道）
     rho_init   只决定"两维初值有多像"（决定了 direct 是否偶然开闸、预热能转移多少）
   因此 D1（ρ 合一）回答"现象层面"，D2（拆开）回答"机制层面"。

预注册的方向性预测（可证伪，见 S1-03 §5.4）
--------------------------------------------
P1  ΔI(κ) 在 [0, 0.8] 上递增（耦合提供预降与转移）
P2  ΔI(κ=0) 显著小于 ΔI(κ=0.8)，但**未必**为 0（闸门不需要耦合）
P3  ΔI 随 rho_couple 增大而增大，随 rho_init 增大而增大
P4  若三者皆平（等价于 0）⇒ H3 否证：优势与 ρ、κ 无关
"""
from __future__ import annotations

import math

import numpy as np

from . import design
from . import stats as S
from .frames import as_float, group_by, index, pairs, rate_with_ci
from .stats import mean_ci

__all__ = ["analyze"]

MARGIN_FLAT = 0.05      # |ΔI| < 0.05 视为"实际可忽略"（预注册等价边界）


def _d1_id(path: str, rho: float, kap: float) -> str:
    return f"D1-{path}-r{rho:.1f}-k{kap:.1f}"


def _d2_id(path: str, ri: float, rc: float, kap: float) -> str:
    return f"D2-{path}-ri{ri:.1f}-rc{rc:.1f}-k{kap:.1f}"


def _dI(idx: dict, t_id: str, c_id: str) -> dict:
    seeds_ok, t, c = pairs(idx, t_id, c_id, "I_final")
    eff = S.paired_effect(t, c)
    return {"n": eff["n"], "dI": eff["diff"], "lo": eff["lo"], "hi": eff["hi"],
            "dz": eff["dz"], "win": eff["win_rate"], "p_t": eff["p_t"]}


def _slope(x, y) -> dict:
    x = np.asarray([np.nan if v is None else v for v in x], dtype=float)
    y = np.asarray([np.nan if v is None else v for v in y], dtype=float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if x.size < 3 or float(np.ptp(x)) == 0:
        return {"slope": float("nan"), "p": float("nan"), "n": int(x.size)}
    xm = x - x.mean()
    sxx = float((xm ** 2).sum())
    b = float((xm * (y - y.mean())).sum() / sxx)
    resid = y - (y.mean() + b * xm)
    s2 = float((resid ** 2).sum() / (x.size - 2))
    se = math.sqrt(s2 / sxx) if s2 > 0 else float("nan")
    return {"slope": b, "se": se,
            "p": S.t_sf2(b / se, x.size - 2) if se and math.isfinite(se) else float("nan"),
            "n": int(x.size)}


def analyze(rows: list[dict]) -> dict:
    idx = index(rows)
    tables: dict[str, list[dict]] = {}
    decisions: dict[str, dict] = {}

    # ---------------------------------------------------------- D1 主网格
    d1 = []
    for key, rs in sorted(group_by(rows, ("group", "rho_init", "rho_couple",
                                          "kappa", "path")).items(),
                          key=lambda kv: str(kv[0])):
        group, ri, rc, kap, path = key
        if group != "D1":
            continue
        E = mean_ci([as_float(r["E_final"]) for r in rs])
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        d1.append({"path": path, "rho": ri, "kappa": kap, "n": len(rs),
                   "E_mean": E["mean"], "E_lo": E["lo"], "E_hi": E["hi"],
                   "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
                   "bf_rate": rate_with_ci([r.get("bf_any") for r in rs])["p"],
                   "aligned_switch": mean_ci([as_float(r.get("aligned_switch"))
                                              for r in rs])["mean"],
                   "pre_reduction": mean_ci([as_float(r.get("pre_reduction"))
                                             for r in rs])["mean"]})
    tables["d1_grid"] = d1

    # ---------------------------------------------------------- D2 优势面
    d2 = []
    for rho in design.RHOS:
        for kap in design.KAPPAS:
            t_id, c_id = _d1_id("cross", rho, kap), _d1_id("direct", rho, kap)
            if t_id not in idx or c_id not in idx:
                continue
            r = _dI(idx, t_id, c_id)
            d2.append({"rho": rho, "kappa": kap, **r})
    tables["d2_advantage"] = d2

    # ---------------------------------------------------------- D3 κ 切片
    d3 = []
    for rho in design.RHOS:
        sel = [r for r in d2 if abs(as_float(r["rho"]) - rho) < 1e-9]
        if len(sel) < 3:
            continue
        fit = _slope([r["kappa"] for r in sel], [r["dI"] for r in sel])
        d3.append({"rho": rho, "slope_over_kappa": fit["slope"], "p": fit["p"],
                   "dI_at_kappa0": next((r["dI"] for r in sel
                                         if abs(as_float(r["kappa"])) < 1e-9), None),
                   "dI_at_kappa08": next((r["dI"] for r in sel
                                          if abs(as_float(r["kappa"]) - 0.8) < 1e-9), None),
                   "n_points": len(sel)})
    tables["d3_kappa_slices"] = d3

    # ---------------------------------------------------------- D4 分解（D2 组）
    d4 = []
    for key, rs in sorted(group_by(rows, ("group", "rho_init", "rho_couple",
                                          "kappa", "path")).items(),
                          key=lambda kv: str(kv[0])):
        group, ri, rc, kap, path = key
        if group != "D2":
            continue
        I = mean_ci([as_float(r["I_final"]) for r in rs])
        rec = {"path": path, "rho_init": ri, "rho_couple": rc, "kappa": kap,
               "n": len(rs), "I_mean": I["mean"], "I_lo": I["lo"], "I_hi": I["hi"],
               "E_mean": mean_ci([as_float(r["E_final"]) for r in rs])["mean"]}
        if path == "cross":
            ctrl = _d2_id("direct", ri, 0.6, kap)   # direct 不受 rho_couple 影响
            if ctrl in idx:
                r = _dI(idx, _d2_id("cross", ri, rc, kap), ctrl)
                rec.update({"dI": r["dI"], "dI_lo": r["lo"], "dI_hi": r["hi"]})
        d4.append(rec)
    tables["d4_decomposition"] = d4

    # ---------------------------------------------------------- 判定
    decisions["H3_kappa"] = _h3_kappa(d2, d3)
    decisions["H3_rho"] = _h3_rho(d2)
    decisions["H3_interaction"] = _h3_interaction(d2)
    decisions["H3_decomposition"] = _h3_decomp(d4)
    return {"tables": tables, "decisions": decisions}


# ---------------------------------------------------------------- 判定细则


def _h3_kappa(d2: list[dict], d3: list[dict]) -> dict:
    if not d2:
        return {"verdict": "无数据"}
    k0 = [r for r in d2 if abs(as_float(r["kappa"])) < 1e-9]
    k8 = [r for r in d2 if abs(as_float(r["kappa"]) - 0.8) < 1e-9]
    slopes = [r["slope_over_kappa"] for r in d3 if r["slope_over_kappa"] is not None]
    positive = sum(1 for s in slopes if s > 0)
    k0_mean = float(np.mean([r["dI"] for r in k0])) if k0 else float("nan")
    k8_mean = float(np.mean([r["dI"] for r in k8])) if k8 else float("nan")
    flat_at_zero = bool(np.isfinite(k0_mean) and abs(k0_mean) < MARGIN_FLAT)
    return {"dI_kappa0_mean": k0_mean, "dI_kappa08_mean": k8_mean,
            "n_rho_with_positive_slope": positive, "n_rho": len(slopes),
            "flat_at_kappa0": flat_at_zero,
            "verdict": _kappa_verdict(k0_mean, k8_mean, positive, len(slopes))}


def _kappa_verdict(k0, k8, n_pos, n_tot) -> str:
    if not (np.isfinite(k0) and np.isfinite(k8)):
        return "不判定"
    if abs(k8 - k0) < MARGIN_FLAT:
        return "H3 否证：优势与耦合强度无关"
    if k0 < MARGIN_FLAT and k8 > MARGIN_FLAT:
        return "H3 成立：优势依赖耦合（κ=0 时消失）"
    if n_pos >= max(1, n_tot - 1):
        return "H3 成立（弱形式）：优势随耦合增强而增大，但 κ=0 时仍有残留"
    return "H3 部分成立：依赖关系非单调（需按 ρ 分层解释）"


def _h3_rho(d2: list[dict]) -> dict:
    if not d2:
        return {"verdict": "无数据"}
    by_rho = group_by(d2, ("rho",))
    rhos = sorted(by_rho)
    means = [float(np.mean([r["dI"] for r in by_rho[x]])) for x in rhos]
    spread = float(max(means) - min(means))
    fit = _slope([r["rho"] for r in d2], [r["dI"] for r in d2])
    return {"rho": rhos, "mean_dI": means, "spread": spread,
            "slope_over_rho": fit["slope"], "p_slope": fit["p"], "n": fit["n"],
            "verdict": ("优势随议题相关性变化（非平）" if spread >= MARGIN_FLAT
                        else "优势与议题相关性无关")}


def _h3_interaction(d2: list[dict]) -> dict:
    """总括检验：ΔI 在整个 (ρ,κ) 网格上是否"有变化"（H3 的最弱形式）。"""
    if not d2:
        return {"verdict": "无数据"}
    vals = [r["dI"] for r in d2 if r["dI"] is not None]
    if len(vals) < 4:
        return {"verdict": "无数据"}
    spread = float(max(vals) - min(vals))
    return {"min": float(min(vals)), "max": float(max(vals)), "spread": spread,
            "verdict": ("H3 成立（优势依赖 ρ 与/或 κ）" if spread >= 2 * MARGIN_FLAT
                        else "H3 否证（优势在整个网格上近似恒定）")}


def _h3_decomp(d4: list[dict]) -> dict:
    """把 ρ 拆开后，看"初值相关"与"耦合系数"各自的作用。"""
    sel = [r for r in d4 if r.get("path") == "cross" and "dI" in r]
    if not sel:
        return {"verdict": "无数据"}
    out = {"by_rho_init": {}, "by_rho_couple": {}}
    for ri in sorted({as_float(r["rho_init"]) for r in sel}):
        sub = [r["dI"] for r in sel if abs(as_float(r["rho_init"]) - ri) < 1e-9]
        out["by_rho_init"][f"{ri:g}"] = float(np.mean(sub)) if sub else None
    for rc in sorted({as_float(r["rho_couple"]) for r in sel}):
        sub = [r["dI"] for r in sel if abs(as_float(r["rho_couple"]) - rc) < 1e-9]
        out["by_rho_couple"][f"{rc:g}"] = float(np.mean(sub)) if sub else None
    v_init = [v for v in out["by_rho_init"].values() if v is not None]
    v_coup = [v for v in out["by_rho_couple"].values() if v is not None]
    out["spread_rho_init"] = (max(v_init) - min(v_init)) if v_init else None
    out["spread_rho_couple"] = (max(v_coup) - min(v_coup)) if v_coup else None
    a = out["spread_rho_init"] or 0.0
    b = out["spread_rho_couple"] or 0.0
    out["verdict"] = ("耦合系数通道是主因" if b > a else "初值相关通道是主因")
    return out
