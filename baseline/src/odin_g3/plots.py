# -*- coding: utf-8 -*-
"""图表输出（阶段 0 的图 1-5）。

全部使用 Agg 后端，可在无显示环境跑；中文字体缺失时自动回退英文标签。
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .analysis import by_config, mean_ci

matplotlib.rcParams["axes.unicode_minus"] = False
for _f in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"):
    matplotlib.rcParams["font.sans-serif"] = [_f] + list(matplotlib.rcParams["font.sans-serif"])
    break

C = {"direct": "#d95f02", "cross": "#1b9e77", "random": "#1b9e77", "hub": "#7570b3",
     "none": "#333333", "placebo": "#999999", "noadv": "#66a61e"}


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)
    return path


def fig_phase(summary: list[dict], baseline_mean: float, path, betas=(0.05, 0.10, 0.20)):
    """图 1：治理效果相图（2 模式 × 2 布点；上排 extreme，下排 backfire 率）。"""
    rows = [s for s in summary if s["mode"] in ("direct", "cross")]
    taus = sorted({s["tau"] for s in rows})
    fig, axes = plt.subplots(2, len(taus), figsize=(4.6 * len(taus), 7.0), squeeze=False)
    for j, tau in enumerate(taus):
        ax_e, ax_b = axes[0][j], axes[1][j]
        for placement in ("random", "hub"):
            for mode in ("direct", "cross"):
                sel = [s for s in rows if s["mode"] == mode and s["placement"] == placement
                       and s["tau"] == tau]
                if not sel:
                    continue
                sel.sort(key=lambda s: s["beta_gov"])
                x = [s["beta_gov"] for s in sel]
                y = [s["extreme_mean"] for s in sel]
                lo = [s["extreme_lo"] for s in sel]
                hi = [s["extreme_hi"] for s in sel]
                style = "-" if placement == "random" else "--"
                ax_e.errorbar(x, y, yerr=[np.array(y) - np.array(lo), np.array(hi) - np.array(y)],
                              marker="o", linestyle=style, capsize=3,
                              color=C[mode], alpha=1.0 if placement == "random" else 0.55,
                              label=f"{mode} / {placement}")
                ax_b.plot(x, [s["backfire_rate"] for s in sel], marker="s", linestyle=style,
                          color=C[mode], alpha=1.0 if placement == "random" else 0.55)
        ax_e.axhline(baseline_mean, color=C["none"], linestyle=":", linewidth=1.2,
                     label="no governance")
        ax_e.set_title(f"extreme (tau={tau})")
        ax_e.set_xlabel("beta_gov")
        ax_e.set_ylabel("extreme share (ordinary nodes)")
        ax_e.set_ylim(0, 1)
        ax_b.set_title(f"backfire rate (tau={tau})")
        ax_b.set_xlabel("beta_gov")
        ax_b.set_ylabel("P(backfire)")
        ax_b.set_ylim(-0.03, 1.03)
    axes[0][0].legend(fontsize=7, loc="lower left")
    return _save(fig, path)


def fig_forest(contrasts: list[dict], path, metric="extreme_final_ord"):
    """图 2：配对效应森林图（Δ 与 95% CI；0 线左侧=有改善）。"""
    rows = [c for c in contrasts if c["metric"] == metric]
    rows.sort(key=lambda c: c["diff"])
    fig, ax = plt.subplots(figsize=(7.2, 0.34 * len(rows) + 1.8))
    y = np.arange(len(rows))
    diff = np.array([c["diff"] for c in rows])
    lo = np.array([c["ci_lo"] for c in rows])
    hi = np.array([c["ci_hi"] for c in rows])
    ax.axvline(0.0, color="k", linewidth=1)
    ax.errorbar(diff, y, xerr=[diff - lo, hi - diff], fmt="o", capsize=3, color="#2166ac")
    ax.set_yticks(y, [c["label"] for c in rows], fontsize=8)
    ax.set_xlabel(f"paired difference ({metric}, treat - control)")
    ax.set_title("effect with 95% CI (same-seed pairing)")
    return _save(fig, path)


def fig_seed_spread(rows, paths_by_config, path):
    """图 3：种子间分布（说明均值之外的不确定性）。"""
    groups = by_config(rows)
    ids = [c for c in paths_by_config if c in groups]
    fig, ax = plt.subplots(figsize=(max(7, 0.6 * len(ids)), 4.4))
    data = [[r["extreme_final_ord"] for r in groups[c]] for c in ids]
    bp = ax.boxplot(data, widths=0.5, showfliers=False, patch_artist=True)
    for patch in bp["boxes"]:
        patch.set_facecolor("#dbe9f6")
    for i, vals in enumerate(data):
        x = np.full(len(vals), i + 1) + np.linspace(-0.11, 0.11, len(vals))
        ax.scatter(x, vals, s=9, color="#2166ac", alpha=0.6, zorder=3)
    ax.set_xticks(range(1, len(ids) + 1), ids, rotation=38, ha="right", fontsize=7)
    ax.set_ylabel("extreme (final, ordinary nodes)")
    ax.set_title(f"seed-to-seed spread, {len(data[0])} seeds per config")
    return _save(fig, path)


def fig_alert(series_long, path, tau_alert=0.55, tau_event=0.80):
    """图 4：渐进极化场景下的 J(t) 与预警/事件阈值。

    series_long: list of dicts (config_id, seed, t, joint, extreme)
    """
    import collections
    buckets = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in series_long:
        buckets[r["config_id"]][int(r["t"])].append(float(r["joint"]))
    order = [c for c in ("none_ba_b000_t00", "direct_random_b200_t60",
                         "cross_random_b200_t60") if c in buckets] or list(buckets)
    fig, ax = plt.subplots(figsize=(7.0, 4.2))
    for cid in order:
        ts = sorted(buckets[cid])
        m = np.array([np.mean(buckets[cid][t]) for t in ts])
        lo = np.array([np.percentile(buckets[cid][t], 10) for t in ts])
        hi = np.array([np.percentile(buckets[cid][t], 90) for t in ts])
        ax.plot(ts, m, label=cid, color=C.get(cid.split("_")[0], None))
        ax.fill_between(ts, lo, hi, alpha=0.13,
                        color=C.get(cid.split("_")[0], None))
    ax.axhline(tau_alert, color="#d95f02", linestyle="--", linewidth=1,
               label=f"alert threshold {tau_alert}")
    ax.axhline(tau_event, color="#b2182b", linestyle=":", linewidth=1,
               label=f"event threshold {tau_event}")
    ax.set_xlabel("step")
    ax.set_ylabel("joint extreme share J(t)")
    ax.set_title("progressive polarization: joint index and warning thresholds")
    ax.legend(fontsize=7)
    return _save(fig, path)


def fig_sensitivity(sens_rows, path):
    """图 5：未标定参数敏感性（w_gov × lam_trust）→ cross 相对 direct 的差值。"""
    import collections
    grid = collections.defaultdict(lambda: collections.defaultdict(list))
    wg = sorted({r["w_gov"] for r in sens_rows})
    lt = sorted({r["lam_trust"] for r in sens_rows})
    for r in sens_rows:                      # 逐种子累积，取均值（不能只留最后一行）
        grid[(r["lam_trust"], r["w_gov"])][r["mode"]].append(r["delta_extreme"])
    mat = np.full((len(lt), len(wg)), np.nan)
    for i, a in enumerate(lt):
        for j, b in enumerate(wg):
            d = grid.get((a, b), {})
            if "cross" in d and "direct" in d:
                mat[i, j] = (float(np.mean(d["cross"])) - float(np.mean(d["direct"])))
    fig, ax = plt.subplots(figsize=(5.6, 4.2))
    lim = float(np.nanmax(np.abs(mat))) if np.isfinite(mat).any() else 1.0
    im = ax.imshow(mat, cmap="RdYlGn_r", vmin=-lim, vmax=lim)
    ax.set_xticks(range(len(wg)), [f"{v:g}" for v in wg])
    ax.set_yticks(range(len(lt)), [f"{v:g}" for v in lt])
    ax.set_xlabel("w_gov")
    ax.set_ylabel("lam_trust")
    for i in range(len(lt)):
        for j in range(len(wg)):
            if not np.isnan(mat[i, j]):
                ax.text(j, i, f"{mat[i, j]:+.3f}", ha="center", va="center", fontsize=8)
    ax.set_title("cross - direct (negative = cross better)")
    fig.colorbar(im, ax=ax, shrink=0.85)
    return _save(fig, path)
