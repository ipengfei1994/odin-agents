"""M12：导出前的数据一致性检查（实施文档 §14.5 / Sprint 6 专文 §13.1）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .run_store import RunStore
from .trace import RunTrace


@dataclass
class ValidationReport:
    """逐项检查结果；``ok`` 为 False 时不应把数据集交给下游训练。"""

    checks: dict[str, bool] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(self.checks.values()) and not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "checks": dict(self.checks), "errors": list(self.errors)}


def validate_dataset(store: RunStore, *, trace: RunTrace | None = None) -> ValidationReport:
    """校验 ID 唯一、轮次可重建、快照可追溯、动作与决策可关联。"""
    active = trace or store.load_trace()
    report = ValidationReport()

    event_ids = [row.get("event_id") for row in active.rows("event_log")]
    report.checks["unique_event_ids"] = len(event_ids) == len(set(event_ids)) and all(event_ids)
    if not report.checks["unique_event_ids"]:
        report.errors.append("event_log 存在重复或缺失 event_id")

    state_ids = [row.get("state_id") for row in active.rows("step_state")]
    report.checks["unique_state_ids"] = len(state_ids) == len(set(state_ids)) and all(state_ids)
    if not report.checks["unique_state_ids"]:
        report.errors.append("step_state 存在重复或缺失 state_id")

    missing_manifest: list[str] = []
    broken_timeline: list[str] = []
    missing_metrics: list[str] = []
    for run_id in active.run_ids():
        if not active.rows("experiment_manifest", run_id=run_id):
            missing_manifest.append(run_id)
        steps = sorted(int(row["step"]) for row in active.rows("step_state", run_id=run_id))
        if steps != list(range(len(steps))):
            broken_timeline.append(run_id)
        for step in steps:
            if not active.rows("polarization_metrics", run_id=run_id, step=step):
                missing_metrics.append(f"{run_id}:{step}")
    report.checks["manifest_per_run"] = not missing_manifest
    report.checks["contiguous_rounds"] = not broken_timeline
    report.checks["metrics_per_round"] = not missing_metrics
    if missing_manifest:
        report.errors.append(f"缺少 experiment_manifest 的 run: {missing_manifest}")
    if broken_timeline:
        report.errors.append(f"轮次不能按 run 连续重建: {broken_timeline}")
    if missing_metrics:
        report.errors.append(f"缺少逐轮指标: {missing_metrics[:5]}")

    missing_snapshots = [
        row.get("snapshot_ref")
        for row in active.rows("step_state")
        if not row.get("snapshot_ref")
        or not (store.root / str(row["snapshot_ref"])).is_file()
    ]
    report.checks["snapshot_refs_exist"] = not missing_snapshots
    if missing_snapshots:
        report.errors.append(f"状态快照引用缺失: {missing_snapshots[:5]}")

    action_ids = {
        row.get("action_id") for row in active.rows("intervention_log")
    }
    dangling = [
        row.get("action_id")
        for row in active.rows("governance_decisions")
        if row.get("action_id") not in action_ids
    ]
    report.checks["decisions_link_to_actions"] = not dangling
    if dangling:
        report.errors.append(f"决策无法关联动作执行记录: {dangling[:5]}")

    ordered = True
    leaked = False
    for row in active.rows("governance_transitions"):
        next_observation = row.get("next_observation") or {}
        if not isinstance(next_observation, dict):
            ordered = False
        if int(row.get("step", -1)) + 1 != int(row.get("action_effective_step", -2)):
            ordered = False
        observation = row.get("observation") or {}
        if isinstance(observation, dict) and any(
            str(key).startswith("next_") for key in observation
        ):
            leaked = True
    report.checks["transition_time_order"] = ordered
    report.checks["no_future_observation_fields"] = not leaked
    if not ordered:
        report.errors.append("转移样本的 s_t / a_t / s_{t+1} 时间顺序不一致")
    if leaked:
        report.errors.append("observation 中出现 next_* 字段，疑似未来信息泄漏")

    return report


__all__ = ["ValidationReport", "validate_dataset"]
