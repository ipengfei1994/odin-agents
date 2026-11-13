"""数据集质量报告：覆盖率、缺失、重复、溯源完整性与校验结论。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..contracts.bundle import BUNDLE_ENTITIES, CanonicalBundle
from ..utilities.hashing import content_hash
from ..utilities.time import utc_now_iso
from .core import ValidationReport
from .rules import validate_bundle

__all__ = ["QualityReport", "dataset_quality_report"]


@dataclass
class QualityReport:
    bundle_id: str
    generated_at: str = field(default_factory=utc_now_iso)
    counts: dict[str, int] = field(default_factory=dict)
    missing: dict[str, Any] = field(default_factory=dict)
    coverage: dict[str, float] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)
    fingerprint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_type": "odin_foundation.dataset_quality.v1",
            "bundle_id": self.bundle_id,
            "generated_at": self.generated_at,
            "counts": dict(self.counts),
            "missing": dict(self.missing),
            "coverage": dict(self.coverage),
            "provenance": dict(self.provenance),
            "validation": dict(self.validation),
            "fingerprint": self.fingerprint,
        }


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def dataset_quality_report(bundle: CanonicalBundle) -> QualityReport:
    """生成可落盘的质量报告。缺失值按位置统计，不会被当作 0 参与计算。"""
    report = validate_bundle(bundle)
    counts = {name: len(bundle.entities(name)) for name in BUNDLE_ENTITIES}

    missing_values = 0
    total_values = 0
    incomplete_states = 0
    for state in bundle.opinions:
        total_values += len(state.values)
        missing_values += sum(state.missing_mask)
        if any(state.missing_mask):
            incomplete_states += 1

    opinion_agents = {state.agent_id for state in bundle.opinions}
    claims_with_stance = sum(1 for c in bundle.claims if c.stance)
    claims_with_provenance = sum(1 for c in bundle.claims if c.provenance is not None)
    contents_with_stance = sum(1 for c in bundle.contents if c.stance)
    agents_with_provenance = sum(1 for a in bundle.agents if a.provenance is not None)

    quality = QualityReport(bundle_id=bundle.bundle_id)
    quality.counts = counts
    quality.missing = {
        "opinion_values_total": total_values,
        "opinion_values_missing": missing_values,
        "opinion_missing_rate": _ratio(missing_values, total_values),
        "opinion_states_incomplete": incomplete_states,
        "claims_without_stance": counts["claims"] - claims_with_stance,
        "contents_without_stance": counts["contents"] - contents_with_stance,
    }
    quality.coverage = {
        "agents_with_opinion": _ratio(len(opinion_agents), counts["agents"]),
        "agents_with_provenance": _ratio(agents_with_provenance, counts["agents"]),
        "claims_with_provenance": _ratio(claims_with_provenance, counts["claims"]),
        "snapshots": counts["snapshots"],
    }
    quality.provenance = {
        "manifest_present": bundle.manifest is not None,
        "config_hash": bundle.manifest.config_hash if bundle.manifest else None,
        "components": dict(bundle.manifest.components) if bundle.manifest else {},
        "max_transform_chain": max(
            (len(c.provenance.transform_chain) for c in bundle.claims
             if c.provenance is not None),
            default=0,
        ),
    }
    quality.validation = report.to_dict()
    # 指纹只依赖「数据内容 + 校验结论」，不依赖生成时间。
    quality.fingerprint = content_hash({k: v for k, v in quality.to_dict().items()
                                        if k not in ("generated_at", "fingerprint")})
    return quality


def report_from_validation(report: ValidationReport) -> dict[str, Any]:
    """把校验报告压成一行摘要，便于写进实验汇总表。"""
    return {
        "ok": report.ok,
        "n_errors": len(report.errors),
        "n_warnings": len(report.warnings),
        "error_codes": sorted({issue.code for issue in report.errors}),
    }
