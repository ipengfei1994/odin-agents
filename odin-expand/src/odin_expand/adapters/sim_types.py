"""ODIN-Sim 公共协议类型的**惰性**访问层。

* 不在导入期 ``import odin_sim``：``odin_expand`` 可以在只装了 Foundation 的环境里
  被导入、做纯数据工作；只有真正需要构造引擎对象时才要求 Sim 可用。
* 只使用 ``odin_sim.model`` 暴露的公开类型与 ``odin_sim.model.registry`` 注册表，
  不触碰引擎内部实现，也不 monkey patch。
"""
from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass
from types import ModuleType
from typing import Any

__all__ = [
    "CapabilityDeclaration",
    "SimNotAvailableError",
    "make_capabilities",
    "make_metric_context",
    "make_network",
    "make_network_spec",
    "make_run_output",
    "make_run_request",
    "model_api",
    "registry_api",
    "registry_names",
    "sim_available",
    "sim_version",
]


class SimNotAvailableError(RuntimeError):
    """当前环境缺少 ODIN-Sim，或缺少所需的公开协议类型。"""


@dataclass(frozen=True)
class CapabilityDeclaration:
    """与 ``ModelCapabilities`` 同形状的后备声明，保证无 Sim 环境也能构造模型。"""

    stepwise: bool = False
    multi_dim: bool = True
    requires_control: bool = False
    deterministic_given_seed: bool = True


def sim_available() -> bool:
    try:
        return importlib.util.find_spec("odin_sim") is not None
    except (ImportError, ValueError, AttributeError):
        return False


def sim_version() -> str | None:
    if not sim_available():
        return None
    try:
        module = importlib.import_module("odin_sim")
    except ImportError:
        return None
    return str(getattr(module, "__version__", "unknown"))


def model_api() -> ModuleType:
    if not sim_available():
        raise SimNotAvailableError(
            "未找到 odin_sim：请在同一虚拟环境安装基础仿真引擎，例如 "
            "pip install -e ../odin-sim"
        )
    try:
        return importlib.import_module("odin_sim.model")
    except ImportError as exc:
        raise SimNotAvailableError(f"无法导入 odin_sim.model 公开协议：{exc}") from exc


def registry_api() -> ModuleType:
    return importlib.import_module("odin_sim.model.registry")


def make_run_request(**kwargs: Any) -> Any:
    return model_api().RunRequest(**kwargs)


def make_run_output(**kwargs: Any) -> Any:
    return model_api().RunOutput(**kwargs)


def make_network(**kwargs: Any) -> Any:
    return model_api().Network(**kwargs)


def make_network_spec(**kwargs: Any) -> Any:
    return model_api().NetworkSpec(**kwargs)


def make_metric_context(**kwargs: Any) -> Any:
    return model_api().MetricContext(**kwargs)


def make_capabilities(**kwargs: Any) -> Any:
    """优先使用 Sim 的 ``ModelCapabilities``；缺失时返回同形状的后备对象。"""
    try:
        return model_api().ModelCapabilities(**kwargs)
    except SimNotAvailableError:
        return CapabilityDeclaration(**kwargs)


def registry_names() -> dict[str, list[str]]:
    """读取三个公开注册表的当前条目名（供挂载检查）。"""
    api = registry_api()
    return {
        "dynamics": api.DYNAMICS.names(),
        "topology": api.TOPOLOGY.names(),
        "metrics": api.METRICS.names(),
    }
