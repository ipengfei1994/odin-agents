"""M13：治理训练数据集导出（JSONL + Parquet）与筛选。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from odin_social.storage.run_store import RunStore
from odin_social.storage.trace import RunTrace

from .transitions import Transition, TransitionBuilder, filter_transitions


def write_jsonl(transitions: Sequence[Transition], path: str | Path) -> Path:
    """一行一个 transition；每行都能被 ``json.loads`` 独立解析。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in transitions:
            handle.write(json.dumps(item.to_row(), ensure_ascii=False, sort_keys=True) + "\n")
    return target


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def export_transitions(
    store: RunStore,
    transitions: Sequence[Transition],
    *,
    trace: RunTrace | None = None,
    builder: TransitionBuilder | None = None,
    filters: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """把转移样本写回 M12 数据集，并额外产出便于离线 RL 使用的别名文件。"""
    active_trace = trace or store.load_trace()
    active_builder = builder or TransitionBuilder(active_trace)
    selected = filter_transitions(transitions, **(dict(filters or {})))
    rows = [item.to_row() for item in selected]
    store.append("governance_transitions", rows)
    parquet_files = store.export_parquet(("governance_transitions",))
    alias_jsonl = write_jsonl(selected, store.root / "transitions.jsonl")
    alias_parquet = store.root / "transitions.parquet"
    alias_parquet.write_bytes((store.root / parquet_files["governance_transitions"]).read_bytes())
    return {
        "transition_count": len(selected),
        "table_jsonl": "governance_transitions.jsonl",
        "table_parquet": parquet_files["governance_transitions"],
        "alias_jsonl": alias_jsonl.name,
        "alias_parquet": alias_parquet.name,
    }


def build_dataset(
    store: RunStore,
    *,
    trace: RunTrace | None = None,
    primary_metric: str | None = None,
    feedback_window_steps: int = 0,
    reward_weights: Mapping[str, float] | None = None,
    rule_version: str | None = None,
    filters: Mapping[str, Any] | None = None,
    export: bool = True,
) -> tuple[list[Transition], dict[str, Any]]:
    """M12 轨迹 → M13 转移样本 → JSONL/Parquet 导出（Sprint 6 完成标志）。"""
    active_trace = trace or store.load_trace()
    kwargs: dict[str, Any] = {
        "feedback_window_steps": feedback_window_steps,
        "reward_weights": reward_weights,
    }
    if primary_metric is not None:
        kwargs["primary_metric"] = primary_metric
    if rule_version is not None:
        kwargs["rule_version"] = rule_version
    builder = TransitionBuilder(active_trace, **kwargs)
    selected = builder.build(**(dict(filters or {})))
    info = (
        export_transitions(
            store, selected, trace=active_trace, builder=builder, filters=filters
        )
        if export
        else {"transition_count": len(selected)}
    )
    return selected, info


def validate_transitions(transitions: Sequence[Transition]) -> dict[str, Any]:
    """逐条检查时间顺序、动作来源和反馈口径，供端到端验收使用。"""
    errors: list[str] = []
    for item in transitions:
        if item.action_effective_step != item.step + 1:
            errors.append(f"{item.transition_id}: 生效轮次不是 step+1")
        if item.next_observation.get("next_round") != item.step + 1:
            errors.append(f"{item.transition_id}: next_observation 轮次不匹配")
        if item.observation_id == item.next_observation_id:
            errors.append(f"{item.transition_id}: s_t 与 s_(t+1) 引用相同观测")
        if any(str(key).startswith("next_") for key in item.observation):
            errors.append(f"{item.transition_id}: observation 泄漏未来字段")
        if not any(value is not None for value in item.feedback.values()):
            errors.append(f"{item.transition_id}: 反馈全为 None")
        if item.feedback_window_end < item.feedback_window_start:
            errors.append(f"{item.transition_id}: 反馈窗口倒置")
        try:
            item.to_contract()
        except ValueError as exc:
            errors.append(f"{item.transition_id}: 不满足 M00 契约: {exc}")
    return {
        "ok": not errors,
        "count": len(transitions),
        "no_op_count": sum(1 for item in transitions if item.is_no_op),
        "treatment_count": sum(1 for item in transitions if not item.is_no_op),
        "done_count": sum(1 for item in transitions if item.done),
        "feedback_valid_count": sum(1 for item in transitions if item.feedback_valid),
        "errors": errors,
    }


__all__ = [
    "write_jsonl",
    "read_jsonl",
    "export_transitions",
    "build_dataset",
    "validate_transitions",
]
