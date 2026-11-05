"""1000 人规则社会，是 ODIN-Sim 自己的动力学，不再调用外部试点引擎。

数值型 agent 做规则更新和基础信息判断。认知型只判断接不接受、改哪些维度。
治理型按代价和是否已经大规模极化决定能否干预。默认只跑数值型。
"""

from .loader import load_person_model
from .simulation import load_society_config, run_society

__all__ = ["load_person_model", "load_society_config", "run_society"]
