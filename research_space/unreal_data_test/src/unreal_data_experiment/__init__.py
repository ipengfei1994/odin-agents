"""纯虚拟实验线（Synthetic-only Track）。

输入：``data/unreal_structure_data``（由本包 generator 构造，不使用真实数据）
输出：``output/unreal_data_output``
分析：``analysis/unreal``
"""
from __future__ import annotations

from pathlib import Path

from experiment_core import bootstrap

bootstrap.setup_imports(Path(__file__).resolve().parents[1])

__version__ = "0.1.0"

__all__ = ["__version__"]
