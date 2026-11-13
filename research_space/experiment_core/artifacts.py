"""单次 Run 的产物落盘：流式事件表 + 静态报告 + 关键快照。

设计依据：v0.2 §10.1/§10.2/§10.3、v0.3 §28.1/§28.2/§28.3。
事件流按行 append 并一次 flush，避免逐行 fsync；JSONL 为权威格式，
CSV 只作为便于阅读的附表，缺失语义以 JSONL 为准。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from odin_foundation.io import write_csv, write_json, write_jsonl

SNAPSHOT_TYPES = (
    "S0_initial", "S_pre_event", "S_warn", "S_pre_action", "S_post_action",
    "S_post_short", "S_post_long", "S_final",
)


class JsonlSink:
    """一次打开、批量写入、关闭时 flush；避免逐行原子写的高开销。"""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._handle = path.open("w", encoding="utf-8", newline="\n")
        self.n_rows = 0

    def write(self, row: Mapping[str, Any]) -> None:
        self._handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":"), default=str) + "\n")
        self.n_rows += 1

    def write_all(self, rows: Iterable[Mapping[str, Any]]) -> None:
        for row in rows:
            self.write(row)

    def close(self) -> None:
        if not self._handle.closed:
            self._handle.flush()
            self._handle.close()

    @property
    def relative_path(self) -> str:
        return self.path.name


class RunArtifacts:
    """一次 Run 的全部输出句柄；所有路径固定在 ``out_dir`` 下。"""

    EVENT_FILES = (
        "exposure_events", "interaction_events", "agent_decisions",
        "state_update_events", "warning_records", "governance_actions",
        "polarization_state", "risk_event_labels", "opinion_long",
        "macro_timeseries",
    )

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        (self.out_dir / "snapshots").mkdir(exist_ok=True)
        (self.out_dir / "metrics").mkdir(exist_ok=True)
        self.sinks: dict[str, JsonlSink] = {
            name: JsonlSink(self.out_dir / "events" / f"{name}.jsonl")
            if name not in ("polarization_state", "risk_event_labels", "macro_timeseries")
            else JsonlSink(self.out_dir / "metrics" / f"{name}.jsonl")
            for name in self.EVENT_FILES
        }
        self.written: dict[str, int] = {}

    def write(self, name: str, row: Mapping[str, Any]) -> None:
        self.sinks[name].write(row)

    def write_many(self, name: str, rows: Iterable[Mapping[str, Any]]) -> None:
        self.sinks[name].write_all(rows)

    def write_json(self, relative: str, payload: Any) -> Path:
        return write_json(self.out_dir / relative, payload)

    def write_jsonl(self, relative: str, rows: Sequence[Mapping[str, Any]]) -> Path:
        return write_jsonl(self.out_dir / relative, rows, atomic=True)

    def write_csv(self, relative: str, rows: Sequence[Mapping[str, Any]],
                  fieldnames: Sequence[str]) -> Path:
        return write_csv(self.out_dir / relative, rows, fieldnames=list(fieldnames))

    def write_snapshot(self, name: str, payload: Mapping[str, Any]) -> Path:
        return write_json(self.out_dir / "snapshots" / f"{name.lower()}.json", payload)

    def close(self) -> dict[str, int]:
        self.written = {name: sink.n_rows for name, sink in self.sinks.items()}
        for sink in self.sinks.values():
            sink.close()
        return dict(self.written)

    def __enter__(self) -> RunArtifacts:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()


def opinion_long_rows(
    trajectory: Sequence[Sequence[Sequence[float]]],
    *,
    run_id: str,
    condition_id: str,
    scenario_id: str,
    seed: int,
    agent_ids: Sequence[str],
    dim_ids: Sequence[str],
    blocks: Sequence[int],
    role_types: Sequence[str],
    exposures_per_agent_round: Mapping[int, Mapping[int, int]],
    interactions_per_agent_round: Mapping[int, Mapping[int, int]],
    update_sources: Mapping[int, Mapping[int, str]],
) -> Iterable[dict[str, Any]]:
    """v0.3 §28.2 的意见长表（惰性生成，不把全量长表堆在内存里）。"""
    for round_index, snapshot in enumerate(trajectory):
        for agent_index, vector in enumerate(snapshot):
            for dim_index, value in enumerate(vector):
                yield {
                    "run_id": run_id,
                    "scenario_id": scenario_id,
                    "condition_id": condition_id,
                    "master_seed": seed,
                    "round": round_index,
                    "sim_time": round_index,
                    "agent_id": agent_ids[agent_index],
                    "dimension_id": dim_ids[dim_index],
                    "opinion_value": value,
                    "opinion_value_design_range": round(2.0 * float(value) - 1.0, 8),
                    "initial_opinion": trajectory[0][agent_index][dim_index],
                    "group_id": blocks[agent_index],
                    "role_type": role_types[agent_index],
                    "exposure_count_window": exposures_per_agent_round.get(round_index, {}).get(agent_index, 0),
                    "interaction_count_window": interactions_per_agent_round.get(round_index, {}).get(agent_index, 0),
                    "last_update_source": update_sources.get(round_index, {}).get(agent_index),
                    "update_component_flags": [],
                }
