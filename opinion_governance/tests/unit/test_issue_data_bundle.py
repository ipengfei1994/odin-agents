"""议题交接包契约测试：三维 Schema、计数口径、稳定 ID 与初始化归属。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "data" / "issue_content" / "issue_spec_bundle.json"
SCHEMA = ROOT / "data" / "issue_content" / "dimension_schema_abc_3d.v1.json"
CORPUS = ROOT / "data" / "issue_content" / "issue_corpus.jsonl"


@pytest.fixture(scope="module")
def bundle() -> dict:
    if not BUNDLE.exists():
        pytest.skip("议题 bundle 未生成；先运行 tools/issue_discovery/02→03→04")
    return json.loads(BUNDLE.read_text(encoding="utf-8"))


def test_bundle_has_three_dimension_schema(bundle: dict) -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    names = [item["name"] for item in schema["dimensions"]]
    assert names == ["belief_stance", "affective_stance", "behavioral_stance"]
    assert abs(sum(item["weight"] for item in schema["dimensions"]) - 1.0) < 1e-9
    assert bundle["dimension_schema"]["schema_id"] == schema["schema_id"]


def test_every_issue_has_required_contract_fields(bundle: dict) -> None:
    for issue in bundle["issues"]:
        assert issue["issue_key"].startswith("ODIN-IS-")
        assert issue["dimension_schema_ref"] == "ODIN-DS-ABC-3D"
        assert isinstance(issue["context_timeline"], list)
        assert issue["context_timeline_status"]
        assert issue["stance_evidence"]["grain"] == "dedup_text_stance_pair"
        assert issue["initialization"]["use_stance_evidence_for_initialization"] is False
        assert issue["stance_evidence"]["agent_initial_opinions"] is None


def test_counts_and_proportions_are_consistent(bundle: dict) -> None:
    for issue in bundle["issues"]:
        evidence = issue["stance_evidence"]
        counts = evidence["stance_counts"]
        assert sum(counts.values()) == evidence["evidence_count"]
        assert evidence["unique_text_count"] <= evidence["evidence_count"]
        total = counts["favor"] + counts["against"] + counts["neutral"]
        if total:
            assert abs(
                evidence["stance_proportions"]["favor"]
                + evidence["stance_proportions"]["against"]
                + evidence["stance_proportions"]["neutral"]
                - 1.0
            ) < 1e-3


def test_issue_keys_are_unique(bundle: dict) -> None:
    keys = [issue["issue_key"] for issue in bundle["issues"]]
    assert len(keys) == len(set(keys))


def test_relative_polarity_is_flagged(bundle: dict) -> None:
    for issue in bundle["issues"]:
        if issue["stance_evidence"]["semantics"] == "two_opposing_sides_relative":
            assert issue["stance_evidence"]["comparable_across_issues"] is False


def test_primary_selection_size_and_membership(bundle: dict) -> None:
    primary = bundle["recommended_primary_ids"]
    assert len(primary) == 150
    ids = {issue["issue_id"] for issue in bundle["issues"]}
    assert set(primary) <= ids


def test_corpus_covers_recommended_issues(bundle: dict) -> None:
    if not CORPUS.exists():
        pytest.skip("issue_corpus.jsonl 未生成")
    recommended = {
        issue["issue_id"]
        for issue in bundle["issues"]
        if issue["selection_tier"] in {"recommended_primary", "recommended"}
    }
    seen: set[str] = set()
    with CORPUS.open(encoding="utf-8") as handle:
        for line in handle:
            seen.add(json.loads(line)["issue_id"])
    assert recommended <= seen
