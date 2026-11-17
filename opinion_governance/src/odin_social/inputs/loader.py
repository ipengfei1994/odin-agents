"""YAML / JSON 配置加载器（实施文档 3.5 节）。

统一处理路径解析、文件存在性与格式解析；字段校验交给 Pydantic 模型。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigFileNotFoundError, ConfigParseError

SUPPORTED_SUFFIXES = {".yaml", ".yml", ".json"}


class ConfigLoader:
    """按配置根路径解析相对路径并加载 YAML / JSON 文件。"""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        self.base_dir = Path(base_dir).resolve() if base_dir is not None else None

    def resolve_path(self, path: str | Path) -> Path:
        """将相对路径按 ``base_dir`` 解析为绝对路径。"""
        candidate = Path(path).expanduser()
        if candidate.is_absolute():
            return candidate.resolve()
        if self.base_dir is None:
            raise ValueError(f"相对路径需要 base_dir: {path}")
        return (self.base_dir / candidate).resolve()

    def load_file(self, path: str | Path) -> dict[str, Any]:
        """加载一个 YAML / JSON 配置文件，返回顶层映射。"""
        resolved = self.resolve_path(path)
        if not resolved.is_file():
            raise ConfigFileNotFoundError(f"配置文件不存在: {resolved}")

        suffix = resolved.suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            raise ConfigParseError(
                f"不支持的配置文件格式: {resolved.suffix}（仅支持 .yaml/.yml/.json）: {resolved}"
            )

        try:
            text = resolved.read_text(encoding="utf-8")
        except OSError as exc:
            raise ConfigParseError(f"无法读取配置文件 {resolved}: {exc}") from exc

        try:
            if suffix == ".json":
                data: Any = json.loads(text)
            else:
                data = yaml.safe_load(text)
        except (json.JSONDecodeError, yaml.YAMLError) as exc:
            raise ConfigParseError(f"配置文件解析失败 {resolved}: {exc}") from exc

        if not isinstance(data, dict):
            raise ConfigParseError(f"配置文件顶层必须是映射: {resolved}")
        return data
