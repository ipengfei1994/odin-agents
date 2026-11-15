import json
from pathlib import Path

import pytest

from odin_persona.pipeline import (
    PipelineConfig,
    load_manifest,
    probe,
    run_pipeline,
    stratified_sample,
    verify_only,
)

ROOT = Path(__file__).resolve().parents[1]
FULL_RAW = ROOT / "data/raw/spb_2508_full.jsonl"
FULL_SHA = "4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5"


def test_demo_pipeline_dry_run(tmp_path):
    cfg = PipelineConfig(
        source="demo",
        target_size=12,
        dry_run=True,
        output=str(tmp_path / "personas.jsonl"),
        report_path=str(tmp_path / "report.json"),
    )
    report = run_pipeline(cfg)
    assert report.passed
    assert report.steps["1_ingestion"]["records"] == 12
    assert report.steps["4_generation"]["generated_fields"] == 0
    assert report.validation["record_count"] == 12
    assert not Path(cfg.output).exists()
    assert json.loads(Path(cfg.report_path).read_text(encoding="utf-8"))["passed"] is True


def test_real_pipeline_on_public_preview(tmp_path):
    """Historical 25-line preview manifest, kept for reproducibility."""
    manifest = load_manifest(str(ROOT / "data/raw/manifest.preview.json"))
    cfg = PipelineConfig(
        source="real",
        manifest=manifest,
        dry_run=True,
        output=str(tmp_path / "preview.jsonl"),
        report_path=str(tmp_path / "report.json"),
    )
    report = run_pipeline(cfg)
    assert report.passed
    assert report.validation["record_count"] == 25
    source_info = report.steps["1_ingestion"]["sources"][0]
    assert source_info["available"] == 25
    assert len(source_info["sha256"]) == 64
    assert source_info["source_verified"] is False


@pytest.mark.skipif(not FULL_RAW.exists(), reason="full SPB file not downloaded")
def test_real_pipeline_on_full_spb(tmp_path):
    """The delivered real library manifest must produce 150 VERIFIED records."""
    manifest = load_manifest(str(ROOT / "data/raw/manifest.json"))
    cfg = PipelineConfig(
        source="real",
        manifest=manifest,
        dry_run=True,
        output=str(tmp_path / "real.jsonl"),
        report_path=str(tmp_path / "report.json"),
    )
    report = run_pipeline(cfg)
    assert report.passed
    assert report.validation["record_count"] == 150
    source_info = report.steps["1_ingestion"]["sources"][0]
    assert source_info["available"] == 5000
    assert source_info["sampled"] == 150
    assert source_info["sha256"] == FULL_SHA
    assert source_info["source_verified"] is True
    assert report.validation["stats"]["source_verified_records"] == 150
    assert report.validation["stats"]["generated_field_count"] == 0


@pytest.mark.skipif(not FULL_RAW.exists(), reason="full SPB file not downloaded")
def test_probe_full_spb_file():
    info = probe(str(FULL_RAW))
    assert info["rows"] == 5000
    assert info["sha256"] == FULL_SHA
    assert set(info["columns"]) == {
        "name", "username", "age", "traits", "background",
        "chatting_style", "model", "id",
    }


@pytest.mark.skipif(not (ROOT / "data/library/personas.real.jsonl").exists(),
                    reason="real library not generated")
def test_verify_only_on_real_library():
    result = verify_only(str(ROOT / "data/library/personas.real.jsonl"))
    assert result["passed"] is True
    assert result["records"] == 150
    assert result["stats"]["source_verified_records"] == 150
    assert result["stats"]["generated_field_count"] == 0


def test_probe_reports_header_and_checksum():
    info = probe(str(ROOT / "data/raw/spb_public_preview.jsonl"))
    assert info["format"] == "jsonl"
    assert info["rows"] == 25
    assert set(info["columns"]) == {
        "name", "username", "age", "traits", "background",
        "chatting_style", "model", "id",
    }
    assert len(info["sha256"]) == 64


def test_verify_only_on_exported_library():
    result = verify_only(str(ROOT / "data/library/personas.jsonl"))
    assert result["passed"] is True
    assert result["records"] == 150
    assert result["stats"]["generated_field_count"] == 0
    assert result["failures"] == {}


def test_stratified_sample_spreads_age_buckets():
    records = [{"age": age, "id": str(age)} for age in range(18, 80)]
    sample = stratified_sample(records, 12, seed=7)
    assert len(sample) == 12
    decades = {int(r["age"]) // 10 for r in sample}
    assert len(decades) >= 4


def test_demo_is_reproducible(tmp_path):
    a = PipelineConfig(source="demo", target_size=8, dry_run=True,
                       output=str(tmp_path / "a.jsonl"), report_path=str(tmp_path / "a.json"))
    b = PipelineConfig(source="demo", target_size=8, dry_run=True,
                       output=str(tmp_path / "b.jsonl"), report_path=str(tmp_path / "b.json"))
    ra, rb = run_pipeline(a), run_pipeline(b)
    assert ra.validation["stats"]["source_datasets"] == rb.validation["stats"]["source_datasets"]
    assert ra.dedup["max_pair_similarity"] == rb.dedup["max_pair_similarity"]
