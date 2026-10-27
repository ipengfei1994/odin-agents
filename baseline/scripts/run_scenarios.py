# -*- coding: utf-8 -*-
"""S3：两个附加场景。

1) progressive 渐进极化：初值温和，恶意源逐步推高 —— 用于测预警步与提前量
   （文档的已知局限是"双峰初值在第 0 步就越阈"，此场景专门回答该问题）。
2) recovery 停投恢复：治理在第 100 步撤出 —— 用于测 recovery（治理持续性）。

输出：
  data/g3_progressive_runs.csv    逐次运行指标
  data/g3_progressive_series.csv  逐次运行的 J(t) 序列（画图用）
  data/g3_recovery_runs.csv       逐次运行指标（含 rebound）
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from odin_g3.config import DATA, Config, scenario_params, scenario_configs
from odin_g3.model import simulate
from odin_g3.runner import ROW_FIELDS, _fmt, run_many, run_row, write_rows


def run_progressive(seeds):
    p = scenario_params("progressive")
    cfgs = scenario_configs()
    rows = []
    series = []
    for cfg in cfgs:
        for seed in seeds:
            rows.append(run_row(cfg, seed, p))
            res = simulate(cfg, seed, p)
            for t, (j, e) in enumerate(zip(res.series_ord["joint"],
                                           res.series_ord["extreme"])):
                series.append({"config_id": cfg.config_id, "seed": seed, "t": t,
                               "joint": f"{j:.6g}", "extreme": f"{e:.6g}"})
        print(f"  [progressive] {cfg.config_id} done", flush=True)
    write_rows(rows, DATA / "g3_progressive_runs.csv")
    path = DATA / "g3_progressive_series.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["config_id", "seed", "t", "joint", "extreme"])
        w.writeheader()
        w.writerows(series)
    print(f"  -> {path} ({len(series)} rows)")


def run_recovery(seeds):
    p = scenario_params("recovery")
    cfgs = [Config("direct", "random", 0.20, 60), Config("cross", "random", 0.20, 60)]
    run_many(cfgs, seeds, p, DATA / "g3_recovery_runs.csv", tag="recovery",
             log_extra={"gov_stop": p.gov_stop, "scenario": "recovery"})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="0-19")
    args = ap.parse_args()
    if "-" in args.seeds:
        a, b = args.seeds.split("-")
        seeds = list(range(int(a), int(b) + 1))
    else:
        seeds = [int(s) for s in args.seeds.split(",")]
    print(f"[scenarios] {len(seeds)} seeds")
    run_progressive(seeds)
    run_recovery(seeds)


if __name__ == "__main__":
    main()
