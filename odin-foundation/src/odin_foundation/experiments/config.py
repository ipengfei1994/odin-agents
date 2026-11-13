"""配置规范化、哈希与差异比较（不认识任何具体研究参数）。"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..utilities.config import merge_config, normalize_config
from ..utilities.errors import ConfigError
from ..utilities.hashing import canonical_json, content_hash

__all__ = [
    "canonical_config",
    "config_diff",
    "config_hash",
    "freeze_config",
    "merge_configs",
]


def canonical_config(config: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(config, Mapping):
        raise ConfigError(f"配置必须是映射，实际：{type(config).__name__}")
    return normalize_config(config)


def config_hash(config: Mapping[str, Any], *, salt: str = "", length: int = 16) -> str:
    """内容寻址哈希：键序、路径、时间都不影响结果。"""
    return content_hash({"config": canonical_config(config), "salt": salt}, length=length)


def merge_configs(*configs: Mapping[str, Any]) -> dict[str, Any]:
    """按顺序深合并多份配置；后一份覆盖前一份。"""
    result: dict[str, Any] = {}
    for config in configs:
        result = merge_config(result, config)
    return result


def freeze_config(config: Mapping[str, Any]) -> str:
    """可写入 Manifest 的规范化配置文本。"""
    return canonical_json(canonical_config(config))


def config_diff(
    left: Mapping[str, Any], right: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    """扁平化差异，便于审计「干预组相对对照组改了什么」。"""
    def flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
        if isinstance(obj, Mapping):
            out: dict[str, Any] = {}
            for key, value in obj.items():
                out.update(flatten(value, f"{prefix}.{key}" if prefix else str(key)))
            return out
        if isinstance(obj, (list, tuple)):
            return {prefix: list(obj)}
        return {prefix: obj}

    a, b = flatten(left), flatten(right)
    added = {k: b[k] for k in b.keys() - a.keys()}
    removed = {k: a[k] for k in a.keys() - b.keys()}
    changed = {k: {"left": a[k], "right": b[k]}
               for k in a.keys() & b.keys() if a[k] != b[k]}
    return {"added": added, "removed": removed, "changed": changed}
