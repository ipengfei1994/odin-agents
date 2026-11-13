#!/usr/bin/env python
"""纯虚拟实验入口。

用法（工作区解释器，例如 ``.venv/Scripts/python.exe``）::

    python research_space/unreal_data_test/run_unreal_experiment.py build-data
    python research_space/unreal_data_test/run_unreal_experiment.py check
    python research_space/unreal_data_test/run_unreal_experiment.py plan
    python research_space/unreal_data_test/run_unreal_experiment.py run

``build-data`` 只构造 ``data/unreal_structure_data``，不运行仿真；
``check`` / ``plan`` 不写实验产物、不运行仿真。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE / "src"))

from experiment_core import bootstrap  # noqa: E402

bootstrap.setup_imports(HERE / "src")

from unreal_data_experiment import pipeline  # noqa: E402

DEFAULT_CONFIG = HERE / "configs" / "unreal_experiment.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="odin-unreal-experiment")
    parser.add_argument("command", choices=("build-data", "check", "plan", "run"),
                        help="build-data=构造虚拟输入；check=准入校验；plan=只输出计划；run=执行")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--out-root", default=None,
                        help="build-data 的输出目录（默认取配置的 data_root）")
    parser.add_argument("--limit", type=int, default=None,
                        help="只执行前 N 个运行计划（工程自检用）")
    parser.add_argument("--skip-hash-verify", action="store_true")
    parser.add_argument("--no-auto-build", action="store_true",
                        help="run/plan 时若输入目录为空则报错，不自动构造")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    bootstrap.setup_imports(HERE / "src")
    if args.command == "build-data":
        payload = pipeline.build_data(args.config, out_root=args.out_root)
    elif args.command == "check":
        prepared = pipeline.prepare(
            args.config, verify_hashes=not args.skip_hash_verify, auto_build=False
        )
        payload = {
            "command": "check",
            "validation_errors": prepared["errors"],
            "gate": prepared["gate"],
            "n_conditions": len(prepared["conditions"]),
            "n_planned_runs": len(prepared["plans"]),
            "materialized_scenarios": (
                prepared["dataset"].materialized_scenarios
                if prepared["dataset"] is not None else []
            ),
            "components": bootstrap.setup_imports(HERE / "src"),
        }
    elif args.command == "plan":
        payload = pipeline.execute(
            args.config, dry_run=True,
            verify_hashes=not args.skip_hash_verify,
            auto_build=not args.no_auto_build, limit=args.limit,
        )
    else:
        payload = pipeline.execute(
            args.config, dry_run=False,
            verify_hashes=not args.skip_hash_verify,
            auto_build=not args.no_auto_build, limit=args.limit,
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if not payload.get("validation_errors") else 2


if __name__ == "__main__":
    raise SystemExit(main())
