"""Reproducible six-step Persona Generation Pipeline.

    Step 1 Ingestion      JSON / JSONL / CSV / Parquet
    Step 2 Normalization  pluggable DatasetAdapter -> odin.persona.v1
    Step 3 Deduplication  token Jaccard on background + expression_style
    Step 4 Generation     optional LLM enrichment (default: none)
    Step 5 Validation     V1-V9 gates
    Step 6 Export         JSONL + machine-readable run report

Usage
-----
    python -m odin_persona.pipeline --source demo --target-size 150 \
        --output data/library/personas.jsonl
    python -m odin_persona.pipeline --source real --manifest data/raw/manifest.json \
        --output data/library/personas.real.jsonl
    python -m odin_persona.pipeline --probe data/raw/spb_public_preview.jsonl
    python -m odin_persona.pipeline --verify-only --input data/library/personas.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .adapters import get_adapter
from .dedup import DEFAULT_SIMILARITY_THRESHOLD, deduplicate
from .demo_seed import DATASET_ID as DEMO_ID
from .demo_seed import DemoSeedAdapter, iter_demo_raw
from .generate import LLMEnricher, NullEnricher
from .io import detect_format, read_records, sha256_file, write_jsonl
from .rules import age_bucket
from .schema import PersonaRecord
from .validate import validate_library


@dataclass
class SourceSpec:
    adapter: str
    path: str
    target_size: int
    source_version: str
    source_verified: bool = False
    confidence_note: str | None = None


@dataclass
class PipelineConfig:
    source: str = "demo"
    manifest: list[SourceSpec] = field(default_factory=list)
    output: str = "data/library/personas.jsonl"
    report_path: str | None = None
    target_size: int = 150
    demo_seed: int = 20261115
    sample_seed: int = 20261115
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD
    enricher: str = "null"
    dry_run: bool = False


@dataclass
class PipelineReport:
    source: str
    steps: dict[str, Any]
    dedup: dict[str, Any]
    validation: dict[str, Any]
    output: str
    output_sha256: str | None
    passed: bool
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def stratified_sample(records: list[dict[str, Any]], size: int, seed: int) -> list[dict[str, Any]]:
    """Round-robin sampling over age buckets to protect population diversity."""
    if size <= 0 or len(records) <= size:
        return records[: max(size, 0)]
    rng = random.Random(seed)
    shuffled = list(records)
    rng.shuffle(shuffled)
    buckets: dict[str, list[dict[str, Any]]] = {}
    for record in shuffled:
        raw_age = record.get("age")
        try:
            key = age_bucket(int(raw_age)) or "unknown"
        except (TypeError, ValueError):
            key = "unknown"
        buckets.setdefault(key, []).append(record)
    keys = sorted(buckets)
    out: list[dict[str, Any]] = []
    while len(out) < size:
        progressed = False
        for key in keys:
            if buckets[key] and len(out) < size:
                out.append(buckets[key].pop(0))
                progressed = True
        if not progressed:
            break
    return out


def _ingest(cfg: PipelineConfig) -> tuple[list[tuple[str, list[dict[str, Any]], Any, str, bool, str | None]], dict[str, Any]]:
    groups: list[tuple[str, list[dict[str, Any]], Any, str, bool, str | None]] = []
    info: dict[str, Any] = {}
    if cfg.source == "demo":
        raws = list(iter_demo_raw(cfg.target_size, cfg.demo_seed))
        groups.append(("demo", raws, DemoSeedAdapter(), f"demo-seed-v1-r{cfg.demo_seed}", False, None))
        info = {
            "mode": "INTERNAL_TECHNICAL_DEMO",
            "records": len(raws),
            "source_dataset": DEMO_ID,
            "warning": "Procedural local fixture, NOT downloaded dataset data. Not for experiments.",
        }
    elif cfg.source == "real":
        info = {"mode": "real", "sources": []}
        for spec in cfg.manifest:
            raws = list(read_records(spec.path))
            sampled = stratified_sample(raws, spec.target_size, cfg.sample_seed)
            groups.append((spec.adapter, sampled, get_adapter(spec.adapter),
                           spec.source_version, spec.source_verified, spec.confidence_note))
            info["sources"].append({
                "adapter": spec.adapter,
                "path": spec.path,
                "format": detect_format(spec.path),
                "sha256": sha256_file(spec.path),
                "available": len(raws),
                "sampled": len(sampled),
                "source_version": spec.source_version,
                "source_verified": spec.source_verified,
            })
    else:
        raise ValueError(f"Unknown source mode: {cfg.source}")
    return groups, info


def run_pipeline(cfg: PipelineConfig) -> PipelineReport:
    steps: dict[str, Any] = {}
    warnings: list[str] = []

    # Step 1 - Ingestion
    groups, ingest_info = _ingest(cfg)
    steps["1_ingestion"] = ingest_info
    if cfg.source == "demo":
        warnings.append(ingest_info["warning"])

    # Step 2 - Normalization
    personas: list[PersonaRecord] = []
    normalize_info: dict[str, Any] = {"per_source": []}
    for name, raws, adapter, version, verified, note in groups:
        produced = 0
        for raw in raws:
            personas.append(adapter.normalize(raw, version, source_verified=verified, confidence_note=note))
            produced += 1
        normalize_info["per_source"].append({"adapter": name, "records": produced})
    normalize_info["total"] = len(personas)
    steps["2_normalization"] = normalize_info

    # Step 3 - Deduplication
    kept, dedup_report = deduplicate(personas, cfg.similarity_threshold)
    steps["3_deduplication"] = dedup_report.as_dict()

    # Step 4 - Persona Generation (optional enrichment)
    enricher = LLMEnricher() if cfg.enricher == "llm" else NullEnricher()
    enriched_count = 0
    if cfg.enricher == "llm":
        from llm.registry import build_llm_adapter
        llm = build_llm_adapter()
        updated: list[PersonaRecord] = []
        for persona in kept:
            result, new_steps = enricher.enrich(persona, llm)
            enriched_count += len(new_steps)
            updated.append(result)
        kept = updated
    steps["4_generation"] = {
        "enricher": enricher.name,
        "generated_fields": enriched_count,
        "note": "Default 'null' enricher keeps the library free of generated fields.",
    }

    # Step 5 - Validation
    validation = validate_library(kept, cfg.similarity_threshold)
    steps["5_validation"] = {
        "passed": validation.passed,
        "hard_gates": [c.code for c in validation.checks if c.code in validation.stats["hard_gates"]],
        "failures": {c.code: c.failures for c in validation.checks if c.failures},
    }

    # Step 6 - Export
    output_sha: str | None = None
    if validation.passed and not cfg.dry_run:
        out_path = Path(cfg.output)
        count = write_jsonl(out_path, (p.model_dump(mode="json") for p in kept))
        output_sha = sha256_file(out_path)
        steps["6_export"] = {"path": str(out_path), "records": count}
    else:
        steps["6_export"] = {
            "skipped": True,
            "reason": "validation failed" if not validation.passed else "dry_run",
        }

    report = PipelineReport(
        source=cfg.source,
        steps=steps,
        dedup=dedup_report.as_dict(),
        validation=validation.as_dict(),
        output=cfg.output,
        output_sha256=output_sha,
        passed=validation.passed,
        warnings=warnings,
    )
    report_path = cfg.report_path or str(Path(cfg.output).with_suffix(".report.json"))
    Path(report_path).parent.mkdir(parents=True, exist_ok=True)
    Path(report_path).write_text(json.dumps(report.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def probe(path: str) -> dict[str, Any]:
    """Phase 3 first deliverable: verify a downloaded file's header and checksum."""
    records = list(read_records(path))
    columns: set[str] = set()
    for record in records:
        columns.update(record.keys())
    return {
        "path": path,
        "format": detect_format(path),
        "rows": len(records),
        "columns": sorted(columns),
        "sha256": sha256_file(path),
        "first_record_keys": sorted(records[0].keys()) if records else [],
    }


def verify_only(path: str) -> dict[str, Any]:
    records = [PersonaRecord(**row) for row in read_records(path, fmt="jsonl")]
    result = validate_library(records)
    return {
        "path": path,
        "records": len(records),
        "sha256": sha256_file(path),
        "passed": result.passed,
        "stats": result.stats,
        "failures": {c.code: c.messages for c in result.checks if c.failures},
    }


def load_manifest(path: str) -> list[SourceSpec]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return [SourceSpec(**item) for item in payload["sources"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ODIN Persona Generation Pipeline")
    parser.add_argument("--source", choices=("demo", "real"), default="demo")
    parser.add_argument("--manifest", help="JSON manifest for --source real")
    parser.add_argument("--output", default="data/library/personas.jsonl")
    parser.add_argument("--report-path", default=None)
    parser.add_argument("--target-size", type=int, default=150)
    parser.add_argument("--demo-seed", type=int, default=20261115)
    parser.add_argument("--sample-seed", type=int, default=20261115)
    parser.add_argument("--similarity-threshold", type=float, default=DEFAULT_SIMILARITY_THRESHOLD)
    parser.add_argument("--enricher", choices=("null", "llm"), default="null")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--probe", help="Print format/columns/row count/sha256 for a raw file and exit")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--input", help="Persona JSONL to validate with --verify-only")
    args = parser.parse_args(argv)

    if args.probe:
        print(json.dumps(probe(args.probe), ensure_ascii=False, indent=2))
        return 0
    if args.verify_only:
        if not args.input:
            parser.error("--verify-only requires --input")
        result = verify_only(args.input)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["passed"] else 2

    manifest = load_manifest(args.manifest) if args.source == "real" else []
    if args.source == "real" and not manifest:
        parser.error("--source real requires --manifest with at least one source")

    cfg = PipelineConfig(
        source=args.source,
        manifest=manifest,
        output=args.output,
        report_path=args.report_path,
        target_size=args.target_size,
        demo_seed=args.demo_seed,
        sample_seed=args.sample_seed,
        similarity_threshold=args.similarity_threshold,
        enricher=args.enricher,
        dry_run=args.dry_run,
    )
    report = run_pipeline(cfg)
    summary = {
        "passed": report.passed,
        "source": report.source,
        "records": report.validation["record_count"],
        "dedup_removed": report.dedup["removed"],
        "output": report.output,
        "output_sha256": report.output_sha256,
        "warnings": report.warnings,
        "validation_failures": report.steps["5_validation"]["failures"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if report.passed else 2


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["SourceSpec", "PipelineConfig", "PipelineReport", "stratified_sample",
           "run_pipeline", "probe", "verify_only", "load_manifest", "main"]
