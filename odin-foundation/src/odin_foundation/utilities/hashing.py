"""规范化序列化与内容哈希。

「配置哈希 / run_id / 文件清单」都必须与字典键序、输出目录、执行时间无关，
因此统一走 :func:`canonical_json`：键排序、紧凑分隔符、UTF-8、不转义中文。
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any

__all__ = [
    "canonical_bytes",
    "canonical_json",
    "composite_id",
    "content_hash",
    "sha256_bytes",
    "sha256_file",
    "sha256_text",
]


def _json_default(value: Any) -> Any:
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return value.to_dict()
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, (set, frozenset)):
        return sorted(str(item) for item in value)
    if isinstance(value, bytes):
        return {"__bytes_hex__": value.hex()}
    # 容忍调用方传入 numpy 标量/数组，但 Foundation 本身不依赖 numpy。
    if hasattr(value, "tolist") and callable(value.tolist):
        return value.tolist()
    if hasattr(value, "item") and callable(value.item):
        try:
            return value.item()
        except (ValueError, TypeError):
            pass
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
    raise TypeError(f"无法规范化类型：{type(value).__name__}")


def canonical_json(obj: Any, *, pretty: bool = False) -> str:
    """与键序无关的规范化 JSON 文本。``pretty=True`` 仅供人类阅读，不参与哈希。"""
    return json.dumps(
        obj,
        sort_keys=True,
        ensure_ascii=False,
        default=_json_default,
        indent=2 if pretty else None,
        separators=None if pretty else (",", ":"),
    )


def canonical_bytes(obj: Any) -> bytes:
    return canonical_json(obj).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: str | Path, *, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def content_hash(obj: Any, *, length: int = 16) -> str:
    """对象内容哈希。默认取 sha256 前 16 位，与 odin-sim 的 run_id 长度习惯一致。"""
    if length <= 0 or length > 64:
        raise ValueError("length 必须在 1..64 之间")
    return sha256_bytes(canonical_bytes(obj))[:length]


def composite_id(prefix: str, *parts: Any, length: int = 16) -> str:
    """由多个稳定部件组合出可读 ID，例如 ``run-<hash>``。"""
    if not prefix:
        raise ValueError("prefix 不能为空")
    return f"{prefix}-{content_hash(list(parts), length=length)}"
