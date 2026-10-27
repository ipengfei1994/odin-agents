# -*- coding: utf-8 -*-
"""baseline v1 一键复现入口。

  .venv/Scripts/python.exe run_baseline.py            # 全套（约 1-2 分钟）
  .venv/Scripts/python.exe run_baseline.py --quick    # 少量种子（约 20 秒）
  .venv/Scripts/python.exe run_baseline.py --skip-tests

流程：环境自检 → 参数清单 → 网格(24+3) → 扩大重复 → 场景探针 → 敏感性 → 报告
产物：data/*.csv（逐次运行行）、logs/*.json（运行日志）、
      ../stage0/reports/{tables,figures}（表与图）
"""
import argparse
import os
import sys
from pathlib import Path

# 中文输出在 Windows 重定向到文件时默认用 cp936，会乱码；统一成 UTF-8
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))

from odin_g3 import report  # noqa: E402
from odin_g3.config import DATA, all_configs, scenario_params  # noqa: E402
from odin_g3.runner import env_snapshot, run_many, write_config_manifest  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="用较少种子快速走通")
    ap.add_argument("--skip-tests", action="store_true", help="跳过 pytest")
    args = ap.parse_args()

    n_grid = 3 if not args.quick else 2
    n_rep = 40 if not args.quick else 8
    n_scn = 20 if not args.quick else 6
    n_sens = 10 if not args.quick else 4

    print("环境:", env_snapshot())
    if not args.skip_tests:
        import pytest
        print("\n[1/6] 单元测试 ...")
        code = pytest.main(["-q", str(HERE / "tests")])
        if code != 0:
            raise SystemExit("测试未通过，停止复现")

    print("\n[2/6] 参数清单 -> configs/params_manifest.json ...")
    write_config_manifest(scenario_params("polarized"), all_configs())

    print(f"\n[3/6] 网格：{len(all_configs())} 配置 x {n_grid} 种子 ...")
    run_many(all_configs(), list(range(n_grid)), scenario_params("polarized"),
             DATA / "g3_grid_runs.csv", tag="grid")

    print("\n[4/6] 扩大重复与场景探针 ...")
    import subprocess
    py = sys.executable
    subprocess.run([py, str(HERE / "scripts" / "run_replicates.py"),
                    "--n-seeds", str(n_rep)], check=True)
    subprocess.run([py, str(HERE / "scripts" / "run_scenarios.py"),
                    "--seeds", f"0-{n_scn - 1}"], check=True)
    subprocess.run([py, str(HERE / "scripts" / "run_sensitivity.py"),
                    "--seeds", f"0-{n_sens - 1}"], check=True)
    subprocess.run([py, str(HERE / "scripts" / "probe_metric_thresholds.py")], check=True)
    subprocess.run([py, str(HERE / "scripts" / "confirm_holdout.py"),
                    "--seeds", ("100-109" if args.quick else "100-139")], check=True)
    subprocess.run([py, str(HERE / "scripts" / "check_data.py")], check=True)

    print("\n[5/6] 统计与图表 ...")
    res = report.build()

    print("\n[6/6] 摘要")
    report.print_summary(res)


if __name__ == "__main__":
    main()
