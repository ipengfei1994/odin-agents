"""纯虚拟输入适配器：只读 ``data/unreal_structure_data``。

不读取任何真实数据目录；若输入目录不存在或校验未通过，明确报错并提示先运行
``build-data`` 构造器，不用其它来源的数据顶替。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from odin_foundation.contracts import CanonicalBundle
from odin_foundation.io import read_json, read_jsonl
from odin_foundation.utilities.hashing import sha256_file


@dataclass
class VirtualDataset:
    root: Path
    build_manifest: dict[str, Any]
    scenario_index: dict[str, Any]
    validation: dict[str, Any]
    parameter_registry: list[dict[str, Any]]
    fact_base: dict[str, Any]
    bundles: dict[str, CanonicalBundle] = field(default_factory=dict)
    content_meta: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    config_resolved: dict[str, dict[str, Any]] = field(default_factory=dict)
    scenario_validation: dict[str, dict[str, Any]] = field(default_factory=dict)
    feed_policy: dict[str, dict[str, Any]] = field(default_factory=dict)
    integrity: dict[str, Any] = field(default_factory=dict)

    @property
    def materialized_scenarios(self) -> list[str]:
        return [
            str(item["scenario_id"])
            for item in self.scenario_index.get("scenarios", [])
            if item.get("materialized")
        ]


def _bundle(root: Path, scenario_id: str) -> CanonicalBundle:
    path = root / "scenarios" / scenario_id / "bundle.json"
    if not path.is_file():
        raise FileNotFoundError(f"虚拟场景 Bundle 不存在：{path}")
    return CanonicalBundle.from_dict(read_json(path))


def load_virtual_dataset(root: str | Path, *, verify_hashes: bool = True) -> VirtualDataset:
    base = Path(root)
    if not base.is_dir():
        raise FileNotFoundError(
            f"虚拟结构化数据目录不存在：{base}；请先运行 build-data 构造纯虚拟输入"
        )
    for required in ("build_manifest.json", "scenario_index.json",
                     "validation_report.json", "parameter_registry.jsonl",
                     "world/fact_base.json"):
        if not (base / required).is_file():
            raise FileNotFoundError(
                f"虚拟输入缺少 {required}；请先运行 build-data 构造纯虚拟输入"
            )
    dataset = VirtualDataset(
        root=base,
        build_manifest=read_json(base / "build_manifest.json"),
        scenario_index=read_json(base / "scenario_index.json"),
        validation=read_json(base / "validation_report.json"),
        parameter_registry=read_jsonl(base / "parameter_registry.jsonl"),
        fact_base=read_json(base / "world" / "fact_base.json"),
    )
    for scenario_id in dataset.materialized_scenarios:
        folder = base / "scenarios" / scenario_id
        dataset.bundles[scenario_id] = _bundle(base, scenario_id)
        dataset.content_meta[scenario_id] = read_json(folder / "content_meta.json")
        dataset.config_resolved[scenario_id] = read_json(folder / "config_resolved.json")
        dataset.scenario_validation[scenario_id] = read_json(folder / "validation_report.json")
        dataset.feed_policy[scenario_id] = read_json(folder / "platform" / "feed_policy.json")
    dataset.integrity = (
        verify_output_integrity(base, dataset.build_manifest) if verify_hashes
        else {"check_type": "output_integrity", "skipped": True, "ok": None}
    )
    return dataset


def verify_output_integrity(root: Path, build_manifest: Mapping[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for entry in build_manifest.get("outputs", []):
        relative = str(entry["path"])
        path = root / relative
        if relative == "build_manifest.json":
            continue  # 清单文件不校验自身
        exists = path.is_file()
        actual = sha256_file(path) if exists else None
        rows.append({
            "path": relative, "exists": exists,
            "expected_sha256": entry.get("sha256"), "actual_sha256": actual,
            "ok": bool(exists and actual == entry.get("sha256")),
        })
    bad = [row for row in rows if not row["ok"]]
    return {
        "check_type": "output_integrity",
        "n_declared": len(rows), "n_ok": len(rows) - len(bad), "n_bad": len(bad),
        "ok": not bad, "bad_entries": [row["path"] for row in bad[:20]],
    }


def gate_report(dataset: VirtualDataset) -> dict[str, Any]:
    """V1 生成器验证 + 纯虚拟边界检查；不引入任何经验校准结论。"""
    gates = dict(dataset.build_manifest.get("gates", {}))
    v1 = gates.get("V1_generator_verification", {})
    g1 = gates.get("G1_data_admission", {})
    integrity = dataset.integrity
    forbidden = [
        str(row.get("parameter_id"))
        for row in dataset.parameter_registry
        if str(row.get("source_type")) == "empirically_calibrated"
    ]
    checks = {
        "V1_generator_verification": bool(v1.get("ok")),
        "G1_data_admission": bool(g1.get("ok")),
        "output_integrity": integrity.get("ok"),
        "no_empirically_calibrated_parameters": not forbidden,
        "no_real_platform_fields": all(
            bool(item.get("boundary_checks", {}).get("no_real_platform_fields"))
            for item in dataset.scenario_validation.values()
        ),
        "sigma_c_issue_separated": all(
            "Sigma_issue_sample_covariance_design_range" in item.get("matrix_separation", {})
            and "C_issue_configured_dynamic_coupling" in item.get("matrix_separation", {})
            for item in dataset.scenario_validation.values()
        ),
    }
    reasons: list[str] = []
    for name, ok in checks.items():
        if ok is False:
            reasons.append(f"{name} 未通过")
    if not dataset.materialized_scenarios:
        reasons.append("没有已 materialize 的虚拟场景")
    return {
        "report_type": "odin_experiment.unreal_gate_report.v1",
        "track": "V_synthetic_only",
        "checks": checks,
        "forbidden_parameter_ids": forbidden,
        "integrity": integrity,
        "materialized_scenarios": dataset.materialized_scenarios,
        "blocking_reasons": reasons,
        "allow_simulation": not reasons,
        "conclusion_boundary": [
            "只能得到『在所定义模型与参数条件下』的机制结论",
            "不能推出真实社区极化变化百分比或现实平台治理效果",
        ],
    }
