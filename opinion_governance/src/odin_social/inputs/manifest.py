"""输入版本与哈希 manifest（实施文档 3.5 / 3.6 节）。

记录每个输入文件的路径、版本、哈希与来源，并为每次实验生成
确定性的 ``config_hash``，保证同一配置重复加载得到相同结果。
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _validate_sha256(value: str) -> str:
    if not _SHA256_RE.fullmatch(value):
        raise ValueError("哈希值必须是 64 位小写十六进制 SHA-256 字符串")
    return value


def sha256_file(path: str | Path) -> str:
    """流式计算文件 SHA-256，返回小写十六进制字符串。"""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(data: Any) -> str:
    """确定性 JSON 序列化：键排序、无多余空白、保留中文。"""
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text: str) -> str:
    """计算文本 SHA-256。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class InputFileRecord(BaseModel):
    """单个输入文件的溯源记录。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    logical_name: str
    path: str
    version: str | None = None
    sha256: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)
    source: str = "local_file"

    @field_validator("sha256")
    @classmethod
    def check_sha256(cls, value: str) -> str:
        return _validate_sha256(value)


class InputManifest(BaseModel):
    """一次实验的完整输入 manifest。"""

    model_config = ConfigDict(extra="forbid")

    experiment_id: str
    project_root: str
    files: list[InputFileRecord]
    config_hash: str = Field(min_length=1)
    generated_at: datetime | None = None

    @field_validator("config_hash")
    @classmethod
    def check_config_hash(cls, value: str) -> str:
        return _validate_sha256(value)

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 可序列化字典。"""
        return self.model_dump(mode="json")

    def write_json(self, path: str | Path) -> None:
        """将 manifest 写入 JSON 文件（父目录需已存在）。"""
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
