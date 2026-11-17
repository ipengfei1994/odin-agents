"""M12：追加式运行存储（JSONL 主存储 + Parquet 分析副本 + 原始快照）。

设计要点（实施文档 §14 / Sprint 6 专文 §11–§12）：

* 四类主表：``experiment_manifest``、``step_state``、``polarization_metrics``、
  ``event_log``；其余表按实施文档 §14.3 的建议逐项落地。
* 所有记录按 ``run_id`` + ``step`` 关联；ID 唯一、历史追加不覆盖。
* 完整 ``X_t`` / 网络 / 环境快照写在 ``snapshots/``，主表只存引用与 hash。
* JSONL 是事实来源；Parquet 由 JSONL 重新导出，列与类型固定。
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .schema import (
    DATA_VERSION,
    PARQUET_TABLES,
    SCHEMA_VERSION,
    TABLE_COLUMNS,
    column_kind,
    normalize_row,
)
from .trace import RunTrace

_UNIQUE_KEYS: dict[str, tuple[str, ...]] = {
    "experiment_manifest": ("run_id",),
    "step_state": ("run_id", "step"),
    "governance_decisions": ("run_id", "step"),
    "event_log": ("event_id",),
    "intervention_log": ("run_id", "action_id"),
    "feedback": ("feedback_id",),
    "governance_transitions": ("transition_id",),
    "warning_log": ("run_id", "step"),
    "opinion_trajectory": ("run_id", "step"),
}


def _json_default(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return str(value)


def _as_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=_json_default)
    return str(value)


def _coerce_series(values: list[Any], kind: str) -> Any:
    import pandas as pd

    series = pd.Series(values, dtype="object")
    if kind == "string":
        return series.map(_as_text).astype("string")
    if kind == "Int64":
        return pd.to_numeric(series, errors="coerce").astype("Int64")
    if kind == "float64":
        return pd.to_numeric(series, errors="coerce").astype("float64")

    def to_bool(value: Any) -> Any:
        if value is None or value is pd.NA:
            return pd.NA
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in {"true", "1"}:
                return True
            if lowered in {"false", "0"}:
                return False
            return pd.NA
        return bool(value)

    return series.map(to_bool).astype("boolean")


class RunStore:
    """一次实验（可含多个 run / arm / seed）的数据集写入器。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "snapshots").mkdir(exist_ok=True)
        self._unique: dict[str, set[tuple[Any, ...]]] = {}
        self._unique_loaded: set[str] = set()
        self._row_counts: dict[str, int] = {name: 0 for name in TABLE_COLUMNS}

    def reset(self) -> None:
        """清空本数据集已知的产物（供重新运行同一实验；不影响其他目录）。"""
        for table in TABLE_COLUMNS:
            for suffix in ("jsonl", "parquet"):
                target = self.path_for(table, suffix=suffix)
                if target.exists():
                    target.unlink()
        for extra in ("transitions.jsonl", "transitions.parquet", "experiment_summary.json"):
            target = self.root / extra
            if target.exists():
                target.unlink()
        snapshots = self.root / "snapshots"
        if snapshots.exists():
            import shutil

            shutil.rmtree(snapshots)
        snapshots.mkdir(exist_ok=True)
        self._unique.clear()
        self._unique_loaded.clear()
        self._row_counts = {name: 0 for name in TABLE_COLUMNS}

    @property
    def data_version(self) -> str:
        return DATA_VERSION

    @property
    def schema_version(self) -> str:
        return SCHEMA_VERSION

    def path_for(self, table: str, suffix: str = "jsonl") -> Path:
        if table not in TABLE_COLUMNS:
            raise ValueError(f"未知数据表: {table}")
        return self.root / f"{table}.{suffix}"

    def append(self, table: str, rows: Iterable[Mapping[str, Any]]) -> int:
        """以追加方式写入记录；重复主键直接拒绝，防止无痕覆盖历史。"""
        columns = TABLE_COLUMNS.get(table)
        if columns is None:
            raise ValueError(f"未知数据表: {table}")
        normalized: list[dict[str, Any]] = [normalize_row(table, dict(row)) for row in rows]
        unique_key = _UNIQUE_KEYS.get(table)
        seen = self._unique.setdefault(table, set())
        target = self.path_for(table)
        if table not in self._unique_loaded and unique_key is not None and target.exists():
            for line in target.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                existing = json.loads(line)
                seen.add(tuple(existing.get(name) for name in unique_key))
            self._unique_loaded.add(table)
        with target.open("a", encoding="utf-8") as handle:
            for row in normalized:
                if unique_key is not None:
                    key = tuple(row.get(name) for name in unique_key)
                    if key in seen:
                        raise ValueError(f"表 {table} 主键重复，拒绝覆盖: {key}")
                    seen.add(key)
                handle.write(
                    json.dumps(
                        row, ensure_ascii=False, sort_keys=True, default=_json_default
                    )
                    + "\n"
                )
        self._row_counts[table] += len(normalized)
        return len(normalized)

    def write_snapshot(
        self, run_id: str, round_index: int, payload: Mapping[str, Any]
    ) -> str:
        """写入一轮完整状态快照，返回相对数据集根目录的引用路径。"""
        target = self.root / "snapshots" / run_id / f"state_{int(round_index):04d}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(payload, ensure_ascii=False, sort_keys=True, default=_json_default),
            encoding="utf-8",
        )
        return target.relative_to(self.root).as_posix()

    def load_snapshot(self, ref: str) -> dict[str, Any]:
        return json.loads((self.root / ref).read_text(encoding="utf-8"))

    def load_trace(self, run_id: str | None = None) -> RunTrace:
        """从 JSONL 重建轨迹，供 M13 / 数据校验使用。"""
        tables: dict[str, list[dict[str, Any]]] = {}
        for table in TABLE_COLUMNS:
            path = self.path_for(table)
            rows: list[dict[str, Any]] = []
            if path.exists():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if run_id is not None and row.get("run_id") != run_id:
                        continue
                    rows.append(row)
            tables[table] = rows
        return RunTrace(tables=tables, root=self.root)

    def export_parquet(self, tables: Sequence[str] | None = None) -> dict[str, str]:
        """把指定表导出为 Parquet；空表也写出固定 schema。"""
        import pandas as pd

        selected = list(tables or PARQUET_TABLES)
        trace = self.load_trace()
        written: dict[str, str] = {}
        for table in selected:
            columns = TABLE_COLUMNS.get(table)
            if columns is None:
                raise ValueError(f"未知数据表: {table}")
            rows = trace.rows(table)
            data: dict[str, Any] = {
                column: _coerce_series(
                    [row.get(column) for row in rows], column_kind(column)
                )
                for column in columns
            }
            frame = pd.DataFrame(data, columns=list(columns))
            target = self.path_for(table, suffix="parquet")
            frame.to_parquet(target, engine="pyarrow", index=False)
            written[table] = target.name
        return written

    def parquet_schema(self, table: str) -> dict[str, str]:
        """读取已导出 Parquet 的列类型，供 schema 稳定性测试。"""
        import pandas as pd

        target = self.path_for(table, suffix="parquet")
        if not target.exists():
            raise FileNotFoundError(f"表 {table} 尚未导出 Parquet")
        frame = pd.read_parquet(target)
        return {column: str(dtype) for column, dtype in frame.dtypes.items()}

    def write_summary(self, payload: Mapping[str, Any]) -> str:
        target = self.root / "experiment_summary.json"
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default),
            encoding="utf-8",
        )
        return target.name

    def read_summary(self) -> dict[str, Any]:
        return json.loads((self.root / "experiment_summary.json").read_text(encoding="utf-8"))

    def counts(self) -> dict[str, int]:
        trace = self.load_trace()
        return {table: len(rows) for table, rows in trace.tables.items()}

    def dataset_manifest(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "data_version": DATA_VERSION,
            "tables": {
                table: {
                    "columns": list(columns),
                    "jsonl": f"{table}.jsonl",
                    "parquet": f"{table}.parquet" if table in PARQUET_TABLES else None,
                }
                for table, columns in TABLE_COLUMNS.items()
            },
            "parquet_tables": list(PARQUET_TABLES),
            "row_counts": self.counts(),
        }


def finite_or_none(value: Any) -> float | None:
    """NaN / Inf 一律写成 ``None``，绝不静默修正为 0。"""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


__all__ = ["RunStore", "finite_or_none"]
