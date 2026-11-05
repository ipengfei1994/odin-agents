"""模型层：协议 + 注册表 + 适配器。

导入本包会注册所有内建适配器：参考模型（始终可用）、G3 baseline（需外部内核）、
规则社会 society-v1（本包内的 ``odin_sim.society``），以及环境变量
``ODIN_PLUGINS`` 指定的外部插件。G3 或 society 注册失败**不会**中断导入——平台仍可用，
只是该模型不可用，原因可由 ``odin-sim models`` 查看。society 失败属于本包缺陷，不是缺少外部代码。
"""
from __future__ import annotations

from .protocol import (  # noqa: F401
    DynamicsModel,
    Metric,
    MetricContext,
    ModelCapabilities,
    Network,
    NetworkSpec,
    RunOutput,
    RunRequest,
    TopologyModel,
)
from .registry import DYNAMICS, METRICS, TOPOLOGY, Registry, RegistryError  # noqa: F401

__all__ = [
    "DYNAMICS",
    "METRICS",
    "TOPOLOGY",
    "Registry",
    "RegistryError",
    "DynamicsModel",
    "Metric",
    "MetricContext",
    "ModelCapabilities",
    "Network",
    "NetworkSpec",
    "RunOutput",
    "RunRequest",
    "TopologyModel",
    "register_builtins",
    "builtin_registration_error",
    "extension_errors",
    "load_plugins",
    "PLUGINS_ENV",
]

PLUGINS_ENV = "ODIN_PLUGINS"
"""外部模型插件：逗号分隔的模块名或 ``.py`` 文件路径，每个模块须提供 ``register()``。"""

_builtin_error: str | None = None
_extension_errors: dict[str, str] = {}


def load_plugins(spec: str | None = None) -> dict[str, str]:
    """导入插件并调用其 ``register()``；返回 ``{插件: 失败原因}``（全部成功则为空）。

    插件失败不影响平台和其他插件，原因可由 ``extension_errors()`` 与
    ``odin-sim models`` 查到。
    """
    import importlib
    import importlib.util
    import os
    from pathlib import Path

    raw = os.environ.get(PLUGINS_ENV, "") if spec is None else spec
    errors: dict[str, str] = {}
    for item in (part.strip() for part in raw.split(",")):
        if not item:
            continue
        try:
            if item.endswith(".py"):
                path = Path(item).expanduser().resolve()
                mod_name = f"odin_plugin_{path.stem}"
                module_spec = importlib.util.spec_from_file_location(mod_name, path)
                if module_spec is None or module_spec.loader is None:
                    raise ImportError(f"无法从文件加载插件：{path}")
                module = importlib.util.module_from_spec(module_spec)
                module_spec.loader.exec_module(module)
            else:
                module = importlib.import_module(item)
            register = getattr(module, "register", None)
            if not callable(register):
                raise AttributeError("插件模块缺少 register() 函数")
            register()
        except Exception as exc:
            errors[item] = f"{type(exc).__name__}: {exc}"
    _extension_errors.update({f"plugin:{k}": v for k, v in errors.items()})
    return errors


def extension_errors() -> dict[str, str]:
    """可选适配器与插件的注册失败原因（G3 的原因见 ``builtin_registration_error``）。"""
    return dict(_extension_errors)


def register_builtins() -> None:
    """注册内建实现。重复调用是幂等的（同名覆盖）。

    平台原生的拓扑生成器**不依赖 baseline**，先注册；G3 适配器依赖
    baseline，失败时只记录原因，不影响前面已注册的部分。
    """
    global _builtin_error
    from ..topology.model import TOPOLOGY_NAME, PlatformTopology

    TOPOLOGY.register(TOPOLOGY_NAME, PlatformTopology(), overwrite=True)

    g3_error: str | None = None
    try:
        from .adapters.g3 import register as _register_g3

        _register_g3()
    except Exception as exc:  # pragma: no cover - 取决于外部环境
        g3_error = f"{type(exc).__name__}: {exc}"

    # 参考模型不依赖内核，始终注册：作为内置 CI / 测试 / 离线演示模型，
    # 让平台在没有 odin_g3 时也能端到端跑通。它若失败属平台自身 bug，直接抛出。
    from .adapters.reference import register as _register_ref

    _register_ref()

    # 规则社会是本包动力学。注册失败不影响参考模型，原因记在 extension_errors。
    _extension_errors.pop("society", None)
    try:
        from .adapters.society import register as _register_society

        _register_society()
    except Exception as exc:
        _extension_errors["society"] = f"{type(exc).__name__}: {exc}"

    load_plugins()

    # _builtin_error 仅反映 G3 内核可用性；参考模型失败不掩盖该信息。
    _builtin_error = g3_error


def builtin_registration_error() -> str | None:
    """返回内建适配器注册失败的原因；成功则为 ``None``。"""
    return _builtin_error


register_builtins()
