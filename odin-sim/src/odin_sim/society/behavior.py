"""个体信息处理参数。

``stubbornness`` 缩放规则更新的步长，``epsilon`` 是有界信任阈值。
全局步长 ``alpha``、噪声和耦合矩阵留在配置里，不写进每个人，避免人设字段
悄悄变成另一套动力学。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Behavior:
    stubbornness: float
    confidence: float
    epsilon: float
