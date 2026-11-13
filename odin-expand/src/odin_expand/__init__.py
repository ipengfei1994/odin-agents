"""ODIN Expand：可挂载到 ODIN-Sim 的研究扩展包。

依赖方向：``odin-expand`` -> ``odin-foundation`` + ``odin-sim`` 公开协议。
Foundation 不反向依赖 Expand；Expand 不复制 Foundation 的通用 Schema / I/O 代码。
"""
from __future__ import annotations

from .plugins.metadata import PLUGIN_VERSION, plugin_metadata

__version__ = "0.1.0"

__all__ = ["PLUGIN_VERSION", "__version__", "plugin_metadata"]
