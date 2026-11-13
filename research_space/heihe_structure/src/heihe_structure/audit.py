"""P1 数据准入审计：重算 counts / 去重 / 缺失 / 时间精度 / 关系指针 / 采集覆盖。

设计稿 §13.3 G1：去重、字段、缺失、时间、指针校验报告通过，且缺失语义正确保留。
审计只读，不修改来源，也不把采集覆盖不足伪装成观测值。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Mapping

from .inventory import Inventory
from .normalize import Normalized
from .reader import COMMENT_FIELDS, POST_FIELDS, SnapshotData
from .util import anonymize_id, coverage, redact_local, time_precision


def build_audit(
    data: SnapshotData,
    normalized: Normalized,
    inventory: Inventory,
    config: Mapping[str, Any],
) -> dict[str, Any]:
    day_marker = str(config["source"].get("day_precision_marker", "00:00:00"))
    post_ids = [str(p.get("post_id")) for p in data.posts]
    comment_ids = [str(c.get("comment_id")) for c in data.comments]
    post_id_set = set(post_ids)
    comment_file_set = set(data.comment_files)

    duplicate_posts = sorted(pid for pid, n in Counter(post_ids).items() if n > 1)
    duplicate_comments = sorted(cid for cid, n in Counter(comment_ids).items() if n > 1)

    dangling_comment_post_refs = sorted({
        str(c.get("post_id")) for c in data.comments if str(c.get("post_id")) not in post_id_set
    })
    comment_files_without_post = sorted(comment_file_set - post_id_set)
    posts_without_comment_file = sorted(
        str(p.get("post_id")) for p in data.posts
        if str(p.get("post_id")) not in comment_file_set
    )
    declared_missing_comment_files = sum(
        1 for p in data.posts
        if p.get("comments_file") and str(p.get("post_id")) not in comment_file_set
    )
    file_stem_mismatch = sum(
        1 for p in data.posts if str(p.get("_file_stem")) != str(p.get("post_id"))
    )
    comment_file_stem_mismatch = sum(
        1 for c in data.comments if str(c.get("_file_stem")) != str(c.get("post_id"))
    )

    post_precision = Counter(
        time_precision(p.get("published_at"), day_marker=day_marker) for p in data.posts
    )
    comment_precision = Counter(
        time_precision(c.get("published_at"), day_marker=day_marker) for c in data.comments
    )

    raw_status = Counter(str(r.get("status")) for r in data.raw_responses)
    declared = dict(data.existing_schema_report.get("declared_counts") or {})
    recomputed = {
        "posts": len(data.posts),
        "comments": len(data.comments),
        "comment_files": len(data.comment_files),
        "raw_responses": len(data.raw_responses),
        "seen_post": len(data.seen_by_kind.get("post", set())),
        "seen_comment": len(data.seen_by_kind.get("comment", set())),
    }
    stale_schema_report = (
        declared.get("posts") != recomputed["posts"]
        or declared.get("comments") != recomputed["comments"]
    )

    seen_posts = data.seen_by_kind.get("post", set())
    seen_comments = data.seen_by_kind.get("comment", set())
    seen_without_file = {
        "post": len(seen_posts - post_id_set),
        "comment": len(seen_comments - set(comment_ids)),
    }

    parent_observed = sum(1 for c in data.comments if c.get("parent_id") is not None)
    gates_cfg = config["gates"]["G1"]
    errors: list[str] = []
    warnings: list[str] = []

    if len(duplicate_posts) > gates_cfg["max_duplicate_ids"]:
        errors.append(f"主帖 ID 重复 {len(duplicate_posts)} 个")
    if len(duplicate_comments) > gates_cfg["max_duplicate_ids"]:
        errors.append(f"评论 ID 重复 {len(duplicate_comments)} 个")
    if len(data.parse_errors) > gates_cfg["max_parse_errors"]:
        errors.append(f"解析失败 {len(data.parse_errors)} 处")
    if len(dangling_comment_post_refs) > gates_cfg["max_dangling_comment_post_refs"]:
        errors.append(f"评论引用了不存在的主帖 {len(dangling_comment_post_refs)} 个")
    if file_stem_mismatch or comment_file_stem_mismatch:
        errors.append("文件名与实体 ID 不一致")
    if gates_cfg["require_snapshot_manifest"] and not inventory.snapshot_time:
        errors.append("缺少 SNAPSHOT_TIME.txt")

    if declared_missing_comment_files:
        warnings.append(
            f"{declared_missing_comment_files} 个主帖声明了 comments_file 但文件不存在；"
            "按「未采集」处理，comments_collected 置 null，不写 0"
        )
    if stale_schema_report:
        warnings.append(
            "快照自带 schema_report.json 的 counts 与重算结果不一致，判定为过期报告；以本审计为准"
        )
    if parent_observed == 0:
        warnings.append("评论 parent_id 全为 null，不构造评论者之间真实回复边")
    if normalized.meta["self_loop_edges_skipped"]:
        warnings.append(
            f"跳过 {normalized.meta['self_loop_edges_skipped']} 条作者自评形成的自环代理边"
        )
    if any(seen_without_file.values()):
        warnings.append(f"seen.sqlite 中存在未落盘实体：{seen_without_file}")
    if data.state.get("captcha_hits"):
        warnings.append(f"采集期间 captcha_hits={data.state['captcha_hits']}，覆盖率需谨慎解释")

    notes = [
        "comment_count 是平台报告值，不等于本快照实际采集到的评论数；两者分列保存。",
        "favorite_count / coin_count / share_count 大量缺失：保留 null + observed_mask=false，不填 0。",
        "published_at 的 00:00:00 记为 day 精度，不解释为真实午夜发布时刻。",
        "raw/*.json 的 URL 含会话凭据，只抽取状态与结构元信息，未写入任何输出。",
        "用户 ID、昵称、平台帖子/评论 ID 只以盐化伪名进入输出；正文、URL、页面指纹和本机路径不导出。",
        "P1 的人工标注集 / 立场投影器评测尚未开展，输出中相关字段为 candidate_not_annotated，不伪造立场值。",
    ]

    return {
        "audit_version": "heihe_structure.source_data_audit.v1",
        "design_reference": config["design_reference"],
        "snapshot": {
            "root": f"local:{config['snapshot_id']}",
            "snapshot_sha256": inventory.snapshot_hash,
            "snapshot_time": inventory.snapshot_time,
            "snapshot_id": config["snapshot_id"],
            "timezone": config["source"].get("timezone"),
        },
        "counts": {
            **recomputed,
            "post_files": len(data.post_files),
            "comment_files": len(data.comment_files),
            "log_files": len(data.log_files),
            "distinct_users_anon": normalized.meta["n_users"],
            "user_day_windows": normalized.meta["n_user_day_windows"],
            "proxy_edges": normalized.meta["n_proxy_edges"],
            "distinct_days": normalized.meta["distinct_days"],
        },
        "duplicates": {
            "post_ids": _pseudonyms(duplicate_posts, config, "post"),
            "comment_ids": _pseudonyms(duplicate_comments, config, "comment"),
            "comment_counts_are_platform_reported_not_collected_counts": True,
        },
        "field_coverage": {
            "posts": coverage(data.posts, POST_FIELDS),
            "comments": coverage(data.comments, COMMENT_FIELDS),
            "normalized_posts": coverage(normalized.posts, (
                "favorite_count", "coin_count", "share_count", "comments_collected",
                "html_sha256", "html_path", "content", "published_at",
            )),
            "normalized_comments": coverage(normalized.comments, (
                "parent_id", "published_at", "text", "like_count",
            )),
        },
        "time_precision": {
            "day_precision_marker": day_marker,
            "posts": dict(post_precision),
            "comments": dict(comment_precision),
            "note": "day 表示只有日期；missing 表示完全缺失，均不推断真实时刻",
        },
        "pointers": {
            "posts_declaring_missing_comment_file": declared_missing_comment_files,
            "posts_without_comment_file_count": len(posts_without_comment_file),
            "comment_files_without_post": _pseudonyms(comment_files_without_post, config, "post"),
            "dangling_comment_post_refs": _pseudonyms(dangling_comment_post_refs, config, "post"),
            "file_stem_mismatch_posts": file_stem_mismatch,
            "file_stem_mismatch_comments": comment_file_stem_mismatch,
            "parent_id_observed": parent_observed,
            "reply_edges_observed": parent_observed > 0,
            "proxy_edges_only": True,
            "proxy_edge_causal_claim": False,
            "posts_with_comment_file": normalized.meta["posts_with_comment_file"],
        },
        "collection_state": {
            "checkpoint": redact_local(data.state),
            "seen_by_kind": {k: len(v) for k, v in data.seen_by_kind.items()},
            "seen_without_file": seen_without_file,
            "log_event_counts": dict(data.log_event_counts),
            "raw_response_status": dict(raw_status),
            "raw_url_policy": "never exported",
        },
        "existing_schema_report": redact_local({
            **data.existing_schema_report,
            "recomputed_counts": recomputed,
            "stale": stale_schema_report,
        }),
        "missing_semantics": {
            "null_to_zero_forbidden": True,
            "observed_mask_fields": "tables/missing_masks.csv",
            "csv_projection": "每个可空字段附带 <field>_observed 列",
            "canonical_format": "JSONL (null)",
        },
        "pending_p1_deliverables": {
            "annotation_guideline": "not_produced_human_task",
            "gold_labels": "not_produced_human_task",
            "projection_eval": "not_produced_requires_projector",
            "role_cards": "declared_from_design_not_inferred_from_text",
            "issue_cards": "candidate_dimensions_only_no_annotated_claims",
        },
        "gates": {
            "G1": {
                "ok": not errors,
                "errors": errors,
                "warnings": warnings,
                "criteria": dict(gates_cfg),
            }
        },
        "notes": notes,
    }


def _pseudonyms(raw_ids: list[str], config: Mapping[str, Any], kind: str) -> list[str]:
    salt = str(config["anonymization"]["salt"])
    prefix = {"post": "p", "comment": "c"}.get(kind, "x")
    return [anonymize_id(f"{kind}:{item}", salt=salt, prefix=prefix) for item in raw_ids]
