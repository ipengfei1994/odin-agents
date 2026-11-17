#!/usr/bin/env python3
"""依次运行 6 个独立的初始分布实验（不混用）。

每个实验 = 一个根配置 + 一个初始分布 preset；共享 Persona、网络与随机种子。
输出:
  data/output/issue_experiments/<experiment_id>/seed_<seed>.json
  data/output/issue_experiments/summary.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from odin_social.simulation import run_simulation_from_experiment

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = [
    "exp_issue_01_single_peak.yaml",
    "exp_issue_02_bimodal_symmetric.yaml",
    "exp_issue_03_bimodal_asymmetric.yaml",
    "exp_issue_04_multimodal.yaml",
    "exp_issue_05_multidim_correlated.yaml",
    "exp_issue_06_mixed_heterogeneous.yaml",
    "exp_issue_07_single_peak_zh.yaml",
]

SUMMARY_KEYS = [
    "dimension_variance.variance_weighted",
    "opinion_std.std_weighted",
    "group_between_variance.between_weighted",
    "distribution_shape.bimodality_coefficient.belief_stance",
    "distribution_shape.peak_count.belief_stance",
    "polarization_score.score",
]


def pick(values: dict[str, float], keys: list[str]) -> dict[str, float]:
    return {key: values[key] for key in keys if key in values}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rounds", type=int, default=None)
    parser.add_argument("--seeds", type=int, nargs="+", default=[7001, 7002])
    parser.add_argument("--runtime-config", default="configs/agents/agent_runtime.mock.yaml")
    parser.add_argument("--only", nargs="+", default=None, help="只运行指定实验文件名")
    parser.add_argument("--output-dir", default="data/output/issue_experiments")
    args = parser.parse_args()

    selected = [name for name in EXPERIMENTS if not args.only or name in args.only]
    output_root = ROOT / args.output_dir
    output_root.mkdir(parents=True, exist_ok=True)
    summary: dict[str, object] = {"experiments": [], "seeds": args.seeds}

    for name in selected:
        config_path = ROOT / "configs" / "experiments" / name
        if not config_path.exists():
            raise FileNotFoundError(config_path)
        experiment_dir = output_root / config_path.stem
        experiment_dir.mkdir(parents=True, exist_ok=True)
        for seed in args.seeds:
            result = run_simulation_from_experiment(
                config_path,
                ROOT,
                runtime_config_path=args.runtime_config,
                output_path=experiment_dir / f"seed_{seed}.json",
                rounds=args.rounds,
                seed=seed,
            )
            assert result.timeseries is not None
            p0 = result.timeseries.p0
            final = result.timeseries.snapshots[-1]
            summary["experiments"].append({
                "config": name,
                "experiment_id": result.experiment_id,
                "run_id": result.run_id,
                "seed": seed,
                "rounds": result.rounds,
                "llm_backend": result.metadata.get("llm_backend"),
                "llm_model_id": result.metadata.get("llm_model_id"),
                "prompt_template_id": result.metadata.get("prompt_template_id"),
                "p0": pick(p0.values, SUMMARY_KEYS),
                "final": pick(final.values, SUMMARY_KEYS),
                "skipped_metrics": p0.skipped_metrics,
            })
            print(f"[ok] {name} seed={seed} final_score={final.values.get('polarization_score.score')}")

    (output_root / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[summary] {output_root / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
