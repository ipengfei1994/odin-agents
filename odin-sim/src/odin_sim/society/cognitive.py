"""认知型 agent。

它接收这一步的信息，以及数值型 agent 已经做出的基础判断，再决定立场是否改变、
改变哪些意见维度。它不计算新的意见数字。``backend: none`` 时这一层不出场，
数值型的判断直接进入执行器。这里不调用语言模型。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class CognitiveProposal:
    agent_index: int
    info_id: str
    accept_dims: tuple
    reason: str


class AbsentCognitive:
    """语言认知层的空位。调用它不会产生判断，也不计为一次认知调用。"""

    backend = "none"

    def judge(self, step, opinions, informations, numerical_judgments):
        return None
