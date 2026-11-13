"""Foundation CanonicalBundle 的构造、校验与 S0 初始快照落盘。

设计依据：v0.2 §10.2/§10.4、v0.3 §28.1/§29.1。
缺失一律保留 ``None`` + ``missing_mask``；``missing_policy="raise"`` 是 R 线
G2 Gate 的技术实现，不允许把未标注意见补成 0。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from odin_foundation.contracts import CanonicalBundle
from odin_foundation.io import (
    bundle_to_jsonl,
    write_bundle,
    write_json,
    write_jsonl,
)
from odin_foundation.validation import dataset_quality_report
from odin_foundation.schemas import (
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionSpace,
    OpinionState,
    RoleCard,
    RunManifest,
    Snapshot,
)
from odin_foundation.schemas.entities import OpinionDimension
from odin_foundation.utilities.hashing import content_hash

from .bootstrap import DETERMINISTIC_TIMESTAMP

ENGINE_RANGE = (0.0, 1.0)
DESIGN_RANGE = (-1.0, 1.0)
VALUE_MAPPING = "engine_value = (design_value + 1) / 2"


def to_engine_value(design_value: float) -> float:
    """设计稿 [-1,1] -> 引擎 [0,1]；映射口径写入 OpinionSpace.metadata。"""
    return round(min(1.0, max(0.0, (float(design_value) + 1.0) / 2.0)), 8)


def to_design_value(engine_value: float) -> float:
    return round(2.0 * float(engine_value) - 1.0, 8)


def make_space(
    space_id: str,
    dimensions: Sequence[Mapping[str, Any]],
    *,
    data_origin: str,
    extra_metadata: Mapping[str, Any] | None = None,
) -> OpinionSpace:
    """只使用配置里声明的候选维度；正负锚点是设计定义，不是观测立场。"""
    lower, upper = ENGINE_RANGE
    return OpinionSpace(
        space_id=space_id,
        dimensions=tuple(
            OpinionDimension(
                dim_id=str(item["dim_id"]),
                name=str(item.get("name", "")),
                lower=lower,
                upper=upper,
                negative_anchor=item.get("negative_anchor"),
                positive_anchor=item.get("positive_anchor"),
                weight=float(item.get("weight", 1.0)),
            )
            for item in dimensions
        ),
        space_version="1.0.0-experiment",
        description="实验意见空间；引擎值域 [0,1]，设计值域 [-1,1]",
        metadata={
            "data_origin": data_origin,
            "design_range": list(DESIGN_RANGE),
            "engine_range": list(ENGINE_RANGE),
            "value_mapping": VALUE_MAPPING,
            **(extra_metadata or {}),
        },
    )


def make_run_manifest(
    config: Mapping[str, Any],
    *,
    seed: int,
    components: Mapping[str, str],
    data_versions: Mapping[str, str],
    group: str,
    pair_id: str | None,
    notes: str,
) -> RunManifest:
    """手工构造 Manifest，固定 created_at，保证同 seed 逐位重建。"""
    from odin_foundation.experiments import config_hash

    from odin_foundation.experiments.run import make_run_id

    return RunManifest(
        run_id=make_run_id(config, seed=seed, components=components),
        config_hash=config_hash(config),
        seed=seed,
        created_at=DETERMINISTIC_TIMESTAMP,
        components=dict(components),
        data_versions=dict(data_versions),
        schema_versions={"odin_foundation": "1.0.0"},
        params=dict(config),
        group=group,
        pair_id=pair_id,
        notes=notes,
    )


def build_bundle(
    *,
    bundle_id: str,
    manifest: RunManifest,
    space: OpinionSpace,
    agents: Sequence[AgentRecord],
    opinions: Sequence[OpinionState],
    edges: Sequence[NetworkEdge] = (),
    contents: Sequence[ContentRecord] = (),
    issues: Sequence[IssueRecord] = (),
    claims: Sequence[ClaimRecord] = (),
    roles: Sequence[RoleCard] = (),
    snapshot_metrics: Mapping[str, Any] | None = None,
) -> CanonicalBundle:
    states = tuple(opinions)
    return CanonicalBundle(
        bundle_id=bundle_id,
        manifest=manifest,
        spaces=(space,),
        roles=tuple(roles),
        agents=tuple(agents),
        opinions=states,
        issues=tuple(issues),
        claims=tuple(claims),
        edges=tuple(edges),
        contents=tuple(contents),
        snapshots=(Snapshot(
            snapshot_id="snap-000000",
            step=0,
            space_id=space.space_id,
            states=states,
            timestamp=0,
            metrics={
                "snapshot_type": "S0_initial",
                "n_agents": len(agents),
                "n_contents": len(contents),
                "n_edges": len(edges),
                "n_complete_opinions": sum(1 for state in states if state.is_complete),
                **(snapshot_metrics or {}),
            },
            action_ids=(),
        ),),
    )


def validate_bundle(bundle: CanonicalBundle) -> dict[str, Any]:
    """先产出可审计报告，再由调用方决定是否中断。"""
    report = bundle.validate()
    payload = {
        "report_type": "odin_experiment.initial_bundle_validation.v1",
        "bundle_id": bundle.bundle_id,
        "foundation_validation": report.to_dict(),
        "entity_counts": bundle.entity_counts(),
        "snapshot_types": ["S0_initial"],
    }
    return payload


def write_initial_bundle(bundle: CanonicalBundle, out_dir: Path) -> dict[str, Any]:
    """写不可变 S0 快照；JSONL 为权威流式形态，避免大量小文件。"""
    validation = validate_bundle(bundle)
    report = bundle.validate()
    write_preflight = report.to_dict()
    if not write_preflight["ok"]:
        # 先落校验报告再中断，保证失败 Run 可审计、不静默丢弃。
        out_dir.mkdir(parents=True, exist_ok=True)
        write_json(out_dir / "validation_report.json", validation)
        report.raise_for_errors()
    out_dir.mkdir(parents=True, exist_ok=True)
    listing = write_bundle(bundle, out_dir, one_file_per_entity=False)
    write_jsonl(out_dir / "bundle.jsonl", bundle_to_jsonl(bundle), atomic=True)
    write_json(out_dir / "validation_report.json", validation)
    quality = dataset_quality_report(bundle)
    write_json(out_dir / "quality_report.json", quality.to_dict())
    return {
        "bundle_dir": out_dir.as_posix(),
        "bundle_id": bundle.bundle_id,
        "bundle_sha256": listing["bundle_sha256"],
        "validation": validation,
        "quality": quality.to_dict(),
        "files": listing,
    }


def to_initial_state(bundle: CanonicalBundle) -> Any:
    """交给 odin-expand 的适配层；缺失意见会在这里被明确拒绝。"""
    from odin_expand.adapters.bundle import bundle_to_initial_state

    return bundle_to_initial_state(bundle, step=0, missing_policy="raise")


def bundle_fingerprint(bundle: CanonicalBundle) -> str:
    return content_hash({
        "agents": [item.to_dict() for item in bundle.agents],
        "opinions": [item.to_dict() for item in bundle.opinions],
        "edges": [item.to_dict() for item in bundle.edges],
        "contents": [item.to_dict() for item in bundle.contents],
    }, length=24)
