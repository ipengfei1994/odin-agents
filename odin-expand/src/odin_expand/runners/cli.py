"""``odin-expand`` 命令行：非侵入式插件桥接 + 直接运行 + 冒烟自检。

为什么需要这层桥接：本地 odin-sim v0.1.0 源码没有内建 ``ODIN_PLUGINS`` 加载器，
且架构要求不修改 ``odin-sim/src``。因此由本 CLI 在调用 Sim 之前读取
``ODIN_PLUGINS`` 并调用插件的 ``register()``；「不设置插件时 Sim 行为不变」
仍然成立（``sim`` 子命令不注入任何默认插件）。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import Any

from odin_foundation.utilities import load_config

from .. import __version__
from ..adapters.sim_types import make_run_request, registry_names, sim_available
from ..dynamics.config import ExpandConfig
from ..plugins.loader import DEFAULT_PLUGIN, bootstrap, load_plugins
from .direct import run_direct, smoke_check, write_artifacts

__all__ = ["build_parser", "main"]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def _require_sim() -> None:
    if not sim_available():
        raise RuntimeError(
            "当前环境未安装 odin-sim；请先在同一虚拟环境执行 pip install -e ../odin-sim"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="odin-expand", description="ODIN 外挂扩展：插件挂载、直接运行与自检"
    )
    parser.add_argument("--version", action="version", version=f"odin-expand {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("models", help="加载插件并列出 ODIN-Sim 注册表中的模型/拓扑/指标")

    sweep = sub.add_parser("sweep", help="加载 Expand 插件后调用 odin-sim sweep")
    sweep.add_argument("--config", required=True, help="ODIN-Sim sweep 配置 JSON")
    sweep.add_argument("--out", default="results", help="产物根目录")
    sweep.add_argument("--metrics", default=None, help="逗号分隔的指标名，或 all")
    sweep.add_argument("--dry-run", action="store_true")
    sweep.add_argument("--show", type=int, default=20)
    sweep.add_argument("--quiet", action="store_true")

    passthrough = sub.add_parser(
        "sim", help="仅按 ODIN_PLUGINS 加载插件，然后原样委托给 odin-sim CLI"
    )
    passthrough.add_argument("args", nargs=argparse.REMAINDER,
                             help="传给 odin-sim 的参数，例如: info 或 sweep --config x.json")

    run = sub.add_parser("run", help="直接运行一次 Expand 模型并输出可追溯产物")
    run.add_argument("--seed", type=int, default=7)
    run.add_argument("--config", default=None, help="扩展配置 JSON（覆盖默认值）")
    run.add_argument("--out", default=None, help="产物目录；不指定则只打印摘要")
    run.add_argument("--beta-gov", type=float, default=0.0)
    run.add_argument("--tau", type=int, default=0)
    run.add_argument("--scenario", default="polarized")
    run.add_argument("--n-agents", type=int, default=None)
    run.add_argument("--n-steps", type=int, default=None)
    run.add_argument("--full-bundle", action="store_true", help="额外写一实体一文件")

    smoke = sub.add_parser("smoke", help="最小端到端自检（不修改注册表）")
    smoke.add_argument("--seed", type=int, default=7)
    return parser


def _sweep_argv(args: argparse.Namespace) -> list[str]:
    argv = ["sweep", "--config", args.config, "--out", args.out]
    if args.metrics:
        argv += ["--metrics", args.metrics]
    if args.dry_run:
        argv.append("--dry-run")
    if args.quiet:
        argv.append("--quiet")
    argv += ["--show", str(args.show)]
    return argv


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "models":
            _require_sim()
            results = bootstrap(strict=True)
            print(_json({
                "plugin_loads": [item.to_dict() for item in results],
                "default_plugin": DEFAULT_PLUGIN,
                "registries": registry_names(),
            }))
            return 0

        if args.command in ("sweep", "sim"):
            _require_sim()
            if args.command == "sweep":
                results = bootstrap(strict=True)
                passthrough = _sweep_argv(args)
            else:
                # 无 ODIN_PLUGINS 时保持 Sim 原样，不注入默认插件。
                results = load_plugins(None, strict=True, default_entry=None)
                passthrough = list(args.args)
            if not passthrough:
                print("[error] sim 子命令缺少要委托的参数", file=sys.stderr)
                return 2
            from odin_sim.cli import main as sim_main

            if results:
                print(f"[odin-expand] loaded plugins: {[r.entry for r in results]}",
                      file=sys.stderr)
            return int(sim_main(passthrough))

        if args.command == "run":
            _require_sim()
            overrides: dict[str, Any] = {}
            if args.config:
                overrides.update(load_config(args.config))
            if args.n_agents is not None:
                overrides["n_agents"] = args.n_agents
            if args.n_steps is not None:
                overrides["n_steps"] = args.n_steps
            base = ExpandConfig.from_mapping(overrides) if overrides else None
            request = make_run_request(
                mode="governed", seed=args.seed,
                beta_gov=args.beta_gov, tau=args.tau,
                scenario=args.scenario, param_overrides={},
            )
            result = run_direct(request, base_config=base)
            payload: dict[str, Any] = {
                "run_id": result.manifest.run_id,
                "traj_hash": result.output.traj_hash,
                "network_hash": result.output.network_hash,
                "model_name": result.output.model_name,
                "config_hash": result.output.meta.get("config_hash"),
                "series_final_all": {
                    key: float(values[-1])
                    for key, values in result.output.series_all.items()
                },
                "bundle_valid": result.bundle.validate().ok,
            }
            if args.out:
                payload["artifacts"] = write_artifacts(
                    result, args.out, full_bundle=args.full_bundle
                )
            print(_json(payload))
            return 0

        if args.command == "smoke":
            report = smoke_check(seed=args.seed)
            print(_json(report))
            return 0 if report["ok"] else 1
    except Exception as exc:  # noqa: BLE001 - CLI 顶层必须给出明确错误而不是堆栈
        print(f"[error] {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
