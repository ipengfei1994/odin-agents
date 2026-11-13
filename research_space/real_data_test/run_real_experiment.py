#!/usr/bin/env python
"""真实数据实验入口。

用法（工作区解释器，例如 ``.venv/Scripts/python.exe``）::

    python research_space/real_data_test/run_real_experiment.py check
    python research_space/real_data_test/run_real_experiment.py plan  --line H
    python research_space/real_data_test/run_real_experiment.py run   --line H
    python research_space/real_data_test/run_real_experiment.py run   --line R

``check`` / ``plan`` 不写任何文件、不运行仿真；``--line R`` 在 G2 量化效度
未通过时会明确阻塞，不会伪造意见值后运行。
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

from real_data_experiment import pipeline  # noqa: E402

DEFAULT_CONFIG = HERE / "configs" / "real_experiment.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="odin-real-experiment")
    parser.add_argument("command", choices=("check", "plan", "run"),
                        help="check=只校验环境与准入；plan=只输出计划；run=执行")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG))
    parser.add_argument("--line", choices=("R", "H"), default=None,
                        help="R=经验数据驱动（需 G2 通过）；H=经验锚定半合成")
    parser.add_argument("--limit", type=int, default=None,
                        help="只执行前 N 个运行计划（工程自检用）")
    parser.add_argument("--skip-hash-verify", action="store_true",
                        help="跳过输入文件哈希重算（仅在明确的调试场景使用）")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    bootstrap.setup_imports(HERE / "src")
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    line = args.line or config["active_line"]
    if args.command == "check":
        prepared = pipeline.prepare(
            args.config, line=line, verify_hashes=not args.skip_hash_verify
        )
        payload = {
            "command": "check",
            "line": line,
            "validation_errors": prepared["errors"],
            "gate": prepared["gate"],
            "n_conditions": len(prepared["conditions"]),
            "n_planned_runs": len(prepared["plans"]),
            "field_coverage": prepared["field_coverage"],
            "components": bootstrap.setup_imports(HERE / "src"),
        }
    elif args.command == "plan":
        payload = pipeline.execute(
            args.config, line=line, dry_run=True,
            verify_hashes=not args.skip_hash_verify, limit=args.limit,
        )
    else:
        payload = pipeline.execute(
            args.config, line=line, dry_run=False,
            verify_hashes=not args.skip_hash_verify, limit=args.limit,
        )
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0 if not payload.get("validation_errors") else 2


if __name__ == "__main__":
    raise SystemExit(main())
