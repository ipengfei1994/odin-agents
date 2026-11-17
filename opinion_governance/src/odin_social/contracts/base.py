"""M00 公共基础模型与通用字段（实施文档 2.3 节）。

所有核心对象继承 :class:`ODINBaseModel`，统一包含 schema_version、
experiment_id、run_id、arm_id、round、created_at 字段，并默认拒绝未知字段。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ODINBaseModel(BaseModel):
    """核心对象公共基类。

    - ``extra='forbid'``：未知字段一律拒绝，避免模块间静默传递脏数据。
    - ``validate_assignment``：运行期赋值同样校验。
    - ``created_at`` 默认为 ``None``：保证同一配置重复解析结果一致（可复现）。
      由运行期模块在创建状态时显式写入时间戳。
    """

    model_config = ConfigDict(
        extra="forbid",
        validate_assignment=True,
        str_strip_whitespace=True,
        populate_by_name=True,
    )

    schema_version: str = Field(default="1.0", min_length=1)
    experiment_id: str | None = Field(default=None, min_length=1)
    run_id: str | None = Field(default=None, min_length=1)
    arm_id: str | None = Field(default=None, min_length=1)
    round: int | None = Field(default=None, ge=0)
    created_at: datetime | None = None
