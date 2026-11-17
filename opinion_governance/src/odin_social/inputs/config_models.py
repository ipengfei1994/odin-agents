"""各配置文件的 Pydantic 模型（M01）。

基础实验字段直接复用 M00 契约；本模块只定义 M01 特有的“文件引用”
与模块配置结构，避免重复定义字段导致漂移。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from odin_social.contracts import (
    AgentRef,
    ExperimentConfig,
    GovernanceActionType,
    TargetScope,
)


class StrictConfigModel(BaseModel):
    """配置文件顶层模型基类：拒绝未知字段。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConfigRef(StrictConfigModel):
    """对另一份配置文件的引用。"""

    path: str = Field(min_length=1)
    version: str | None = None
    source: str = Field(default="local_file", min_length=1)


class GovernanceArmRef(ConfigRef):
    """一个治理臂对策略配置文件的引用。"""

    arm_id: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)


class GovernanceRefs(StrictConfigModel):
    """治理臂列表，至少包含对照组与一个治理组。"""

    arms: list[GovernanceArmRef] = Field(min_length=1)

    @model_validator(mode="after")
    def check_unique_arms(self) -> "GovernanceRefs":
        ids = [arm.arm_id for arm in self.arms]
        if len(ids) != len(set(ids)):
            raise ValueError("arm_id 必须唯一")
        return self


class ExperimentConfigFile(ExperimentConfig):
    """根实验配置：总配置 + 各子配置文件引用。"""

    persona_library: ConfigRef
    issue_spec: ConfigRef
    dimension_schema: ConfigRef
    initial_opinion: ConfigRef
    network: ConfigRef
    platform: ConfigRef
    feed: ConfigRef
    opinion: ConfigRef
    metrics: ConfigRef
    warning: ConfigRef
    governance: GovernanceRefs


class PersonaManifestFile(StrictConfigModel):
    """Persona Library 清单（只读引用的集合）。"""

    schema_version: str = Field(min_length=1)
    library_path: str = Field(min_length=1)
    library_sha256: str | None = None
    agents: list[AgentRef] = Field(default_factory=list)


class InitialOpinionConfig(StrictConfigModel):
    """初始意见分布配置。``parameters.dimensions`` 用于维度一致性校验。"""

    schema_version: str = Field(min_length=1)
    dimension_schema_ref: str = Field(min_length=1)
    distribution: str = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)


class NetworkConfig(StrictConfigModel):
    """社会网络生成配置。"""

    schema_version: str = Field(min_length=1)
    graph_type: str = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)


class PlatformConfig(StrictConfigModel):
    """社媒平台配置。"""

    schema_version: str = Field(min_length=1)
    max_actions_per_round: int = Field(default=1, ge=1)
    allowed_action_types: list[str] = Field(default_factory=list)


class FeedConfig(StrictConfigModel):
    """Feed 与曝光配置。"""

    schema_version: str = Field(min_length=1)
    candidate_pool_size: int = Field(default=100, ge=1)
    feed_size: int = Field(default=20, ge=1)
    ranking: str = "chronological"


class OpinionConfig(StrictConfigModel):
    """意见演化模型配置。``parameters.dimensions`` 用于维度一致性校验。

    ``opinion_min`` / ``opinion_max`` 是全局意见范围（Sprint 4 专文 §3.1），
    与 ``DimensionSchema`` 的逐维范围取交集；``range_policy`` 决定越界处理。
    """

    schema_version: str = Field(min_length=1)
    dimension_schema_ref: str = Field(min_length=1)
    engine: str = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
    opinion_min: float | None = None
    opinion_max: float | None = None
    range_policy: str = "strict"


class MetricConfig(StrictConfigModel):
    """极化指标配置。

    ``parameters`` 可携带实验设定提供的群体标签、维度权重与固定基线等；
    ``missing_value_policy`` 明确缺失值处理口径，避免静默补造数值。
    """

    schema_version: str = Field(min_length=1)
    metrics: list[str] = Field(min_length=1)
    parameters: dict[str, Any] = Field(default_factory=dict)
    missing_value_policy: str = "strict"


class RuleCondition(StrictConfigModel):
    """预警规则中的一个原子条件（``all`` 组合规则使用）。"""

    feature: str = Field(default="level", min_length=1)
    operator: str = Field(default="gte", min_length=1)
    threshold: float
    threshold_source: str = Field(default="configured", min_length=1)
    metric_key: str | None = None


class BaselineFeatureSpec(StrictConfigModel):
    """基线分布法用到的参考均值 / 标准差（不得每轮重算）。"""

    mean: float
    std: float = Field(ge=0.0)


class WarningRule(StrictConfigModel):
    """一条预警规则。

    保留 Sprint 1 的 ``operator`` / ``threshold`` 简易写法；Sprint 5 起也支持
    ``feature``（对滚动特征判定）与 ``all``（多条件组合）。
    """

    rule_id: str = Field(min_length=1)
    metric: str = Field(min_length=1)
    operator: str | None = None
    threshold: float | None = None
    risk_level: str = Field(min_length=1)
    feature: str | None = None
    min_consecutive_windows: int = Field(default=1, ge=1)
    all: list[RuleCondition] = Field(default_factory=list)
    threshold_source: str = Field(default="configured", min_length=1)

    @model_validator(mode="after")
    def check_condition(self) -> "WarningRule":
        if not self.all and (self.operator is None or self.threshold is None):
            raise ValueError("规则必须提供 operator + threshold，或提供 all 条件组合")
        return self

    def conditions(self) -> list[RuleCondition]:
        """统一展开为原子条件列表，便于规则引擎只处理一种形态。"""
        if self.all:
            return [condition.model_copy(deep=True) for condition in self.all]
        assert self.operator is not None and self.threshold is not None
        feature = self.feature or (
            "change" if self.operator in {"increase", "decrease"} else "level"
        )
        return [
            RuleCondition(
                feature=feature,
                operator=self.operator,
                threshold=self.threshold,
                threshold_source=self.threshold_source,
                metric_key=self.metric,
            )
        ]


class WarningConfig(StrictConfigModel):
    """风险预警配置（M09）。

    ``window_size`` 是滚动窗口长度 W；``variance_ddof`` 固定方差口径并写入输出；
    ``baseline`` 来自无干预/稳定状态重复实验，不在运行期按当前轮次重算。
    """

    schema_version: str = Field(min_length=1)
    rules: list[WarningRule] = Field(default_factory=list)
    lookback_rounds: int = Field(default=1, ge=1)
    window_size: int = Field(default=5, ge=2)
    variance_ddof: int = Field(default=1, ge=0)
    metric_keys: list[str] = Field(default_factory=list)
    warning_model_version: str = Field(default="rule_based@1.0.0", min_length=1)
    threshold_config_version: str = Field(default="thresholds@1.0.0", min_length=1)
    baseline: dict[str, BaselineFeatureSpec] = Field(default_factory=dict)
    min_baseline_std: float = Field(default=1e-9, gt=0.0)

    @model_validator(mode="after")
    def check_window(self) -> "WarningConfig":
        if self.variance_ddof >= self.window_size:
            raise ValueError("variance_ddof 必须小于 window_size")
        return self


class GovernanceConfigFile(StrictConfigModel):
    """单个治理策略的独立配置（Sprint 5 起每种策略带自己的版本）。"""

    strategy_id: str = Field(min_length=1)
    action_type: GovernanceActionType
    target_scope: TargetScope
    parameters: dict[str, Any] = Field(default_factory=dict)
    start_round: int = Field(ge=0)
    end_round: int | None = None
    strategy_version: str = Field(default="1.0.0", min_length=1)
    policy_id: str | None = None
    duration_rounds: int = Field(default=1, ge=1)
    trigger_on: str = Field(default="warning", min_length=1)
    intervention_surface: str | None = None

    @model_validator(mode="after")
    def check_rounds(self) -> "GovernanceConfigFile":
        if self.end_round is not None and self.end_round < self.start_round:
            raise ValueError("end_round 不能小于 start_round")
        if self.trigger_on not in {"warning", "always", "round"}:
            raise ValueError("trigger_on 只能是 warning / always / round")
        return self


class PolicyRef(StrictConfigModel):
    """Sprint 5 策略插件清单中的一项引用。"""

    policy_id: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    version: str | None = None


class GovernanceLoopConfig(StrictConfigModel):
    """预警—治理闭环的调度口径。

    ``effective_from`` 全局声明动作生效轮次，不允许各策略各用一套口径
    （Sprint 4 专文 §4.7）；``fallback_policy_id`` 用于未触发预警时的 no_op 对照。
    Sprint 5 的闭环驱动只实现 ``next_round``；``same_round`` 需要 M11 调整
    Feed 与决策的调度顺序，配置层直接拒绝以免声明与实现不一致。
    """

    schema_version: str = Field(min_length=1)
    effective_from: str = Field(default="next_round", min_length=1)
    default_policy_id: str = Field(min_length=1)
    fallback_policy_id: str = Field(default="no_op", min_length=1)
    policies: list[PolicyRef] = Field(min_length=1)

    @model_validator(mode="after")
    def check_config(self) -> "GovernanceLoopConfig":
        if self.effective_from != "next_round":
            raise ValueError(
                "Sprint 5 闭环驱动只实现 next_round；"
                "same_round 需要 M11 调整 Feed 与决策顺序，配置层不予接受"
            )
        ids = [ref.policy_id for ref in self.policies]
        if len(ids) != len(set(ids)):
            raise ValueError("policy_id 必须唯一")
        if self.default_policy_id not in ids or self.fallback_policy_id not in ids:
            raise ValueError("default_policy_id / fallback_policy_id 必须在 policies 中声明")
        return self

    @property
    def effective_offset(self) -> int:
        return 1 if self.effective_from == "next_round" else 0
