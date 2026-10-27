# -*- coding: utf-8 -*-
"""S2：代表性配置扩大重复（探索性，默认 40 个种子）。

40 不是"标准答案"：最终样本量由 t3_uncertainty 的配对差值标准差反推
（见协议 §5.3）。
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from odin_g3.config import DATA, replicate_configs, scenario_params
from odin_g3.runner import run_many


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="0-39", help="形如 0-39 或 0,1,2")
    ap.add_argument("--n-seeds", type=int, default=None)
    args = ap.parse_args()
    if args.n_seeds is not None:
        seeds = list(range(args.n_seeds))
    elif "-" in args.seeds:
        a, b = args.seeds.split("-")
        seeds = list(range(int(a), int(b) + 1))
    else:
        seeds = [int(s) for s in args.seeds.split(",")]
    p = scenario_params("polarized")
    cfgs = replicate_configs()
    print(f"[replicates] {len(cfgs)} configs x {len(seeds)} seeds, scenario=polarized")
    run_many(cfgs, seeds, p, DATA / "g3_replicates_runs.csv", tag="replicates")


if __name__ == "__main__":
    main()
