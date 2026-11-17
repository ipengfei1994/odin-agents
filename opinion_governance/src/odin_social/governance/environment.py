"""M10 明确的环境变量与补丁应用。

治理策略**不直接改写 Agent 意见 / Persona**，只改变这里声明的环境变量：

- ``feed.*``：跨群体曝光混合强度、干预候选与开关（对应 M06 的 ``extra_content_ids``）；
- ``network.*``：跨群体桥接 follow 边（对应 M04 可接触集合）。

before/after hash 只对环境变量计算，轮次与调度状态不参与，便于验证动作生效轮次。
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import NetworkEdge
from odin_social.inputs.manifest import canonical_json, sha256_text


class FeedEnvironment(BaseModel):
    """Feed / 曝光侧的环境变量。"""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    intervention_enabled: bool = False
    intervention_id: str | None = None
    exposure_mix: float = Field(default=0.0, ge=0.0, le=1.0)
    extra_content_ids: list[str] = Field(default_factory=list)
    # 定向注入：为空表示 extra_content_ids 对所有 viewer 生效（广播）；
    # 非空表示只有这些 Agent 的信息流会拿到干预候选（counter_speech 使用）。
    target_agent_ids: list[str] = Field(default_factory=list)
    top_k: int | None = Field(default=None, ge=1)


class NetworkEnvironment(BaseModel):
    """网络侧的环境变量；边集合与本模块外的 follow 图分开记录。"""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    bridge_edges: list[NetworkEdge] = Field(default_factory=list)


class GovernanceEnvironment(BaseModel):
    """某一轮治理环境的完整可变状态。"""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    round: int = Field(default=0, ge=0)
    feed: FeedEnvironment = Field(default_factory=FeedEnvironment)
    network: NetworkEnvironment = Field(default_factory=NetworkEnvironment)
    active_action_ids: list[str] = Field(default_factory=list)

    def fingerprint(self) -> dict[str, Any]:
        """只取环境变量，供确定性 hash 使用。"""
        return self.model_dump(mode="json", include={"feed", "network"})

    def environment_hash(self) -> str:
        return sha256_text(canonical_json(self.fingerprint()))

    def copy_deep(self) -> "GovernanceEnvironment":
        return self.model_copy(deep=True)


class EnvironmentPatch(BaseModel):
    """策略 ``apply()`` 产出的环境补丁；空补丁表示 ``no_op``。"""

    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=1)
    changed_fields: list[str] = Field(default_factory=list)
    feed: dict[str, Any] = Field(default_factory=dict)
    network: dict[str, Any] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.feed and not self.network


def _assign(environment: GovernanceEnvironment, dotted_key: str, value: Any) -> None:
    section, field = dotted_key.split(".", 1)
    target = getattr(environment, section)
    if section == "network" and field == "bridge_edges" and value:
        value = [
            item if isinstance(item, NetworkEdge) else NetworkEdge.model_validate(item)
            for item in value
        ]
    setattr(target, field, value)


def apply_patch(
    environment: GovernanceEnvironment, patch: EnvironmentPatch
) -> tuple[str, str, dict[str, Any]]:
    """应用补丁，返回 ``(before_hash, after_hash, restore)``。"""
    before = environment.environment_hash()
    restore: dict[str, Any] = {}
    for section, values in (("feed", patch.feed), ("network", patch.network)):
        source = getattr(environment, section).model_dump(mode="json")
        for field, value in values.items():
            dotted = f"{section}.{field}"
            restore[dotted] = source.get(field)
            _assign(environment, dotted, value)
    return before, environment.environment_hash(), restore


def restore_patch(
    environment: GovernanceEnvironment, restore: dict[str, Any]
) -> tuple[str, str]:
    """按应用前的值还原环境，用于动作持续时长结束。"""
    before = environment.environment_hash()
    for dotted, value in restore.items():
        _assign(environment, dotted, value)
    return before, environment.environment_hash()


__all__ = [
    "FeedEnvironment",
    "NetworkEnvironment",
    "GovernanceEnvironment",
    "EnvironmentPatch",
    "apply_patch",
    "restore_patch",
]
