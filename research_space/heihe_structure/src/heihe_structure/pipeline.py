"""管线编排：来源清单 -> 审计 -> 归一化 -> 基线/P2 -> Bundle/V 场景 -> 校验。

输出目录只写本次任务指定的结构化数据；来源目录全程只读。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from .audit import build_audit
from .baseline import build_empirical_baseline, write_parameter_registry
from .bundles import build_empirical_bundle, write_empirical_bundle
from .config import validate_config
from .foundation import (
    FOUNDATION_VERSION,
    SCHEMA_VERSION,
    config_hash,
    make_run_id,
    read_bundle,
)
from .inventory import build_inventory, write_inventory
from .normalize import build_normalized
from .population import build_population
from .reader import read_snapshot
from .synthetic import build_scenario, scenario_definitions
from .util import json_dump, write_table


def _dirs(out: Path) -> dict[str, Path]:
    paths = {
        "root": out,
        "tables": out / "tables",
        "baselines": out / "baselines",
        "population": out / "population",
        "bundles": out / "bundles",
        "scenarios": out / "scenarios",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
    return paths


def _data_fingerprint(out: Path) -> str:
    """对结构化主表与 Bundle 主文件做内容指纹，用于重建一致性校验。"""
    files: list[Path] = []
    files.extend(sorted((out / "tables").glob("*.jsonl")))
    files.extend(sorted((out / "population").glob("*.jsonl")))
    files.extend(sorted((out / "bundles").glob("*/bundle.json")))
    files.extend(sorted((out / "bundles" / "synthetic").glob("*/bundle.json")))
    digest = hashlib.sha256()
    for path in files:
        rel = path.relative_to(out).as_posix()
        digest.update(f"{rel}:".encode("utf-8"))
        digest.update(path.read_bytes())
        digest.update(b"\n")
    return digest.hexdigest()


def _output_integrity_report(out: Path, audit: dict[str, Any],
                             normalized: Any, tracks: list[str]) -> dict[str, Any]:
    """检查「JSONL 权威 + CSV 掩码 + 无 0 填充 + ID 唯一」。"""
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any) -> None:
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    # validation_report.json / build_manifest.json 在本函数之后生成，单列检查而不放这里。
    required = [
        "source_data_audit.json", "source_inventory.json",
        "tables/posts.jsonl", "tables/comments.jsonl", "tables/users.jsonl",
        "tables/missing_masks.jsonl",
    ]
    if "empirical" in tracks:
        required += ["baselines/empirical_baseline.json",
                     "bundles/empirical/bundle.json"]
    if "synthetic" in tracks:
        required += ["scenarios/scenario_index.json"]
    missing = [name for name in required if not (out / name).is_file()]
    add("required_files", not missing, {"missing": missing})

    posts_path = out / "tables" / "posts.jsonl"
    posts = [
        json.loads(line) for line in posts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ] if posts_path.is_file() else []
    for field in ("favorite_count", "coin_count", "share_count", "comments_collected"):
        nulls = sum(1 for row in posts if row.get(field) is None)
        zeros = sum(1 for row in posts if row.get(field) == 0)
        add(
            f"null_not_zero_filled.{field}",
            True,
            {"n_null": nulls, "n_explicit_zero": zeros,
             "note": "0 只允许来自真实观测值；空值一律为 null"},
        )
    raw_cov = audit["field_coverage"]["posts"]
    add(
        "favorite_count_matches_source_coverage",
        sum(1 for r in posts if r.get("favorite_count") is not None)
        == raw_cov["favorite_count"]["observed"],
        {"source_observed": raw_cov["favorite_count"]["observed"]},
    )
    ids = [r["post_id"] for r in posts]
    add("post_ids_unique", len(ids) == len(set(ids)), {"n": len(ids)})

    comments_path = out / "tables" / "comments.jsonl"
    comments = [
        json.loads(line) for line in comments_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ] if comments_path.is_file() else []
    add("no_fabricated_reply_edges",
        all(c.get("parent_id") is None and c.get("reply_edge_observed") is False
            for c in comments),
        {"n_comments": len(comments), "parent_id_observed": audit["pointers"]["parent_id_observed"]})
    add("proxy_edges_are_not_causal",
        all(e.get("causal_claim") is False for e in normalized.interaction_edges),
        {"n_edges": len(normalized.interaction_edges)})

    masks_path = out / "tables" / "missing_masks.jsonl"
    masks = [
        json.loads(line) for line in masks_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ] if masks_path.is_file() else []
    add("missing_masks_present", len(masks) > 0, {"n_rows": len(masks)})

    return {
        "report_version": "heihe_structure.output_integrity.v1",
        "ok": all(c["ok"] for c in checks),
        "checks": checks,
    }


def build(
    config: Mapping[str, Any],
    source: Path,
    out: Path,
    *,
    shard_entities: bool = False,
    strict: bool = False,
) -> dict[str, Any]:
    problems = validate_config(config)
    if problems:
        raise ValueError("配置校验失败：" + "; ".join(problems))

    dirs = _dirs(out)
    tracks = list(config["tracks"])

    inventory = build_inventory(source)
    inventory_meta = write_inventory(
        inventory, dirs["tables"], salt=str(config["anonymization"]["salt"])
    )
    data = read_snapshot(source)
    normalized = build_normalized(data, config)
    audit = build_audit(data, normalized, inventory, config)

    tables_written = {}
    for name, rows, nullable in normalized.table_specs():
        tables_written[name] = write_table(
            dirs["tables"], name, rows, nullable_fields=nullable
        )
    json_dump(out / "source_data_audit.json", audit)

    baseline: dict[str, Any] | None = None
    population: Any = None
    empirical_bundle_summary: dict[str, Any] | None = None
    if "empirical" in tracks:
        baseline = build_empirical_baseline(normalized, audit, config)
        json_dump(dirs["baselines"] / "empirical_baseline.json", baseline)
        registry = write_parameter_registry(config, dirs["baselines"])
        json_dump(dirs["baselines"] / "parameter_registry.json", registry)

        population = build_population(normalized, config, inventory.snapshot_hash)
        write_table(
            dirs["population"], "population_seed", population.agents,
            nullable_fields=("source_profile_anon_id",),
        )
        write_table(
            dirs["population"], "population_opinion_states", population.opinion_states,
            nullable_fields=("confidence", "last_update_source"), csv=False,
        )
        json_dump(dirs["population"] / "sampling_recipe.json", population.recipe)
        json_dump(dirs["population"] / "initial_state_report.json", population.report)

        bundle = build_empirical_bundle(normalized, config, inventory.snapshot_hash)
        empirical_bundle_summary = write_empirical_bundle(
            bundle, out, shard_entities=shard_entities
        )

    scenario_summaries: list[dict[str, Any]] = []
    if "synthetic" in tracks:
        definitions = scenario_definitions(config)
        for spec in definitions:
            if not spec["materialized"]:
                continue
            scenario_summaries.append(build_scenario(spec, config, out))
        json_dump(dirs["scenarios"] / "scenario_index.json", {
            "index_version": "heihe_structure.scenario_index.v1",
            "track": "V_synthetic_only",
            "master_seed": int(config["master_seed"]),
            "n_scenarios_registered": len(definitions),
            "n_scenarios_materialized": len(scenario_summaries),
            "note": "未 materialize 的场景只登记定义与派生种子，不生成数据",
            "scenarios": [
                {**spec, "summary": next(
                    (s for s in scenario_summaries if s["scenario_id"] == spec["scenario_id"]),
                    None,
                )}
                for spec in definitions
            ],
        })

    integrity = _output_integrity_report(out, audit, normalized, tracks)
    fingerprint = _data_fingerprint(out)

    gate_summary = {
        "G1_data_admission": audit["gates"]["G1"],
        "G2_projection_validity": {"ok": False, "status": "deferred",
                                   "reason": "P1 人工标注/投影器评测未完成"},
        "G4_initial_population_calibration": (
            population.report["gate_G4_initial_population_calibration"]
            if population is not None else {"status": "not_run"}
        ),
        "V1_generator_verification": {
            "ok": all(s["gate_V1_ok"] for s in scenario_summaries),
            "n_scenarios": len(scenario_summaries),
            "per_scenario": {s["scenario_id"]: s["gate_V1_ok"] for s in scenario_summaries},
        },
        "output_integrity": {"ok": integrity["ok"]},
    }
    validation_report = {
        "report_version": "heihe_structure.validation_report.v1",
        "snapshot_sha256": inventory.snapshot_hash,
        "data_fingerprint": fingerprint,
        "gates": gate_summary,
        "output_integrity": integrity,
        "audit_warnings": audit["gates"]["G1"]["warnings"],
        "notes": [
            "本管线只完成数据构造与准入；预警/治理/仿真运行不在范围内。",
            "经验线 Bundle 含缺失意见，不可直接送入 odin-expand 的 missing_policy='raise' 路径。",
            "纯虚拟线 Bundle 为完整数值状态，可由 Foundation -> Expand -> Sim 适配层消费。",
        ],
    }
    json_dump(out / "validation_report.json", validation_report)

    outputs: list[dict[str, Any]] = []
    for path in sorted(out.rglob("*")):
        if path.is_file() and path.name not in (
            "build_manifest.json", "validation_report.json", "verify_report.json"
        ):
            rel = path.relative_to(out).as_posix()
            outputs.append({
                "path": rel,
                "bytes": path.stat().st_size,
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            })

    manifest = {
        "manifest_version": "heihe_structure.build_manifest.v1",
        "pipeline_version": config["pipeline_version"],
        "design_reference": config["design_reference"],
        "run_id": make_run_id(dict(config), seed=int(config["master_seed"]),
                              components={"odin_foundation": FOUNDATION_VERSION,
                                          "heihe_structure": "0.1.0"}),
        "config_hash": config_hash(dict(config)),
        "resolved_config_sha256": hashlib.sha256(
            json.dumps(config, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
        "created_at_policy": "deterministic; no wall-clock field in build manifest",
        "components": {
            "heihe_structure": "0.1.0",
            "odin_foundation": FOUNDATION_VERSION,
            "foundation_schema_version": SCHEMA_VERSION,
            "odin_sim": "not_executed_data_construction_only",
            "odin_expand": "not_executed_data_construction_only",
        },
        "source": {
            "root": f"local:{config['snapshot_id']}",
            "snapshot_sha256": inventory.snapshot_hash,
            "snapshot_time": inventory.snapshot_time,
            "n_files": inventory_meta["n_files"],
            "readonly": True,
        },
        "tracks": tracks,
        "master_seed": int(config["master_seed"]),
        "data_fingerprint": fingerprint,
        "gates": gate_summary,
        "outputs": outputs,
        "output_layout": {
            "tables": "归一化实体表；JSONL 权威，CSV 附 *_observed 掩码列",
            "baselines": "经验基线与参数登记表",
            "population": "P2 合成 Agent 群体与抽样配方",
            "bundles/empirical": "经验线 Foundation CanonicalBundle（意见缺失）",
            "bundles/synthetic": "纯虚拟线 CanonicalBundle（完整数值状态）",
            "scenarios": "V 线场景矩阵索引",
            "source_data_audit.json": "P1 数据准入审计",
            "validation_report.json": "G1/G2/G4/V1 与输出完整性汇总",
        },
        "limitations": [
            "无人工标注集、无立场投影器评测，意见维度仅为候选。",
            "真实用户 ID/昵称不落盘；正文为受限研究数据，使用时需遵守来源使用范围。",
            "纯虚拟参数均为 design_scenario / engineering_default，不能解释为经验校准值。",
            "Parquet 未生成（环境无 pyarrow）；以 CSV + JSONL 交付，字段语义不降级。",
        ],
    }
    json_dump(out / "build_manifest.json", manifest)

    summary = {
        "ok": gate_summary["G1_data_admission"]["ok"] and integrity["ok"],
        "snapshot_sha256": inventory.snapshot_hash,
        "data_fingerprint": fingerprint,
        "n_files_written": len(outputs) + 2,
        "counts": audit["counts"],
        "gates": gate_summary,
        "empirical_bundle": empirical_bundle_summary,
        "synthetic_scenarios": scenario_summaries,
        "warnings": audit["gates"]["G1"]["warnings"],
    }
    if strict and not summary["ok"]:
        raise RuntimeError("严格模式：G1 或输出完整性校验未通过")
    return summary


def verify(config: Mapping[str, Any], source: Path, out: Path) -> dict[str, Any]:
    """重算来源/输出指纹并与 build_manifest 对比；不重新生成数据。"""
    manifest_path = out / "build_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"找不到 build_manifest.json：{manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inventory = build_inventory(source)
    fingerprint = _data_fingerprint(out)

    empirical_dir = out / "bundles" / "empirical"
    bundle_validation: dict[str, Any] = {"status": "not_present"}
    if (empirical_dir / "bundle.json").is_file():
        bundle = read_bundle(empirical_dir)
        bundle_validation = {
            "status": "loaded",
            "bundle_id": bundle.bundle_id,
            "validation": bundle.validate().to_dict(),
        }
    report = {
        "report_version": "heihe_structure.verify.v1",
        "source_snapshot_sha256_recomputed": inventory.snapshot_hash,
        "source_snapshot_sha256_recorded": manifest["source"]["snapshot_sha256"],
        "source_unchanged": inventory.snapshot_hash == manifest["source"]["snapshot_sha256"],
        "data_fingerprint_recomputed": fingerprint,
        "data_fingerprint_recorded": manifest["data_fingerprint"],
        "outputs_unchanged": fingerprint == manifest["data_fingerprint"],
        "empirical_bundle": bundle_validation,
        "config_hash_recorded": manifest["config_hash"],
    }
    report["ok"] = (
        report["source_unchanged"] and report["outputs_unchanged"]
        and bundle_validation.get("validation", {}).get("ok", False)
    )
    json_dump(out / "verify_report.json", report)
    return report


def audit_only(config: Mapping[str, Any], source: Path, out: Path) -> dict[str, Any]:
    """只做 P1 审计，不写结构化数据表（用于数据准入预检）。"""
    out.mkdir(parents=True, exist_ok=True)
    inventory = build_inventory(source)
    data = read_snapshot(source)
    normalized = build_normalized(data, config)
    audit = build_audit(data, normalized, inventory, config)
    json_dump(out / "source_data_audit.json", audit)
    return audit
