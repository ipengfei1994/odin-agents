"""纯虚拟实验线编排：构造输入 → V1 准入 → 规格冻结 → 校准 → 配对 Run → 分析。

设计依据：v0.3 §23 / §27 / §28 / §29 / §30。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from experiment_core import analysis, bootstrap, protocol
from experiment_core.artifacts import RunArtifacts
from experiment_core.bundle import to_initial_state, write_initial_bundle
from experiment_core.engine import EngineInput, RunResult, run_experiment
from odin_foundation.io import write_json
from odin_foundation.utilities.hashing import content_hash

from .adapter import gate_report, load_virtual_dataset
from .bundle import build_initial_snapshot
from .conditions import (
    build_virtual_conditions,
    data_versions,
    governance_config,
    resolve_dynamics,
)
from .generator import build_virtual_data


def build_data(config_path: str | Path, *, out_root: str | Path | None = None) -> dict[str, Any]:
    """构造 ``data/unreal_structure_data``；不运行任何仿真实验。"""
    bootstrap.setup_imports(Path(__file__).resolve().parents[1])
    config = protocol.load_config(config_path)
    root = Path(out_root) if out_root else bootstrap.workspace_path(config["data_root"])
    return build_virtual_data(root, config)


def prepare(config_path: str | Path, *, verify_hashes: bool = True,
            auto_build: bool = False) -> dict[str, Any]:
    bootstrap.setup_imports(Path(__file__).resolve().parents[1])
    config = protocol.load_config(config_path)
    errors = protocol.validate_experiment_config(config)
    root = bootstrap.workspace_path(config["data_root"])
    if auto_build and not (root / "build_manifest.json").is_file():
        build_virtual_data(root, config)
    if not (root / "build_manifest.json").is_file():
        errors.append("虚拟输入目录为空；请先执行 build-data 构造纯虚拟结构化数据")
        return {
            "config": config, "dataset": None,
            "gate": {"checks": {}, "blocking_reasons": errors,
                     "allow_simulation": False},
            "conditions": build_virtual_conditions(config), "plans": [],
            "errors": errors,
        }
    dataset = load_virtual_dataset(root, verify_hashes=verify_hashes)
    gate = gate_report(dataset)
    conditions = build_virtual_conditions(config)
    unknown = sorted({
        item.scenario_id for item in conditions
        if item.scenario_id not in dataset.materialized_scenarios
    })
    if unknown:
        errors.append(f"条件引用了未 materialize 的场景：{unknown}")
    plans = protocol.build_run_plans(
        config, conditions, bootstrap.workspace_path(config["output_root"]),
        components=bootstrap.setup_imports(Path(__file__).resolve().parents[1]),
    )
    return {
        "config": config, "dataset": dataset, "gate": gate,
        "conditions": conditions, "plans": plans, "errors": errors,
    }


def _blocked_result(plan: protocol.RunPlan, reasons: Sequence[str]) -> RunResult:
    return RunResult(
        run_id=plan.run_id, plan=plan, out_dir=Path(plan.out_dir),
        trajectory=[], macro_rows=[], warning_rows=[], action_rows=[],
        polarization_rows=[], risk_labels=[], signals={}, quality={},
        cost={"participation": {}}, params={}, snapshots={},
        status="blocked", blocking_reasons=list(reasons),
    )


def _run_one(
    plan: protocol.RunPlan,
    prepared: Mapping[str, Any],
    *,
    components: Mapping[str, str],
    baseline: Mapping[str, Any] | None,
    collect_only: bool,
) -> tuple[RunResult, dict[str, Any]]:
    config = prepared["config"]
    dataset = prepared["dataset"]
    condition = plan.condition
    out_dir = Path(plan.out_dir)
    reasons = list(condition.blocking_reasons)
    if not prepared["gate"]["allow_simulation"]:
        reasons.extend(prepared["gate"]["blocking_reasons"])
    if condition.scenario_id not in dataset.materialized_scenarios:
        reasons.append(f"场景 {condition.scenario_id} 未 materialize")
    if reasons:
        out_dir.mkdir(parents=True, exist_ok=True)
        write_json(out_dir / "run_status.json", {
            "run_id": plan.run_id, "condition_id": condition.condition_id,
            "status": "blocked", "blocking_reasons": reasons,
            "gate": prepared["gate"]["checks"],
        })
        return _blocked_result(plan, reasons), {}

    snapshot = build_initial_snapshot(dataset, config,
                                      scenario_id=condition.scenario_id)
    initial_info = write_initial_bundle(snapshot.bundle, out_dir / "initial")
    state = to_initial_state(snapshot.bundle)
    cfg, coupling_notes = resolve_dynamics(
        config, condition, plan.seed, snapshot.scenario
    )
    signature = content_hash({
        "master_seed": config["master_seed"],
        "scenario_id": condition.scenario_id,
        "track": config["track"],
    }, length=24)
    with RunArtifacts(out_dir) as art:
        result = run_experiment(EngineInput(
            plan=plan, config=cfg, state=state,
            content_meta=snapshot.content_meta, role_types=snapshot.role_types,
            warning_cfg=config["warning"],
            governance_cfg=governance_config(config, condition),
            thresholds=config["thresholds"], artifacts=art,
            components=dict(components),
            data_versions=data_versions(config, dataset.build_manifest,
                                        snapshot.scenario),
            baseline=dict(baseline) if baseline else None,
            has_fact_base=snapshot.has_fact_base,
            collect_only=collect_only,
            stream_signature=signature,
            initial_engagement=snapshot.initial_engagement,
        ))
    written = art.written
    write_json(out_dir / "run_manifest.json", {
        "manifest_type": "odin_experiment.run_manifest.v1",
        "run_id": plan.run_id,
        "condition_id": condition.condition_id,
        "track": config["track"],
        "scenario_id": condition.scenario_id,
        "series": condition.series,
        "mechanism_level": condition.mechanism_level,
        "seed_id": plan.seed,
        "pair_id": plan.pair_id,
        "scenario_seed": snapshot.scenario["scenario_seed"],
        "run_split": condition.run_split,
        "initial_state_hash": snapshot.initial_state_hash,
        "config_hash": cfg.config_hash(),
        "code_commit": prepared["environment"].get("git_commit"),
        "llm_version": "NONE_FOR_NUMERIC_BASELINE",
        "prompt_hash": None,
        "sampling_clock": "synchronous_round_t_to_t_plus_1",
        "data_versions": data_versions(config, dataset.build_manifest,
                                       snapshot.scenario),
        "components": dict(components),
        "warning_threshold_version": result.params["warning_threshold_version"],
        "warning_calibrated": result.params["warning_calibrated"],
        "coupling_notes": coupling_notes,
        "direct_opinion_intervention": False,
        "initial": initial_info,
        "written_rows": written,
        "status": result.status,
    })
    write_json(out_dir / "quality_report.json", result.quality)
    write_json(out_dir / "status.json", {
        "run_id": plan.run_id, "status": result.status,
        "blocking_reasons": result.blocking_reasons,
        "finish_reason": "reached_preset_rounds",
    })
    info = {
        "run_id": plan.run_id,
        "initial_state_hash": snapshot.initial_state_hash,
        "condition_id": condition.condition_id,
        "pair_id": plan.pair_id,
        "run_split": condition.run_split,
    }
    return result, info


def execute(
    config_path: str | Path,
    *,
    dry_run: bool = False,
    check_only: bool = False,
    verify_hashes: bool = True,
    auto_build: bool = True,
    limit: int | None = None,
) -> dict[str, Any]:
    bootstrap.setup_imports(Path(__file__).resolve().parents[1])
    config = protocol.load_config(config_path)
    errors = protocol.validate_experiment_config(config)
    if errors:
        raise ValueError("实验规格校验失败：" + "; ".join(errors))
    root = bootstrap.workspace_path(config["data_root"])
    if auto_build and not (dry_run or check_only) and not (root / "build_manifest.json").is_file():
        build_virtual_data(root, config)
    if not (root / "build_manifest.json").is_file():
        if dry_run or check_only:
            message = "虚拟输入目录为空；plan/check 不构造数据，请先执行 build-data"
            return {
                "experiment_id": config["experiment_id"], "track": config["track"],
                "dry_run": dry_run, "check_only": check_only,
                "validation_errors": [message],
                "n_conditions": len(build_virtual_conditions(config)),
                "n_planned_runs": 0, "plans": [],
                "gate": {"checks": {}, "blocking_reasons": [message],
                         "allow_simulation": False},
            }
        raise FileNotFoundError("虚拟输入目录为空；请先执行 build-data 构造纯虚拟结构化数据")
    dataset = load_virtual_dataset(root, verify_hashes=verify_hashes)
    gate = gate_report(dataset)
    conditions = build_virtual_conditions(config)
    components = bootstrap.setup_imports(Path(__file__).resolve().parents[1])
    environment = bootstrap.environment_snapshot({"track": config["track"]})
    plugin = bootstrap.register_expand_plugin()
    registry = bootstrap.registry_state()
    planned = protocol.build_run_plans(
        config, conditions, bootstrap.workspace_path(config["output_root"]),
        components=components,
    )
    if limit:
        planned = planned[:limit]
    summary = {
        "experiment_id": config["experiment_id"],
        "track": config["track"],
        "dry_run": dry_run, "check_only": check_only,
        "n_conditions": len(conditions), "n_planned_runs": len(planned),
        "gate": gate, "validation_errors": errors,
        "plans": [plan.to_dict() for plan in planned],
        "components": components, "environment": environment,
        "plugin_registration": plugin, "registry": registry,
        "materialized_scenarios": dataset.materialized_scenarios,
    }
    if check_only or dry_run:
        return summary

    out_root = bootstrap.workspace_path(config["output_root"])
    analysis_root = bootstrap.workspace_path(config["analysis_root"])
    out_root.mkdir(parents=True, exist_ok=True)
    analysis_root.mkdir(parents=True, exist_ok=True)
    write_json(out_root / "gate_report.json", gate)
    write_json(out_root / "experiment_manifest.json", {
        "manifest_type": "odin_experiment.experiment_manifest.v1",
        "experiment_id": config["experiment_id"],
        "design_reference": config["design_reference"],
        "track": "V_synthetic_only",
        "research_position": "理论机制探索 / 模型实现验证 / 预警受控基准 / 治理反事实比较",
        "hypotheses": {
            "A": "M0–M5 逐层算子产生可区分的宏观意见轨迹",
            "B": "F0–F3 与 A0/A1/A2 在相同初态下改变曝光与意见演化",
            "C": "在相同预警触发与资源预算下，跨群体/跨议题桥接优于随机对照",
        },
        "estimands": [
            "Effect_M(k) = E[Y|M_k] - E[Y|M_0]",
            "Effect_F = E[Y|F_k] - E[Y|F0]",
            "ITT = E[Y|治理组] - E[Y|对照组]，按同 seed 配对",
        ],
        "scenario_matrix": [
            {key: value for key, value in item.items() if key != "summary"}
            for item in dataset.scenario_index["scenarios"]
        ],
        "conditions": [item.to_dict() for item in conditions],
        "seeds": config["seeds"],
        "master_seed": config["master_seed"],
        "n_rounds": config["n_rounds"],
        "data_versions": {
            "generator_version": dataset.build_manifest.get("generator_version"),
            "master_seed": dataset.build_manifest.get("master_seed"),
            "source": "synthetic_only/no_empirical_input",
        },
        "components": components,
        "environment": environment,
        "plugin_registration": plugin,
        "registry": registry,
        "config_hash": content_hash(config, length=24),
        "gates": gate,
        "conclusion_boundary": gate["conclusion_boundary"],
        "output_layout": {
            "runs": "output/unreal_data_output/V_synthetic_only/{scenario}/{condition}/run_{seed}/",
            "analysis": str(config["analysis_root"]),
        },
    })
    protocol.write_parameter_registry(
        dataset.parameter_registry, out_root / "parameter_registry.csv"
    )
    prepared = {
        "config": config, "dataset": dataset, "gate": gate, "environment": environment,
    }
    baseline: dict[str, Any] | None = None
    signals: list[dict[str, list[float]]] = []
    if config["warning"].get("calibrate_from_runs"):
        for plan in [item for item in planned
                     if item.condition.run_split == "calibration"]:
            result, _ = _run_one(
                plan, prepared, components=components,
                baseline=None, collect_only=True,
            )
            if result.status == "completed":
                signals.append(result.signals)
        if signals:
            baseline = analysis.derive_calibration_baseline(signals)
            write_json(out_root / "calibration_baseline.json", {
                "report_type": "odin_experiment.calibration_baseline.v1",
                "split": "calibration_runs_only",
                "n_runs": len(signals), "baseline": baseline,
                "note": "test/development seeds 未参与阈值选择",
            })

    results: list[RunResult] = []
    run_info: list[dict[str, Any]] = []
    for plan in planned:
        result, info = _run_one(
            plan, prepared, components=components,
            baseline=baseline, collect_only=False,
        )
        results.append(result)
        if info:
            run_info.append(info)
    paired_hashes: dict[str, set[str]] = {}
    for info in run_info:
        paired_hashes.setdefault(info["pair_id"], set()).add(info["initial_state_hash"])
    pairing_check = {
        pair_id: {"n_runs": len(hashes), "identical_initial_state": len(hashes) == 1}
        for pair_id, hashes in paired_hashes.items()
    }
    write_json(out_root / "pairing_check.json", {
        "report_type": "odin_experiment.pairing_check.v1",
        "note": "同 seed 的对照组必须从相同初态分叉",
        "pairs": pairing_check,
    })
    report = analysis.write_analysis(
        results, out_dir=analysis_root, config=config,
        control_condition_id=config["analysis"]["control_condition_id"],
        calibration_baseline=baseline, components=components,
        data_versions={
            "generator_version": str(dataset.build_manifest.get("generator_version")),
            "source": "synthetic_only/no_empirical_input",
        },
    )
    write_json(out_root / "experiment_summary.json", {
        "experiment_id": config["experiment_id"],
        "n_runs_total": len(results),
        "n_runs_completed": sum(1 for item in results if item.status == "completed"),
        "n_runs_blocked": sum(1 for item in results if item.status != "completed"),
        "calibration_baseline_available": baseline is not None,
        "pairing_check": pairing_check,
        "analysis_manifest": str(analysis_root / "analysis_manifest.json"),
    })
    summary.update({
        "n_runs_completed": sum(1 for item in results if item.status == "completed"),
        "analysis_report": report,
        "output_root": out_root.as_posix(),
        "analysis_root": analysis_root.as_posix(),
    })
    return summary
