"""实验、议题与意见维度 Schema 相关契约。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .base import ODINBaseModel
from .enums import SimulationMode


class SeedBundle(BaseModel):
    """按用途拆分的随机种子（实施文档 3.5 节）。

    网络、意见初始化、Feed 抽样、治理策略使用彼此独立的种子，
    避免某一模块改动影响其他模块的可复现性。
    """

    model_config = ConfigDict(extra="forbid")

    network: int = Field(ge=0, description="网络生成种子")
    opinion_init: int = Field(ge=0, description="意见初始化种子")
    feed_sampling: int = Field(ge=0, description="Feed 抽样种子")
    governance: int = Field(ge=0, description="治理策略种子")
    extra: dict[str, int] = Field(default_factory=dict, description="其他用途种子")


class DimensionSpec(BaseModel):
    """单个意见维度的定义；范围与含义来自议题 Schema。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1)
    label: str | None = None
    description: str | None = None
    min_value: float = -1.0
    max_value: float = 1.0

    @model_validator(mode="after")
    def check_range(self) -> "DimensionSpec":
        if self.min_value >= self.max_value:
            raise ValueError("min_value 必须小于 max_value")
        return self


class DimensionSchema(BaseModel):
    """议题维度 Schema。代码不硬编码具体维度，全部由外部文件提供。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schema_version: str = Field(min_length=1)
    schema_id: str = Field(min_length=1)
    dimensions: list[DimensionSpec] = Field(min_length=1)

    @property
    def dimension_names(self) -> list[str]:
        """维度名称列表（顺序即意见向量中维度的顺序）。"""
        return [d.name for d in self.dimensions]

    @field_validator("dimensions")
    @classmethod
    def check_unique_names(cls, value: list[DimensionSpec]) -> list[DimensionSpec]:
        names = [d.name for d in value]
        if len(names) != len(set(names)):
            raise ValueError("维度名称必须唯一")
        return value


class ContextEvent(BaseModel):
    """议题上下文时间线中的一条事件。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    round: int = Field(ge=0)
    event_type: str = Field(min_length=1)
    description: str = ""


class IssueSpec(ODINBaseModel):
    """议题定义。``dimension_schema_ref`` 指向外部 DimensionSchema.schema_id。"""

    issue_id: str = Field(min_length=1)
    dimension_schema_ref: str = Field(min_length=1)
    context_timeline: list[ContextEvent] = Field(default_factory=list)
    title: str | None = None
    description: str | None = None


class ExperimentConfig(ODINBaseModel):
    """一次实验的总配置。"""

    experiment_id: str = Field(min_length=1)
    simulation_mode: SimulationMode
    rounds: int = Field(gt=0)
    seed_bundle: SeedBundle
    repeat_count: int = Field(default=1, ge=1)
    persona_library_ref: str = Field(min_length=1)
    description: str | None = None
