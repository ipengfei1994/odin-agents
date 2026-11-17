"""意见状态契约。"""

from __future__ import annotations

import math

from pydantic import Field, field_validator

from .base import ODINBaseModel


class OpinionState(ODINBaseModel):
    """某 Agent 在某轮、某议题上的意见向量。

    - ``values`` 以维度名称为键，避免“不带维度说明的数字数组”。
    - ``dimension_schema_version`` 指向维度 Schema 版本，意见向量必须携带。
    - 本对象不写入 PersonaRecord（实施文档 2.4 节）。
    """

    agent_id: str = Field(min_length=1)
    issue_id: str = Field(min_length=1)
    round: int = Field(ge=0)
    dimension_schema_version: str = Field(min_length=1)
    values: dict[str, float] = Field(min_length=1)

    @field_validator("values")
    @classmethod
    def validate_values(cls, value: dict[str, float]) -> dict[str, float]:
        for name, number in value.items():
            if not name.strip():
                raise ValueError("意见维度名称不能为空")
            if not math.isfinite(number):
                raise ValueError("意见值必须是有限数值，不允许 NaN 或无穷大")
        return value
