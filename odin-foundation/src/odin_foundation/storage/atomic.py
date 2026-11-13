"""原子写与追加：临时文件 + fsync + ``os.replace``，避免半截文件。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from ..utilities.errors import StorageError
from ..utilities.hashing import canonical_json

__all__ = [
    "atomic_append_line",
    "atomic_write_bytes",
    "atomic_write_json",
    "atomic_write_text",
]


def _atomic_replace(path: Path, write) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            write(handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise StorageError(f"原子写失败：{path}: {exc}") from exc
    return path


def atomic_write_bytes(path: str | Path, data: bytes) -> Path:
    return _atomic_replace(Path(path), lambda handle: handle.write(data))


def atomic_write_text(path: str | Path, text: str, *, encoding: str = "utf-8") -> Path:
    return atomic_write_bytes(path, text.encode(encoding))


def atomic_write_json(path: str | Path, obj: Any, *, pretty: bool = True) -> Path:
    return atomic_write_text(path, canonical_json(obj, pretty=pretty) + "\n")


def atomic_append_line(path: str | Path, line: str, *, encoding: str = "utf-8") -> None:
    """追加一行并立即 flush/fsync，供 JSONL 事件流使用。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    text = line if line.endswith("\n") else line + "\n"
    try:
        with target.open("a", encoding=encoding) as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        raise StorageError(f"追加写入失败：{target}: {exc}") from exc
