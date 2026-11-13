"""Expand 的轻量工具：结构化日志与稳定模块名（复用 Foundation，不复制实现）。"""
from __future__ import annotations

import logging
from pathlib import Path

from odin_foundation.utilities import content_hash
from odin_foundation.utilities import get_logger as _foundation_logger

__all__ = ["get_logger", "module_name_for_path"]


def get_logger(name: str = "odin_expand") -> logging.Logger:
    return _foundation_logger(name)


def module_name_for_path(path: Path) -> str:
    """由路径内容派生稳定的私有模块名，避免不同路径插件互相覆盖。

    挂在 ``odin_expand.plugins`` 包下，使插件文件里的 ``from ..adapters ...``
    等相对导入能够正常解析（否则顶层加载会报 beyond-top-level-package）。
    """
    return f"odin_expand.plugins._external_{content_hash(str(path.resolve()))[:10]}"
