# -*- coding: utf-8 -*-
"""S1：24 组治理配置 + 3 组基线，逐次运行（默认 3 个种子，与文档对齐）。

用法：.venv/Scripts/python.exe scripts/run_grid.py [--seeds 0,1,2]
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from odin_g3.config import DATA, all_configs, scenario_params
from odin_g3.runner import run_many, write_config_manifest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="0,1,2", help="逗号分隔的随机种子")
    args = ap.parse_args()
    seeds = [int(s) for s in args.seeds.split(",") if s.strip() != ""]
    p = scenario_params("polarized")
    cfgs = all_configs()
    print(f"[grid] {len(cfgs)} configs x {len(seeds)} seeds, scenario=polarized")
    write_config_manifest(p, cfgs)
    run_many(cfgs, seeds, p, DATA / "g3_grid_runs.csv", tag="grid")


if __name__ == "__main__":
    main()
