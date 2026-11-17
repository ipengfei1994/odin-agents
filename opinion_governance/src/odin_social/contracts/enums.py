"""M00 枚举定义。

治理动作与普通社交行动使用不同的枚举，体现实施文档 0.2 节的边界要求。
"""

from __future__ import annotations

from enum import Enum


class SimulationMode(str, Enum):
    """实验仿真模式。"""

    MATH = "math"
    LLM = "llm"
    HYBRID = "hybrid"


class EdgeType(str, Enum):
    """网络关系类型（实施文档 6.2 节：三类关系分开记录）。"""

    FOLLOW = "follow"
    REPLY = "reply"
    MENTION = "mention"
    REPOST = "repost"
    QUOTE = "quote"
    EXPOSURE = "exposure"


class ActionType(str, Enum):
    """普通社交 Agent 可执行的行动类型。"""

    CREATE_POST = "create_post"
    REPLY = "reply"
    REPOST = "repost"
    QUOTE_POST = "quote_post"
    LIKE = "like"
    FOLLOW = "follow"
    UNFOLLOW = "unfollow"
    MUTE = "mute"


class ContentType(str, Enum):
    """平台内容类型。"""

    POST = "post"
    COMMENT = "comment"
    REPOST = "repost"
    QUOTE = "quote"


class SourceType(str, Enum):
    """信息曝光的来源类型。"""

    FOLLOW_FEED = "follow_feed"
    RECOMMENDATION = "recommendation"
    TRENDING = "trending"
    SEARCH = "search"
    INTERVENTION = "intervention"


class RiskLevel(str, Enum):
    """预警风险等级。"""

    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class GovernanceActionType(str, Enum):
    """治理控制器动作类型（不得作为普通社交 Agent 的属性或 action_space）。"""

    NO_OP = "no_op"
    COUNTER_SPEECH = "counter_speech"
    EXPOSURE_ADJUSTMENT = "exposure_adjustment"
    NETWORK_INTERVENTION = "network_intervention"
    AGENT_SELECTION = "agent_selection"
    FRAMING = "framing"
