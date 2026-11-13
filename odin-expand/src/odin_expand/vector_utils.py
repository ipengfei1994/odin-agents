"""维度无关的归一化距离工具（放在中立模块，避免子包之间循环导入）。"""
from __future__ import annotations

import math
from collections.abc import Sequence

from odin_foundation.vectors import distance

__all__ = ["normalized_distance"]


def normalized_distance(a: Sequence[float], b: Sequence[float]) -> float:
    """欧氏距离除以 ``sqrt(D)``，使同一阈值在任意维度数量下含义一致。"""
    if not a:
        return 0.0
    return distance(a, b) / math.sqrt(len(a))
