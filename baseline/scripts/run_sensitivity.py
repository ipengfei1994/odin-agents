# -*- coding: utf-8 -*-
"""S4：未标定参数敏感性（把"结论依赖哪个旋钮"画出来）。

文档没有给出 w_gov（治理说服力）、lam_trust（跨维信任对拒绝阈值的放宽）等
参数的取值，本脚本在两个维度上扫描，观察 cross - direct 是否翻转。
这张图是阶段 0 最重要的"可信度"证据之一：若结论随未标定参数翻转，
则该结论不能进入确认性检验，必须先由话术库/真人数据标定。
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from odin_g3.config import DATA, Config, scenario_params
from odin_g3.runner import run_row, write_log

W_GOV = (0.20, 0.35, 0.70, 1.00)
LAM_TRUST = (0.0, 0.45, 0.75)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="0-9")
    args = ap.parse_args()
    if "-" in args.seeds:
        a, b = args.seeds.split("-")
        seeds = list(range(int(a), int(b) + 1))
    else:
        seeds = [int(s) for s in args.seeds.split(",")]

    rows = []
    for lt in LAM_TRUST:
        for wg in W_GOV:
            p = scenario_params("polarized", lam_trust=lt, w_gov=wg)
            for mode in ("direct", "cross"):
                cfg = Config(mode, "random", 0.20, 60)
                for seed in seeds:
                    r = run_row(cfg, seed, p)
                    rows.append({
                        "lam_trust": lt, "w_gov": wg, "mode": mode,
                        "placement": "random", "beta_gov": 0.20, "tau": 60,
                        "seed": seed,
                        "extreme_final_ord": f"{r['extreme_final_ord']:.6g}",
                        "joint_final_ord": f"{r['joint_final_ord']:.6g}",
                        "delta_extreme": f"{(r['delta_extreme'] if r['delta_extreme'] is not None else 0.0):.6g}",
                        "bf_any": r["bf_any"],
                    })
            print(f"  [sensitivity] lam_trust={lt} w_gov={wg} done", flush=True)

    path = DATA / "g3_sensitivity_runs.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"  -> {path} ({len(rows)} runs)")
    write_log("sensitivity", {"w_gov": list(W_GOV), "lam_trust": list(LAM_TRUST),
                              "seeds": seeds, "n_runs": len(rows),
                              "params": scenario_params("polarized").to_dict(),
                              "out_csv": path.name})


if __name__ == "__main__":
    main()
