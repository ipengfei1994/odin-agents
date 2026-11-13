"""命令行入口：build / verify / audit。

示例（Windows Git Bash）：
  PYTHONPATH="<workspace>/research_space/heihe_structure/src" \
    "<workspace>/.venv/Scripts/python.exe" -m heihe_structure build \
    --source "<workspace>/data/topic-779045-20261112-131526" \
    --out "<workspace>/data/heihe_structure_data"
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

# 在导入任何依赖 foundation 的模块之前处理 --foundation-src。
def _prescan_foundation(argv: Sequence[str]) -> None:
    for index, arg in enumerate(argv):
        if arg == "--foundation-src" and index + 1 < len(argv):
            os.environ["ODIN_FOUNDATION_SRC"] = str(Path(argv[index + 1]).resolve())
        elif arg.startswith("--foundation-src="):
            os.environ["ODIN_FOUNDATION_SRC"] = str(
                Path(arg.split("=", 1)[1]).resolve()
            )


_prescan_foundation(sys.argv[1:])

from .config import (  # noqa: E402
    DEFAULT_CONFIG_PATH,
    load_config,
    parse_overrides,
    resolve_paths,
    set_nested,
    validate_config,
)
from .foundation import ensure_foundation  # noqa: E402
from .pipeline import audit_only, build, verify  # noqa: E402


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="结构配置文件路径")
    parser.add_argument("--source", default=None, help="来源快照目录（只读）")
    parser.add_argument("--out", default=None, help="结构化数据输出目录")
    parser.add_argument("--foundation-src", default=None,
                        help="odin-foundation/src 绝对路径（等价于 ODIN_FOUNDATION_SRC）")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                        help="覆盖配置，如 synthetic.n_agents=200；可重复")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="heihe_structure",
        description="ODIN 小黑盒快照结构化数据构造（P1/P2 + 纯虚拟 V 线）",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_build = sub.add_parser("build", help="构造全部结构化数据")
    _common(p_build)
    p_build.add_argument("--master-seed", type=int, default=None)
    p_build.add_argument("--n-agents", type=int, default=None, help="P2 合成 Agent 数")
    p_build.add_argument("--synthetic-n", type=int, default=None, help="纯虚拟 pilot 规模")
    p_build.add_argument("--scenarios", default=None,
                         help="要落盘的场景 ID，逗号分隔，如 V-01,V-03")
    p_build.add_argument("--tracks", default=None, help="empirical,synthetic")
    p_build.add_argument("--shard-entities", action="store_true",
                         help="Bundle 额外写一实体一文件（数据量大时较慢）")
    p_build.add_argument("--strict", action="store_true", help="Gate 未通过时以非零码退出")

    p_verify = sub.add_parser("verify", help="重算来源与输出指纹，检查漂移")
    _common(p_verify)

    p_audit = sub.add_parser("audit", help="只执行 P1 数据准入审计")
    _common(p_audit)
    return parser


def _resolve(args: argparse.Namespace) -> tuple[dict[str, Any], Path, Path]:
    overrides = parse_overrides(list(args.set or []))
    if getattr(args, "master_seed", None) is not None:
        set_nested(overrides, "master_seed", int(args.master_seed))
    if getattr(args, "n_agents", None) is not None:
        set_nested(overrides, "population.n_agents", int(args.n_agents))
    if getattr(args, "synthetic_n", None) is not None:
        set_nested(overrides, "synthetic.n_agents", int(args.synthetic_n))
    if getattr(args, "scenarios", None):
        set_nested(
            overrides, "synthetic.materialize_scenarios",
            [item.strip() for item in args.scenarios.split(",") if item.strip()],
        )
    if getattr(args, "tracks", None):
        set_nested(
            overrides, "tracks",
            [item.strip() for item in args.tracks.split(",") if item.strip()],
        )
    config = load_config(args.config, overrides)
    problems = validate_config(config)
    if problems:
        raise ValueError("配置校验失败：" + "; ".join(problems))
    source, out = resolve_paths(config, args.source, args.out)
    ensure_foundation(str(args.foundation_src) if args.foundation_src else None)
    return config, source, out


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        config, source, out = _resolve(args)
        if args.command == "build":
            summary = build(
                config, source, out,
                shard_entities=bool(args.shard_entities),
                strict=bool(args.strict),
            )
            print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
            return 0 if summary["ok"] else 1
        if args.command == "verify":
            report = verify(config, source, out)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 1
        if args.command == "audit":
            report = audit_only(config, source, out)
            gate = report["gates"]["G1"]
            print(json.dumps({"ok": gate["ok"], "counts": report["counts"],
                              "warnings": gate["warnings"]}, ensure_ascii=False, indent=2))
            return 0 if gate["ok"] else 1
    except Exception as exc:  # noqa: BLE001 - CLI 需要给出明确错误而非栈回溯
        print(f"[heihe_structure] 失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    parser.error(f"未知命令：{args.command}")
    return 2
