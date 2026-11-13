"""经验线 CanonicalBundle：把归一化实体装进 odin-foundation 契约。

关键边界：意见与立场在 P1 标注完成前全部缺失（``None`` + ``missing_mask``），
Bundle 允许携带缺失状态但不允许把缺失伪装成 0；因此该 Bundle 通过 Foundation
结构校验，却不应被 odin-expand 的 ``missing_policy='raise'`` 直接拿去跑仿真
（对应设计稿 G2 量化效度 Gate）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .foundation import (
    AgentRecord,
    bundle_to_jsonl,
    CanonicalBundle,
    ClaimRecord,
    Confidence,
    ContentRecord,
    IssueRecord,
    MissingReason,
    MissingValue,
    NetworkEdge,
    OpinionDimension,
    OpinionSpace,
    OpinionState,
    Provenance,
    RoleCard,
    RunManifest,
    Snapshot,
    content_hash,
    dataset_quality_report,
    make_run_id,
    write_bundle,
    write_json,
)
from .normalize import Normalized
from .synthetic import DETERMINISTIC_TIMESTAMP
from .util import json_dump, jsonl_dump

ISSUE_ID = "issue-topic-779045"


def _empirical_provenance(source: str, *, confidence: float | None = None) -> Provenance:
    return Provenance(
        source=source,
        transform_version="0.1.0",
        transform_chain=("heihe_structure@0.1.0.normalize",),
        collected_at=DETERMINISTIC_TIMESTAMP,
        confidence=Confidence(value=confidence, method="empirical_observation")
        if confidence is not None else None,
        attributes={"data_origin": "empirical", "identity": "pseudonymized"},
    )


def _missing_provenance(n_dims: int) -> Provenance:
    return Provenance(
        source="empirical/unannotated",
        transform_version="0.1.0",
        transform_chain=("heihe_structure@0.1.0.normalize",),
        collected_at=DETERMINISTIC_TIMESTAMP,
        confidence=None,
        missing=tuple(
            MissingValue(field=f"values[{i}]", reason=MissingReason.NOT_OBSERVED,
                         detail="P1 人工标注与立场投影尚未完成")
            for i in range(n_dims)
        ),
        attributes={"null_to_zero_forbidden": True},
    )


def build_empirical_bundle(
    normalized: Normalized,
    config: Mapping[str, Any],
    snapshot_hash: str,
) -> CanonicalBundle:
    space_cfg = config["opinion_space"]
    dim_defs = list(space_cfg["dimensions"])
    dim_ids = [d["dim_id"] for d in dim_defs]
    n_dims = len(dim_ids)
    e_lo, e_hi = [float(x) for x in space_cfg["engine_range"]]

    space = OpinionSpace(
        space_id=space_cfg["space_id"],
        dimensions=tuple(
            OpinionDimension(
                dim_id=d["dim_id"], name=d["name"], lower=e_lo, upper=e_hi,
                negative_anchor=d["negative_anchor"], positive_anchor=d["positive_anchor"],
                weight=1.0,
            ) for d in dim_defs
        ),
        space_version=space_cfg["space_version"],
        description="候选意见维度：仅定义锚点，尚无人工标注立场值",
        metadata={
            "data_origin": "empirical",
            "design_range": space_cfg["design_range"],
            "engine_range": space_cfg["engine_range"],
            "value_mapping": space_cfg["value_mapping"],
            "annotation_status": space_cfg["annotation_status"],
            "calibration_status": space_cfg["calibration_status"],
            "note": "维度为候选，人工标注后允许合并/拆分；正向不是跨议题一致的价值方向",
        },
    )

    roles = tuple(
        RoleCard(
            role_id=f"role-{name}", name=name, weight=float(weight),
            behavior={"source_type": "design_scenario", "inferred_from_text": False},
            description="设计稿声明的参与方式，不从真实用户文本推断",
        )
        for name, weight in config["population"]["role_mixture"].items()
    )

    agents = tuple(
        AgentRecord(
            agent_id=user["anon_id"],
            role_id=None,
            label=None,
            external_ref=None,
            attributes={
                "evidence_count": user["evidence_count"],
                "profile_confidence": user["profile_confidence"],
                "activity_stratum": user["activity_stratum"],
                "role_vector_observable_fields": list(
                    config["population"]["observable_role_vector_fields"]
                ),
                "role_vector_unobservable_fields": list(
                    config["population"]["unobservable_role_vector_fields"]
                ),
                "data_origin": "empirical_aggregate",
                "contains_real_user_identity": False,
            },
            provenance=_empirical_provenance(
                "empirical/user-window-aggregate", confidence=user["profile_confidence"]
            ),
        )
        for user in normalized.users
    )

    opinions = tuple(
        OpinionState(
            agent_id=user["anon_id"],
            space_id=space.space_id,
            step=0,
            values=(None,) * n_dims,
            missing_mask=(True,) * n_dims,
            confidence=None,
            provenance=_missing_provenance(n_dims),
        )
        for user in normalized.users
    )

    issues = (IssueRecord(
        issue_id=ISSUE_ID,
        title="小黑盒 topic-779045 社区讨论（候选议题容器）",
        space_id=space.space_id,
        description="真实数据线议题容器；具体 Claim 需 P1 人工标注后确定",
        metadata={
            "data_origin": "empirical",
            "annotation_status": space_cfg["annotation_status"],
            "claim_status": "candidate_dimensions_only",
            "semantic_embedding": None,
            "stance_score": None,
            "opinion_vector": None,
            "note": "语义向量/立场分数/内部意见状态三者不得互相替代",
        },
    ),)

    claims = tuple(
        ClaimRecord(
            claim_id=f"claim-{d['dim_id']}",
            issue_id=ISSUE_ID,
            text=f"[candidate claim] {d['name']}: {d['negative_anchor']} <-> {d['positive_anchor']}",
            space_id=space.space_id,
            stance=(),
            confidence=None,
            provenance=Provenance(
                source="empirical/candidate-claim",
                transform_version="0.1.0",
                transform_chain=("heihe_structure@0.1.0.candidate-dimensions",),
                collected_at=DETERMINISTIC_TIMESTAMP,
                missing=(
                    MissingValue(field="stance", reason=MissingReason.NOT_OBSERVED,
                                 detail="需要人工标注与立场投影评测"),
                    MissingValue(field="confidence", reason=MissingReason.NOT_OBSERVED),
                ),
                attributes={"annotation_status": space_cfg["annotation_status"]},
            ),
        )
        for d in dim_defs
    )

    contents: list[ContentRecord] = []
    for post in normalized.posts:
        contents.append(ContentRecord(
            content_id=post["post_id"],
            author_id=post["author_anon_id"],
            issue_id=ISSUE_ID,
            claim_id=None,
            text=(
                (post["title"] or "") + ("\n" + post["content"] if post["content"] else "")
                if post.get("contains_raw_user_text") else ""
            ),
            created_at=post["published_at"],
            stance=(),
            space_id=space.space_id,
            attributes={
                "content_kind": "post",
                "platform_post_id": post["platform_post_id"],
                "data_origin": "empirical",
                "text_observed": bool(post.get("text_observed")),
                "text_access": post["text_access"],
                "like_count": post["like_count"],
                "favorite_count": post["favorite_count"],
                "coin_count": post["coin_count"],
                "share_count": post["share_count"],
                "favorite_count_observed": post["favorite_count"] is not None,
                "coin_count_observed": post["coin_count"] is not None,
                "share_count_observed": post["share_count"] is not None,
                "comment_count_platform_reported": post["comment_count"],
                "comments_collected": post["comments_collected"],
                "comments_collected_observed": post["comments_collected"] is not None,
                "published_at_precision": post["published_at_precision"],
                "source_file": None,
            },
            provenance=_empirical_provenance("empirical/post-json"),
        ))
    for comment in normalized.comments:
        contents.append(ContentRecord(
            content_id=comment["comment_id"],
            author_id=comment["author_anon_id"],
            issue_id=ISSUE_ID,
            claim_id=None,
            text=comment["text"] or "" if comment.get("contains_raw_user_text") else "",
            created_at=comment["published_at"],
            stance=(),
            space_id=space.space_id,
            attributes={
                "content_kind": "comment",
                "platform_comment_id": comment["platform_comment_id"],
                "data_origin": "empirical",
                "text_observed": bool(comment.get("text_observed")),
                "parent_id": comment["parent_id"],
                "reply_edge_observed": comment["reply_edge_observed"],
                "like_count": comment["like_count"],
                "like_count_observed": comment["like_count"] is not None,
                "published_at_precision": comment["published_at_precision"],
                "source_file": None,
                "source_line": None,
            },
            provenance=_empirical_provenance("empirical/comment-jsonl"),
        ))

    edges = tuple(
        NetworkEdge(
            src_id=edge["src_anon_id"], dst_id=edge["dst_anon_id"],
            edge_type=edge["edge_type"], directed=True,
            weight=float(edge["n_comments"]), valid_from=0, valid_to=None,
            attributes={
                "post_id": edge["post_id"],
                "is_reply": False,
                "causal_claim": False,
                "reply_edges_observed": False,
                "data_origin": "empirical_proxy",
                "note": "只表示帖子作者—评论者—帖子的共现代理，不代表影响因果边",
            },
        )
        for edge in normalized.interaction_edges
    )

    manifest_config = {
        "track": "empirical",
        "snapshot_id": config["snapshot_id"],
        "snapshot_sha256": snapshot_hash,
        "master_seed": int(config["master_seed"]),
        "pipeline_version": config["pipeline_version"],
        "annotation_status": space_cfg["annotation_status"],
    }
    manifest = RunManifest(
        run_id=make_run_id(manifest_config, seed=int(config["master_seed"]),
                           components={"odin_foundation": "0.1.0",
                                       "heihe_structure": "0.1.0"}),
        config_hash=content_hash(manifest_config, length=16),
        seed=int(config["master_seed"]),
        created_at=DETERMINISTIC_TIMESTAMP,
        components={"odin_foundation": "0.1.0", "heihe_structure": "0.1.0"},
        data_versions={"source_snapshot_sha256": snapshot_hash,
                       "snapshot_id": config["snapshot_id"]},
        schema_versions={"odin_foundation": "1.0.0"},
        params=manifest_config,
        group="R_empirical",
        notes="经验线结构化 Bundle；意见/立场缺失，未通过 G2 量化效度 Gate，不可直接跑仿真",
    )
    bundle = CanonicalBundle(
        bundle_id=f"bundle-empirical-{snapshot_hash[:12]}",
        manifest=manifest,
        spaces=(space,),
        roles=roles,
        agents=agents,
        opinions=opinions,
        issues=issues,
        claims=claims,
        edges=edges,
        contents=tuple(contents),
        snapshots=(Snapshot(
            snapshot_id="snap-000000", step=0, space_id=space.space_id,
            states=opinions, timestamp=0,
            metrics={
                "n_agents": len(agents),
                "n_contents": len(contents),
                "n_edges": len(edges),
                "opinion_missing_rate": 1.0,
                "snapshot_type": "S0_initial",
            },
        ),),
    )
    return bundle


def write_empirical_bundle(
    bundle: CanonicalBundle, out_root: Path, *, shard_entities: bool = False
) -> dict[str, Any]:
    out_dir = Path(out_root) / "bundles" / "empirical"
    out_dir.mkdir(parents=True, exist_ok=True)
    listing = write_bundle(bundle, out_dir, one_file_per_entity=shard_entities)
    jsonl_dump(out_dir / "bundle.jsonl", bundle_to_jsonl(bundle))
    report = dataset_quality_report(bundle)
    write_json(out_dir / "quality_report.json", report.to_dict())
    validation = bundle.validate()
    json_dump(out_dir / "validation_report.json", {
        "report_version": "heihe_structure.empirical_bundle_validation.v1",
        "bundle_id": bundle.bundle_id,
        "foundation_validation": validation.to_dict(),
        "entity_counts": bundle.entity_counts(),
        "gate_G2_projection_validity": {
            "ok": False,
            "status": "deferred",
            "reason": "意见/立场缺失；禁止用缺失 Bundle 直接跑仿真或声称量化效度通过",
        },
        "engine_consumability": {
            "odin_expand_bundle_to_initial_state": "blocked_by_missing_policy=raise",
            "required_next_step": "P1 人工标注 + 立场投影评测 -> 填充 OpinionState/ContentRecord.stance",
        },
    })
    return {
        "bundle_dir": out_dir.relative_to(Path(out_root)).as_posix(),
        "bundle_id": bundle.bundle_id,
        "run_id": bundle.manifest.run_id if bundle.manifest else None,
        "entity_counts": bundle.entity_counts(),
        "foundation_validation": validation.to_dict(),
        "quality_fingerprint": report.fingerprint,
        "files": listing,
    }
