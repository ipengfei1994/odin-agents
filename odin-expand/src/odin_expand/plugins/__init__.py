"""ODIN-Sim 插件入口与加载器。"""
from .metadata import (
    DYNAMICS_NAME,
    FOUNDATION_MIN_VERSION,
    METRIC_NAMES,
    PLUGIN_VERSION,
    SIM_API_VERSION,
    TOPOLOGY_NAME,
    compatibility_notes,
    plugin_metadata,
)

__all__ = [
    "DYNAMICS_NAME",
    "FOUNDATION_MIN_VERSION",
    "METRIC_NAMES",
    "PLUGIN_VERSION",
    "SIM_API_VERSION",
    "TOPOLOGY_NAME",
    "compatibility_notes",
    "plugin_metadata",
]
