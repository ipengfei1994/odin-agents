"""真实数据线实验编排：准入 → 规格冻结 → 校准 → 配对 Run → 输出 → 分析。

设计依据：v0.2 §8–§11、v0.3 第一部分与 §21.1 的 R/H 路线边界。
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

from .adapter import gate_report, load_real_dataset, observed_field_coverage
from .bundle import build_initial_snapshot
from .conditions import (
    condition_blocking_reasons,
    conditions_for_line,
    governance_config,
    resolve_dynamics,
)


def prepare(
    config_path: str | Path,
    *,
    line: str,
    verify_hashes: bool = True,
) -> dict[str, Any]:
    """只做规格与 Gate 检查，不写任何文件、不运行仿真。"""
    bootstrap.setup_imports(Path(__file__).resolve().parents[1])
    config = protocol.load_config(config_path)
    config = dict(config)
    config["track"] = config["track_by_line"][line]
    errors = protocol.validate_experiment_config(config)
    dataset = load_real_dataset(
        bootstrap.workspace_path(config["data_root"]), verify_hashes=verify_hashes
    )
    gate = gate_report(dataset, config, line)
    conditions = conditions_for_line(config, line)
    plans = protocol.build_run_plans(
        config, conditions, bootstrap.workspace_path(config["output_root"]),
        components=bootstrap.setup_imports(Path(__file__).resolve().parents[1]),
    )
    return {
        "config": config,
        "dataset": dataset,
        "gate": gate,
        "conditions": conditions,
        "plans": plans,
        "errors": errors,
        "field_coverage": observed_field_coverage(dataset),
    }


def _blocked_result(plan: protocol.RunPlan, reasons: Sequence[str]) -> RunResult:
    out_dir = Path(plan.out_dir)
    return RunResult(
        run_id=plan.run_id, plan=plan, out_dir=out_dir,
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
    reasons = condition_blocking_reasons(
        condition, line=prepared["line"], gate=prepared["gate"]
    )
    if not prepared["gate"]["allow_simulation"]:
        reasons = list(prepared["gate"]["blocking_reasons"]) or reasons
    if reasons:
        out_dir.mkdir(parents=True, exist_ok=True)
        write_json(out_dir / "run_status.json", {
            "run_id": plan.run_id,
            "condition_id": condition.condition_id,
            "status": "blocked",
            "blocking_reasons": reasons,
            "gate": prepared["gate"]["checks"],
        })
        return _blocked_result(plan, reasons), {}

    snapshot = build_initial_snapshot(
        dataset, config, line=prepared["line"],
        condition_id=condition.condition_id,
        scenario_id=condition.scenario_id, seed=plan.seed, pair_id=plan.pair_id,
        components=components,
    )
    initial_info = write_initial_bundle(snapshot.bundle, out_dir / "initial")
    state = to_initial_state(snapshot.bundle)
    cfg = resolve_dynamics(config, condition, plan.seed)
    signature = content_hash({
        "master_seed": config["master_seed"],
        "scenario_id": condition.scenario_id,
        "line": prepared["line"],
    }, length=24)
    with RunArtifacts(out_dir) as art:
        result = run_experiment(EngineInput(
            plan=plan, config=cfg, state=state,
            content_meta=snapshot.content_meta, role_types=snapshot.role_types,
            warning_cfg=config["warning"],
            governance_cfg=governance_config(config, condition),
            thresholds=config["thresholds"], artifacts=art,
            components=dict(components),
            data_versions=snapshot.metadata["data_versions"],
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
        "line": prepared["line"],
        "scenario_id": condition.scenario_id,
        "seed_id": plan.seed,
        "pair_id": plan.pair_id,
        "run_split": condition.run_split,
        "initial_state_hash": snapshot.initial_state_hash,
        "config_hash": cfg.config_hash(),
        "code_commit": prepared["environment"].get("git_commit"),
        "llm_version": "NONE_FOR_NUMERIC_BASELINE",
        "prompt_hash": None,
        "sampling_clock": "synchronous_round_t_to_t_plus_1",
        "data_versions": snapshot.metadata["data_versions"],
        "components": dict(components),
        "warning_threshold_version": result.params["warning_threshold_version"],
        "warning_calibrated": result.params["warning_calibrated"],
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
    line: str | None = None,
    dry_run: bool = False,
    check_only: bool = False,
    verify_hashes: bool = True,
    limit: int | None = None,
) -> dict[str, Any]:
    bootstrap.setup_imports(Path(__file__).resolve().parents[1])
    config = protocol.load_config(config_path)
    active_line = str(line or config["active_line"])
    config = dict(config)
    config["track"] = config["track_by_line"][active_line]
    errors = protocol.validate_experiment_config(config)
    if errors:
        raise ValueError("实验规格校验失败：" + "; ".join(errors))
    dataset = load_real_dataset(
        bootstrap.workspace_path(config["data_root"]), verify_hashes=verify_hashes
    )
    gate = gate_report(dataset, config, active_line)
    conditions = conditions_for_line(config, active_line)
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
        "line": active_line,
        "track": config["track"],
        "dry_run": dry_run,
        "check_only": check_only,
        "n_conditions": len(conditions),
        "n_planned_runs": len(planned),
        "gate": gate,
        "validation_errors": errors,
        "plans": [plan.to_dict() for plan in planned],
        "field_coverage": observed_field_coverage(dataset),
        "components": components,
        "environment": environment,
        "plugin_registration": plugin,
        "registry": registry,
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
        "hypotheses": {
            "H1": "A0 与 A1 参与后端在相同初态下改变意见轨迹（A1 需注入 LLM client）",
            "H2": "F0–F3 排序改变曝光结构，进而改变意见演化路径",
            "H3": "多域规则预警相较单指标获得更好的提前量—误报权衡",
            "H4": "桥接曝光治理改善群体分离且保护参与度/少数意见可见度",
        },
        "estimands": [
            "Effect_G = E[Y|A1] - E[Y|A0]",
            "Effect_F = E[Y|F_k] - E[Y|F0]",
            "预警效能 = P(事件 | 提前预警) 与提前量/误报权衡",
            "ITT = E[Y|治理组] - E[Y|对照组]，按同 seed 配对",
        ],
        "track": config["track"],
        "line": active_line,
        "conditions": [item.to_dict() for item in conditions],
        "seeds": config["seeds"],
        "master_seed": config["master_seed"],
        "n_rounds": config["n_rounds"],
        "data_versions": {
            "data_fingerprint": dataset.data_fingerprint,
            "snapshot_sha256": dataset.snapshot_sha256,
        },
        "components": components,
        "environment": environment,
        "plugin_registration": plugin,
        "registry": registry,
        "config_hash": content_hash(config, length=24),
        "gates": gate,
        "output_layout": {
            "runs": "output/real_data_output/{track}/{scenario}/{condition}/run_{seed}/",
            "analysis": str(config["analysis_root"]),
        },
    })
    protocol.write_parameter_registry(
        config["parameter_registry"], out_root / "parameter_registry.csv"
    )

    prepared = {
        "config": config, "dataset": dataset, "gate": gate,
        "line": active_line, "environment": environment,
    }
    # 第一阶段：calibration runs 只用 ≤t 的信号建立阈值基线，不参与效果评估。
    baseline: dict[str, Any] | None = None
    calibration_plans = [
        plan for plan in planned
        if plan.condition.run_split == "calibration"
    ]
    calibration_signals: list[dict[str, list[float]]] = []
    if config["warning"].get("calibrate_from_runs") and calibration_plans:
        for plan in calibration_plans:
            result, _ = _run_one(
                plan, prepared, components=components,
                baseline=None, collect_only=True,
            )
            if result.status == "completed":
                calibration_signals.append(result.signals)
        baseline = analysis.derive_calibration_baseline(calibration_signals)
        write_json(out_root / "calibration_baseline.json", {
            "report_type": "odin_experiment.calibration_baseline.v1",
            "split": "calibration_runs_only",
            "n_runs": len(calibration_signals),
            "baseline": baseline,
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
            "data_fingerprint": dataset.data_fingerprint,
            "snapshot_sha256": dataset.snapshot_sha256,
        },
    )
    write_json(out_root / "experiment_summary.json", {
        "experiment_id": config["experiment_id"],
        "line": active_line,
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
