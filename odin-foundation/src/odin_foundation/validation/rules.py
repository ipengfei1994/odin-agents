"""字段、范围、引用、时序、完整性校验（跨领域通用规则）。

只检查「数据契约层面」的正确性，不判断某个阈值或极化定义是否合理。
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import fields, is_dataclass
from typing import Any

from ..contracts.bundle import BUNDLE_ENTITIES, CanonicalBundle
from ..schemas.base import SCHEMA_MAJOR, VersionedRecord
from ..utilities.errors import SchemaError
from ..utilities.paths import validate_id
from ..utilities.time import is_monotonic, normalize_timestamp
from .core import ValidationReport

__all__ = [
    "check_schema_version",
    "check_unique_ids",
    "check_vector",
    "validate_bundle",
    "validate_record",
]

_ID_FIELDS: dict[str, str] = {
    "spaces": "space_id",
    "agents": "agent_id",
    "roles": "role_id",
    "issues": "issue_id",
    "claims": "claim_id",
    "contents": "content_id",
    "exposures": "event_id",
    "interactions": "event_id",
    "snapshots": "snapshot_id",
    "actions": "action_id",
}


def check_schema_version(record: Any, report: ValidationReport, *, path: str) -> None:
    if isinstance(record, VersionedRecord):
        version = str(record.schema_version)
        if not version or version.split(".", 1)[0] != SCHEMA_MAJOR:
            report.error(
                "schema_version.incompatible",
                f"主版本不兼容：{version!r}，期望 {SCHEMA_MAJOR}.x",
                path=path,
            )
    elif is_dataclass(record) and not isinstance(record, type):
        report.warn("schema_version.missing", "值对象不带版本号（可接受的嵌套值对象）", path=path)


def check_unique_ids(
    records: Sequence[Any],
    id_field: str,
    report: ValidationReport,
    *,
    path: str,
) -> set[str]:
    seen: set[str] = set()
    duplicates: set[str] = set()
    for index, record in enumerate(records):
        value = getattr(record, id_field, None)
        where = f"{path}[{index}]"
        try:
            text = validate_id(value, field=id_field)
        except SchemaError as exc:
            report.error("id.invalid", str(exc), path=where)
            continue
        if text in seen:
            duplicates.add(text)
        seen.add(text)
    for value in sorted(duplicates):
        report.error("id.duplicate", f"重复 ID：{value}", path=path)
    return seen


def check_vector(
    values: Sequence[float | None],
    space: Any,
    report: ValidationReport,
    *,
    path: str,
) -> None:
    if space is None:
        report.error("reference.missing", "引用的 OpinionSpace 不存在", path=path)
        return
    if len(values) != space.n_dims:
        report.error(
            "vector.dimension",
            f"维度不匹配：期望 {space.n_dims}，实际 {len(values)}",
            path=path,
        )
        return
    for index, (value, dim) in enumerate(zip(values, space.dimensions)):
        if value is None:
            continue  # 缺失是合法状态，绝不补 0
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            report.error("vector.type", f"分量必须是数值或 None：{value!r}",
                         path=f"{path}[{index}]")
        elif not dim.contains(float(value)):
            report.error(
                "vector.range",
                f"{value} 超出 [{dim.lower}, {dim.upper}]",
                path=f"{path}[{index}]",
            )


def _validate_ids_and_versions(bundle: CanonicalBundle, report: ValidationReport) -> dict[str, set[str]]:
    check_schema_version(bundle, report, path="bundle")
    try:
        validate_id(bundle.bundle_id, field="bundle_id")
    except SchemaError as exc:
        report.error("id.invalid", str(exc), path="bundle.bundle_id")

    id_sets: dict[str, set[str]] = {}
    for name in BUNDLE_ENTITIES:
        records = bundle.entities(name)
        for index, record in enumerate(records):
            check_schema_version(record, report, path=f"{name}[{index}]")
        if name in _ID_FIELDS:
            id_sets[name] = check_unique_ids(
                records, _ID_FIELDS[name], report, path=name
            )
    return id_sets


def _check_ref(value: str | None, known: set[str], kind: str,
               report: ValidationReport, *, path: str, required: bool = False) -> None:
    if value is None or value == "":
        if required:
            report.error("reference.missing", f"缺少必填引用 {kind}", path=path)
        return
    if value not in known:
        report.error("reference.dangling", f"引用了不存在的 {kind}：{value}", path=path)


def validate_record(record: Any) -> ValidationReport:
    """单条记录的轻量校验（版本、ID 形状、值域、区间）。"""
    report = ValidationReport()
    check_schema_version(record, report, path=type(record).__name__)
    for item in fields(record) if is_dataclass(record) and not isinstance(record, type) else []:
        value = getattr(record, item.name)
        if item.name.endswith("_id") and value is not None:
            try:
                validate_id(value, field=item.name)
            except SchemaError as exc:
                report.error("id.invalid", str(exc), path=item.name)
        if item.name == "weight" and isinstance(value, (int, float)) and value < 0:
            report.error("range.negative", "weight 不能为负", path=item.name)
        if item.name in ("valid_from", "valid_to") and value is not None and value < 0:
            report.error("range.negative", "生效步不能为负", path=item.name)
    lo, hi = getattr(record, "valid_from", None), getattr(record, "valid_to", None)
    if lo is not None and hi is not None and lo > hi:
        report.error("range.interval", f"生效区间倒置：{lo} > {hi}", path="valid_from..valid_to")
    return report


def validate_bundle(bundle: CanonicalBundle) -> ValidationReport:
    """执行全部通用规则；返回报告（不自动抛错，便于先写质量报告再决定是否中断）。"""
    report = ValidationReport()
    id_sets = _validate_ids_and_versions(bundle, report)
    agents = id_sets.get("agents", set())
    spaces = id_sets.get("spaces", set())
    roles = id_sets.get("roles", set())
    issues = id_sets.get("issues", set())
    claims = id_sets.get("claims", set())
    contents = id_sets.get("contents", set())
    actions = id_sets.get("actions", set())
    space_by_id = {s.space_id: s for s in bundle.spaces}

    # manifest
    if bundle.manifest is None:
        report.warn("manifest.missing", "Bundle 未携带 RunManifest，复现信息不足", path="manifest")
    else:
        check_schema_version(bundle.manifest, report, path="manifest")
        if not bundle.manifest.config_hash:
            report.warn("manifest.config_hash", "未记录配置哈希", path="manifest.config_hash")

    # roles / agents
    for index, agent in enumerate(bundle.agents):
        _check_ref(agent.role_id, roles, "RoleCard", report, path=f"agents[{index}].role_id")
    for index, role in enumerate(bundle.roles):
        if float(role.weight) < 0:
            report.error("range.negative", "role.weight 不能为负", path=f"roles[{index}].weight")

    # opinions：维度、值域、引用、缺失掩码一致性
    opinion_keys: set[tuple[str, str, int]] = set()
    for index, state in enumerate(bundle.opinions):
        where = f"opinions[{index}]"
        _check_ref(state.agent_id, agents, "AgentRecord", report, path=f"{where}.agent_id")
        _check_ref(state.space_id, spaces, "OpinionSpace", report,
                   path=f"{where}.space_id", required=True)
        key = (state.agent_id, state.space_id, int(state.step))
        if key in opinion_keys:
            report.error("id.duplicate", f"重复的 (agent, space, step) 状态：{key}", path=where)
        opinion_keys.add(key)
        check_vector(state.values, space_by_id.get(state.space_id), report, path=f"{where}.values")
        derived = tuple(v is None for v in state.values)
        if state.missing_mask and tuple(state.missing_mask) != derived:
            report.error(
                "missing.mask_mismatch",
                f"missing_mask={state.missing_mask} 与 values 推导的 {derived} 不一致",
                path=f"{where}.missing_mask",
            )
        if int(state.step) < 0:
            report.error("time.negative_step", "step 不能为负", path=f"{where}.step")

    # issues / claims
    for index, issue in enumerate(bundle.issues):
        _check_ref(issue.space_id, spaces, "OpinionSpace", report,
                   path=f"issues[{index}].space_id")
    for index, claim in enumerate(bundle.claims):
        where = f"claims[{index}]"
        _check_ref(claim.issue_id, issues, "IssueRecord", report,
                   path=f"{where}.issue_id", required=True)
        _check_ref(claim.space_id, spaces, "OpinionSpace", report, path=f"{where}.space_id")
        if claim.stance:
            check_vector(claim.stance, space_by_id.get(claim.space_id or ""), report,
                         path=f"{where}.stance")
            if claim.provenance is None and all(v is not None for v in claim.stance):
                report.warn("provenance.missing", "完整立场向量没有溯源记录（无法审计投影方法）",
                            path=f"{where}.provenance")

    # edges
    edge_keys: set[tuple[str, str, str, bool]] = set()
    for index, edge in enumerate(bundle.edges):
        where = f"edges[{index}]"
        _check_ref(edge.src_id, agents, "AgentRecord", report, path=f"{where}.src_id", required=True)
        _check_ref(edge.dst_id, agents, "AgentRecord", report, path=f"{where}.dst_id", required=True)
        if float(edge.weight) < 0:
            report.error("range.negative", "边权重不能为负", path=f"{where}.weight")
        if edge.valid_from is not None and edge.valid_to is not None \
                and edge.valid_from > edge.valid_to:
            report.error("range.interval", "生效区间倒置", path=f"{where}.valid_from..valid_to")
        if edge.src_id == edge.dst_id:
            report.warn("edge.self_loop", "自环边", path=where)
        key = (edge.src_id, edge.dst_id, edge.edge_type, bool(edge.directed))
        if key in edge_keys:
            report.warn("edge.duplicate", f"重复边：{key}", path=where)
        edge_keys.add(key)

    # contents
    for index, content in enumerate(bundle.contents):
        where = f"contents[{index}]"
        _check_ref(content.author_id, agents, "AgentRecord", report,
                   path=f"{where}.author_id", required=True)
        _check_ref(content.issue_id, issues, "IssueRecord", report,
                   path=f"{where}.issue_id", required=True)
        _check_ref(content.claim_id, claims, "ClaimRecord", report, path=f"{where}.claim_id")
        _check_ref(content.space_id, spaces, "OpinionSpace", report, path=f"{where}.space_id")
        if content.stance:
            check_vector(content.stance, space_by_id.get(content.space_id or ""), report,
                         path=f"{where}.stance")

    # events：引用、步序、时序单调
    for name in ("exposures", "interactions"):
        records = bundle.entities(name)
        for index, event in enumerate(records):
            where = f"{name}[{index}]"
            _check_ref(event.agent_id, agents, "AgentRecord", report,
                       path=f"{where}.agent_id", required=True)
            _check_ref(event.content_id, contents, "ContentRecord", report,
                       path=f"{where}.content_id")
            if int(event.step) < 0:
                report.error("time.negative_step", "step 不能为负", path=f"{where}.step")
            if getattr(event, "rank", None) is not None and int(event.rank) < 0:
                report.error("range.negative", "rank 不能为负", path=f"{where}.rank")
        _check_time_monotonic(records, report, path=name)

    # snapshots / actions
    steps = [int(s.step) for s in bundle.snapshots]
    if steps and steps != sorted(steps):
        report.error("time.non_monotonic", f"快照 step 非单调：{steps}", path="snapshots")
    for index, snap in enumerate(bundle.snapshots):
        where = f"snapshots[{index}]"
        _check_ref(snap.space_id, spaces, "OpinionSpace", report, path=f"{where}.space_id",
                   required=True)
        for state_index, state in enumerate(snap.states):
            _check_ref(state.agent_id, agents, "AgentRecord", report,
                       path=f"{where}.states[{state_index}].agent_id")
            check_vector(state.values, space_by_id.get(state.space_id), report,
                         path=f"{where}.states[{state_index}].values")
        for action_id in snap.action_ids:
            _check_ref(action_id, actions, "ActionEnvelope", report,
                       path=f"{where}.action_ids")
    for index, action in enumerate(bundle.actions):
        where = f"actions[{index}]"
        if float(action.budget_cost) < 0:
            report.error("range.negative", "budget_cost 不能为负", path=f"{where}.budget_cost")
        if bundle.manifest and action.run_id != bundle.manifest.run_id:
            report.warn("action.run_id", "动作 run_id 与 Manifest 不一致", path=f"{where}.run_id")

    if not bundle.agents:
        report.warn("dataset.empty", "Bundle 不含 AgentRecord", path="agents")
    if not bundle.opinions:
        report.warn("dataset.empty", "Bundle 不含 OpinionState", path="opinions")
    return report


def _check_time_monotonic(
    records: Sequence[Any], report: ValidationReport, *, path: str
) -> None:
    """有 timestamp 时才校验时序；step 允许并列（同一时刻多个事件）。"""
    stamps: list[Any] = []
    for record in records:
        stamp = getattr(record, "timestamp", None)
        if stamp is None:
            continue
        try:
            stamps.append(normalize_timestamp(stamp))
        except (TypeError, ValueError) as exc:
            report.error("time.invalid", str(exc), path=path)
            return
    if stamps and not is_monotonic(stamps):
        report.error("time.non_monotonic", "事件时间戳与记录顺序不一致", path=path)


def validate_all(records: Iterable[Any]) -> ValidationReport:
    """对一批独立记录逐条跑 :func:`validate_record` 并汇总路径。"""
    report = ValidationReport()
    for index, record in enumerate(records):
        sub = validate_record(record)
        for issue in sub.issues:
            report.add(issue.code, issue.message,
                       path=f"[{index}].{issue.path}" if issue.path else f"[{index}]",
                       severity=issue.severity)
    return report
