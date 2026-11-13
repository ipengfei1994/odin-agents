"""路径与 ID 安全工具：一实体一文件、防目录穿越、ID 字符约束。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .errors import SchemaError, StorageError

__all__ = ["ensure_dir", "entity_path", "safe_join", "validate_id"]

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def ensure_dir(path: str | Path) -> Path:
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def safe_join(root: str | Path, *parts: str) -> Path:
    """在 ``root`` 内拼接路径；拒绝绝对路径与 ``..`` 穿越。"""
    base = Path(root).resolve()
    target = base.joinpath(*parts).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise StorageError(f"路径越出根目录：{parts!r}（root={base}）") from exc
    return target


def validate_id(value: Any, *, field: str = "id") -> str:
    if not isinstance(value, str) or not _ID_PATTERN.match(value):
        raise SchemaError(
            f"{field} 必须是非空且仅含 [A-Za-z0-9._:-] 的字符串（长度<=128），实际：{value!r}"
        )
    return value


def entity_path(
    root: str | Path,
    kind: str,
    entity_id: str,
    *,
    suffix: str = ".json",
) -> Path:
    """一实体一文件的标准路径：``<root>/<kind>/<id><suffix>``。"""
    try:
        safe_kind = validate_id(kind, field="kind")
        safe_name = validate_id(entity_id) + suffix
    except SchemaError as exc:
        raise StorageError(f"非法实体路径：{exc}") from exc
    return safe_join(root, safe_kind, safe_name)
