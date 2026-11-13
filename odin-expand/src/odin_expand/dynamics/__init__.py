"""扩展动力学：配置、多维 BC/HK 闭环与 DynamicsModel 实现。"""
from .config import ConfigIssue, ExpandConfig, load_default_config
from .model import DYNAMICS_NAME, ExpandDynamics
from .multidimensional_bc import (
    ExpandSimulation,
    SimulationResult,
    evolve,
    step_series,
)

__all__ = [
    "DYNAMICS_NAME",
    "ConfigIssue",
    "ExpandConfig",
    "ExpandDynamics",
    "ExpandSimulation",
    "SimulationResult",
    "evolve",
    "load_default_config",
    "step_series",
]
