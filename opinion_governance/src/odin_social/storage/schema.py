"""M12：全链路状态记录的稳定表结构（实施文档 §14 / Sprint 6 专文 §11）。

所有表共享一组溯源列，嵌套结构在 JSONL 里保留原生 dict/list，导出 Parquet
时统一序列化成 JSON 字符串，保证跨 run、跨 seed 的 schema 稳定。
"""

from __future__ import annotations

from typing import Any

SCHEMA_VERSION = "1.0"
DATA_VERSION = "odin_sprint6_dataset@1.0.0"

COMMON_COLUMNS: tuple[str, ...] = (
    "schema_version",
    "experiment_id",
    "design_id",
    "run_id",
    "arm_id",
    "group_id",
    "seed",
    "repeat_index",
    "step",
)

_EXTRA_COLUMNS: dict[str, tuple[str, ...]] = {
    "experiment_manifest": (
        "config_hash", "design_hash", "root_config_path", "config_snapshot",
        "persona_library_sha256", "dimension_schema_id", "issue_id",
        "network_seed", "opinion_init_seed", "feed_sampling_seed",
        "governance_seed", "opinion_update_seed", "seed_derivation",
        "model_name", "model_version", "metric_versions",
        "warning_model_version", "threshold_config_version", "policy_versions",
        "python_version", "dependency_versions", "code_commit",
        "started_at", "ended_at", "failures", "group_label_source",
        "random_stream_rule", "run_count", "rounds",
    ),
    "agent_static_ref": (
        "agent_id", "persona_hash", "persona_schema_version", "group_label", "source",
    ),
    "step_state": (
        "state_id", "state_hash", "snapshot_ref", "opinion_hash",
        "network_version", "feed_version", "model_name", "model_version",
        "metric_versions", "formula_refs", "warning_state", "warning_score",
        "warning_level", "warning_id", "action_id", "decision_id",
        "effective_from_step", "environment_hash", "active_action_ids",
        "observation", "observation_id", "opinion_summary", "network_summary",
        "exposure_summary", "is_terminal",
    ),
    "agent_state": (
        "agent_id", "group_label", "opinion_vector", "opinion_hash",
        "network_degree_in", "network_degree_out", "exposure_count", "state_id",
    ),
    "network_edges": (
        "network_version", "source_id", "target_id", "edge_type", "weight",
        "active", "is_bridge", "state_id",
    ),
    "platform_posts": (
        "content_id", "author_id", "content_type", "text", "sequence",
        "issue_id", "parent_id",
    ),
    "platform_actions": (
        "event_id", "source_action_id", "actor_id", "action_type", "status",
        "target_id", "content_id", "created_content_id", "reason",
    ),
    "exposure_log": (
        "exposure_id", "viewer_id", "content_id", "author_id", "source_type",
        "rank_in_feed", "intervention_id", "ranking_policy_version",
        "was_opened", "was_interacted", "cross_group", "feed_environment_hash",
    ),
    "opinion_trajectory": (
        "state_id", "input_hash", "output_hash", "model_name", "model_version",
        "parameters_hash", "exposure_refs", "interaction_refs", "diagnostics",
        "projections", "status", "errors",
    ),
    "social_state": (
        "state_id", "environment_hash", "feed_count", "exposure_count",
        "unique_viewers", "intervention_exposure_count",
        "cross_group_exposure_rate", "unlabeled_exposure_count",
        "bridge_edge_count", "active_action_ids", "applied_action_ids",
        "snapshot_ref",
    ),
    "polarization_metrics": (
        "metric_id", "key", "value", "version", "formula_ref", "state_id",
    ),
    "warning_log": (
        "warning_id", "status", "risk_score", "risk_level", "triggered_rules",
        "feature_values", "reasons", "warning_model_version",
        "threshold_config_version", "evidence_sufficiency", "state_id",
    ),
    "governance_decisions": (
        "decision_id", "action_id", "policy_id", "policy_version",
        "strategy_id", "strategy_version", "action_type", "action_source",
        "execution_status", "planned_at_step", "effective_from_step",
        "duration_steps", "ended_at_step", "parameters", "target_agent_ids",
        "target_group_ids", "target_content_ids", "observation",
        "observation_id", "state_id", "next_state_id", "next_observation_id",
        "next_round", "warning_id", "trigger_rules", "triggered", "is_no_op",
        "changed_fields", "before_environment_hash", "after_environment_hash",
        "applied_at_step", "suppressed_reason",
    ),
    "intervention_log": (
        "action_id", "decision_id", "policy_id", "status", "planned_at_step",
        "effective_from_step", "duration_steps", "ended_at_step",
        "applied_at_step", "expired_at_step", "changed_fields",
        "before_environment_hash", "after_environment_hash", "status_history",
        "result_summary", "notes",
    ),
    "feedback": (
        "action_id", "feedback_id", "feedback_window_start",
        "feedback_window_end", "components", "feedback_valid", "notes",
    ),
    "governance_transitions": (
        "transition_id", "decision_id", "action_id", "policy_id",
        "strategy_id", "action_type", "is_no_op",
        "observation", "action", "next_observation", "reward_components",
        "reward", "done", "action_effective_step", "action_applied_at_step",
        "feedback_window_start", "feedback_window_end", "feedback_valid",
        "feedback", "full_state_ref", "next_full_state_ref", "metric_version",
        "model_version", "rule_version", "data_version", "source",
        "observation_id", "next_observation_id", "state_id", "next_state_id",
    ),
    "event_log": (
        "event_id", "event_type", "payload", "action_id", "state_id", "ref_id",
    ),
}

TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    name: COMMON_COLUMNS + extra for name, extra in _EXTRA_COLUMNS.items()
}

#: 大型轨迹表单独导出 Parquet（Sprint 6 专文 §12.6）。
PARQUET_TABLES: tuple[str, ...] = (
    "step_state",
    "agent_state",
    "network_edges",
    "exposure_log",
    "opinion_trajectory",
    "social_state",
    "polarization_metrics",
    "warning_log",
    "governance_decisions",
    "intervention_log",
    "feedback",
    "governance_transitions",
    "event_log",
)

_INT_COLUMNS: frozenset[str] = frozenset(
    {
        "step", "round", "rounds", "seed", "repeat_index", "run_count",
        "rank_in_feed", "sequence", "sample_size", "valid_observations",
        "planned_at_step", "effective_from_step", "duration_steps",
        "ended_at_step", "applied_at_step", "expired_at_step", "next_round",
        "action_effective_step", "action_applied_at_step",
        "feedback_window_start", "feedback_window_end",
        "agent_count", "feed_count", "exposure_count", "unique_viewers",
        "intervention_exposure_count", "unlabeled_exposure_count",
        "bridge_edge_count", "network_degree_in", "network_degree_out",
        "network_seed", "opinion_init_seed", "feed_sampling_seed",
        "governance_seed", "opinion_update_seed", "window_size",
    }
)

_FLOAT_COLUMNS: frozenset[str] = frozenset(
    {
        "value", "weight", "risk_score", "evidence_sufficiency",
        "cross_group_exposure_rate", "reward", "warning_score",
    }
)

_BOOL_COLUMNS: frozenset[str] = frozenset(
    {
        "done", "feedback_valid", "is_no_op", "is_terminal", "triggered",
        "is_bridge", "active", "cross_group", "was_opened", "was_interacted",
    }
)


def column_kind(name: str) -> str:
    """列名 → Parquet 逻辑类型；同一列在所有 run 中类型恒定。"""
    if name in _INT_COLUMNS or name.endswith(("_count", "_steps", "_step", "_index")):
        return "Int64"
    if name in _FLOAT_COLUMNS or name.startswith(("mean_", "delta_", "max_", "min_")):
        return "float64"
    if name in _BOOL_COLUMNS or name.startswith(("is_", "has_", "was_")):
        return "boolean"
    return "string"


def common_fields(
    *,
    experiment_id: str,
    design_id: str,
    run_id: str,
    arm_id: str,
    seed: int,
    repeat_index: int,
    step: int,
    schema_version: str = SCHEMA_VERSION,
) -> dict[str, Any]:
    """生成所有表共用的溯源字段；``group_id`` 与 ``arm_id`` 同义便于下游筛选。"""
    return {
        "schema_version": schema_version,
        "experiment_id": experiment_id,
        "design_id": design_id,
        "run_id": run_id,
        "arm_id": arm_id,
        "group_id": arm_id,
        "seed": int(seed),
        "repeat_index": int(repeat_index),
        "step": int(step),
    }


def normalize_row(table: str, row: dict[str, Any]) -> dict[str, Any]:
    """校验字段白名单并补齐缺失列为 ``None``；任何未知字段都视为 schema 漂移。"""
    columns = TABLE_COLUMNS.get(table)
    if columns is None:
        raise ValueError(f"未知数据表: {table}")
    unknown = sorted(set(row) - set(columns))
    if unknown:
        raise ValueError(f"表 {table} 出现未声明字段: {unknown}")
    return {column: row.get(column) for column in columns}


__all__ = [
    "SCHEMA_VERSION",
    "DATA_VERSION",
    "COMMON_COLUMNS",
    "TABLE_COLUMNS",
    "PARQUET_TABLES",
    "column_kind",
    "common_fields",
    "normalize_row",
]
