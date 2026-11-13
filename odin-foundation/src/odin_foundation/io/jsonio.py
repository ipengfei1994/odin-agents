"""JSON / JSONL 通用读写接口，支持分块与原子写。"""
from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

from ..schemas.base import encode_value
from ..storage.atomic import atomic_append_line, atomic_write_json, atomic_write_text
from ..utilities.errors import DataIOError
from ..utilities.hashing import canonical_json

__all__ = [
    "iter_chunks",
    "iter_jsonl",
    "read_json",
    "read_jsonl",
    "write_json",
    "write_jsonl",
]


def read_json(path: str | Path) -> Any:
    file = Path(path)
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DataIOError(f"读取 JSON 失败：{file}: {exc}") from exc


def write_json(path: str | Path, obj: Any, *, atomic: bool = True, pretty: bool = True) -> Path:
    file = Path(path)
    if atomic:
        return atomic_write_json(file, encode_value(obj), pretty=pretty)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(canonical_json(encode_value(obj), pretty=pretty) + "\n", encoding="utf-8")
    return file


def iter_jsonl(
    path: str | Path,
    *,
    skip_invalid: bool = False,
    skip_blank: bool = True,
) -> Iterator[dict[str, Any]]:
    """逐行读取 JSONL；默认对坏行报错，绝不静默丢数据。"""
    file = Path(path)
    try:
        handle = file.open("r", encoding="utf-8")
    except OSError as exc:
        raise DataIOError(f"读取 JSONL 失败：{file}: {exc}") from exc
    with handle:
        for line_no, line in enumerate(handle, start=1):
            text = line.strip()
            if not text:
                if not skip_blank:
                    raise DataIOError(f"{file}:{line_no} 空行")
                continue
            try:
                item = json.loads(text)
            except json.JSONDecodeError as exc:
                if skip_invalid:
                    continue
                raise DataIOError(f"{file}:{line_no} 非法 JSON：{exc}") from exc
            if not isinstance(item, dict):
                if skip_invalid:
                    continue
                raise DataIOError(f"{file}:{line_no} 行不是对象：{type(item).__name__}")
            yield item


def read_jsonl(path: str | Path, *, skip_invalid: bool = False) -> list[dict[str, Any]]:
    return list(iter_jsonl(path, skip_invalid=skip_invalid))


def write_jsonl(
    path: str | Path,
    rows: Iterable[Any],
    *,
    append: bool = False,
    atomic: bool = False,
) -> Path:
    """写 JSONL。``atomic=True`` 时整文件一次替换；默认逐行追加（可断点续写）。"""
    file = Path(path)
    encoded = [canonical_json(encode_value(row)) for row in rows]
    if atomic:
        return atomic_write_text(file, "".join(line + "\n" for line in encoded))
    file.parent.mkdir(parents=True, exist_ok=True)
    if not append:
        file.write_text("", encoding="utf-8")
    for line in encoded:
        atomic_append_line(file, line)
    return file


def iter_chunks(items: Sequence[Any] | Iterable[Any], size: int) -> Iterator[list[Any]]:
    """把任意可迭代对象切成固定大小的块，便于大文件分块处理。"""
    if size <= 0:
        raise ValueError("chunk size 必须为正")
    chunk: list[Any] = []
    for item in items:
        chunk.append(item)
        if len(chunk) == size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk
