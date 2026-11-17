"""ODIN 命令行入口：S0 构建、多轮仿真、预警治理闭环与 Sprint 6 对照实验。"""

from __future__ import annotations

import argparse
import json
from typing import Any, Sequence

from .experiments import DEFAULT_DESIGN, run_experiment
from .governance import DEFAULT_LOOP_CONFIG, run_governance_from_experiment
from .initialization import build_s0_from_experiment
from .simulation import run_simulation_from_experiment

DEFAULT_CONFIG = "configs/experiments/exp_demo.yaml"


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--project-root", default=None)
    parser.add_argument("--runtime-config", default=None)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="odin-social", description="ODIN 仿真工程命令行")
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build-s0", help="生成并保存 S0 初始快照")
    _add_common_arguments(build)
    build.add_argument("--output", default=None)

    simulate = subparsers.add_parser(
        "run-simulation", help="运行多轮意见演化并导出 P0 / 逐轮 Pt 极化时间序列"
    )
    _add_common_arguments(simulate)
    simulate.add_argument("--output", default="data/output/simulation.demo.json")
    simulate.add_argument("--rounds", type=int, default=None)
    simulate.add_argument("--seed", type=int, default=None)

    govern = subparsers.add_parser(
        "run-governance", help="运行 M09 预警 + M10 治理闭环并导出动作与环境日志"
    )
    _add_common_arguments(govern)
    govern.add_argument("--output", default="data/output/governance.demo.json")
    govern.add_argument("--rounds", type=int, default=None)
    govern.add_argument("--seed", type=int, default=None)
    govern.add_argument("--loop-config", default=DEFAULT_LOOP_CONFIG)
    govern.add_argument("--policy-id", default=None)

    experiment = subparsers.add_parser(
        "run-experiment",
        help="运行 Sprint 6 多组多 seed 对照实验并导出治理训练数据集",
    )
    _add_common_arguments(experiment)
    experiment.add_argument("--design", default=DEFAULT_DESIGN)
    experiment.add_argument("--output-dir", default=None)
    experiment.add_argument("--rounds", type=int, default=None)
    experiment.add_argument("--seeds", type=int, nargs="+", default=None)
    experiment.add_argument(
        "--policy-id",
        default=None,
        help="单次实验执行的唯一治理策略（设计登记多个治理组时必须指定）",
    )
    experiment.add_argument("--code-commit", default=None)
    experiment.add_argument(
        "--no-overwrite", action="store_true", help="保留已有数据集文件（追加模式）"
    )

    args = parser.parse_args(argv)
    summary: dict[str, Any]

    if args.command == "build-s0":
        result = build_s0_from_experiment(
            args.config,
            args.project_root,
            runtime_config_path=args.runtime_config,
            output_path=args.output,
        )
        bundle = result.bundle
        summary = {
            "experiment_id": bundle.experiment_id,
            "state_id": bundle.state.state_id,
            "network_snapshot_id": bundle.network_snapshot.snapshot_id,
            "agent_count": len(bundle.initial_agents),
            "opinion_count": len(bundle.opinions),
            "follow_edge_count": len(bundle.network_snapshot.edges),
            "agent_adapter": bundle.runtime_manifest.agent_adapter,
            "llm_backend": bundle.runtime_manifest.llm_backend,
            "model_id": bundle.runtime_manifest.model_id,
            "persona_hash_verified": bundle.runtime_manifest.persona_hash_verified,
        }
    elif args.command == "run-simulation":
        simulation = run_simulation_from_experiment(
            args.config,
            args.project_root,
            runtime_config_path=args.runtime_config,
            output_path=args.output,
            rounds=args.rounds,
            seed=args.seed,
        )
        assert simulation.timeseries is not None
        p0 = simulation.timeseries.p0
        summary = {
            "run_id": simulation.run_id,
            "experiment_id": simulation.experiment_id,
            "rounds": simulation.rounds,
            "model": f"{simulation.metadata['model_name']}@{simulation.metadata['model_version']}",
            "opinion_seed": simulation.metadata["opinion_seed"],
            "p0_metric_count": len(p0.values),
            "pt_rounds": simulation.timeseries.snapshot_rounds,
            "skipped_metrics": p0.skipped_metrics,
            "output": str(args.output),
        }
    elif args.command == "run-governance":
        result = run_governance_from_experiment(
            args.config,
            args.project_root,
            runtime_config_path=args.runtime_config,
            loop_config_path=args.loop_config,
            policy_id=args.policy_id,
            output_path=args.output,
            rounds=args.rounds,
            seed=args.seed,
        )
        metadata = result.metadata
        summary = {
            "run_id": metadata["run_id"],
            "experiment_id": metadata["experiment_id"],
            "rounds": metadata["rounds"],
            "policy_id": metadata["policy_id"],
            "policy_version": metadata["policy_version"],
            "effective_from": metadata["effective_from"],
            "warning_triggered_rounds": metadata["warning_triggered_rounds"],
            "action_status_counts": metadata["action_status_counts"],
            "applied_action_count": metadata["applied_action_count"],
            "changed_fields_total": metadata["changed_fields_total"],
            "intervention_exposure_total": sum(
                item.intervention_exposure_count for item in result.feed_history
            ),
            "bridge_edge_max": max(
                (item.bridge_edge_count for item in result.feed_history), default=0
            ),
            "completion_flag": metadata["completion_flag"],
            "output": str(args.output),
        }
    else:
        experiment_result = run_experiment(
            args.config,
            args.project_root,
            design_path=args.design,
            runtime_config_path=args.runtime_config,
            rounds=args.rounds,
            seeds=args.seeds,
            output_dir=args.output_dir,
            code_commit=args.code_commit,
            overwrite=not args.no_overwrite,
            policy_id=args.policy_id,
        )
        summary = {
            "experiment_id": experiment_result.experiment_id,
            "design_id": experiment_result.design_id,
            "completion_flag": experiment_result.completion_flag,
            "run_count": len(experiment_result.runs),
            "transition_count": len(experiment_result.transitions),
            "dataset": experiment_result.dataset_info,
            "validation_ok": experiment_result.validation.get("ok"),
            "transition_validation_ok": experiment_result.transition_validation.get("ok"),
            "output_dir": experiment_result.output_dir,
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
