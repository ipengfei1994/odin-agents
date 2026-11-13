"""配置加载、深合并与规范化。

只处理「通用配置形状」，不认识任何研究参数名；未知字段原样保留，由使用方校验。
"""
from __future__ import annotations

import json
import tomllib
from collections.abc import Iterable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

from ..utilities.errors import ConfigError, DataIOError, MissingDependencyError

__all__ = ["load_config", "merge_config", "normalize_config", "require_keys"]


def load_config(path: str | Path) -> dict[str, Any]:
    """读取 JSON / TOML；YAML 需要可选依赖 PyYAML。"""
    file = Path(path)
    if not file.is_file():
        raise DataIOError(f"配置文件不存在：{file}")
    suffix = file.suffix.lower()
    try:
        if suffix == ".json":
            data = json.loads(file.read_text(encoding="utf-8"))
        elif suffix == ".toml":
            with file.open("rb") as handle:
                data = tomllib.load(handle)
        elif suffix in (".yaml", ".yml"):
            try:
                import yaml  # type: ignore[import-not-found]
            except ImportError as exc:
                raise MissingDependencyError(
                    "读取 YAML 配置需要 PyYAML：pip install PyYAML"
                ) from exc
            data = yaml.safe_load(file.read_text(encoding="utf-8"))
        else:
            raise DataIOError(f"不支持的配置格式：{suffix or '(无扩展名)'}")
    except (OSError, json.JSONDecodeError, tomllib.TOMLDecodeError) as exc:
        raise DataIOError(f"读取配置失败：{file}: {exc}") from exc
    if not isinstance(data, Mapping):
        raise ConfigError(f"配置顶层必须是对象/映射，实际：{type(data).__name__}")
    return dict(deepcopy(data))


def merge_config(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """递归深合并；``override`` 中的 ``None`` 表示显式删除该键。不修改入参。"""
    result: dict[str, Any] = deepcopy(dict(base))
    for key, value in override.items():
        if value is None:
            result.pop(key, None)
            continue
        current = result.get(key)
        if isinstance(current, Mapping) and isinstance(value, Mapping):
            result[key] = merge_config(current, value)
        else:
            result[key] = deepcopy(value)
    return result


def normalize_config(obj: Any) -> Any:
    """转成可 JSON 序列化、键序稳定的结构（字典键排序、元组转列表）。"""
    from datetime import date, datetime
    from enum import Enum
    from pathlib import Path

    from ..utilities.hashing import _json_default  # 局部导入避免循环

    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, (datetime, date, Path)):
        return _json_default(obj)
    if isinstance(obj, Mapping):
        return {str(k): normalize_config(v) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))}
    if isinstance(obj, (list, tuple, set, frozenset)):
        values = sorted(obj, key=str) if isinstance(obj, (set, frozenset)) else list(obj)
        return [normalize_config(v) for v in values]
    if hasattr(obj, "to_dict") and callable(obj.to_dict):
        return normalize_config(obj.to_dict())
    raise ConfigError(f"无法规范化配置节点：{type(obj).__name__}")


def require_keys(
    mapping: Mapping[str, Any],
    keys: Iterable[str],
    *,
    where: str = "config",
) -> None:
    missing = [key for key in keys if key not in mapping]
    if missing:
        raise ConfigError(f"{where} 缺少必填键：{sorted(missing)}")
