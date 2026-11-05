"""随时间变化的状态。与画像分开存放，避免把初始人设和当前意见写进同一个对象。"""

from dataclasses import dataclass

import numpy as np


@dataclass
class AgentState:
    opinions: np.ndarray
    opinions_init: np.ndarray
    emotion: float
    trust: float
    attention: np.ndarray

    def __post_init__(self):
        self.opinions = np.asarray(self.opinions, dtype=float).copy()
        self.opinions_init = np.asarray(self.opinions_init, dtype=float).copy()
        self.attention = np.asarray(self.attention, dtype=float).copy()
        if self.opinions.shape != self.opinions_init.shape:
            raise ValueError("opinions 与 opinions_init 的维度不一致")
        if self.attention.shape != self.opinions.shape:
            raise ValueError("attention 必须与意见向量等长")
