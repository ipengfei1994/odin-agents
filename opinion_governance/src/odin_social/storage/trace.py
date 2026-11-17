"""M12：从落盘 JSONL 重建的一次实验轨迹（只读视图）。

M13 只消费这里的对象，不直接持有运行期内存状态，保证「M12 → M13」的
衔接是数据文件级别的：即使重新加载，构造出的转移样本也完全一致。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .schema import TABLE_COLUMNS


@dataclass
class RunTrace:
    """按表名组织的记录集合。"""

    tables: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    root: Path | None = None

    def rows(
        self,
        table: str,
        *,
        run_id: str | None = None,
        **filters: Any,
    ) -> list[dict[str, Any]]:
        if table not in TABLE_COLUMNS:
            raise ValueError(f"未知数据表: {table}")
        result = list(self.tables.get(table, ()))
        if run_id is not None:
            result = [row for row in result if row.get("run_id") == run_id]
        for key, value in filters.items():
            result = [row for row in result if row.get(key) == value]
        return result

    def one(self, table: str, **filters: Any) -> dict[str, Any] | None:
        matches = self.rows(table, **filters)
        return matches[0] if matches else None

    def run_ids(self) -> list[str]:
        ids = {
            row.get("run_id")
            for table, rows in self.tables.items()
            if table in TABLE_COLUMNS
            for row in rows
            if row.get("run_id")
        }
        return sorted(str(item) for item in ids)

    def reconstruction(self, run_id: str) -> list[dict[str, Any]]:
        """按 (round) 关联 step_state / 指标 / 事件 / 决策，用于 IT-13。"""
        steps = sorted(
            self.rows("step_state", run_id=run_id), key=lambda row: int(row["step"])
        )
        timeline: list[dict[str, Any]] = []
        for step in steps:
            round_index = int(step["step"])
            timeline.append(
                {
                    "step": round_index,
                    "state_id": step.get("state_id"),
                    "state_hash": step.get("state_hash"),
                    "snapshot_ref": step.get("snapshot_ref"),
                    "metric_count": len(
                        self.rows(
                            "polarization_metrics", run_id=run_id, step=round_index
                        )
                    ),
                    "event_ids": [
                        row.get("event_id")
                        for row in self.rows("event_log", run_id=run_id, step=round_index)
                    ],
                    "decision_ids": [
                        row.get("decision_id")
                        for row in self.rows(
                            "governance_decisions", run_id=run_id, step=round_index
                        )
                    ],
                    "action_ids": [
                        row.get("action_id")
                        for row in self.rows(
                            "governance_decisions", run_id=run_id, step=round_index
                        )
                    ],
                }
            )
        return timeline

    def tables_with_rows(self) -> Iterable[str]:
        return (name for name, rows in self.tables.items() if rows)


__all__ = ["RunTrace"]
