"""Sprint 6 单元测试：M12 追加式存储、Parquet schema 与数据校验。"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from odin_social.storage import (
    PARQUET_TABLES,
    TABLE_COLUMNS,
    RunStore,
    common_fields,
    normalize_row,
    validate_dataset,
)


def _fields(run_id: str = "run_a", step: int = 0) -> dict:
    return common_fields(
        experiment_id="exp_sprint6_001",
        design_id="unit",
        run_id=run_id,
        arm_id="control",
        seed=7001,
        repeat_index=0,
        step=step,
    )


def test_append_only_and_unique_keys(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    first = {**_fields(0), "event_id": "evt_1", "event_type": "round_start", "payload": {"a": 1}}
    store.append("event_log", [first])
    store.append("event_log", [{**_fields(1), "event_id": "evt_2", "event_type": "warning", "payload": {}}])
    lines = (tmp_path / "event_log.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["event_id"] == "evt_1"
    with pytest.raises(ValueError, match="主键重复"):
        store.append("event_log", [first])
    with pytest.raises(ValueError, match="未声明字段"):
        normalize_row("event_log", {**first, "unknown_column": 1})


def test_parquet_schema_is_stable_across_exports(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    common = _fields(0)
    store.append(
        "step_state",
        [
            {
                **common,
                "state_id": "state_1",
                "state_hash": "hash_1",
                "snapshot_ref": "snapshots/run_a/state_0000.json",
                "observation": {"polarization_metrics": {"polarization_score.score": 0.3}},
                "is_terminal": False,
            }
        ],
    )
    store.append(
        "polarization_metrics",
        [
            {
                **common,
                "metric_id": "polarization_score",
                "key": "polarization_score.score",
                "value": 0.3,
                "state_id": "state_1",
            }
        ],
    )
    files = store.export_parquet(("step_state", "polarization_metrics"))
    schema_before = {name: store.parquet_schema(name) for name in files}
    assert set(schema_before["step_state"]) == set(TABLE_COLUMNS["step_state"])
    frame = pd.read_parquet(tmp_path / "step_state.parquet")
    assert frame["step"].tolist() == [0]
    assert json.loads(frame["observation"].iloc[0])["polarization_metrics"] == {
        "polarization_score.score": 0.3
    }

    store.append(
        "step_state",
        [{**_fields(1), "state_id": "state_2", "state_hash": "hash_2", "is_terminal": True}],
    )
    store.export_parquet(("step_state", "polarization_metrics"))
    schema_after = {name: store.parquet_schema(name) for name in files}
    assert schema_before == schema_after
    assert set(PARQUET_TABLES).issuperset({"governance_transitions", "polarization_metrics"})


def test_snapshots_and_trace_reconstruction(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    ref = store.write_snapshot("run_a", 0, {"opinions": [[0.1, 0.2]], "round": 0})
    assert store.load_snapshot(ref)["round"] == 0
    for step in (0, 1):
        store.append(
            "step_state",
            [{**_fields(step=step), "state_id": f"state_{step}", "state_hash": f"h{step}", "snapshot_ref": ref}],
        )
        store.append(
            "polarization_metrics",
            [{**_fields(step=step), "key": "polarization_score.score", "value": 0.2, "state_id": f"state_{step}"}],
        )
        store.append(
            "event_log",
            [{**_fields(step=step), "event_id": f"evt_{step}", "event_type": "round_start", "payload": {}}],
        )
        store.append("intervention_log", [{**_fields(step=step), "action_id": f"act_{step}"}])
        store.append(
            "governance_decisions",
            [{**_fields(step=step), "decision_id": f"dec_{step}", "action_id": f"act_{step}"}],
        )
    store.append("experiment_manifest", [{**_fields(), "config_hash": "cfg"}])
    trace = store.load_trace("run_a")
    timeline = trace.reconstruction("run_a")
    assert [item["step"] for item in timeline] == [0, 1]
    assert timeline[1]["event_ids"] == ["evt_1"]
    assert timeline[0]["state_hash"] == "h0"
    assert store.counts()["step_state"] == 2


def test_validation_detects_duplicate_event_ids(tmp_path: Path) -> None:
    store = RunStore(tmp_path)
    for step in (0, 1):
        store.append(
            "step_state",
            [{**_fields(step=step), "state_id": f"state_{step}", "snapshot_ref": "missing.json"}],
        )
        store.append(
            "polarization_metrics",
            [{**_fields(step=step), "key": "polarization_score.score", "value": 0.1}],
        )
    store.append("experiment_manifest", [{**_fields(), "config_hash": "cfg"}])
    # 直接构造一份含重复 event_id 的轨迹（绕过 append 主键检查）
    trace = store.load_trace()
    trace.tables["event_log"] = [
        {**_fields(0), "event_id": "evt_dup", "event_type": "round_start"},
        {**_fields(1), "event_id": "evt_dup", "event_type": "warning"},
    ]
    report = validate_dataset(store, trace=trace)
    assert not report.ok
    assert report.checks["unique_event_ids"] is False
    assert any("event_log" in error for error in report.errors)
