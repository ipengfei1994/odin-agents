"""M07：意见更新日志（实施文档 §9.4 / M12 事件日志的最小前置）。

每轮追加一条：模型名/版本、参数哈希、随机种子、更新前后状态哈希、
使用的曝光/互动引用、诊断指标与状态。日志不可事后覆盖。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, Field

from .base import UpdateResult

if TYPE_CHECKING:
    from .mathematical_engine import OpinionUpdate


class OpinionUpdateLog(BaseModel):
    """单次意见更新的可追溯记录。"""

    model_config = ConfigDict(extra="forbid")

    round: int = Field(ge=0)
    model_name: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    parameters_hash: str = Field(min_length=1)
    seed: int | None = None
    input_hash: str = Field(min_length=1)
    output_hash: str = Field(min_length=1)
    network_snapshot_id: str | None = None
    exposure_refs: list[str] = Field(default_factory=list)
    interaction_refs: list[str] = Field(default_factory=list)
    diagnostics: dict[str, float] = Field(default_factory=dict)
    projections: list[dict[str, Any]] = Field(default_factory=list)
    status: str = Field(default="ok", min_length=1)
    errors: list[str] = Field(default_factory=list)


def build_update_log(
    result: UpdateResult,
    *,
    round: int,
    network_snapshot_id: str | None = None,
) -> OpinionUpdateLog:
    """把统一更新结果转换为可持久化日志。"""
    return OpinionUpdateLog(
        round=round,
        model_name=result.model_name,
        model_version=result.model_version,
        parameters_hash=result.parameters_hash,
        seed=result.seed,
        input_hash=result.input_hash,
        output_hash=result.output_hash,
        network_snapshot_id=network_snapshot_id,
        exposure_refs=list(result.exposure_refs),
        interaction_refs=list(result.interaction_refs),
        diagnostics=dict(result.diagnostics),
        projections=[dict(item) for item in result.projections],
        status="ok",
    )


def build_update_log_from_update(
    update: "OpinionUpdate",
    *,
    network_snapshot_id: str | None = None,
) -> OpinionUpdateLog:
    """把统一 ``OpinionUpdate`` 结构转换为更新日志。"""
    return OpinionUpdateLog(
        round=update.round,
        model_name=update.model_name,
        model_version=update.model_version,
        parameters_hash=update.parameters_hash,
        seed=update.seed,
        input_hash=update.input_hash,
        output_hash=update.output_hash or "unavailable",
        network_snapshot_id=network_snapshot_id,
        exposure_refs=list(update.exposure_refs),
        interaction_refs=list(update.interaction_refs),
        diagnostics=dict(update.diagnostics),
        projections=[dict(item) for item in update.projections],
        status=update.status,
        errors=list(update.errors),
    )


class OpinionUpdateLogStore(BaseModel):
    """append-only 的更新日志集合。"""

    model_config = ConfigDict(extra="forbid")

    records: list[OpinionUpdateLog] = Field(default_factory=list)

    def append(self, record: OpinionUpdateLog) -> None:
        if self.records and record.round <= self.records[-1].round:
            raise ValueError("更新日志必须按轮次严格递增追加")
        self.records.append(record)

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "OpinionUpdateLogStore":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


__all__ = [
    "OpinionUpdateLog",
    "OpinionUpdateLogStore",
    "build_update_log",
    "build_update_log_from_update",
]
