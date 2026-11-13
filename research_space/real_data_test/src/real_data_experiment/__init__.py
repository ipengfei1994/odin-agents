"""真实数据实验线（R：经验数据驱动；H：经验锚定半合成）。

输入：``data/heihe_structure_data``
输出：``output/real_data_output``
分析：``analysis/real``
"""
from __future__ import annotations

from pathlib import Path

from experiment_core import bootstrap

# 导入本包任一子模块前先把三个底座的 src 目录加入搜索路径。
bootstrap.setup_imports(Path(__file__).resolve().parents[1])

__version__ = "0.1.0"

__all__ = ["__version__"]
