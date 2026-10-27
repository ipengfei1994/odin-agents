# -*- coding: utf-8 -*-
"""确认性复核：在**未参与建模与调参的独立种子**上重跑五条预注册判据。

阶段 0 的全部结论都来自种子 0–39（用于选配置、定口径、写协议）。
本脚本用 100–139（渐进场景 100–119）重新检验同一批判据，用来回答
"这些结论是数据挖掘的产物，还是能在新样本上复现"。

判据（在跑之前写死，不得因结果修改）：
  C1 跨维优势      : Δ(cross−direct) ≤ −0.05 且 95% CI 上界 < 0
  C2 机制必要性    : lam_trust=0 时 |Δ(cross−direct)| ≤ 0.02（优势消失）
  C3 剂量阈值      : backfire(β=0.05) − backfire(β=0.20) ≥ 0.10
  C4 布点          : Δ(hub−random) ≤ −0.02 且 95% CI 上界 < 0
  C5 预警提前量    : 渐进场景 lead_time 均值 95% CI 下界 > 0 且删失率 ≤ 20%
  C6 预热          : ΔE(τ60) ≤ ΔE(τ30) − 0.05（正效应）且 ΔE(τ90) − ΔE(τ60) ≥ −0.02（已饱和）

输出：data/g3_confirm_runs.csv（逐次运行）、data/g3_holdout_criteria.csv（判据结果）
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from odin_g3.analysis import by_config, mean_ci, paired_effect, wilson
from odin_g3.config import DATA, Config, scenario_params
from odin_g3.runner import run_many, write_log

SEEDS = list(range(100, 140))
SEEDS_SCN = list(range(100, 120))

CFG = {
    "none": Config("none", "ba", 0.0, 0),
    "cross_b200": Config("cross", "random", 0.20, 60),
    "direct_b200": Config("direct", "random", 0.20, 60),
    "cross_b050": Config("cross", "random", 0.05, 60),
    "cross_hub_b200": Config("cross", "hub", 0.20, 60),
    "cross_t30": Config("cross", "random", 0.20, 30),
    "cross_t90": Config("cross", "random", 0.20, 90),
}


def _metrics(rows, cfg):
    rs = sorted(by_config(rows)[cfg.config_id], key=lambda r: r["seed"])
    return rs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="100-139", help="独立种子区间，如 100-139")
    ap.add_argument("--n-scn", type=int, default=20, help="渐进场景用前多少个种子")
    args = ap.parse_args()
    a, b = args.seeds.split("-")
    global SEEDS, SEEDS_SCN
    SEEDS = list(range(int(a), int(b) + 1))
    SEEDS_SCN = SEEDS[:args.n_scn]

    p = scenario_params("polarized")
    print(f"[holdout] 独立种子 {SEEDS[0]}–{SEEDS[-1]}，5 配置")
    rows = run_many(list(CFG.values()), SEEDS, p, DATA / "g3_confirm_runs.csv", tag="holdout")

    out = []

    def add(name, est, lo, hi, thr, verdict):
        out.append({"criterion": name, "estimate": f"{est:.4f}",
                    "ci_lo": f"{lo:.4f}", "ci_hi": f"{hi:.4f}",
                    "threshold": thr, "verdict": verdict})

    def paired(a, b, metric="extreme_final_ord"):
        ra, rb = _metrics(rows, CFG[a]), _metrics(rows, CFG[b])
        seeds = sorted({r["seed"] for r in ra} & {r["seed"] for r in rb})
        da = {r["seed"]: r for r in ra}
        db = {r["seed"]: r for r in rb}
        return paired_effect([da[s][metric] for s in seeds], [db[s][metric] for s in seeds])

    e = paired("cross_b200", "direct_b200")
    add("C1 cross-direct (beta=0.20)", e["diff"], e["lo"], e["hi"],
        "diff<=-0.05 & hi<0", "PASS" if (e["diff"] <= -0.05 and e["hi"] < 0) else "FAIL")

    # C2：关掉信任门后优势应消失
    p0 = scenario_params("polarized", lam_trust=0.0)
    print("[holdout] lam_trust=0 ...")
    rows0 = run_many([CFG["cross_b200"], CFG["direct_b200"]], SEEDS, p0,
                     DATA / "g3_confirm_lam0_runs.csv", tag="holdout_lam0")
    rc = sorted(by_config(rows0)["cross_random_b200_t60"], key=lambda r: r["seed"])
    rd = sorted(by_config(rows0)["direct_random_b200_t60"], key=lambda r: r["seed"])
    e0 = paired_effect([r["extreme_final_ord"] for r in rc],
                       [r["extreme_final_ord"] for r in rd])
    add("C2 cross-direct @ lam_trust=0", e0["diff"], e0["lo"], e0["hi"],
        "|diff|<=0.02", "PASS" if abs(e0["diff"]) <= 0.02 else "FAIL")

    # C3：低剂量 vs 高剂量的 backfire 率
    r05 = _metrics(rows, CFG["cross_b050"])
    r20 = _metrics(rows, CFG["cross_b200"])
    k05 = sum(1 for r in r05 if r["bf_any"])
    k20 = sum(1 for r in r20 if r["bf_any"])
    w05, w20 = wilson(k05, len(r05)), wilson(k20, len(r20))
    diff = w05["p"] - w20["p"]
    add("C3 backfire(b0.05)-backfire(b0.20)", diff, w05["lo"] - w20["hi"], w05["hi"] - w20["lo"],
        "diff>=0.10", "PASS" if diff >= 0.10 else "FAIL")
    print(f"       backfire: b0.05={k05}/{len(r05)}  b0.20={k20}/{len(r20)}")

    h = paired("cross_hub_b200", "cross_b200")
    add("C4 hub-random (cross, beta=0.20)", h["diff"], h["lo"], h["hi"],
        "diff<=-0.02 & hi<0", "PASS" if (h["diff"] <= -0.02 and h["hi"] < 0) else "FAIL")

    # C5：渐进极化场景的提前量
    print("[holdout] progressive ...")
    pp = scenario_params("progressive")
    rows_p = run_many([CFG["none"]], SEEDS_SCN, pp, DATA / "g3_confirm_progressive_runs.csv",
                      tag="holdout_progressive")
    leads = [r["lead_time"] for r in rows_p if r["lead_time"] is not None]
    cens = sum(1 for r in rows_p if r["censored"]) / len(rows_p)
    lc = mean_ci(leads)
    add("C5 lead_time (progressive, none)", lc["mean"], lc["lo"], lc["hi"],
        "lo>0 & censored<=0.20",
        "PASS" if (lc["lo"] > 0 and cens <= 0.20) else "FAIL")
    print(f"       lead n={len(leads)} censored={cens:.2f}")

    # C6：预热时长（正效应 + 饱和）。直接对两个 τ 做同种子配对，得到真实区间
    g1 = paired("cross_b200", "cross_t30")
    add("C6a preheat tau60 vs tau30", g1["diff"], g1["lo"], g1["hi"], "<=-0.05",
        "PASS" if g1["diff"] <= -0.05 else "FAIL")
    g2 = paired("cross_t90", "cross_b200")
    add("C6b preheat tau90 vs tau60", g2["diff"], g2["lo"], g2["hi"], ">=-0.02 (saturated)",
        "PASS" if g2["diff"] >= -0.02 else "FAIL")

    path = DATA / "g3_holdout_criteria.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["criterion", "estimate", "ci_lo", "ci_hi",
                                          "threshold", "verdict"])
        w.writeheader()
        w.writerows(out)
    print("\n== 预注册判据（独立种子 100–139）==")
    for r in out:
        print(f"  {r['verdict']:<4} {r['criterion']:<44} {r['estimate']:>8} "
              f"[{r['ci_lo']}, {r['ci_hi']}]  ({r['threshold']})")
    write_log("holdout", {"seeds": SEEDS, "seeds_scn": SEEDS_SCN,
                          "criteria": out, "out_csv": path.name})
    return path


if __name__ == "__main__":
    main()
