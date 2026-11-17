"""M00：公共接口与数据契约。

13 个核心对象全部在此统一导出，其他模块只依赖本包，不自定义同名字段。
"""

from .base import ODINBaseModel
from .enums import (
    ActionType,
    ContentType,
    EdgeType,
    GovernanceActionType,
    RiskLevel,
    SimulationMode,
    SourceType,
)
from .experiment import (
    ContextEvent,
    DimensionSchema,
    DimensionSpec,
    ExperimentConfig,
    IssueSpec,
    SeedBundle,
)
from .population import AgentRef
from .opinion import OpinionState
from .network import NetworkEdge
from .platform import ContentItem, PlatformAction
from .feed import ExposureEvent
from .state import SocialState
from .analysis import PolarizationMetrics, WarningEvent
from .governance import GovernanceTransition, InterventionPlan, TargetScope

__all__ = [
    "ODINBaseModel",
    "SimulationMode",
    "EdgeType",
    "ActionType",
    "ContentType",
    "SourceType",
    "RiskLevel",
    "GovernanceActionType",
    "SeedBundle",
    "DimensionSpec",
    "DimensionSchema",
    "ContextEvent",
    "IssueSpec",
    "ExperimentConfig",
    "AgentRef",
    "OpinionState",
    "NetworkEdge",
    "PlatformAction",
    "ContentItem",
    "ExposureEvent",
    "SocialState",
    "PolarizationMetrics",
    "WarningEvent",
    "TargetScope",
    "InterventionPlan",
    "GovernanceTransition",
]
