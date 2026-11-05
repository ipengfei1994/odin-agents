"""一名居民 = 稳定画像 + 动态状态 + 行为参数。"""

from dataclasses import dataclass

from .behavior import Behavior
from .persona import Persona
from .state import AgentState


@dataclass
class Resident:
    persona: Persona
    state: AgentState
    behavior: Behavior

    @property
    def agent_id(self):
        return self.persona.agent_id
