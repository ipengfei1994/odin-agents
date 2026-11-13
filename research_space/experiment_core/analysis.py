"""Run 层统计与分析产物。

设计依据：v0.2 §11、v0.3 §26.3 / §29.4。
统计单位是一次完整 Run / seed；同一 Run 内的 Agent 行与轮次观测都不当作独立重复。
odin-sim 的统计模块明确标注 ``statistics_version="unlocked"``，因此这里不输出
任何「达标 / 通过」布尔结论，只报告效应量、置信区间与观测分布。
"""
from __future__ import annotations

import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from odin_foundation.io import write_csv, write_json
from odin_foundation.utilities.hashing import content_hash
from odin_sim.research.stats import benjamini_hochberg, compare_groups

from . import measures
from .engine import DOMAIN_KEYS, RunResult

PRIMARY_OUTCOMES = (
    "final_polarization", "final_mean_pairwise_distance", "final_extreme_share",
    "final_joint_extreme", "final_mean_opinion", "cross_group_exposure_ratio",
    "interaction_rate", "warning_lead_time", "n_governance_injected_exposures",
)


def derive_calibration_baseline(signal_runs: Sequence[Mapping[str, Sequence[float]]]) -> dict[str, dict[str, float]]:
    """只用 calibration runs 的信号建立稳健基线（median / MAD）。"""
    baseline: dict[str, dict[str, float]] = {}
    for key in DOMAIN_KEYS:
        values = [
            float(value)
            for run in signal_runs
            for value in run.get(key, [])
            if value is not None and math.isfinite(float(value))
        ]
        if not values:
            baseline[key] = {"median": 0.0, "mad": 0.0, "std": 0.0, "n": 0}
            continue
        median = measures.quantile(values, 0.5) or 0.0
        deviations = [abs(value - median) for value in values]
        mad = measures.quantile(deviations, 0.5) or 0.0
        baseline[key] = {
            "median": round(median, 8),
            "mad": round(mad, 8),
            "std": round(math.sqrt(measures.variance(values) or 0.0), 8),
            "n": len(values),
        }
    return baseline


def summarize_run(result: RunResult) -> dict[str, Any]:
    """把一次 Run 压成一条 Run 级结果行（统计单位 = Run）。"""
    macro = result.macro_rows
    last = macro[-1] if macro else {}
    final_snapshot = result.trajectory[-1]
    dims = len(final_snapshot[0]) if final_snapshot else 0
    columns = [[row[d] for row in final_snapshot] for d in range(dims)]
    distances = [
        measures.mean_pairwise_distance(column) or 0.0 for column in columns
    ]
    extreme = [
        sum(1 for value in column if abs(2.0 * value - 1.0) >= 0.7) / len(column)
        for column in columns
    ]
    joint = sum(
        1 for row in final_snapshot
        if all(value > 0.75 or value < 0.25 for value in row)
    ) / len(final_snapshot) if final_snapshot else 0.0
    warning_onsets = [row for row in result.warning_rows if row.get("is_onset_of_warning")]
    perf_path = result.out_dir / "metrics" / "warning_performance.json"
    warning_eval: dict[str, Any] = {}
    if perf_path.is_file():
        from odin_foundation.io import read_json

        warning_eval = read_json(perf_path)
    return {
        "run_id": result.run_id,
        "scenario_id": result.plan.condition.scenario_id,
        "condition_id": result.plan.condition.condition_id,
        "seed": result.plan.seed,
        "pair_id": result.plan.pair_id,
        "track": result.plan.condition.track,
        "series": result.plan.condition.series,
        "agent_backend": result.plan.condition.agent_backend,
        "feed_policy": result.plan.condition.feed_policy,
        "warning_policy": result.plan.condition.warning_policy,
        "governance_policy": result.plan.condition.governance_policy,
        "mechanism_level": result.plan.condition.mechanism_level,
        "run_split": result.plan.condition.run_split,
        "status": result.status,
        "final_polarization": last.get("polarization"),
        "final_mean_pairwise_distance": round(sum(distances) / len(distances), 8) if distances else None,
        "final_extreme_share": round(sum(extreme) / len(extreme), 8) if extreme else None,
        "final_joint_extreme": round(joint, 8),
        "final_mean_opinion": last.get("mean_opinion"),
        "cross_group_exposure_ratio": result.cost.get("cross_group_exposure_ratio"),
        "interaction_rate": result.cost["participation"].get("interaction_rate"),
        "n_exposures": result.cost["participation"].get("n_exposures"),
        "n_interactions": result.cost["participation"].get("n_interactions"),
        "n_governance_injected_exposures": result.cost["participation"].get(
            "n_governance_injected_exposures"
        ),
        "warning_lead_time": warning_eval.get("median_lead_time"),
        "warning_precision": warning_eval.get("precision"),
        "warning_recall": warning_eval.get("recall"),
        "warning_auprc": warning_eval.get("auprc"),
        "n_risk_events": len([
            row for row in result.risk_labels if row.get("onset_round") is not None
        ]),
        "audit_verified": result.quality.get("audit_verified"),
        "out_dir": result.out_dir.as_posix(),
    }


def _percentile(values: Sequence[float], q: float) -> float | None:
    data = sorted(values)
    if not data:
        return None
    index = min(len(data) - 1, max(0, int(round(q * (len(data) - 1)))))
    return data[index]


def _bootstrap_ci(deltas: Sequence[float], *, seed: int, n_draws: int = 2000,
                  confidence: float = 0.95) -> tuple[float | None, float | None]:
    if len(deltas) < 2:
        return (None, None)
    rng = random.Random(seed)
    means = []
    for _ in range(n_draws):
        sample = [deltas[rng.randrange(len(deltas))] for _ in deltas]
        means.append(sum(sample) / len(sample))
    alpha = (1.0 - confidence) / 2.0
    return (_percentile(means, alpha), _percentile(means, 1.0 - alpha))


def paired_effects(
    run_summaries: Sequence[Mapping[str, Any]],
    *,
    control_condition_id: str,
    outcomes: Sequence[str] = PRIMARY_OUTCOMES,
    alpha: float = 0.05,
    seed: int = 20261112,
) -> list[dict[str, Any]]:
    """同 seed 配对：``Δ_s = Y(s, treatment) - Y(s, control)``。"""
    by_condition: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in run_summaries:
        if row.get("status") != "completed":
            continue
        by_condition[str(row["condition_id"])][str(row["pair_id"])] = dict(row)
    control = by_condition.get(control_condition_id, {})
    rows: list[dict[str, Any]] = []
    pvalues: list[float] = []
    for condition_id, runs in sorted(by_condition.items()):
        if condition_id == control_condition_id:
            continue
        for outcome in outcomes:
            deltas: list[float] = []
            for pair_id in sorted(set(runs) & set(control)):
                left, right = runs[pair_id].get(outcome), control[pair_id].get(outcome)
                if left is None or right is None:
                    continue
                deltas.append(float(left) - float(right))
            if not deltas:
                continue
            low, high = _bootstrap_ci(deltas, seed=seed + len(rows))
            stats = compare_groups(deltas, [0.0] * len(deltas), alpha=alpha)
            p_value = float(stats["mann_whitney_u"]["p_normal_approx"])
            pvalues.append(p_value)
            rows.append({
                "condition_id": condition_id,
                "control_condition_id": control_condition_id,
                "outcome": outcome,
                "n_pairs": len(deltas),
                "mean_delta": round(sum(deltas) / len(deltas), 8),
                "median_delta": round(_percentile(deltas, 0.5) or 0.0, 8),
                "ci95_low": round(low, 8) if low is not None else None,
                "ci95_high": round(high, 8) if high is not None else None,
                "cohens_d_vs_zero": stats["cohens_d"],
                "mann_whitney_p_normal_approx": p_value,
                "bf01_bic_approx": stats["bf01_bic_approx"],
                "statistics_version": stats["statistics_version"],
                "thresholds_locked": stats["thresholds_locked"],
                "note": "Δ_s 为同 seed 配对差；不含达标判定；BF01 为 BIC 近似",
            })
    if pvalues:
        fdr = benjamini_hochberg(pvalues, alpha=alpha)
        for row, adjusted, rejected in zip(
            rows, fdr["adjusted_pvalues"], fdr["rejected"]
        ):
            row["bh_adjusted_p"] = round(float(adjusted), 8)
            row["bh_rejected_at_alpha"] = bool(rejected)
    return rows


def trajectory_summary(results: Sequence[RunResult]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for result in results:
        for row in result.macro_rows:
            rows.append({
                "run_id": result.run_id,
                "scenario_id": result.plan.condition.scenario_id,
                "condition_id": result.plan.condition.condition_id,
                "seed": result.plan.seed,
                "round": row["round"],
                "polarization": row["polarization"],
                "extreme": row["extreme"],
                "joint": row["joint"],
                "mean_opinion": row["mean_opinion"],
                "risk_score": row["risk_score"],
                "warning_state": row["warning_state"],
            })
    return rows


def _plotly_dashboard(results: Sequence[RunResult], out_dir: Path,
                      summaries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """把多张子图合并进一个自包含 HTML；plotly 缺失时如实记录，不静默跳过。"""
    figures_dir = out_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    try:
        import plotly.graph_objects as go
        from plotly.subplots import make_subplots
    except ImportError:
        write_json(figures_dir / "figure_status.json", {
            "plotly_available": False,
            "reason": "当前解释器未安装 plotly；未生成 HTML 图表",
            "fallback": "结构化分析产物（CSV/JSON）完整，可直接用于绘图",
        })
        return {"plotly_available": False, "path": None}
    figure = make_subplots(
        rows=2, cols=2,
        subplot_titles=(
            "意见分歧轨迹（按 Run）", "极端/联合极端比例轨迹",
            "预警风险分数轨迹", "Run 级终值分布",
        ),
    )
    palette = ("#2563eb", "#dc2626", "#059669", "#d97706", "#7c3aed", "#0891b2")
    for index, result in enumerate(results[:12]):
        color = palette[index % len(palette)]
        label = f"{result.plan.condition.condition_id}#{result.plan.seed}"
        rounds = [row["round"] for row in result.macro_rows]
        figure.add_trace(go.Scatter(
            x=rounds, y=[row["polarization"] for row in result.macro_rows],
            mode="lines", name=label, legendgroup=label, line=dict(color=color),
            showlegend=index == 0,
        ), row=1, col=1)
        figure.add_trace(go.Scatter(
            x=rounds, y=[row["extreme"] for row in result.macro_rows],
            mode="lines", name=label, legendgroup=label, line=dict(color=color, dash="dot"),
            showlegend=False,
        ), row=1, col=2)
        figure.add_trace(go.Scatter(
            x=rounds, y=[row["risk_score"] for row in result.macro_rows],
            mode="lines", name=label, legendgroup=label, line=dict(color=color, dash="dash"),
            showlegend=False,
        ), row=2, col=1)
    by_condition: dict[str, list[float]] = defaultdict(list)
    for row in summaries:
        if row.get("final_polarization") is not None:
            by_condition[str(row["condition_id"])].append(float(row["final_polarization"]))
    figure.add_trace(go.Box(
        x=[condition for condition, values in by_condition.items() for _ in values],
        y=[value for values in by_condition.values() for value in values],
        name="final_polarization", showlegend=False,
    ), row=2, col=2)
    figure.update_layout(
        height=900, title_text="ODIN 实验综合分析报告（轨迹 / 极端化 / 预警 / 终值）",
        template="plotly_white",
        annotations=[dict(
            text="统计单位 = Run/seed；同 Run 轮次不独立；本图仅为观测展示，不含显著性判定",
            x=0.5, y=-0.08, xref="paper", yref="paper", showarrow=False,
        )],
    )
    path = figures_dir / "experiment_dashboard.html"
    figure.write_html(str(path), include_plotlyjs=True, full_html=True)
    return {"plotly_available": True, "path": path.as_posix()}


def write_analysis(
    results: Sequence[RunResult],
    *,
    out_dir: Path,
    config: Mapping[str, Any],
    control_condition_id: str,
    calibration_baseline: Mapping[str, Any] | None,
    components: Mapping[str, str],
    data_versions: Mapping[str, str],
) -> dict[str, Any]:
    """把一次实验批次的全部分析产物写入 ``analysis/real|unreal``。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    completed = [result for result in results if result.status == "completed"]
    summaries = [summarize_run(result) for result in completed]
    effects = paired_effects(
        summaries, control_condition_id=control_condition_id,
        alpha=float(config.get("analysis", {}).get("alpha", 0.05)),
        seed=int(config["master_seed"]),
    )
    trajectories = trajectory_summary(completed)
    warning_evals = []
    governance_costs = []
    for result in completed:
        from odin_foundation.io import read_json

        perf = result.out_dir / "metrics" / "warning_performance.json"
        if perf.is_file():
            warning_evals.append({"run_id": result.run_id, **read_json(perf)})
        governance_costs.append({
            "run_id": result.run_id,
            "condition_id": result.plan.condition.condition_id,
            **result.cost,
        })
    figure = _plotly_dashboard(completed, out_dir, summaries)

    write_json(out_dir / "run_summaries.json", summaries)
    write_json(out_dir / "paired_effects.json", effects)
    write_json(out_dir / "warning_eval_summary.json", warning_evals)
    write_json(out_dir / "governance_cost.json", governance_costs)
    write_json(out_dir / "quality_summary.json", [
        {"run_id": result.run_id, **result.quality} for result in completed
    ])
    write_json(out_dir / "calibration_baseline.json", dict(calibration_baseline or {}))
    effect_columns = [
        "condition_id", "control_condition_id", "outcome", "n_pairs",
        "mean_delta", "median_delta", "ci95_low", "ci95_high",
        "cohens_d_vs_zero", "mann_whitney_p_normal_approx",
        "bh_adjusted_p", "bh_rejected_at_alpha", "statistics_version",
    ]
    if effects:
        write_csv(out_dir / "paired_effects.csv", effects, fieldnames=effect_columns)
    if trajectories:
        write_csv(out_dir / "trajectory_summary.csv", trajectories, fieldnames=list(
            trajectories[0]
        ))
    if summaries:
        write_csv(out_dir / "run_summaries.csv", summaries, fieldnames=list(summaries[0]))
    blocked = [
        {"run_id": result.run_id, "condition_id": result.plan.condition.condition_id,
         "status": result.status, "reasons": result.blocking_reasons}
        for result in results if result.status != "completed"
    ]
    conclusion_boundary = {
        "track": config["track"],
        "allowed": [
            "实现层：程序正确实现了本次设定机制",
            "模型内：在指定模型与参数条件下观察到某处理效应",
        ],
        "not_allowed": [
            "把虚拟/半合成结果解释为现实平台效果或真实人群行为预测",
            "把统计不显著解释为无差异（需等效性检验或贝叶斯证据）",
            "把单规模曲线突变称为严格相变",
        ],
    }
    if str(config["track"]).startswith("V"):
        conclusion_boundary["track_note"] = (
            "纯虚拟线：不含真实帖子/评论/用户属性；参数标签仅 design_scenario / engineering_default"
        )
    else:
        conclusion_boundary["track_note"] = (
            "经验数据线：G2 量化效度未通过时 R 线不得运行；H 线结果须标注半合成口径"
        )
    report = {
        "report_type": "odin_experiment.analysis_report.v1",
        "config_version": config["config_version"],
        "track": config["track"],
        "n_runs_total": len(results),
        "n_runs_completed": len(completed),
        "n_runs_blocked": len(blocked),
        "blocked_runs": blocked,
        "control_condition_id": control_condition_id,
        "n_paired_effect_rows": len(effects),
        "statistics_version": "unlocked",
        "statistics_note": (
            "统计口径未锁定，仅报告效应量与置信区间；不做达标判定；"
            "同一 Run 的轮次观测具有时间依赖，不能当作独立样本"
        ),
        "figure": figure,
        "conclusion_boundary": conclusion_boundary,
        "components": dict(components),
        "data_versions": dict(data_versions),
        "report_fingerprint": content_hash({
            "summaries": summaries, "effects": effects,
        }, length=24),
    }
    write_json(out_dir / "analysis_manifest.json", report)
    write_json(out_dir / "analysis_report.json", report)
    return report
