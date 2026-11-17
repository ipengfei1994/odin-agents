"""M11：实验组结果比较（Sprint 6 专文 §10.3 / §10.5）。

比较量至少包含：最终值 ``P_T``、全程均值、曲线下面积 AUC、峰值、
达到预警阈值的时间、治理动作触发 / 执行次数与持续时间，以及机制指标。
同一 seed 在各组使用同一外生随机流（CRN），因此额外给出配对差值、
样本标准差、标准误与配对相关性；相关性只用于诊断方差缩减是否成立，
不把任何结果外推为现实政策效果（§10.6）。
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from .config import ExperimentDesign
from .scheduler import ArmRunResult

_COMPARE_METRICS = (
    "final_value",
    "mean_value",
    "auc",
    "peak",
    "warning_onset",
    "action_trigger_count",
    "applied_action_count",
    "action_duration_total",
    "intervention_exposure_total",
)


def _mean(values: Sequence[float | None]) -> float | None:
    clean = [float(value) for value in values if value is not None and math.isfinite(float(value))]
    return sum(clean) / len(clean) if clean else None


def _sample_std(values: Sequence[float | None]) -> float | None:
    clean = [float(value) for value in values if value is not None and math.isfinite(float(value))]
    if len(clean) < 2:
        return None
    center = sum(clean) / len(clean)
    return math.sqrt(sum((item - center) ** 2 for item in clean) / (len(clean) - 1))


def _standard_error(values: Sequence[float | None]) -> float | None:
    clean = [value for value in values if value is not None]
    deviation = _sample_std(clean)
    return deviation / math.sqrt(len(clean)) if deviation is not None else None


def _correlation(left: Sequence[float], right: Sequence[float]) -> float | None:
    if len(left) != len(right) or len(left) < 2:
        return None
    left_mean = sum(left) / len(left)
    right_mean = sum(right) / len(right)
    numerator = sum(
        (a - left_mean) * (b - right_mean) for a, b in zip(left, right)
    )
    left_ss = sum((a - left_mean) ** 2 for a in left)
    right_ss = sum((b - right_mean) ** 2 for b in right)
    if left_ss <= 0 or right_ss <= 0:
        return None
    return numerator / math.sqrt(left_ss * right_ss)


def _trapezoid_auc(values: Sequence[float | None]) -> float | None:
    """AUC = Σ (P_t + P_(t+1)) / 2；缺失值不填 0，跳过相应梯形。"""
    total = 0.0
    used = 0
    for left, right in zip(values, values[1:]):
        if left is None or right is None:
            continue
        total += (float(left) + float(right)) / 2.0
        used += 1
    return total if used else None


def summarize_run(
    run: ArmRunResult, *, primary_metric: str
) -> dict[str, Any]:
    """单个 run 的比较量；配套字段都来自已经落盘的同一条链路。"""
    snapshots = run.timeseries.snapshots
    values: list[float | None] = [
        snapshot.values.get(primary_metric) for snapshot in snapshots
    ]
    treatment_decisions = [
        record for record in run.actions.records if record.policy_id != "no_op"
    ]
    applied = [record for record in run.actions.records if record.applied]
    onset = next(
        (item.round for item in run.warnings if item.triggered), None
    )
    return {
        "run_id": run.run_id,
        "arm_id": run.arm_id,
        "policy_id": run.policy_id,
        "seed": run.seed,
        "repeat_index": run.repeat_index,
        "final_value": values[-1] if values else None,
        "mean_value": _mean(values),
        "auc": _trapezoid_auc(values),
        "peak": max((value for value in values if value is not None), default=None),
        "warning_onset": onset,
        "action_trigger_count": float(len(treatment_decisions)),
        "applied_action_count": float(len(applied)),
        "action_duration_total": float(
            sum(record.duration_steps for record in applied)
        ),
        "intervention_exposure_total": float(
            run.metadata.get("intervention_exposure_total", 0.0)
        ),
        "cross_group_edge_ratio_final": (
            snapshots[-1].values.get("cross_group_edge_ratio.cross_group_edge_ratio")
            if snapshots else None
        ),
        "series": values,
    }


def compare_arms(
    runs: Sequence[ArmRunResult], design: ExperimentDesign
) -> dict[str, Any]:
    """按组汇总，并与 control 组做配对差值 / CRN 相关性诊断。"""
    primary = design.primary_metric
    summaries = [summarize_run(run, primary_metric=primary) for run in runs]
    by_arm: dict[str, list[dict[str, Any]]] = {}
    for item in summaries:
        by_arm.setdefault(item["arm_id"], []).append(item)

    arms_report: dict[str, Any] = {}
    for arm_design in design.arms:
        rows = sorted(
            by_arm.get(arm_design.arm_id, []), key=lambda item: item["repeat_index"]
        )
        aggregate: dict[str, Any] = {}
        for metric in _COMPARE_METRICS:
            values = [row.get(metric) for row in rows]
            aggregate[metric] = {
                "mean": _mean(values),
                "sample_std": _sample_std(values),
                "standard_error": _standard_error(values),
                "repeats": len(values),
            }
        arms_report[arm_design.arm_id] = {
            "role": arm_design.role,
            "policy_id": arm_design.policy_id,
            "per_seed": rows,
            "aggregate": aggregate,
        }

    control = {
        row["repeat_index"]: row
        for row in by_arm.get(design.control_arm_id, [])
    }
    paired: dict[str, Any] = {}
    for arm_design in design.arms:
        if arm_design.role == "control":
            continue
        rows = {
            row["repeat_index"]: row
            for row in by_arm.get(arm_design.arm_id, [])
        }
        common = sorted(set(rows) & set(control))
        metric_report: dict[str, Any] = {}
        for metric in _COMPARE_METRICS:
            differences = [
                (
                    rows[index].get(metric) - control[index].get(metric)
                    if rows[index].get(metric) is not None
                    and control[index].get(metric) is not None
                    else None
                )
                for index in common
            ]
            metric_report[metric] = {
                "mean_difference": _mean(differences),
                "sample_std": _sample_std(differences),
                "standard_error": _standard_error(differences),
                "differences": differences,
                "paired_correlation": _correlation(
                    [
                        float(rows[index][metric])
                        for index in common
                        if rows[index].get(metric) is not None
                        and control[index].get(metric) is not None
                    ],
                    [
                        float(control[index][metric])
                        for index in common
                        if rows[index].get(metric) is not None
                        and control[index].get(metric) is not None
                    ],
                ),
            }
        paired[arm_design.arm_id] = {
            "paired_seed_repeat_indices": common,
            "metrics": metric_report,
        }

    return {
        "primary_metric": primary,
        "compared_metrics": list(_COMPARE_METRICS),
        "arms": arms_report,
        "paired_differences": paired,
        "causal_scope": [
            "所有实验组在同一 repeat 内从同一基线 S0 复制，且共享同一 SeedPlan（CRN）",
            "不同 repeat 使用不同种子；策略净效应只在该仿真机制与参数假设下成立",
            "CRN 不保证任何场景下都能降低方差；需检查 paired_correlation",
            "方差、分布形态、群体差异与网络分离应并列报告，不能只用单一极化分数下结论",
        ],
    }


__all__ = ["summarize_run", "compare_arms"]
