"""经验基线与参数登记表（设计稿 §6.3 / §P1 / §23.3 / §V0）。

经验基线只使用可可靠观测的字段；稀疏字段报告覆盖率而不参与聚合。
参数登记表为每个参数标注来源类型，纯虚拟线禁止出现 empirically_calibrated 标签。
"""
from __future__ import annotations

from typing import Any, Mapping

from .normalize import Normalized
from .util import numeric_summary, stable_fingerprint, write_table


def build_empirical_baseline(
    normalized: Normalized, audit: dict[str, Any], config: Mapping[str, Any]
) -> dict[str, Any]:
    posts = normalized.posts
    comments = normalized.comments
    users = normalized.users
    reliable = list(config["source"].get("reliable_observed_fields", []))
    sparse = list(config["source"].get("sparse_or_missing_fields", []))

    collected = [
        r["comments_collected"] for r in posts if r["comments_collected"] is not None
    ]
    observed_likes = [r["like_count"] for r in posts if r["like_count"] is not None]
    comment_likes = [r["like_count"] for r in comments if r["like_count"] is not None]

    return {
        "baseline_version": "heihe_structure.empirical_baseline.v1",
        "data_origin": "empirical",
        "track": "R_empirical_data_driven",
        "snapshot_sha256": audit["snapshot"]["snapshot_sha256"],
        "time_span": {
            "first_day": min(
                (r["published_day"] for r in posts if r["published_day"]), default=None
            ),
            "last_day": max(
                (r["published_day"] for r in posts if r["published_day"]), default=None
            ),
            "n_distinct_days": normalized.meta["distinct_days"],
            "time_precision": audit["time_precision"],
        },
        "reliability": {
            "reliable_observed_fields": reliable,
            "sparse_or_missing_fields": sparse,
            "platform_reported_fields": list(config["source"].get("platform_reported_fields", [])),
            "rule": "缺失字段保留 null + observed_mask=false；不填 0；不把模拟互动量伪装成真实流量",
            "simulated_fields": [],
        },
        "distributions": {
            "post_like_count": numeric_summary(observed_likes),
            "post_comment_count_platform_reported": numeric_summary(
                r["comment_count"] for r in posts
            ),
            "post_comments_collected_only_where_file_exists": numeric_summary(collected),
            "comment_like_count": numeric_summary(comment_likes),
            "user_n_posts": numeric_summary(r["n_posts"] for r in users),
            "user_n_comments": numeric_summary(r["n_comments"] for r in users),
            "user_active_days": numeric_summary(r["active_days"] for r in users),
            "user_activity_score": numeric_summary(r["activity"] for r in users),
            "user_posting_score": numeric_summary(r["posting"] for r in users),
            "user_commenting_score": numeric_summary(r["commenting"] for r in users),
            "user_profile_confidence": numeric_summary(r["profile_confidence"] for r in users),
        },
        "coverage": {
            "post_like_count_observed": len(observed_likes),
            "post_total": len(posts),
            "comment_like_count_observed": len(comment_likes),
            "comment_total": len(comments),
            "posts_with_comment_file": normalized.meta["posts_with_comment_file"],
            "collected_comment_coverage": round(
                normalized.meta["posts_with_comment_file"] / len(posts), 6
            ) if posts else None,
            "field_level": "tables/missing_masks.csv",
        },
        "content_flow": {
            "daily_activity_table": "tables/daily_activity.jsonl",
            "note": "每日统计仅对观测到的字段求和；缺失日/缺失字段不补 0",
        },
        "usage_boundary": [
            "可用于 Feed 真实基线的校准候选：点赞、评论、发布时间；需先导实验校准权重。",
            "不可用于还原小黑盒真实推荐算法，也不可外推为总体人群行为。",
            "收藏/盒电/分享覆盖率过低，不作为 Feed 热度输入，除非补采后重新审计。",
            "意见维度尚未标注，本基线不含任何立场/意见分布，不能用于极化结论。",
        ],
        "fingerprint": stable_fingerprint({
            "posts": [(r["post_id"], r["like_count"], r["comment_count"],
                       r["comments_collected"]) for r in posts],
            "comments": [(r["comment_id"], r["like_count"]) for r in comments],
        }),
    }


def parameter_registry_rows(config: Mapping[str, Any]) -> list[dict[str, Any]]:
    """V0 / §23.3 参数登记表：每个参数必须有来源标签与设计理由。"""
    rows: list[dict[str, Any]] = []

    def add(
        pid: str, definition: str, unit: str, distribution: str,
        minimum: Any, maximum: Any, default: Any, source_type: str,
        reference: str, reason: str, changed: str = "no",
    ) -> None:
        rows.append({
            "parameter_id": pid,
            "definition": definition,
            "unit": unit,
            "distribution": distribution,
            "min": minimum,
            "max": maximum,
            "default": default,
            "source_type": source_type,
            "source_reference": reference,
            "reason": reason,
            "changed_in_experiment": changed,
        })

    add("master_seed", "主随机种子，派生各组件独立子流", "int", "fixed", 0, 2**31 - 1,
        config["master_seed"], "engineering_default", "design §23.1 / §27.3",
        "保证同配置可重建同样输入；配对组共享 seed", "yes")
    add("population.n_agents", "P2 合成 Agent 数量", "agents", "fixed", 1, "", 
        config["population"]["n_agents"], "design_scenario", "design §8.6 / §15 (N=1000 工程起点)",
        "第一版固定规模，规模扫描后置", "no")
    for key, spec in config["population"]["dynamics_parameters"].items():
        params = spec.get("parameters", [])
        add(f"population.{key}", f"合成 Agent 动力学参数 {key}", "[0,1] 或量纲待定",
            spec.get("distribution", ""), params[0] if params else "",
            params[1] if len(params) > 1 else "", params[0] if params else "",
            spec.get("source_type", "design_scenario"), "design §22.2 / §P2",
            "独立设定，不从短评论臆测固执性/心理属性", "no")
    add("opinion_space.n_dimensions", "候选意见维度数", "dims", "fixed", 1, "",
        len(config["opinion_space"]["dimensions"]), "design_scenario",
        "design §1.2 / §15 (5–7 维)", "候选维度，人工标注后允许合并/拆分", "no")
    add("opinion_space.engine_range", "引擎侧意见值域", "value", "fixed", 
        config["opinion_space"]["engine_range"][0], config["opinion_space"]["engine_range"][1],
        config["opinion_space"]["engine_range"], "engineering_default",
        "odin-expand OpinionSpace / adapters", "与设计稿 [-1,1] 通过线性映射对齐，避免引擎阈值失配", "no")
    synth = config["synthetic"]
    add("synthetic.n_agents", "纯虚拟 pilot 规模", "agents", "fixed", 4, "",
        synth["n_agents"], "design_scenario", "design §30.1 (N=100 调试起点)",
        "纯虚拟线先做机制验证，不做现实人群断言", "yes")
    add("synthetic.n_dims", "纯虚拟意见维度数", "dims", "fixed", 1, "",
        synth["n_dims"], "design_scenario", "design §30.1 (D=3 MVP)",
        "先验证单维/低维分布生成器再扩展", "yes")
    for name, spec in synth["initial_distributions"].items():
        add(f"synthetic.initial.{name}", f"初始意见分布情景 {name}", "[-1,1]",
            spec["family"], -1.0, 1.0, spec["parameters"], "design_scenario",
            "design §22.3 表 / §23.2 场景矩阵",
            "可控人工情景，不代表现实社会意见分布", "yes")
    for key, value in synth["network"].items():
        add(f"synthetic.network.{key}", f"网络生成参数 {key}", "prob/count", "fixed",
            0.0, 1.0 if isinstance(value, float) else "", value, "design_scenario",
            "design §22.6", "SBM 为主基线，ER/WS/BA 作结构对照；示例值需先导校准", "yes")
    for name, spec in synth["issue_coupling"].items():
        add(f"synthetic.coupling.{name}", f"跨维耦合矩阵对照 {name}", "coefficient",
            spec["kind"], -1.0, 1.0, spec["value"], "design_scenario",
            "design §22.5 / §23.2", "Sigma_issue 与 C_issue 独立操纵", "yes")
    add("platform.exposure_budget_per_agent_round", "每 Agent 每轮曝光预算", "posts",
        "fixed", 1, "", synth["exposure_budget_per_agent_round"], "design_scenario",
        "design §6.4 / §25.2", "控制总曝光量，分离排序效应与曝光量效应", "yes")
    add("anonymization.salt", "伪名化盐", "string", "fixed", "", "",
        "configured_in_structure_config.json", "engineering_default",
        "design §10.4 / §P2", "稳定单向伪名；输出目录不保存原始用户 ID", "no")
    return rows


def write_parameter_registry(config: Mapping[str, Any], out_dir: Any) -> dict[str, Any]:
    rows = parameter_registry_rows(config)
    table = write_table(out_dir, "parameter_registry", rows)
    return {
        "registry_version": "heihe_structure.parameter_registry.v1",
        "n_parameters": len(rows),
        "source_types": sorted({r["source_type"] for r in rows}),
        "empirically_calibrated_allowed_in_synthetic_track": False,
        **table,
    }
