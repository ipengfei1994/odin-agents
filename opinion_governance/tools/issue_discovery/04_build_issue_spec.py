#!/usr/bin/env python3
"""ODIN 议题流水线 / Step 04: 生成供 M01 加载的 IssueSpec bundle 与三维维度 Schema.

输入（由 02/03 生成，位于 opinion_governance/data/）:
  data/output/issue_discovery/v2/issue_database.csv
  data/output/issue_discovery/v2/issue_corpus.jsonl
  data/intermediate/issue_discovery/run_stats.json

输出:
  data/issue_content/issue_spec_bundle.json
  data/issue_content/dimension_schema_abc_3d.v1.json
  data/issue_content/issue_corpus.jsonl
  data/issue_content/issue_index.csv
  data/issue_content/manifest.json
  configs/issues/dimension_schema_abc_3d.yaml
  configs/issues/generated/<issue_id>.yaml
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
V2 = ROOT / "data" / "output" / "issue_discovery" / "v2"
INTERIM = ROOT / "data" / "intermediate" / "issue_discovery"
DEST = ROOT / "data" / "issue_content"
CONFIG_ISSUES = ROOT / "configs" / "issues"
GENERATED = CONFIG_ISSUES / "generated"

DIMENSION_SCHEMA_ID = "ODIN-DS-ABC-3D"
DIMENSION_SCHEMA_VERSION = "1.0.0"
DIMENSIONS = [
    {
        "index": 0,
        "key": "belief_stance",
        "name": "belief_stance",
        "label": "认知立场",
        "description": "认为该议题主张是否成立/应采纳；-1 认为不成立，+1 认为成立",
        "min_value": -1.0,
        "max_value": 1.0,
        "weight": 0.4,
        "evidence_status": "assumed_experimental_construct",
        "anchors": {"-1.0": "认为主张不成立", "0.0": "不确定", "1.0": "认为主张成立"},
    },
    {
        "index": 1,
        "key": "affective_stance",
        "name": "affective_stance",
        "label": "情感立场",
        "description": "对该议题对象的好恶；-1 强烈反感，+1 强烈认同",
        "min_value": -1.0,
        "max_value": 1.0,
        "weight": 0.3,
        "evidence_status": "assumed_experimental_construct",
        "anchors": {"-1.0": "强烈反感", "0.0": "中性", "1.0": "强烈认同"},
    },
    {
        "index": 2,
        "key": "behavioral_stance",
        "name": "behavioral_stance",
        "label": "行为立场",
        "description": "是否愿意支持/参与/抵制；-1 强烈反对，+1 积极支持",
        "min_value": -1.0,
        "max_value": 1.0,
        "weight": 0.3,
        "evidence_status": "assumed_experimental_construct",
        "anchors": {"-1.0": "强烈反对/抵制", "0.0": "不行动", "1.0": "积极支持/参与"},
    },
]

DEFAULT_ISSUE_ID = "ODIN-IS-000156"
CHINESE_ISSUE_ID = "ODIN-IS-000156-ZH"
CHINESE_TITLE = "是否应取消校服制度？"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_json(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        if pd.isna(value):
            return default
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default


def as_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        if pd.isna(value):
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def as_int(value: Any, default: int = 0) -> int:
    try:
        if pd.isna(value):
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def dimension_schema_payload() -> dict[str, Any]:
    return {
        "schema_id": DIMENSION_SCHEMA_ID,
        "schema_version": DIMENSION_SCHEMA_VERSION,
        "name": "ODIN 三维态度向量（ABC）",
        "description": (
            "认知/情感/行为三维立场。三维均为实验构念，不是从 favor/against 标签推导的测量值；"
            "三条轴统一使用 [-1,1]，因此 sptin4 的全局 opinion_min/opinion_max 仍然适用。"
        ),
        "dimensions": DIMENSIONS,
        "distance": {"type": "weighted_euclidean", "normalization": "none_same_range"},
        "constraints": {"ordered": True, "sum_weights": 1.0},
        "provenance": {
            "note": "外部议题 Schema；仿真代码不得硬编码具体议题维度",
            "evidence_status": "assumed_experimental_construct",
        },
    }


def dimension_schema_yaml() -> dict[str, Any]:
    """M01 DimensionSchema 只接受 name/label/description/min/max 五个字段。"""
    return {
        "schema_version": DIMENSION_SCHEMA_VERSION,
        "schema_id": DIMENSION_SCHEMA_ID,
        "dimensions": [
            {
                "name": item["name"],
                "label": item["label"],
                "description": item["description"],
                "min_value": item["min_value"],
                "max_value": item["max_value"],
            }
            for item in DIMENSIONS
        ],
    }


def build_issue_record(row: Any, rank: int) -> dict[str, Any]:
    issue_id = str(row["issue_id"])
    issue_key = str(row["issue_key"])
    title = str(row["standardized_title"])
    core_question = str(row["core_question"])
    variants = load_json(row.get("language_variants"), {})
    available = load_json(row.get("available_languages"), [row.get("language")])
    # bundle 只保留语言变体的计数元信息；代表文本在 issue_corpus.jsonl。
    variant_meta = {
        language: {
            key: value
            for key, value in (variant or {}).items()
            if key in {"question", "evidence_count", "unique_text_count", "stance_counts", "source_rows"}
        }
        for language, variant in variants.items()
    }
    counts = {
        "favor": as_int(row["favor_count"]),
        "against": as_int(row["against_count"]),
        "neutral": as_int(row["neutral_count"]),
        "unknown": as_int(row["unknown_count"]),
    }
    semantics = str(row["stance_semantics"])
    return {
        "rank": rank,
        "issue_id": issue_id,
        "issue_key": issue_key,
        "legacy_issue_id": str(row.get("legacy_issue_id") or issue_id),
        "source_topic_id": None if pd.isna(row.get("source_topic_id")) else str(row.get("source_topic_id")),
        "standardized_title": title,
        "core_question": core_question,
        "core_question_generated": as_bool(row["core_question_generated"]),
        "core_question_rule_id": str(row["core_question_rule_id"]),
        "issue_description": str(row["issue_description"]),
        "issue_description_generated": True,
        "domain": str(row["domain"]),
        "primary_language": str(row["language"]),
        "available_languages": available,
        "language_variants": variant_meta,
        "dimension_schema_ref": DIMENSION_SCHEMA_ID,
        "dimension_schema_version": DIMENSION_SCHEMA_VERSION,
        "context_timeline": [],
        "context_timeline_status": "undated_no_source_field",
        "stance_evidence": {
            "type": "issue_level_stance_distribution_evidence",
            "grain": "dedup_text_stance_pair",
            "evidence_count": as_int(row["evidence_count"]),
            "unique_text_count": as_int(row["unique_text_count"]),
            "labels": ["favor", "against", "neutral"] if counts["neutral"] > 0 else ["favor", "against"],
            "stance_counts": counts,
            "stance_proportions": {
                "favor": as_float(row["stance_proportion_favor"]),
                "against": as_float(row["stance_proportion_against"]),
                "neutral": as_float(row["stance_proportion_neutral"]),
            },
            "stance_entropy": None if pd.isna(row["stance_entropy"]) else as_float(row["stance_entropy"]),
            "entropy_definition": "H=-Σ p(k) ln p(k), k∈{favor,against,neutral}; 排除 unknown",
            "entropy_caveat": "立场熵不等于极化程度; 社媒/论坛发言比例不代表社会总体人口意见比例",
            "distribution_shape": str(row["stance_distribution_shape"]),
            "shape_caveat": "离散三分类标签无法判定连续意见分布形态",
            "semantics": semantics,
            "annotation_type": str(row["annotation_type"]),
            "annotation_note": str(row["annotation_note"]),
            "comparable_across_issues": semantics != "two_opposing_sides_relative",
            "stance_label_origin": str(row["stance_label_origin"]),
            "model_inferred_labels": as_bool(row["model_inferred_labels"]),
            "agent_initial_opinions": None,
            "agent_initial_opinions_note": "本包不提供、不推断、不初始化任何 Agent 意见值",
        },
        "initialization": {
            "owner": "M03_experiment_config",
            "use_stance_evidence_for_initialization": False,
            "note": "初始意见由 M03 按维度独立设定；议题包只提供筛选与描述证据",
        },
        "data_source": {
            "dataset": str(row["source_dataset"]),
            "url": str(row["source_url"]),
            "paper": str(row["source_paper"]),
            "license": str(row["license"]),
            "license_status": str(row["license_status"]),
            "file_sha256_reference": "data/raw/issue_discovery/source_manifest.json",
            "evidence_locator": f"data/output/issue_discovery/v2/issue_evidence.jsonl#{issue_id}",
            "corpus_locator": "data/issue_content/issue_corpus.jsonl",
        },
        "evaluation": {
            "score_100_conservative": as_float(row["score_100"]),
            "score_normalized_by_available_weight": as_float(
                row["score_normalized_by_available_weight"]
            ),
            "max_available_weight": as_int(row["max_available_weight"]),
            "grade": str(row["grade"]),
            "admission_status": str(row["admission_status"]),
            "gate_failures": load_json(row.get("gate_failures"), []),
            "B3_status": "NA (缺连续意见数据)",
        },
        "provenance": {
            "pipeline_version": "2.0.0",
            "cluster_size": as_int(row.get("cluster_size"), 1),
            "merged_source_datasets": load_json(row.get("merged_source_datasets"), []),
        },
    }


def select_primary(records: list[dict[str, Any]], limit: int = 150) -> list[str]:
    eligible = [
        record
        for record in records
        if record["evaluation"]["admission_status"] == "pass"
        and record["evaluation"]["score_100_conservative"] >= 75
        and record["stance_evidence"]["evidence_count"] >= 20
    ]
    eligible.sort(
        key=lambda record: (
            -record["evaluation"]["score_100_conservative"],
            -record["stance_evidence"]["evidence_count"],
            record["issue_id"],
        )
    )
    return [record["issue_id"] for record in eligible[:limit]]


def write_issue_yaml(record: dict[str, Any], path: Path, *, issue_id: str | None = None,
                     title: str | None = None, description: str | None = None) -> None:
    evidence = record["stance_evidence"]
    payload = {
        "schema_version": "1.0",
        "issue_id": issue_id or record["issue_id"],
        "dimension_schema_ref": DIMENSION_SCHEMA_ID,
        "title": title or record["standardized_title"],
        "description": description or (
            f"{record['core_question']} | issue_key={record['issue_key']} | "
            f"source={record['data_source']['dataset']} | "
            f"evidence_pairs={evidence['evidence_count']} | "
            f"score={record['evaluation']['score_100_conservative']} | "
            f"B3=NA"
        ),
        "context_timeline": [],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def main() -> int:
    database_path = V2 / "issue_database.csv"
    corpus_path = V2 / "issue_corpus.jsonl"
    if not database_path.exists():
        raise FileNotFoundError(f"缺少 {database_path}；请先运行 02_build_issues.py")

    frame = pd.read_csv(database_path, low_memory=False)
    frame = frame[frame["evaluation_eligible"].map(as_bool)].copy()
    frame = frame.sort_values(
        ["score_100", "evidence_count"], ascending=[False, False], kind="mergesort"
    )
    records = [build_issue_record(row, rank) for rank, (_, row) in enumerate(frame.iterrows(), 1)]
    primary_ids = select_primary(records)
    primary_set = set(primary_ids)
    for record in records:
        record["selection_tier"] = "recommended_primary" if record["issue_id"] in primary_set else (
            "recommended" if record["evaluation"]["admission_status"] == "pass"
            and record["evaluation"]["score_100_conservative"] >= 75
            else "eligible"
        )

    DEST.mkdir(parents=True, exist_ok=True)
    GENERATED.mkdir(parents=True, exist_ok=True)
    for stale in GENERATED.glob("*.yaml"):
        stale.unlink()

    schema = dimension_schema_payload()
    schema_path = DEST / "dimension_schema_abc_3d.v1.json"
    schema_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")

    (CONFIG_ISSUES / "dimension_schema_abc_3d.yaml").write_text(
        yaml.safe_dump(dimension_schema_yaml(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    stats = json.loads((INTERIM / "run_stats.json").read_text(encoding="utf-8"))
    bundle = {
        "bundle_name": "ODIN issue spec bundle",
        "bundle_version": "2.0.0",
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "issue_database": "data/output/issue_discovery/v2/issue_database.csv",
            "issue_corpus": "data/issue_content/issue_corpus.jsonl",
            "pipeline_version": "2.0.0",
            "source_manifest_sha256": stats.get("source_manifest_sha256"),
        },
        "counts": {
            "bundle_issues": len(records),
            "recommended_full": sum(
                1 for record in records
                if record["evaluation"]["admission_status"] == "pass"
                and record["evaluation"]["score_100_conservative"] >= 75
            ),
            "recommended_primary": len(primary_ids),
            "languages": stats.get("language_counts", {}),
            "multi_language_issues": stats.get("multi_language_issue_count", 0),
        },
        "dimension_schema": {
            "schema_id": DIMENSION_SCHEMA_ID,
            "schema_version": DIMENSION_SCHEMA_VERSION,
            "uri": "data/issue_content/dimension_schema_abc_3d.v1.json",
            "dimensions": [item["name"] for item in DIMENSIONS],
            "evidence_status": "assumed_experimental_construct",
        },
        "initialization": {
            "owner": "M03_experiment_config",
            "use_stance_evidence_for_initialization": False,
            "note": "不同初始分布（单峰/对称双峰/非对称双峰/多峰/多维相关/混合异质）是不同实验，不得混用",
        },
        "recommended_primary_ids": primary_ids,
        "issues": records,
    }
    bundle_path = DEST / "issue_spec_bundle.json"
    bundle_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")

    if corpus_path.exists():
        # 只交付推荐议题的语料；全量语料仍保留在 v2 输出目录（gitignored）。
        wanted = {
            record["issue_id"] for record in records
            if record["selection_tier"] in {"recommended_primary", "recommended"}
        }
        with corpus_path.open(encoding="utf-8") as source, (DEST / "issue_corpus.jsonl").open(
            "w", encoding="utf-8"
        ) as target:
            for line in source:
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if payload.get("issue_id") in wanted:
                    target.write(line)

    with (DEST / "issue_index.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "issue_id", "issue_key", "standardized_title", "primary_language",
                "available_languages", "domain", "evidence_count", "score_100",
                "grade", "selection_tier",
            ],
        )
        writer.writeheader()
        for record in records:
            writer.writerow({
                "issue_id": record["issue_id"],
                "issue_key": record["issue_key"],
                "standardized_title": record["standardized_title"],
                "primary_language": record["primary_language"],
                "available_languages": "|".join(record["available_languages"]),
                "domain": record["domain"],
                "evidence_count": record["stance_evidence"]["evidence_count"],
                "score_100": record["evaluation"]["score_100_conservative"],
                "grade": record["evaluation"]["grade"],
                "selection_tier": record["selection_tier"],
            })

    by_id = {record["issue_id"]: record for record in records}
    generated = 0
    for record in records:
        if record["evaluation"]["admission_status"] != "pass":
            continue
        if record["evaluation"]["score_100_conservative"] < 75:
            continue
        write_issue_yaml(record, GENERATED / f"{record['issue_id']}.yaml")
        generated += 1

    default_record = by_id.get(DEFAULT_ISSUE_ID)
    if default_record is not None:
        write_issue_yaml(default_record, CONFIG_ISSUES / "issue_odin_is_000156.yaml")
        write_issue_yaml(
            default_record,
            CONFIG_ISSUES / "issue_odin_is_000156_zh.yaml",
            issue_id=CHINESE_ISSUE_ID,
            title=CHINESE_TITLE,
            description=(
                f"{CHINESE_TITLE}（由 {DEFAULT_ISSUE_ID} 派生的人工翻译表述；"
                "证据统计仍来自英文语料，不声称中文独立标注）"
            ),
        )

    qa_source = ROOT / "data" / "logs" / "issue_discovery" / "qa_report.json"
    qa_target = DEST / "qa_report.json"
    if qa_source.exists():
        qa_target.write_text(qa_source.read_text(encoding="utf-8"), encoding="utf-8")

    mapping_path = DEST / "mappings" / "xstance_question_map.json"
    manifest = {
        "generated_at_utc": bundle["generated_at_utc"],
        "bundle_path": "data/issue_content/issue_spec_bundle.json",
        "dimension_schema_path": "data/issue_content/dimension_schema_abc_3d.v1.json",
        "corpus_path": "data/issue_content/issue_corpus.jsonl",
        "xstance_question_map_path": "data/issue_content/mappings/xstance_question_map.json",
        "qa_report_path": "data/issue_content/qa_report.json",
        "bundle_sha256": sha256_file(bundle_path),
        "dimension_schema_sha256": sha256_file(schema_path),
        "xstance_question_map_sha256": (
            sha256_file(mapping_path) if mapping_path.exists() else None
        ),
        "qa_report_sha256": sha256_file(qa_target) if qa_target.exists() else None,
        "counts": bundle["counts"],
        "generated_issue_yaml": generated,
    }
    (DEST / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(json.dumps({
        "bundle": str(bundle_path),
        "issues": len(records),
        "recommended_primary": len(primary_ids),
        "generated_yaml": generated,
        "dimension_schema": str(schema_path),
    }, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
