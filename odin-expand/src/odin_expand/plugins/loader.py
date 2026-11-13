"""``ODIN_PLUGINS`` 加载器（Expand 侧的非侵入式桥接）。

设计稿要求「只设置 ODIN_PLUGINS 即可挂载」，但本工作区的 odin-sim v0.1.0 没有
内建加载器、也不允许修改其源码。因此由 Expand 提供等价实现：

* 支持逗号分隔的 Python 模块名或 ``.py`` 文件路径；
* 每个插件必须提供可调用的 ``register()``；
* 失败**不静默**：记录结构化错误，``strict=True`` 时抛出 ``PluginLoadError``；
* 未设置环境变量且未指定默认插件时不做任何事，原始 Sim 行为保持不变。
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

from ..utilities_logging import get_logger, module_name_for_path

__all__ = [
    "DEFAULT_PLUGIN",
    "ENV_VAR",
    "PluginLoadError",
    "PluginLoadResult",
    "bootstrap",
    "load_entry",
    "load_plugins",
    "parse_entries",
]

ENV_VAR = "ODIN_PLUGINS"
DEFAULT_PLUGIN = "odin_expand.plugins.odin_sim_plugin"


@dataclass(frozen=True)
class PluginLoadResult:
    entry: str
    origin: str
    ok: bool
    error: str | None = None
    registered: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry": self.entry,
            "origin": self.origin,
            "ok": self.ok,
            "error": self.error,
        }


class PluginLoadError(RuntimeError):
    def __init__(self, message: str, *, results: list[PluginLoadResult]) -> None:
        super().__init__(message)
        self.results = results

    def to_dict(self) -> dict[str, Any]:
        return {"message": str(self), "results": [r.to_dict() for r in self.results]}


def _logger(logger: logging.Logger | None) -> logging.Logger:
    return logger or get_logger("odin_expand.plugins")


def parse_entries(value: str | None) -> list[str]:
    """逗号分隔、去空白、去重保序。"""
    if not value:
        return []
    out: list[str] = []
    for part in value.split(","):
        entry = part.strip()
        if entry and entry not in out:
            out.append(entry)
    return out


def _origin(entry: str) -> str:
    path = Path(entry)
    return "path" if entry.endswith(".py") or path.is_file() else "module"


def _import_path(entry: str) -> ModuleType:
    path = Path(entry).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"插件文件不存在：{path}")
    name = module_name_for_path(path)
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法为插件文件创建 import spec：{path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


def _import_module(entry: str) -> ModuleType:
    path = Path(entry)
    if entry.endswith(".py") or path.is_file():
        return _import_path(entry)
    return importlib.import_module(entry)


def load_entry(entry: str) -> dict[str, Any]:
    """导入单个插件并调用 ``register()``；返回注册结果的规范化字典。"""
    module = _import_module(entry)
    fn = getattr(module, "register", None)
    if not callable(fn):
        raise TypeError(f"插件 {entry!r} 未提供可调用的 register()")
    result = fn()
    if result is None:
        return {}
    if not isinstance(result, Mapping):
        raise TypeError(f"插件 {entry!r} 的 register() 应返回映射或 None")
    return dict(result)


def load_plugins(
    env_value: str | None = None,
    *,
    strict: bool = True,
    default_entry: str | None = None,
    logger: logging.Logger | None = None,
) -> list[PluginLoadResult]:
    """读取 ``ODIN_PLUGINS``（或显式传入的值）并逐个加载。

    ``env_value=None`` 时读取环境变量；``env_value=""`` 表示显式「不加载」。
    ``default_entry`` 仅在没有任何条目时生效，用于 ``odin-expand`` 自身 CLI。
    """
    log = _logger(logger)
    raw = os.environ.get(ENV_VAR, "") if env_value is None else env_value
    entries = parse_entries(raw)
    if not entries and default_entry:
        entries = [default_entry]
    results: list[PluginLoadResult] = []

    for entry in entries:
        origin = _origin(entry)
        try:
            registered = load_entry(entry)
            results.append(PluginLoadResult(entry, origin, True, None, registered))
            log.info("odin plugin loaded: %s (%s)", entry, origin)
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            results.append(PluginLoadResult(entry, origin, False, message))
            log.error("odin plugin failed: %s (%s): %s", entry, origin, message)
            if strict:
                raise PluginLoadError(
                    f"插件加载失败：{entry} ({origin})：{message}",
                    results=results,
                ) from exc
    return results


def bootstrap(
    *,
    strict: bool = True,
    default_entry: str | None = DEFAULT_PLUGIN,
    logger: logging.Logger | None = None,
) -> list[PluginLoadResult]:
    """CLI 入口：默认在未提供 ``ODIN_PLUGINS`` 时加载本包插件。"""
    return load_plugins(
        None, strict=strict, default_entry=default_entry, logger=logger
    )
