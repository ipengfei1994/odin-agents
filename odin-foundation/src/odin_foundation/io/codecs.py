"""Bundle 编解码：整包 JSON、实体分文件、事件 JSONL 三种落地形态。"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

from ..contracts.bundle import BUNDLE_ENTITIES, CanonicalBundle
from ..schemas.entities import (
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionSpace,
    OpinionState,
    RoleCard,
)
from ..schemas.events import ExposureEvent, InteractionEvent, Snapshot
from ..schemas.run import RunManifest
from ..storage.sharded import EntityStore
from ..utilities.errors import DataIOError
from ..utilities.hashing import sha256_file
from .jsonio import iter_jsonl, read_json, write_json, write_jsonl

__all__ = [
    "ID_FIELDS",
    "RECORD_CLASSES",
    "bundle_to_jsonl",
    "decode_record",
    "read_bundle",
    "read_bundle_jsonl",
    "write_bundle",
    "write_bundle_jsonl",
]

RECORD_CLASSES: dict[str, type] = {
    "spaces": OpinionSpace,
    "agents": AgentRecord,
    "roles": RoleCard,
    "opinions": OpinionState,
    "issues": IssueRecord,
    "claims": ClaimRecord,
    "edges": NetworkEdge,
    "contents": ContentRecord,
    "exposures": ExposureEvent,
    "interactions": InteractionEvent,
    "snapshots": Snapshot,
    "actions": None,  # 运行时填充，避免 contracts ↔ io 的循环导入
}

ID_FIELDS: dict[str, str] = {
    "spaces": "space_id",
    "agents": "agent_id",
    "roles": "role_id",
    "opinions": "agent_id",  # 复合键用序号兜底
    "issues": "issue_id",
    "claims": "claim_id",
    "edges": "src_id",
    "contents": "content_id",
    "exposures": "event_id",
    "interactions": "event_id",
    "snapshots": "snapshot_id",
    "actions": "action_id",
}


def decode_record(kind: str, data: Mapping[str, Any]) -> Any:
    if kind == "actions":
        from ..contracts.envelope import ActionEnvelope
        return ActionEnvelope.from_dict(data)
    record_cls = RECORD_CLASSES.get(kind)
    if record_cls is None:
        raise DataIOError(f"未知实体类型：{kind}；可用：{BUNDLE_ENTITIES}")
    return record_cls.from_dict(data)


def _entity_file_id(kind: str, index: int, record: Any) -> str:
    field_name = ID_FIELDS[kind]
    value = getattr(record, field_name, None)
    if kind in ("opinions", "edges"):
        return f"{index:06d}-{value}"
    return str(value)


def write_bundle(
    bundle: CanonicalBundle,
    directory: str | Path,
    *,
    one_file_per_entity: bool = True,
) -> dict[str, Any]:
    """写整包 + 可选的一实体一文件，并返回带哈希的文件清单。"""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    bundle_path = write_json(root / "bundle.json", bundle)
    listing: dict[str, Any] = {
        "format": "odin_foundation.bundle_files.v1",
        "bundle_id": bundle.bundle_id,
        "bundle_file": bundle_path.name,
        "bundle_sha256": sha256_file(bundle_path),
        "entities": {},
    }
    if one_file_per_entity:
        store = EntityStore(root / "entities")
        for kind in BUNDLE_ENTITIES:
            for index, record in enumerate(bundle.entities(kind)):
                store.put(kind, _entity_file_id(kind, index, record), record)
        listing["entities"] = store.manifest()["kinds"]
        write_json(root / "entities-manifest.json", listing["entities"])
        listing["entity_manifest"] = "entities-manifest.json"
    if bundle.manifest is not None:
        manifest_path = write_json(root / "run_manifest.json", bundle.manifest)
        listing["run_manifest"] = manifest_path.name
    write_json(root / "files.json", listing)
    return listing


def read_bundle(directory: str | Path) -> CanonicalBundle:
    root = Path(directory)
    path = root / "bundle.json"
    if not path.is_file():
        raise DataIOError(f"找不到 Bundle 文件：{path}")
    return CanonicalBundle.from_dict(read_json(path))


def bundle_to_jsonl(bundle: CanonicalBundle) -> Iterator[dict[str, Any]]:
    """每行一个实体，``entity`` 字段标明类型，便于流式处理。"""
    if bundle.manifest is not None:
        yield {"entity": "manifest", "record": bundle.manifest.to_dict()}
    for kind, record in bundle.iter_entities():
        yield {"entity": kind, "record": record.to_dict()}


def write_bundle_jsonl(bundle: CanonicalBundle, path: str | Path) -> Path:
    return write_jsonl(path, bundle_to_jsonl(bundle))


def read_bundle_jsonl(path: str | Path) -> CanonicalBundle:
    """从 JSONL 还原 Bundle；``entity=manifest`` 行可缺省。"""
    groups: dict[str, list[Any]] = {name: [] for name in BUNDLE_ENTITIES}
    manifest = None
    for line_no, row in enumerate(iter_jsonl(path), start=1):
        kind = row.get("entity")
        data = row.get("record")
        if not isinstance(data, Mapping):
            raise DataIOError(f"{path}:{line_no} 缺少 record 对象")
        if kind == "manifest":
            manifest = RunManifest.from_dict(data)
        elif kind in groups:
            groups[kind].append(decode_record(kind, data))
        else:
            raise DataIOError(f"{path}:{line_no} 未知实体类型：{kind!r}")
    bundle_id = manifest.run_id if manifest is not None else Path(path).stem
    return CanonicalBundle(
        bundle_id=bundle_id,
        manifest=manifest,
        **{name: tuple(items) for name, items in groups.items()},
    )
