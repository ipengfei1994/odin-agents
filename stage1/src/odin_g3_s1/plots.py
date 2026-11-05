# -*- coding: utf-8 -*-
"""图表输出（stage1 的图 A1–D3）。

约定（与 stage0 一致）
--------------------
- 全部 Agg 后端，可在无显示环境跑；图内标签用英文，正文用中文解释。
- 任何一张图在数据缺失时**安静跳过**（返回 None），不让缺数据阻断整条流水线。
- 相图（heatmap）只画实测值；程序不生成任何"示意曲线"。
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .frames import as_float  # noqa: E402

matplotlib.rcParams["axes.unicode_minus"] = False
for _f in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"):
    matplotlib.rcParams["font.sans-serif"] = [_f] + list(matplotlib.rcParams["font.sans-serif"])
    break

C = {"direct": "#d95f02", "cross": "#1b9e77", "none": "#333333",
     "reverse": "#7570b3", "related_only": "#999999", "hub": "#7570b3",
     "equal_window": "#1b9e77", "equal_sensitive": "#2166ac",
     "equal_messages": "#b2182b"}


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


def _err(rows, key_mean, key_lo, key_hi):
    m = np.array([as_float(r[key_mean], np.nan) for r in rows], dtype=float)
    lo = np.array([as_float(r[key_lo], np.nan) for r in rows], dtype=float)
    hi = np.array([as_float(r[key_hi], np.nan) for r in rows], dtype=float)
    return m, np.vstack([np.nan_to_num(m - lo), np.nan_to_num(hi - m)])


# ---------------------------------------------------------------- 实验 A


def fig_a1(t1: list[dict], path) -> str | None:
    """图 A1：剂量—反应（extreme 末态），直桥 vs 跨维，random/hub 两档。"""
    if not t1:
        return None
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 4.2))
    for ax, placement in zip(axes, ("random", "hub")):
        for mode in ("direct", "cross"):
            sel = [r for r in t1 if r.get("path") == mode
                   and r.get("placement") == placement
                   and r.get("budget") == "equal_window"]
            sel.sort(key=lambda r: as_float(r["dose"], 0))
            if not sel:
                continue
            x = [as_float(r["dose"]) for r in sel]
            m, e = _err(sel, "E_mean", "E_lo", "E_hi")
            ax.errorbar(x, m, yerr=e, marker="o", capsize=3,
                        color=C[mode], label=mode)
        base = [r for r in t1 if r.get("path") == "none"]
        if base:
            ax.axhline(as_float(base[0]["E_mean"]), color=C["none"], linestyle=":",
                       linewidth=1.2, label="no governance")
        ax.set_title(f"extreme share vs dose ({placement})")
        ax.set_xlabel("beta_gov (designed)")
        ax.set_ylabel("extreme (final, ordinary nodes)")
        ax.set_ylim(0, 1)
        ax.legend(fontsize=8)
    return _save(fig, path)


def fig_a2(t2: list[dict], path) -> str | None:
    """图 A2：配对效应森林图（三种预算账本，ΔI>0 = cross 更优）。"""
    if not t2:
        return None
    budgets = [b for b in ("equal_window", "equal_sensitive", "equal_messages")
               if any(r.get("budget") == b for r in t2)]
    fig, ax = plt.subplots(figsize=(7.4, 4.4))
    width = 0.26
    for i, budget in enumerate(budgets):
        sel = [r for r in t2 if r.get("budget") == budget
               and r.get("placement") == "random"]
        sel.sort(key=lambda r: as_float(r["dose"], 0))
        x = np.arange(len(sel)) + (i - (len(budgets) - 1) / 2) * width
        m, e = _err(sel, "dI", "dI_lo", "dI_hi")
        ax.bar(x, m, width=width, yerr=e, capsize=3,
               color=C[budget], alpha=0.85, label=budget)
    doses = sorted({as_float(r["dose"]) for r in t2
                    if r.get("placement") == "random"})
    ax.set_xticks(np.arange(len(doses)), [f"{d:g}" for d in doses])
    ax.axhline(0.0, color="k", linewidth=1)
    ax.set_xlabel("designed dose beta_gov")
    ax.set_ylabel("paired ΔI = I_cross − I_direct")
    ax.set_title("cross vs direct under three budget ledgers (>0 = cross better)")
    ax.legend(fontsize=8)
    return _save(fig, path)


def fig_a3(series: list[dict], path) -> str | None:
    """图 A3：E(t) 轨迹（均值 + 10–90 分位带）。"""
    if not series:
        return None
    order = ["A-none-b000-t00-ba-eqW",
             "A-direct-b200-t60-random-eqW",
             "A-cross-b200-t60-random-eqW"]
    ids = [c for c in order if any(r["cell_id"] == c for r in series)]
    if not ids:
        ids = sorted({r["cell_id"] for r in series})[:3]
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    for cid in ids:
        sub = [r for r in series if r["cell_id"] == cid]
        ts = sorted({int(r["t"]) for r in sub})
        m, lo, hi = [], [], []
        for t in ts:
            vals = [as_float(r["E"]) for r in sub if int(r["t"]) == t]
            vals = [v for v in vals if v is not None]
            m.append(float(np.mean(vals)))
            lo.append(float(np.quantile(vals, 0.1)))
            hi.append(float(np.quantile(vals, 0.9)))
        mode = cid.split("-")[1]
        ax.plot(ts, m, color=C.get(mode), label=cid)
        ax.fill_between(ts, lo, hi, color=C.get(mode), alpha=0.13)
    ax.set_xlabel("step")
    ax.set_ylabel("extreme share E(t) (ordinary nodes)")
    ax.set_title("trajectories: direct vs cross (mean, 10–90% band)")
    ax.legend(fontsize=7)
    return _save(fig, path)


def fig_a4(t3: list[dict], path) -> str | None:
    """图 A4：预算账本——投入（话术条数代理）与效果的关系。"""
    if not t3:
        return None
    fig, ax = plt.subplots(figsize=(6.4, 4.4))
    for budget in ("equal_window", "equal_sensitive", "equal_messages"):
        for mode in ("direct", "cross"):
            sel = [r for r in t3 if r.get("budget") == budget
                   and r.get("path") == mode and as_float(r.get("dose"), 0) >= 0.2]
            if not sel:
                continue
            ax.scatter([as_float(r["msg_count"]) for r in sel],
                       [as_float(r["I_mean"]) for r in sel],
                       marker="o" if mode == "cross" else "s",
                       color=C[budget], alpha=0.85,
                       label=f"{mode}/{budget}")
    ax.set_xlabel("message broadcasts (n_gov x steps)")
    ax.set_ylabel("improvement I (final)")
    ax.set_title("budget ledger: input vs effect (dose>=0.20)")
    ax.legend(fontsize=6, ncol=2)
    return _save(fig, path)


def fig_a5(t4: list[dict], path) -> str | None:
    """图 A5：预热步 τ 扫描（效果与反噬一起看）。"""
    if not t4:
        return None
    sel = sorted(t4, key=lambda r: as_float(r["tau"], 0))
    fig, ax = plt.subplots(figsize=(6.4, 4.2))
    m, e = _err(sel, "I_mean", "I_lo", "I_hi")
    ax.errorbar([as_float(r["tau"]) for r in sel], m, yerr=e,
                marker="o", capsize=3, color=C["cross"], label="I (cross)")
    ax.set_xlabel("preheat steps tau")
    ax.set_ylabel("improvement I")
    ax2 = ax.twinx()
    ax2.plot([as_float(r["tau"]) for r in sel],
             [as_float(r["bf_rate"]) for r in sel],
             marker="s", linestyle="--", color="#b2182b", label="backfire rate")
    ax2.set_ylabel("backfire rate")
    ax2.set_ylim(-0.03, 1.03)
    ax.set_title("preheat length: effect vs backfire")
    return _save(fig, path)


# ---------------------------------------------------------------- 实验 B


def fig_b1(b1: list[dict], path) -> str | None:
    """图 B1：I 随 θ 的曲线（两条路径各一栏，线=剂量）。"""
    if not b1:
        return None
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 4.2), sharey=True)
    for ax, mode in zip(axes, ("direct", "cross")):
        for dose in sorted({as_float(r["dose"]) for r in b1}):
            sel = [r for r in b1 if r.get("path") == mode
                   and abs(as_float(r["lam_trust"], -1) - 0.75) < 1e-9
                   and abs(as_float(r["dose"], -1) - dose) < 1e-9]
            sel.sort(key=lambda r: as_float(r["theta"]))
            if not sel:
                continue
            m, e = _err(sel, "I_mean", "I_lo", "I_hi")
            ax.errorbar([as_float(r["theta"]) for r in sel], m, yerr=e,
                        marker="o", capsize=2, alpha=0.85, label=f"β={dose:g}")
        ax.axhline(0.0, color="k", linewidth=1)
        ax.set_title(f"{mode}: improvement vs theta (lam_trust=0.75)")
        ax.set_xlabel("reactance threshold theta")
        ax.set_ylabel("improvement I")
        ax.legend(fontsize=7)
    return _save(fig, path)


def _heat(ax, rows, xkey, ykey, valkey, xs, ys, title, cmap="RdYlGn", vmin=None, vmax=None):
    mat = np.full((len(ys), len(xs)), np.nan)
    for r in rows:
        xv, yv = as_float(r.get(xkey)), as_float(r.get(ykey))
        v = as_float(r.get(valkey))
        if xv is None or yv is None or v is None:
            continue
        if xv in xs and yv in ys:
            mat[ys.index(yv), xs.index(xv)] = v
    if np.all(~np.isfinite(mat)):
        ax.set_axis_off()
        return None
    im = ax.imshow(mat, aspect="auto", cmap=cmap, vmin=vmin, vmax=vmax, origin="lower")
    ax.set_xticks(range(len(xs)), [f"{v:g}" for v in xs])
    ax.set_yticks(range(len(ys)), [f"{v:g}" for v in ys])
    ax.set_xlabel(xkey)
    ax.set_ylabel(ykey)
    ax.set_title(title)
    for i in range(len(ys)):
        for j in range(len(xs)):
            if np.isfinite(mat[i, j]):
                ax.text(j, i, f"{mat[i, j]:.2f}", ha="center", va="center", fontsize=6)
    return im


def fig_b2(b2: list[dict], path) -> str | None:
    """图 B2：改善量相图（direct / cross / 差值）。"""
    if not b2:
        return None
    xs = sorted({as_float(r["dose"]) for r in b2})
    ys = sorted({as_float(r["theta"]) for r in b2})
    fig, axes = plt.subplots(1, 3, figsize=(14.4, 4.4))
    ims = [
        _heat(axes[0], b2, "dose", "theta", "I_direct", xs, ys, "I: direct", "RdYlGn"),
        _heat(axes[1], b2, "dose", "theta", "I_cross", xs, ys, "I: cross", "RdYlGn"),
        _heat(axes[2], b2, "dose", "theta", "dI", xs, ys, "cross − direct", "RdBu"),
    ]
    for ax, im in zip(axes, ims):
        if im is not None:
            fig.colorbar(im, ax=ax, shrink=0.82)
    return _save(fig, path)


def fig_b3(b3: list[dict], path) -> str | None:
    """图 B3：反噬相图（0.5 等值线即"边界"，若可见）。"""
    if not b3:
        return None
    xs = sorted({as_float(r["dose"]) for r in b3})
    ys = sorted({as_float(r["theta"]) for r in b3})
    fig, axes = plt.subplots(1, 2, figsize=(10.8, 4.4))
    for ax, mode in zip(axes, ("direct", "cross")):
        sub = [r for r in b3 if r.get("path") == mode]
        im = _heat(ax, sub, "dose", "theta", "bf_rate", xs, ys,
                   f"P(backfire): {mode}", "RdYlGn_r", vmin=0.0, vmax=1.0)
        if im is not None:
            fig.colorbar(im, ax=ax, shrink=0.82)
            mat = np.full((len(ys), len(xs)), np.nan)
            for r in sub:
                xv, yv = as_float(r["dose"]), as_float(r["theta"])
                v = as_float(r["bf_rate"])
                if xv in xs and yv in ys and v is not None:
                    mat[ys.index(yv), xs.index(xv)] = v
            if np.isfinite(mat).sum() >= 4 and np.nanmin(mat) < 0.5 < np.nanmax(mat):
                try:
                    ax.contour(mat, levels=[0.5], colors="k", linewidths=1.2,
                               extent=(-0.5, len(xs) - 0.5, -0.5, len(ys) - 0.5))
                except Exception:
                    pass
    return _save(fig, path)


# ---------------------------------------------------------------- 实验 C


def fig_c1(c1: list[dict], path) -> str | None:
    """图 C1：消融各组改善量（β=0.20, random）。"""
    sel = [r for r in c1 if abs(as_float(r.get("dose"), -1) - 0.20) < 1e-9
           and r.get("placement") == "random"]
    if not sel:
        return None
    sel.sort(key=lambda r: str(r["group"]))
    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    m, e = _err(sel, "I_mean", "I_lo", "I_hi")
    ax.bar(range(len(sel)), m, yerr=e, capsize=3,
           color=[C.get("cross") if r["group"] in ("B", "C", "D", "E", "F", "G", "I", "K")
                  else C["direct"] for r in sel], alpha=0.85)
    ax.set_xticks(range(len(sel)), [str(r["group"]) for r in sel])
    ax.axhline(0.0, color="k", linewidth=1)
    ax.set_xlabel("ablation group")
    ax.set_ylabel("improvement I (vs no governance)")
    ax.set_title("mechanism ablation (beta=0.20, random)")
    return _save(fig, path)


def fig_c2(c1: list[dict], path) -> str | None:
    """图 C2：机制中介量（M1 闸门开放 / M2 预降 / M3 抗拒暴露）。"""
    sel = [r for r in c1 if abs(as_float(r.get("dose"), -1) - 0.20) < 1e-9
           and r.get("placement") == "random"]
    if not sel:
        return None
    sel.sort(key=lambda r: str(r["group"]))
    labels = [str(r["group"]) for r in sel]
    fig, axes = plt.subplots(1, 3, figsize=(12.6, 3.8))
    for ax, key, title in zip(
            axes,
            ("aligned_switch", "pre_reduction", "reactance_exposure"),
            ("M1 gate-open share at switch", "M2 pre-reduction of mean|x0|",
             "M3 reactance exposure")):
        vals = [as_float(r.get(key), 0.0) or 0.0 for r in sel]
        ax.bar(range(len(vals)), vals, color="#2166ac", alpha=0.8)
        ax.set_xticks(range(len(vals)), labels)
        ax.set_title(title, fontsize=9)
    return _save(fig, path)


def fig_c3(c3: list[dict], path) -> str | None:
    """图 C3：TE = NIE + CDE 分解。"""
    if not c3:
        return None
    keep = [r for r in c3 if r.get("quantity") in ("TE", "NIE_gate", "CDE")]
    if not keep:
        return None
    fig, ax = plt.subplots(figsize=(5.4, 4.2))
    m, e = _err(keep, "value", "lo", "hi")
    ax.bar([r["quantity"] for r in keep], m, yerr=e, capsize=4,
           color=["#333333", "#1b9e77", "#d95f02"])
    ax.axhline(0.0, color="k", linewidth=1)
    ax.set_ylabel("effect (improvement units)")
    ax.set_title("decomposition: TE = NIE(gate) + CDE")
    return _save(fig, path)


def fig_c4(c4: list[dict], path) -> str | None:
    """图 C4：2×2 交互（闸门 × 耦合）与 DiD。"""
    if not c4:
        return None
    want = ("gate_effect_k08", "gate_effect_k00",
            "coupling_effect_gate_on", "coupling_effect_gate_off")
    sel = [r for r in c4 if r.get("quantity") in want]
    if not sel:
        return None
    order = {k: i for i, k in enumerate(want)}
    sel.sort(key=lambda r: order.get(r["quantity"], 9))
    fig, ax = plt.subplots(figsize=(7.2, 4.2))
    m, e = _err(sel, "value", "lo", "hi")
    ax.bar(range(len(sel)), m, yerr=e, capsize=3, color="#7570b3", alpha=0.85)
    ax.set_xticks(range(len(sel)), [r["quantity"] for r in sel],
                  rotation=18, ha="right", fontsize=8)
    ax.axhline(0.0, color="k", linewidth=1)
    ax.set_ylabel("effect size")
    ax.set_title("2x2 interaction: gate x coupling")
    return _save(fig, path)


# ---------------------------------------------------------------- 实验 D


def fig_d1(d2: list[dict], path) -> str | None:
    """图 D1：ΔI 在 ρ × κ 网格上的热力图。"""
    if not d2:
        return None
    xs = sorted({as_float(r["rho"]) for r in d2})
    ys = sorted({as_float(r["kappa"]) for r in d2})
    fig, ax = plt.subplots(figsize=(5.8, 4.6))
    im = _heat(ax, d2, "rho", "kappa", "dI", xs, ys,
               "ΔI = I_cross − I_direct (ρ=ρ_init=ρ_couple)", "RdYlGn")
    if im is None:
        return None
    fig.colorbar(im, ax=ax, shrink=0.85)
    return _save(fig, path)


def fig_d2(d2: list[dict], path) -> str | None:
    """图 D2：κ 切片（每条线一个 ρ）。"""
    if not d2:
        return None
    fig, ax = plt.subplots(figsize=(6.6, 4.4))
    for rho in sorted({as_float(r["rho"]) for r in d2}):
        sel = [r for r in d2 if abs(as_float(r["rho"]) - rho) < 1e-9]
        sel.sort(key=lambda r: as_float(r["kappa"]))
        m, e = _err(sel, "dI", "lo", "hi")
        ax.errorbar([as_float(r["kappa"]) for r in sel], m, yerr=e,
                    marker="o", capsize=2, alpha=0.85, label=f"ρ={rho:g}")
    ax.axhline(0.0, color="k", linewidth=1)
    ax.set_xlabel("coupling strength kappa")
    ax.set_ylabel("ΔI (cross − direct)")
    ax.set_title("advantage vs coupling, by issue correlation")
    ax.legend(fontsize=7, ncol=2)
    return _save(fig, path)


def fig_d3(d4: list[dict], path) -> str | None:
    """图 D3：ρ 分解（初值相关 vs 耦合系数）。"""
    sel = [r for r in d4 if r.get("path") == "cross" and as_float(r.get("dI")) is not None]
    if not sel:
        return None
    fig, axes = plt.subplots(1, 2, figsize=(10.4, 4.0), sharey=True)
    for ax, key, title in zip(axes, ("rho_init", "rho_couple"),
                              ("by initial correlation rho_init",
                               "by coupling coefficient rho_couple")):
        for kap in sorted({as_float(r["kappa"]) for r in sel}):
            sub = [r for r in sel if abs(as_float(r["kappa"]) - kap) < 1e-9]
            sub.sort(key=lambda r: as_float(r[key]))
            if not sub:
                continue
            ax.errorbar([as_float(r[key]) for r in sub],
                        [as_float(r["dI"]) for r in sub],
                        yerr=[[as_float(r["dI"]) - as_float(r["dI_lo"], as_float(r["dI"]))
                               for r in sub],
                              [as_float(r["dI_hi"], as_float(r["dI"])) - as_float(r["dI"])
                               for r in sub]],
                        marker="o", capsize=2, alpha=0.85, label=f"κ={kap:g}")
        ax.axhline(0.0, color="k", linewidth=1)
        ax.set_xlabel(key)
        ax.set_title(title)
        ax.legend(fontsize=7)
    axes[0].set_ylabel("ΔI (cross − direct)")
    return _save(fig, path)
