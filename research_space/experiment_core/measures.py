"""多维极化画像、风险事件标签、预警评估与治理代价。

设计依据：v0.2 §3 / §4 / §5.5 / §10.1 / §11、v0.3 §26 / §29.4。
重要边界：
* 风险事件标签由**完整轨迹事后回填**，只用于评估，绝不回流到在线预警输入；
* 情感极化没有定向情感状态可测，一律记为 ``evaluable=false``，不伪造；
* BC > 5/9 只是提示信号，不能单独作为双峰极化标签；
* 事实准确率只在虚拟世界存在预声明事实库时才可评估。
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any, Mapping, Sequence

BC_HINT = 5.0 / 9.0
RULE_VERSION = "polarization_rule_v1"
LABEL_RULE_VERSION = "risk_event_label_v1"


def _finite(values: Sequence[float]) -> list[float]:
    return [float(v) for v in values if v is not None and math.isfinite(float(v))]


def quantile(values: Sequence[float], q: float) -> float | None:
    data = sorted(_finite(values))
    if not data:
        return None
    pos = min(len(data) - 1, max(0, int(round(q * (len(data) - 1)))))
    return data[pos]


def mean(values: Sequence[float]) -> float | None:
    data = _finite(values)
    return sum(data) / len(data) if data else None


def variance(values: Sequence[float]) -> float | None:
    data = _finite(values)
    if len(data) < 2:
        return None
    center = sum(data) / len(data)
    return sum((v - center) ** 2 for v in data) / (len(data) - 1)


def mean_pairwise_distance(values: Sequence[float]) -> float | None:
    data = sorted(_finite(values))
    n = len(data)
    if n < 2:
        return None
    # 有序样本的平均两两绝对距离可在 O(n) 内精确计算。
    prefix = 0.0
    total = 0.0
    for index, value in enumerate(data):
        total += index * value - prefix
        prefix += value
    return (2.0 * total) / (n * (n - 1))


def bimodality_coefficient(values: Sequence[float]) -> float | None:
    """BC = (skew^2 + 1) / (kurtosis + 3(n-1)^2/((n-2)(n-3)))。"""
    data = _finite(values)
    n = len(data)
    if n < 4:
        return None
    center = sum(data) / n
    m2 = sum((v - center) ** 2 for v in data) / n
    if m2 <= 0:
        return None
    m3 = sum((v - center) ** 3 for v in data) / n
    m4 = sum((v - center) ** 4 for v in data) / n
    skew2 = (m3 / (m2 ** 1.5)) ** 2
    kurt = m4 / (m2 ** 2)
    denom = kurt + 3 * (n - 1) ** 2 / ((n - 2) * (n - 3))
    return (skew2 + 1.0) / denom if denom else None


def cluster_profile(values: Sequence[float], *, min_share: float = 0.20) -> dict[str, Any]:
    """一维确定性 K=1..3 聚类；用 SSE + 复杂度惩罚选 K。

    这是可复现的工程实现，不是对「真实意见簇」的统计推断；簇数与距离度量、
    最小占比、稳定性一起写进 evidence，结论措辞必须相应降级。
    """
    data = sorted(_finite(values))
    n = len(data)
    if n < 4:
        return {"stable_cluster_count": None, "cluster_shares": [],
                "centroids": [], "centroid_gap": None, "within_dispersion": None,
                "method": "1d_kmeans_insufficient_sample"}
    best: dict[str, Any] | None = None
    for k in (1, 2, 3):
        centers = [quantile(data, (i + 1) / (k + 1)) for i in range(k)]
        centers = [float(c) if c is not None else 0.5 for c in centers]
        labels = [0] * n
        for _ in range(24):
            new_labels = [
                min(range(k), key=lambda j: abs(value - centers[j]))
                for value in data
            ]
            if new_labels == labels:
                break
            labels = new_labels
            for j in range(k):
                members = [value for value, label in zip(data, labels) if label == j]
                if members:
                    centers[j] = sum(members) / len(members)
        sse = sum((value - centers[label]) ** 2 for value, label in zip(data, labels))
        penalty = 0.02 * (n ** 0.5) * k
        score = sse + penalty
        if best is None or score < best["_score"]:
            counts = Counter(labels)
            shares = [counts[j] / n for j in range(k)]
            best = {
                "_score": score,
                "k": k,
                "centroids": [round(c, 6) for c in centers],
                "shares": [round(s, 6) for s in shares],
                "labels": labels,
                "sse": sse,
            }
    assert best is not None
    k = int(best["k"])
    shares = list(best["shares"])
    centers = list(best["centroids"])
    substantial = [j for j, share in enumerate(shares) if share >= min_share]
    within = math.sqrt(best["sse"] / n)
    gap = None
    if len(substantial) >= 2:
        top = sorted(substantial, key=lambda j: shares[j], reverse=True)[:2]
        gap = abs(centers[top[0]] - centers[top[1]]) / max(within, 1e-6)
    return {
        "stable_cluster_count": k,
        "cluster_shares": shares,
        "centroids": centers,
        "centroid_gap": round(gap, 6) if gap is not None else None,
        "standardized_centroid_gap": round(gap, 6) if gap is not None else None,
        "within_dispersion": round(within, 6),
        "substantial_cluster_count": len(substantial),
        "method": "1d_kmeans_sse_penalty_v1",
        "min_cluster_share": min_share,
        "stability_note": "单次确定性划分；bootstrap/多初始化稳定性检验尚未执行",
    }


def network_metrics(edges: Sequence[tuple[int, int, float]],
                    blocks: Sequence[int], n_agents: int) -> dict[str, Any]:
    """潜在网络的 Q / 同配 / 跨社区边比例；社区口径固定为生成时的 block。"""
    if not edges or n_agents < 2:
        return {"n_edges": len(edges), "modularity_q": None, "homophily": None,
                "cross_community_edge_ratio": None, "avg_degree": 0.0 if n_agents else None,
                "evaluable": False}
    degrees = [0] * n_agents
    for u, v, _ in edges:
        degrees[u] += 1
        degrees[v] += 1
    two_m = 2.0 * len(edges)
    same = 0
    cross = 0
    for u, v, _ in edges:
        if blocks[u] == blocks[v]:
            same += 1
        else:
            cross += 1
    # Q = 1 - (1/(2m)^2) * Σ_{i≠j, same community} k_i k_j
    expected = 0.0
    for i in range(n_agents):
        for j in range(i + 1, n_agents):
            if blocks[i] == blocks[j]:
                expected += 2.0 * degrees[i] * degrees[j]
    q = 1.0 - expected / (two_m * two_m)
    return {
        "n_edges": len(edges),
        "modularity_q": round(q, 6),
        "homophily": round(same / len(edges), 6),
        "cross_community_edge_ratio": round(cross / len(edges), 6),
        "avg_degree": round(2.0 * len(edges) / n_agents, 6),
        "community_definition": "generation_block_label_fixed",
        "evaluable": True,
    }


def cross_issue_correlation(vectors: Sequence[Sequence[float]]) -> dict[str, Any]:
    n_dims = len(vectors[0]) if vectors else 0
    if n_dims < 2 or len(vectors) < 3:
        return {"rho_obs": None, "max_abs_pairwise_rho": None, "evaluable": False}
    columns = [[float(row[d]) for row in vectors] for d in range(n_dims)]
    centers = [sum(col) / len(col) for col in columns]
    pairs: list[float] = []
    for i in range(n_dims):
        for j in range(i + 1, n_dims):
            cov = sum((a - centers[i]) * (b - centers[j])
                      for a, b in zip(columns[i], columns[j]))
            var_i = sum((a - centers[i]) ** 2 for a in columns[i])
            var_j = sum((b - centers[j]) ** 2 for b in columns[j])
            if var_i > 0 and var_j > 0:
                pairs.append(cov / math.sqrt(var_i * var_j))
    return {
        "rho_obs": round(sum(pairs) / len(pairs), 6) if pairs else None,
        "max_abs_pairwise_rho": round(max(map(abs, pairs)), 6) if pairs else None,
        "n_dimension_pairs": len(pairs),
        "evaluable": bool(pairs),
        "note": "相关不等于议题间因果影响",
    }


def polarization_rows(
    trajectory: Sequence[Sequence[Sequence[float]]],
    *,
    dim_ids: Sequence[str],
    blocks: Sequence[int],
    edges: Sequence[tuple[int, int, float]],
    thresholds: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """每轮、每个意见维度一条多标签画像；不压成单一「极化指数」。"""
    min_share = float(thresholds.get("min_cluster_share", 0.20))
    bc_hint = float(thresholds.get("bc_hint", BC_HINT))
    gap_min = float(thresholds.get("min_standardized_centroid_gap", 0.60))
    disagreement_ratio = float(thresholds.get("disagreement_ratio", 1.25))
    extreme_ratio = float(thresholds.get("extreme_ratio", 1.25))
    persistence = int(thresholds.get("persistence_windows", 3))
    q_threshold = float(thresholds.get("network_q_threshold", 0.30))
    rho_threshold = float(thresholds.get("cross_issue_rho_threshold", 0.60))

    n_agents = len(trajectory[0]) if trajectory else 0
    net = network_metrics(edges, blocks, n_agents)
    baseline: dict[int, dict[str, float | None]] = {}
    if trajectory:
        for d in range(len(dim_ids)):
            column = [row[d] for row in trajectory[0]]
            baseline[d] = {
                "D": mean_pairwise_distance(column),
                "variance": variance(column),
                "mean_abs": mean([abs(2.0 * v - 1.0) for v in column]),
                "extreme_share": sum(1 for v in column if abs(2.0 * v - 1.0) >= 0.7) / len(column),
            }

    persistence_counter: dict[tuple[str, str], int] = {}
    rows: list[dict[str, Any]] = []
    for round_index, snapshot in enumerate(trajectory):
        rho = cross_issue_correlation(snapshot)
        for d, dim_id in enumerate(dim_ids):
            column = [row[d] for row in snapshot]
            design = [2.0 * v - 1.0 for v in column]
            bc = bimodality_coefficient(column)
            clusters = cluster_profile(column, min_share=min_share)
            dist = mean_pairwise_distance(column)
            var = variance(column)
            mean_abs = mean([abs(v) for v in design])
            extreme_share = sum(1 for v in design if abs(v) >= 0.7) / len(design)
            base = baseline.get(d, {})
            compare = base.get("D")
            disagreement = bool(
                compare is not None and compare > 0 and dist is not None
                and dist >= disagreement_ratio * compare
            )
            extreme_growth = bool(
                base.get("extreme_share") is not None and base["extreme_share"] > 0
                and extreme_share >= extreme_ratio * float(base["extreme_share"])
            )
            bimodal_hint = bool(
                bc is not None and bc > bc_hint
                and clusters["stable_cluster_count"] == 2
                and clusters["substantial_cluster_count"] >= 2
                and clusters["standardized_centroid_gap"] is not None
                and clusters["standardized_centroid_gap"] >= gap_min
            )
            key = (dim_id, "bimodal_polarization")
            persistence_counter[key] = persistence_counter.get(key, 0) + 1 if bimodal_hint else 0
            fragmentation = bool(
                clusters["stable_cluster_count"] is not None
                and clusters["stable_cluster_count"] >= 3
                and clusters["substantial_cluster_count"] >= 3
            )
            network_segregation = bool(
                net["modularity_q"] is not None and net["modularity_q"] >= q_threshold
            )
            cross_issue = bool(
                rho["rho_obs"] is not None and abs(float(rho["rho_obs"])) >= rho_threshold
            )
            profile = {
                "high_disagreement": disagreement,
                "bimodal_polarization": bimodal_hint and persistence_counter[key] >= persistence,
                "fragmentation": fragmentation,
                "extreme_opinion_growth": extreme_growth,
                "affective_polarization": False,
                "network_segregation": network_segregation,
                "cross_issue_alignment": cross_issue,
            }
            rows.append({
                "run_id": "",  # 由写盘层统一回填，保持本函数纯计算
                "round": round_index,
                "dimension_id": dim_id,
                "polarization_profile": profile,
                "evidence": {
                    "mean": mean(column),
                    "median": quantile(column, 0.5),
                    "variance": var,
                    "std": math.sqrt(var) if var is not None else None,
                    "q05": quantile(column, 0.05),
                    "q95": quantile(column, 0.95),
                    "D": dist,
                    "mean_abs_design": mean_abs,
                    "extreme_share": extreme_share,
                    "bc": round(bc, 6) if bc is not None else None,
                    "bc_hint_only_not_label": True,
                    "stable_cluster_count": clusters["stable_cluster_count"],
                    "cluster_shares": clusters["cluster_shares"],
                    "standardized_centroid_gap": clusters["standardized_centroid_gap"],
                    "cross_community_edge_ratio": net["cross_community_edge_ratio"],
                    "modularity_q": net["modularity_q"],
                    "rho_obs": rho["rho_obs"],
                },
                "persistence_windows": persistence_counter[key],
                "definition_version": RULE_VERSION,
                "not_evaluable": ["affective_polarization"],
                "note": "簇划分稳定性/bootstrap 检验未执行；bimodal 需持续窗口共同支持",
            })
    return rows


def risk_event_labels(
    profiles: Sequence[Mapping[str, Any]],
    *,
    dim_ids: Sequence[str],
    horizon_windows: int = 3,
) -> list[dict[str, Any]]:
    """由完整轨迹事后生成风险事件标签；发生以后每轮不再重复计事件。"""
    if not profiles:
        return []
    rounds = max(int(row["round"]) for row in profiles) + 1
    by_dim: dict[str, list[Mapping[str, Any]]] = {
        dim_id: sorted(
            [row for row in profiles if row["dimension_id"] == dim_id],
            key=lambda row: int(row["round"]),
        )
        for dim_id in dim_ids
    }
    events: list[dict[str, Any]] = []
    rules = (
        ("EV_BIMODAL", "bimodal_polarization"),
        ("EV_FRAGMENTATION", "fragmentation"),
        ("EV_NETWORK_SEGREGATION", "network_segregation"),
        ("EV_CROSS_ISSUE_LOCKIN", "cross_issue_alignment"),
    )
    for dim_id, rows in by_dim.items():
        for event_type, flag in rules:
            onset = -1
            duration = 0
            for row in rows:
                active = bool(row["polarization_profile"][flag])
                if active:
                    if onset < 0:
                        onset = int(row["round"])
                    duration += 1
                    if duration >= horizon_windows:
                        break
                else:
                    onset, duration = -1, 0
            if onset >= 0 and duration >= horizon_windows:
                events.append({
                    "event_id": f"{event_type}-{dim_id}-{onset:05d}",
                    "type": event_type,
                    "dimension": dim_id,
                    "onset_round": onset,
                    "duration": duration,
                    "label_rule_version": LABEL_RULE_VERSION,
                    "post_hoc": True,
                    "note": "由完整轨迹回填，仅用于评估，不得回流到在线预警特征",
                })
    events.append({
        "event_id": "EV_AFFECTIVE_GAP-not_evaluable",
        "type": "EV_AFFECTIVE_GAP",
        "dimension": None,
        "onset_round": None,
        "duration": None,
        "label_rule_version": LABEL_RULE_VERSION,
        "post_hoc": True,
        "evaluable": False,
        "note": "当前模型无群体间定向情感状态，不构造情感极化标签",
    })
    return events


def warning_evaluation(
    warning_records: Sequence[Mapping[str, Any]],
    risk_labels: Sequence[Mapping[str, Any]],
    *,
    horizon: int,
    n_rounds: int,
    target_type: str = "EV_BIMODAL",
) -> dict[str, Any]:
    """PR/ROC/误报频率/提前量；规则器输出分数时给出排序型 AUPRC/AUROC。"""
    onsets = sorted(
        int(row["onset_round"]) for row in risk_labels
        if row.get("type") == target_type and row.get("onset_round") is not None
    )
    rows = sorted(warning_records, key=lambda row: int(row["round"]))
    scored: list[tuple[float, int]] = []
    alerts: list[dict[str, Any]] = []
    for row in rows:
        t = int(row["round"])
        label = int(any(t < onset <= t + horizon for onset in onsets))
        score = float(row.get("score") or 0.0)
        scored.append((score, label))
        if row.get("state") == "WARNING" and row.get("is_onset_of_warning"):
            lead = [onset - t for onset in onsets if t < onset <= t + horizon]
            alerts.append({
                "round": t,
                "score": score,
                "matched": bool(lead),
                "lead_time": min(lead) if lead else None,
            })
    tp = sum(1 for item in alerts if item["matched"])
    fp = len(alerts) - tp
    matched_onsets = {
        onset
        for item in alerts if item["matched"]
        for onset in onsets
        if item["round"] < onset <= item["round"] + horizon
    }
    precision = tp / len(alerts) if alerts else None
    recall = len(matched_onsets) / len(onsets) if onsets else None
    f1 = (2 * precision * recall / (precision + recall)) if precision and recall else 0.0
    leads = sorted(item["lead_time"] for item in alerts if item["lead_time"] is not None)
    median_lead = leads[len(leads) // 2] if leads else None

    positives = sum(label for _, label in scored)
    negatives = len(scored) - positives
    order = sorted(range(len(scored)), key=lambda i: -scored[i][0])
    tp_cum = 0
    fp_cum = 0
    average_precision = 0.0
    rank_sum = 0.0
    for rank, index in enumerate(order, start=1):
        label = scored[index][1]
        tp_cum += label
        fp_cum += 1 - label
        if label:
            average_precision += tp_cum / (tp_cum + fp_cum)
            rank_sum += rank
    auprc = average_precision / positives if positives else None
    auroc = (
        (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)
        if positives and negatives else None
    )
    return {
        "evaluation_version": "warning_eval_v1",
        "target_type": target_type,
        "horizon": horizon,
        "n_rounds": n_rounds,
        "n_events": len(onsets),
        "n_warning_onsets": len(alerts),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "auprc": auprc,
        "auroc": auroc,
        "false_alarms_per_100_rounds": round(100.0 * fp / n_rounds, 6) if n_rounds else None,
        "miss_rate": (1.0 - recall) if recall is not None else None,
        "median_lead_time": median_lead,
        "detection_delay_note": "CRITICAL/DETECTED 不计入成功预警；见 warning_records.state",
        "matched_event_onsets": sorted(matched_onsets),
        "baselines_required": ["W0_single", "random_warning", "simple_persistence"],
    }


def governance_cost(
    *,
    exposures: Sequence[Mapping[str, Any]],
    interactions: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    content_meta: Mapping[str, Mapping[str, Any]],
    n_rounds: int,
    has_fact_base: bool,
) -> dict[str, Any]:
    """参与度 / 事实准确率 / 少数意见可见度 三项底线 + 资源代价。"""
    n_exposures = len(exposures)
    n_interactions = sum(
        1 for row in interactions if str(row.get("action")) not in ("silence", "ignore")
    )
    fact_ok: list[int] = []
    for row in exposures:
        meta = content_meta.get(str(row.get("post_id")), {})
        status = meta.get("fact_status")
        if has_fact_base and status == "verified_true":
            fact_ok.append(1)
        elif has_fact_base and status == "verified_false":
            fact_ok.append(0)
    minority: list[int] = []
    for row in exposures:
        meta = content_meta.get(str(row.get("post_id")), {})
        flag = meta.get("minority_visible")
        if flag is not None:
            minority.append(int(bool(flag)))
    action_rows = [row for row in actions if row.get("execution_status")]
    executed = sum(1 for row in action_rows if row["execution_status"] == "executed")
    return {
        "participation": {
            "n_exposures": n_exposures,
            "n_interactions": n_interactions,
            "interaction_rate": round(n_interactions / n_exposures, 6) if n_exposures else None,
            "exposures_per_round": round(n_exposures / n_rounds, 6) if n_rounds else None,
            "note": "全部为 simulated_* 互动量，不是真实平台流量",
        },
        "fact_accuracy": {
            "evaluable": has_fact_base and bool(fact_ok),
            "value": (sum(fact_ok) / len(fact_ok)) if fact_ok else None,
            "n_scored_exposures": len(fact_ok),
            "note": "仅在虚拟世界预声明事实库时可评估；不确定内容标 uncertain 不计入",
        },
        "minority_opinion_visibility": {
            "evaluable": bool(minority),
            "value": (sum(minority) / len(minority)) if minority else None,
            "n_scored_exposures": len(minority),
            "note": "少数群体标签在预警时点固定，避免治理后重聚类混淆比较",
        },
        "action_execution": {
            "n_actions": len(action_rows),
            "n_executed": executed,
            "n_ignored": sum(1 for row in action_rows if row["execution_status"] == "ignored"),
            "n_recorded_only": sum(
                1 for row in action_rows if row["execution_status"] == "recorded_only"
            ),
            "total_budget_cost": round(
                sum(float(row.get("budget_cost") or 0.0) for row in actions), 6
            ),
            "n_targeted_agents": len({row.get("target_id") for row in actions}),
        },
        "protection_rules": [
            "不把中立作为唯一正确意见",
            "不把共识增加等同于治理成功",
            "不因少数意见身份降低可见度",
            "不虚构来源、数据或专家身份",
        ],
    }
