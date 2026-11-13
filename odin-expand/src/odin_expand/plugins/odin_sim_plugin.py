"""ODIN-Sim 插件入口：必须提供 ``register()``。

挂载方式（架构 v0.2 §6）：
    export ODIN_PLUGINS="odin_expand.plugins.odin_sim_plugin"
或指向独立路径：
    export ODIN_PLUGINS="/path/to/odin-expand/src/odin_expand/plugins/odin_sim_plugin.py"

**重要事实**：本工作区的 odin-sim v0.1.0 源码中不存在内建 ``ODIN_PLUGINS``
加载器（设计稿 §5.1 描述的是更新版本）。因此在不修改 odin-sim/src 的前提下，
由 ``odin_expand`` 的 CLI/``load_plugins`` 读取该环境变量并调用本模块的
``register()``。详见 ``runners/cli.py`` 与 README。
"""
from __future__ import annotations

from collections.abc import Mapping
from types import ModuleType
from typing import Any

from ..adapters.bundle import ExpandTopology
from ..adapters.sim_types import registry_api, sim_version
from ..domain_metrics import build_metrics
from ..dynamics.model import ExpandDynamics
from .metadata import (
    DYNAMICS_NAME,
    METRIC_NAMES,
    TOPOLOGY_NAME,
    plugin_metadata,
)

__all__ = ["PLUGIN_API", "plugin_metadata", "register", "unregister"]

PLUGIN_API = "register()->dict"


def _registries() -> ModuleType:
    return registry_api()


def _register_item(registry: Any, name: str, item: Any, *, overwrite: bool) -> str:
    if registry.has(name) and not overwrite:
        existing = registry.get(name)
        if getattr(existing, "__odin_expand__", False):
            return "already_registered"
    registry.register(name, item, overwrite=overwrite)
    return "registered"


def register(*, overwrite: bool = False) -> dict[str, Any]:
    """把 Expand 的实现注册进 ODIN-Sim 的三个公开注册表。

    只做注册，不启动长任务、不写入研究数据。重复调用同一插件是幂等的；
    同名条目若来自其他实现则由注册表拒绝覆盖并抛出明确错误。
    """
    api = _registries()
    registration: dict[str, str] = {}
    registration[DYNAMICS_NAME] = _register_item(
        api.DYNAMICS, DYNAMICS_NAME, ExpandDynamics(), overwrite=overwrite
    )
    registration[TOPOLOGY_NAME] = _register_item(
        api.TOPOLOGY, TOPOLOGY_NAME, ExpandTopology(), overwrite=overwrite
    )
    metrics = build_metrics()
    expected = set(METRIC_NAMES)
    found = {metric.name for metric in metrics}
    if found != expected:
        raise RuntimeError(f"指标集合与元数据不一致：{sorted(found)} vs {sorted(expected)}")
    for metric in metrics:
        registration[metric.name] = _register_item(
            api.METRICS, metric.name, metric, overwrite=overwrite
        )
    payload = plugin_metadata()
    payload["odin_sim_version"] = sim_version()
    payload["registration"] = registration
    return payload


def unregister() -> None:
    """移除本插件注册的全部条目（供测试与插件卸载使用）。"""
    api = _registries()
    api.DYNAMICS.unregister(DYNAMICS_NAME)
    api.TOPOLOGY.unregister(TOPOLOGY_NAME)
    for name in METRIC_NAMES:
        api.METRICS.unregister(name)


def describe() -> Mapping[str, Any]:
    """不改变注册表的只读描述，供挂载检查调用。"""
    payload = plugin_metadata()
    payload["odin_sim_version"] = sim_version()
    return payload
