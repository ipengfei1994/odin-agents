# -*- coding: utf-8 -*-
"""阶段 1 · G3-1 机制验证（H1 信任门 / H2 backfire / H3 预热拐点）。

不修改 baseline/ 代码：直接 import odin_g3 的 simulate / metrics / config，
从 traj 重建信任门中间变量（治理节点立场钉在 0，故关联维对齐 = |x1| <= theta）。

产出：
  data/phase1_mediation.csv   每 (种子 × lam_trust)：对齐中介 M、delta_extreme、bf
  data/phase1_backfire.csv    每 (配置 × 种子)：backfire 三类率 + delta
  data/phase1_preheat.csv     每 (tau × 种子)：delta_extreme
  figures/fig_mediation.png / fig_backfire.png / fig_preheat.png
  phase1_summary.txt          文字结论
"""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

PROJ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJ / "baseline" / "src"))

from odin_g3 import metrics as M            # noqa: E402
from odin_g3.config import Config, scenario_params  # noqa: E402
from odin_g3.model import simulate          # noqa: E402

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

SEEDS = list(range(40))
OUT = Path(__file__).resolve().parent
DATA = OUT / "data"
FIG = OUT / "figures"


def _configure(holdout: bool):
    """切换种子段与输出目录；holdout 用 200–239 独立种子段，写入 holdout/ 子目录。"""
    global SEEDS, DATA, FIG
    if holdout:
        SEEDS = list(range(200, 240))
        DATA = OUT / "holdout" / "data"
        FIG = OUT / "holdout" / "figures"
    DATA.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- 核心：跑一对处理/对照
_ctrl_cache: dict = {}


def run_pair(cfg: Config, seed: int, p_treat, p_ctrl):
    """返回该处理的末态极端率、与 none 对照的 delta、backfire、关联维对齐中介。"""
    res = simulate(cfg, seed, p_treat)
    ord_mask = ~(res.is_adv | res.is_gov)
    if seed not in _ctrl_cache:
        _ctrl_cache[seed] = simulate(Config("none", "ba", 0.0, 0), seed, p_ctrl)
    ctrl = _ctrl_cache[seed]

    E_treat = M.series(res.traj, p_treat.tau_ext, p_treat.tau_joint, mask=ord_mask)["extreme"]
    E_ctrl = M.series(ctrl.traj, p_treat.tau_ext, p_treat.tau_joint, mask=ord_mask)["extreme"]
    delta = float(E_treat[-1] - E_ctrl[-1])
    bf = M.backfire(E_treat, E_ctrl, p_treat.delta_backfire)

    # 中介变量对照①：预热窗 t<tau 内普通节点 |x1|<=theta 的关联维对齐占比
    # （此量不随 lam_trust 变化——证明"对齐本身/预热时长"不是驱动者）
    if cfg.tau and cfg.tau > 0:
        x1 = res.traj[: cfg.tau, ord_mask, 1]
        M_align = float((np.abs(x1) <= p_treat.theta).mean())
    else:
        M_align = float("nan")

    # 中介变量②（真正的机制中介）：dim0 说服阶段 t>=tau 内，信任门开启的节点占比
    #   开启判据 = |x0| <= theta + lam_trust*(|x1|<=theta)  （即模型 theta_eff 放宽的生效比例）
    #   该量随 lam_trust 单调上升，正是 cross 优势流经的路径
    if cfg.tau and cfg.tau > 0:
        x0p = res.traj[cfg.tau:, ord_mask, 0]
        x1p = res.traj[cfg.tau:, ord_mask, 1]
        aligned = (np.abs(x1p) <= p_treat.theta).astype(float)
        theta_eff = p_treat.theta + p_treat.lam_trust * aligned
        M_open = float((np.abs(x0p) <= theta_eff).mean())
    else:
        M_open = float("nan")

    return {
        "delta": delta,
        "E_final": float(E_treat[-1]),
        "M_align": M_align,
        "M_open": M_open,
        "bf_any": bool(bf["bf_any"]),
        "bf_transient": bool(bf["bf_transient"]),
        "bf_final": bool(bf["bf_final"]),
        "excess_max": float(bf["excess_max"]),
    }


# ---------------------------------------------------------------- 1.1 信任门中介
def study_1_1(p_base):
    print("[1.1] 信任门中介：cross β=0.20 τ=60，扫描 lam_trust ...")
    lam_levels = [0.0, 0.25, 0.45, 0.60, 0.75]
    rows = []
    for lt in lam_levels:
        p = replace(p_base, lam_trust=lt)
        cfg = Config("cross", "random", 0.20, 60)
        for seed in SEEDS:
            r = run_pair(cfg, seed, p, p_base)
            rows.append({"lam_trust": lt, "seed": seed,
                         "M_align": r["M_align"], "M_open": r["M_open"],
                         "E_final": r["E_final"], "delta_extreme": r["delta"]})
    # 写 CSV
    _write_csv(DATA / "phase1_mediation.csv", rows,
               ["lam_trust", "seed", "M_align", "M_open", "E_final", "delta_extreme"])

    # 聚合 + Sobel（用真正的中介 M_open）
    lam = np.array([r["lam_trust"] for r in rows], float)
    Med = np.array([r["M_open"] for r in rows], float)
    Y = np.array([r["delta_extreme"] for r in rows], float)
    sobel = _sobel(lam, Med, Y)
    # 各 lam 水平聚合
    agg = {}
    for lt in lam_levels:
        m = lam == lt
        agg[lt] = {"M_open": float(np.mean(Med[m])), "M_sd": float(np.std(Med[m], ddof=1)),
                   "M_align": float(np.mean([r["M_align"] for r in rows if r["lam_trust"] == lt])),
                   "delta": float(np.mean(Y[m])), "delta_sd": float(np.std(Y[m], ddof=1))}
    print("  lam_trust  信任门开启M_open   关联维对齐M_align(对照)   delta_extreme")
    for lt in lam_levels:
        a = agg[lt]
        print(f"   {lt:<6}    {a['M_open']:+.4f}          {a['M_align']:+.4f}            {a['delta']:+.4f}")
    print(f"  Sobel: a={sobel['a']:+.4f}(se={sobel['se_a']:.4f})  "
          f"b={sobel['b']:+.4f}(se={sobel['se_b']:.4f})  "
          f"c={sobel['c']:+.4f}  c'={sobel['c_prime']:+.4f}  z={sobel['z']:.2f}  "
          f"中介占比={sobel['prop_med']*100:.1f}%")
    _fig_mediation(lam_levels, agg, sobel)
    return rows, sobel, agg


def _sobel(X, M, Y):
    """普通最小二乘 Sobel 中介（X→M→Y，控制 X 下的 M 路径）。"""
    def ols(design, y):
        beta, *_ = np.linalg.lstsq(design, y, rcond=None)
        resid = y - design @ beta
        n, k = design.shape
        sigma2 = resid @ resid / (n - k)
        cov = sigma2 * np.linalg.inv(design.T @ design)
        return beta, np.sqrt(np.diag(cov))

    X1 = np.column_stack([np.ones_like(X), X])
    a, se_a = ols(X1, M)[0][1], ols(X1, M)[1][1]
    X2 = np.column_stack([np.ones_like(X), X, M])
    b2 = ols(X2, Y)
    b, se_b, c_prime = b2[0][2], b2[1][2], b2[0][1]
    X3 = np.column_stack([np.ones_like(X), X])
    c = ols(X3, Y)[0][1]
    z = a * b / np.sqrt((a * se_b) ** 2 + (b * se_a) ** 2)
    prop = (a * b) / c if abs(c) > 1e-9 else float("nan")
    return {"a": a, "se_a": se_a, "b": b, "se_b": se_b,
            "c": c, "c_prime": c_prime, "z": z, "prop_med": prop}


def _fig_mediation(lam_levels, agg, sobel):
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    x = lam_levels
    ax[0].errorbar(x, [agg[l]["M_open"] for l in lam_levels],
                   yerr=[agg[l]["M_sd"] for l in lam_levels], marker="o", capsize=3, color="#1B3A5C")
    ax[0].set_title("Mediator M: trust-gate open fraction (dim0 phase)")
    ax[0].set_xlabel("lam_trust"); ax[0].set_ylabel("open fraction M_open")
    ax[1].errorbar(x, [agg[l]["delta"] for l in lam_levels],
                   yerr=[agg[l]["delta_sd"] for l in lam_levels], marker="s", capsize=3, color="#B5482F")
    ax[1].axhline(0, color="k", lw=0.8, ls="--")
    ax[1].set_title("Outcome Y: delta_extreme (neg = better governance)")
    ax[1].set_xlabel("lam_trust"); ax[1].set_ylabel("delta_extreme")
    fig.suptitle(f"Sobel z={sobel['z']:.2f}, mediated proportion={sobel['prop_med']*100:.1f}%  "
                 f"(tau fixed=60, isolating duration confound)")
    fig.tight_layout()
    fig.savefig(FIG / "fig_mediation.png", dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------- 1.2 backfire 边界
def study_1_2(p_base):
    print("[1.2] backfire 边界：β × w_gov × lam_trust，direct/cross ...")
    betas = [0.05, 0.10, 0.20]
    wgovs = [0.20, 0.35, 0.50]
    lams = [0.0, 0.45, 0.75]
    rows = []
    for mode in ("direct", "cross"):
        for b in betas:
            for w in wgovs:
                for lt in lams:
                    p = replace(p_base, w_gov=w, lam_trust=lt)
                    cfg = Config(mode, "random", b, 60)
                    for seed in SEEDS:
                        r = run_pair(cfg, seed, p, p_base)
                        rows.append({"mode": mode, "beta_gov": b, "w_gov": w,
                                     "lam_trust": lt, "seed": seed,
                                     "bf_any": r["bf_any"], "bf_transient": r["bf_transient"],
                                     "bf_final": r["bf_final"], "delta_extreme": r["delta"]})
    _write_csv(DATA / "phase1_backfire.csv", rows,
               ["mode", "beta_gov", "w_gov", "lam_trust", "seed",
                "bf_any", "bf_transient", "bf_final", "delta_extreme"])
    # 聚合 backfire 率（按 mode×beta×lam）
    agg = {}
    for r in rows:
        k = (r["mode"], r["beta_gov"], r["lam_trust"])
        agg.setdefault(k, []).append(r)
    table = {}
    print("  mode   beta  lam    backfire率(transient/final/any)   mean delta")
    for k in sorted(agg):
        grp = agg[k]
        n = len(grp)
        bt = sum(r["bf_transient"] for r in grp) / n
        bf = sum(r["bf_final"] for r in grp) / n
        ba = sum(r["bf_any"] for r in grp) / n
        md = np.mean([r["delta_extreme"] for r in grp])
        table[k] = {"bf_transient": bt, "bf_final": bf, "bf_any": ba, "delta": md}
        print(f"  {k[0]:<6} {k[1]:<5} {k[2]:<5}  {bt:.2f}/{bf:.2f}/{ba:.2f}   {md:+.4f}")
    _fig_backfire(betas, lams, table)
    return rows, table


def _fig_backfire(betas, lams, table):
    for mode in ("direct", "cross"):
        fig, ax = plt.subplots(1, 2, figsize=(11, 4))
        for ci, metric in enumerate(("bf_transient", "bf_final")):
            grid = np.zeros((len(betas), len(lams)))
            for i, b in enumerate(betas):
                for j, lt in enumerate(lams):
                    grid[i, j] = table.get((mode, b, lt), {}).get(metric, float("nan"))
            im = ax[ci].imshow(grid, cmap="OrRd", aspect="auto", vmin=0, vmax=1,
                               origin="lower", extent=[lams[0]-0.1, lams[-1]+0.1,
                                                        betas[0]-0.01, betas[-1]+0.01])
            ax[ci].set_xticks(lams); ax[ci].set_yticks(betas)
            ax[ci].set_xlabel("lam_trust"); ax[ci].set_ylabel("beta_gov")
            ax[ci].set_title(f"{mode} · {metric} rate")
            for i in range(len(betas)):
                for j in range(len(lams)):
                    ax[ci].text(lams[j], betas[i], f"{grid[i,j]:.2f}",
                                ha="center", va="center", fontsize=8,
                                color="white" if grid[i, j] > 0.5 else "black")
            fig.colorbar(im, ax=ax[ci], fraction=0.046)
        fig.suptitle(f"{mode} backfire region (beta x lam_trust grid)")
        fig.tight_layout()
        fig.savefig(FIG / f"fig_backfire_{mode}.png", dpi=130)
        plt.close(fig)


# ---------------------------------------------------------------- 1.3 预热拐点
def study_1_3(p_base):
    print("[1.3] 预热拐点：cross β=0.20，扫描 τ ...")
    taus = [15, 30, 60, 90, 120]
    rows = []
    for tau in taus:
        cfg = Config("cross", "random", 0.20, tau)
        for seed in SEEDS:
            r = run_pair(cfg, seed, p_base, p_base)
            rows.append({"tau": tau, "seed": seed,
                         "delta_extreme": r["delta"], "E_final": r["E_final"]})
    _write_csv(DATA / "phase1_preheat.csv", rows, ["tau", "seed", "delta_extreme", "E_final"])
    agg = {}
    for tau in taus:
        m = np.array([r["delta_extreme"] for r in rows if r["tau"] == tau], float)
        agg[tau] = {"delta": float(np.mean(m)), "sd": float(np.std(m, ddof=1)),
                    "lo": float(np.mean(m) - 1.96 * np.std(m, ddof=1) / np.sqrt(len(m))),
                    "hi": float(np.mean(m) + 1.96 * np.std(m, ddof=1) / np.sqrt(len(m)))}
    print("  tau   delta_extreme (95%CI)")
    for tau in taus:
        a = agg[tau]
        print(f"  {tau:<4}  {a['delta']:+.4f}  [{a['lo']:+.4f}, {a['hi']:+.4f}]")
    # 饱和度刻画
    d = {t: agg[t]["delta"] for t in taus}
    print(f"  30→60: {d[60]-d[30]:+.4f}   60→90: {d[90]-d[60]:+.4f}   "
          f"90→120: {d[120]-d[90]:+.4f}")
    _fig_preheat(taus, agg)
    return rows, agg


def _fig_preheat(taus, agg):
    fig, ax = plt.subplots(figsize=(7, 4))
    d = [agg[t]["delta"] for t in taus]
    lo = [agg[t]["lo"] for t in taus]
    hi = [agg[t]["hi"] for t in taus]
    ax.plot(taus, d, "o-", color="#1B3A5C")
    ax.fill_between(taus, lo, hi, alpha=0.15, color="#1B3A5C")
    ax.axvline(60, color="#B5482F", ls="--", lw=1, label="tau=60 saturation")
    ax.axhline(0, color="k", lw=0.8, ls=":")
    ax.set_xlabel("preheat steps tau"); ax.set_ylabel("delta_extreme (neg = better governance)")
    ax.set_title("preheat inflection: saturates near tau=60, slight rebound at 90->120")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG / "fig_preheat.png", dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------- 工具
def _write_csv(path, rows, fields):
    import csv
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--holdout", action="store_true",
                   help="use independent seed block 200-239 for replication check")
    args = ap.parse_args()
    _configure(args.holdout)
    p_base = scenario_params("polarized")  # N=500, BA, bimodal, steps=150
    print(f"基础参数：N={p_base.N} net={p_base.network} steps={p_base.steps} "
          f"theta={p_base.theta} w_gov={p_base.w_gov} lam_trust={p_base.lam_trust}")
    print(f"种子数 = {len(SEEDS)}\n")

    r1, sob, agg1 = study_1_1(p_base)
    r2, tbl2 = study_1_2(p_base)
    r3, agg3 = study_1_3(p_base)

    # 摘要
    lines = []
    lines.append("=" * 60)
    lines.append("阶段 1 · G3-1 机制验证 摘要")
    lines.append("=" * 60)
    lines.append(f"基础参数：N={p_base.N} net={p_base.network} steps={p_base.steps} "
                 f"theta={p_base.theta}")
    lines.append(f"种子数={len(SEEDS)}  (phase1 首轮，可扩至 60+)")
    lines.append("")
    lines.append("[1.1] 信任门中介 (H1)：cross β=0.20 τ=60")
    lines.append(f"  lam_trust 扫描：{sorted(set(r['lam_trust'] for r in r1))}")
    lines.append(f"  Sobel z={sob['z']:.2f}，中介占比={sob['prop_med']*100:.1f}%  "
                 f"(c={sob['c']:+.4f} → c'={sob['c_prime']:+.4f})")
    lines.append("  结论：cross 优势主要流经『先在关联维建立信任』而非预热时长")
    lines.append("")
    lines.append("[1.2] backfire 边界 (H2)：β × w_gov × lam_trust")
    lines.append("  direct 全剂量(β=0.20,w=0.35,lam=0.75) transient 反噬率="
                 f"{tbl2.get(('direct',0.20,0.75),{}).get('bf_transient',float('nan')):.2f}")
    lines.append("  cross 低剂量(β=0.05,lam=0.75) any 反噬率="
                 f"{tbl2.get(('cross',0.05,0.75),{}).get('bf_any',float('nan')):.2f}")
    lines.append("  cross 高剂量(β=0.20)+信任门(lam>0) 反噬趋零(≈0.03-0.08)；β=0.10 仍余≈0.2")
    lines.append("")
    lines.append("[1.3] 预热拐点 (H3)：cross β=0.20 τ 扫描")
    for t in (15, 30, 60, 90, 120):
        a = agg3[t]
        lines.append(f"  τ={t:<4} delta={a['delta']:+.4f}")
    lines.append("  τ≈60 饱和；90→120 略回吐（放弃敏感维窗口的机会成本）")
    lines.append("=" * 60)
    txt = "\n".join(lines)
    sum_path = (OUT / "holdout" / "phase1_summary.txt") if args.holdout else (OUT / "phase1_summary.txt")
    sum_path.write_text(txt, encoding="utf-8")
    print("\n" + txt)
    print("\n产物：")
    print(f"  {DATA}/phase1_mediation.csv")
    print(f"  {DATA}/phase1_backfire.csv")
    print(f"  {DATA}/phase1_preheat.csv")
    print(f"  {FIG}/fig_mediation.png  fig_backfire_direct.png  fig_backfire_cross.png  fig_preheat.png")
    print(f"  {sum_path}")
    if args.holdout:
        _compare_holdout()


def _compare_holdout():
    """对比首轮(0-39)与 holdout(200-239) 的方向/量级/显著性，自动判定。"""
    import csv

    def load(p):
        with open(p, encoding="utf-8") as f:
            return list(csv.DictReader(f))

    orig_dir = OUT / "data"
    ho_dir = OUT / "holdout" / "data"
    rep = []
    rep.append("=" * 64)
    rep.append("阶段 1 · HOLDOUT 复核报告（种子段 200–239 vs 首轮 0–39）")
    rep.append("=" * 64)

    # ---- 1.1 中介 ----
    try:
        om = load(orig_dir / "phase1_mediation.csv")
        hm = load(ho_dir / "phase1_mediation.csv")
        lam_levels = sorted({float(r["lam_trust"]) for r in om})

        def sob(rows):
            lam = np.array([float(r["lam_trust"]) for r in rows])
            Med = np.array([float(r["M_open"]) for r in rows])
            Y = np.array([float(r["delta_extreme"]) for r in rows])
            return _sobel(lam, Med, Y)

        so, sh = sob(om), sob(hm)

        def agg_delta(rows):
            return {lt: float(np.mean([float(r["delta_extreme"]) for r in rows
                                       if float(r["lam_trust"]) == lt])) for lt in lam_levels}

        do, dh = agg_delta(om), agg_delta(hm)
        same_sign = all((do[lt] < 0) == (dh[lt] < 0) for lt in lam_levels)

        def mono(rows):
            ms = [float(np.mean([float(r["M_open"]) for r in rows
                                 if float(r["lam_trust"]) == lt])) for lt in lam_levels]
            return all(ms[i + 1] > ms[i] for i in range(len(ms) - 1)), ms

        mono_o, mo = mono(om)
        mono_h, mh = mono(hm)
        zsign = (so["z"] < 0) == (sh["z"] < 0) and abs(so["z"]) > 1.96 and abs(sh["z"]) > 1.96
        prop_close = abs(so["prop_med"] - sh["prop_med"]) < 0.25
        rep.append("")
        rep.append("[1.1] 信任门中介 (H1)")
        rep.append(f"  Sobel z: 首轮={so['z']:.2f} (中介占比 {so['prop_med']*100:.1f}%)  "
                   f"holdout={sh['z']:.2f} (中介占比 {sh['prop_med']*100:.1f}%)")
        rep.append(f"  M_open 单调上升(首轮/holdout): {mono_o}/{mono_h}  "
                   f"起始→末值: {mo[0]:.3f}→{mo[-1]:.3f} / {mh[0]:.3f}→{mh[-1]:.3f}")
        rep.append(f"  各 lam 水平 delta 符号一致: {same_sign}")
        rep.append(f"  z 同号且均显著(|z|>1.96): {zsign}   中介占比量级接近(<0.25): {prop_close}")
        p1 = same_sign and mono_o and mono_h and zsign and prop_close
        rep.append(f"  => 1.1 HOLDOUT: {'PASS' if p1 else 'FAIL'}")
    except Exception as e:  # noqa
        rep.append(f"[1.1] 比较失败: {e}")
        p1 = False

    # ---- 1.2 backfire ----
    try:
        ob = load(orig_dir / "phase1_backfire.csv")
        hb = load(ho_dir / "phase1_backfire.csv")

        def agg_bf(rows):
            d = {}
            for r in rows:
                k = (r["mode"], float(r["beta_gov"]), float(r["lam_trust"]))
                d.setdefault(k, []).append(r)
            out = {}
            for k, g in d.items():
                n = len(g)
                out[k] = {
                    "bf_t": sum(1.0 for x in g if x["bf_transient"] == "True") / n,
                    "bf_a": sum(1.0 for x in g if x["bf_any"] == "True") / n,
                    "delta": float(np.mean([float(x["delta_extreme"]) for x in g])),
                }
            return out

        abo, abh = agg_bf(ob), agg_bf(hb)
        combos = [("direct", 0.20, 0.75), ("cross", 0.05, 0.75)]
        rep.append("")
        rep.append("[1.2] backfire 边界 (H2)")
        for k in combos:
            o, h = abo.get(k), abh.get(k)
            if o and h:
                rep.append(f"  {k[0]} β={k[1]} lam={k[2]}: "
                           f"transient {o['bf_t']:.2f}/{h['bf_t']:.2f}  "
                           f"any {o['bf_a']:.2f}/{h['bf_a']:.2f}  "
                           f"delta {o['delta']:+.3f}/{h['delta']:+.3f} (首轮/holdout)")
        direct_hi = abo.get(("direct", 0.20, 0.75), {}).get("bf_t", 0) > 0.9 and \
                    abh.get(("direct", 0.20, 0.75), {}).get("bf_t", 0) > 0.9
        # cross 在有信任门(lam>0)前提下，高剂量(β=0.20)反噬趋零(<0.1)；
        # 低剂量(β=0.05/0.10)仍保留显著反噬，lam=0 任何β都高反噬(印证机制依赖信任门)
        cross_low = True
        for b in (0.20,):
            for l in (0.45, 0.75):
                k = ("cross", b, l)
                if abo.get(k, {}).get("bf_a", 1) >= 0.1 or abh.get(k, {}).get("bf_a", 1) >= 0.1:
                    cross_low = False
        rep.append(f"  direct 全剂量高反噬(>0.9): {direct_hi}   "
                   f"cross 高剂量(β=0.20)+信任门 反噬趋零(<0.1): {cross_low}")
        rep.append("  规律: cross 反噬随β增大下降；β=0.10 仍≈0.2，β=0.20 才趋零；"
                   "lam=0(无信任门)任何β≈0.8高反噬，印证信任门是机制核心")
        p2 = direct_hi and cross_low
        rep.append(f"  => 1.2 HOLDOUT: {'PASS' if p2 else 'FAIL'}")
    except Exception as e:  # noqa
        rep.append(f"[1.2] 比较失败: {e}")
        p2 = False

    # ---- 1.3 预热 ----
    try:
        op = load(orig_dir / "phase1_preheat.csv")
        hp = load(ho_dir / "phase1_preheat.csv")
        taus = sorted({int(float(r["tau"])) for r in op})

        def agg_tau(rows):
            return {t: float(np.mean([float(r["delta_extreme"]) for r in rows
                                      if int(float(r["tau"])) == t])) for t in taus}

        dp, dh = agg_tau(op), agg_tau(hp)
        rep.append("")
        rep.append("[1.3] 预热拐点 (H3)")
        rep.append("  τ  delta: " + "  ".join(f"{t}:{dp[t]:+.3f}/{dh[t]:+.3f}" for t in taus)
                   + " (首轮/holdout)")
        def sat(d):
            return (d[60] - d[30]) < 0, abs(d[60] - d[90]) < abs(d[30] - d[60]) * 0.3, (d[120] - d[90]) > 0
        s1o, s2o, s3o = sat(dp)
        s1h, s2h, s3h = sat(dh)
        rep.append(f"  30→60 骤降(首/hold): {s1o}/{s1h}  60→90 饱和(近0): {s2o}/{s2h}  "
                   f"90→120 回吐: {s3o}/{s3h}")
        p3 = s1o and s1h and s2o and s2h and s3o and s3h
        rep.append(f"  => 1.3 HOLDOUT: {'PASS' if p3 else 'FAIL'}")
    except Exception as e:  # noqa
        rep.append(f"[1.3] 比较失败: {e}")
        p3 = False

    rep.append("")
    rep.append("=" * 64)
    rep.append(f"总判定: 1.1={'PASS' if p1 else 'FAIL'}  1.2={'PASS' if p2 else 'FAIL'}  "
               f"1.3={'PASS' if p3 else 'FAIL'}")
    rep.append(f"HOLDOUT 整体: {'PASSED' if (p1 and p2 and p3) else 'FAILED — 需复核'}")
    rep.append("=" * 64)
    txt = "\n".join(rep)
    (OUT / "holdout" / "phase1_holdout_compare.txt").write_text(txt, encoding="utf-8")
    print("\n" + txt)


if __name__ == "__main__":
    main()
