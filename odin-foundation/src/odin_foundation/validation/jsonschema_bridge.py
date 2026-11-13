"""可选桥接：用根目录 ``schemas/*.json`` 校验非 Python 工具提交的 JSON。

``jsonschema`` 是可选依赖；未安装时给出明确错误，不影响 Foundation 主流程。
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..utilities.errors import DataIOError, MissingDependencyError

__all__ = [
    "list_schemas",
    "load_schema",
    "schema_index",
    "schema_root",
    "validate_instance",
]

_SCHEMA_DIR_CANDIDATES = (
    Path(__file__).resolve().parents[3] / "schemas",           # 源码树根目录
    Path(__file__).resolve().parents[1] / "_schema_files",     # wheel 内分发副本
)


def schema_root() -> Path:
    for candidate in _SCHEMA_DIR_CANDIDATES:
        if candidate.is_dir():
            return candidate
    raise DataIOError(
        f"找不到 JSON Schema 目录，已尝试：{[str(p) for p in _SCHEMA_DIR_CANDIDATES]}"
    )


def list_schemas() -> list[str]:
    return sorted(path.name for path in schema_root().glob("*.schema.json"))


def load_schema(name: str) -> dict[str, Any]:
    filename = name if name.endswith(".schema.json") else f"{name}.schema.json"
    path = schema_root() / filename
    if not path.is_file():
        raise DataIOError(f"JSON Schema 不存在：{filename}；可用：{list_schemas()}")
    return dict(json.loads(path.read_text(encoding="utf-8")))


def schema_index() -> dict[str, Any]:
    path = schema_root() / "schema_index.json"
    if not path.is_file():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8")))


def validate_instance(instance: Mapping[str, Any], schema_name: str) -> None:
    """校验失败抛 ``jsonschema.ValidationError``；未装依赖抛明确异常。"""
    try:
        import jsonschema  # type: ignore[import-not-found]
    except ImportError as exc:
        raise MissingDependencyError(
            "按 JSON Schema 校验需要 jsonschema：pip install 'odin-foundation[jsonschema]'"
        ) from exc
    schema = load_schema(schema_name)
    jsonschema.validate(instance=dict(instance), schema=schema)
