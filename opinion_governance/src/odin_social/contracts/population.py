"""Agent 引用契约。"""

from __future__ import annotations

import re

from pydantic import Field, field_validator

from .base import ODINBaseModel

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class AgentRef(ODINBaseModel):
    """Persona / Agent 只读引用。

    ``persona_hash`` 为 Persona 内容的 SHA-256，仿真期间不得变化。
    本对象只保存引用与哈希，不嵌入 PersonaRecord，也不承载意见或治理动作。
    """

    agent_id: str = Field(min_length=1)
    persona_hash: str = Field(min_length=1)
    persona_schema_version: str = Field(min_length=1)

    @field_validator("persona_hash")
    @classmethod
    def validate_persona_hash(cls, value: str) -> str:
        if not _SHA256_RE.fullmatch(value):
            raise ValueError("persona_hash 必须是 64 位十六进制 SHA-256 字符串")
        return value
