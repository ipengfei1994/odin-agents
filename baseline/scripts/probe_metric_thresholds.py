# -*- coding: utf-8 -*-
"""阈值稳健性探针：极端/联合阈值的取值如何影响结论。

指标口径里的 tau_ext 是一个**人为约定**。本脚本在 tau_ext 上扫描，
检查"基线高极化、治理有效"这两个判断是否依赖某个特定阈值。

输出：data/g3_metric_probe.csv（config_id, tau_ext, seed, extreme, joint）
"""
import csv
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from odin_g3.config import DATA, Config, scenario_params
from odin_g3.model import simulate
from odin_g3.runner import write_log

CONFIGS = [Config("none", "ba", 0.0, 0),
           Config("direct", "random", 0.20, 60),
           Config("cross", "random", 0.20, 60)]
TAU_EXT = (0.50, 0.55, 0.60, 0.65, 0.70)


def main():
    seeds = range(10)
    rows = []
    for tau in TAU_EXT:
        p = scenario_params("polarized", tau_ext=tau)
        for cfg in CONFIGS:
            for seed in seeds:
                res = simulate(cfg, seed, p)
                ordm = ~(res.is_adv | res.is_gov)
                x = res.traj[-1][ordm]
                extreme = float((x[:, 0].__abs__() >= p.tau_ext).mean())
                joint = float(((x[:, 0].__abs__() >= p.tau_ext)
                               & (x[:, 0] * x[:, 1] > 0)
                               & (np_norm(x) >= math.sqrt(2) * p.tau_ext)).mean())
                rows.append({"config_id": cfg.config_id, "tau_ext": tau, "tau_joint":
                             round(math.sqrt(2) * tau, 4), "seed": seed,
                             "extreme": f"{extreme:.6g}", "joint": f"{joint:.6g}"})
        print(f"  [probe] tau_ext={tau} done", flush=True)

    path = DATA / "g3_metric_probe.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"  -> {path} ({len(rows)} rows)")
    write_log("metric_probe", {"tau_ext": list(TAU_EXT), "config_ids": [c.config_id for c in CONFIGS],
                               "seeds": list(seeds), "n_runs": len(rows), "out_csv": path.name})


def np_norm(x):
    import numpy as np
    return np.sqrt((x ** 2).sum(axis=1))


if __name__ == "__main__":
    main()
