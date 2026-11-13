"""归一化实体表：匿名化、缺失掩码、时间精度、可观测行为画像与代理互动边。

严格边界（设计稿 §6.3 / §7.5 / P1 / P2）：
* 收藏 / 盒电 / 分享 / 评论点赞等缺失一律保持 ``null``，不填 0；
* 没有评论文件 = 未采集，不是「0 条评论」；
* ``parent_id`` 缺失时不补造评论者之间的回复边，只保留「帖子作者—评论者—帖子」代理关系，
  并显式标注 ``causal_claim=false``；
* 8 维角色向量中只有可观测的行为维度才给值，其余为 ``null``，不从短评论臆测心理属性。
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Mapping

from .reader import SnapshotData
from .util import (
    coverage,
    day_of,
    empirical_cdf_scale,
    is_missing,
    numeric_summary,
    time_precision,
)

POST_NULLABLE = (
    "favorite_count", "coin_count", "share_count", "html_sha256", "html_path",
    "title", "content", "published_at", "comments_collected",
)
COMMENT_NULLABLE = ("parent_id", "published_at", "text", "like_count", "html_sha256")
USER_NULLABLE = ("first_day", "last_day", "like_received_observed_sum")
BEHAVIOR_NULLABLE = ("like_count_observed_sum",)
EDGE_NULLABLE: tuple[str, ...] = ()


def _n(value: Any) -> Any:
    return None if is_missing(value) else value


def _int(value: Any) -> int | None:
    if is_missing(value) or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@dataclass
class Normalized:
    config: Mapping[str, Any]
    posts: list[dict[str, Any]] = field(default_factory=list)
    comments: list[dict[str, Any]] = field(default_factory=list)
    users: list[dict[str, Any]] = field(default_factory=list)
    user_window_behavior: list[dict[str, Any]] = field(default_factory=list)
    interaction_edges: list[dict[str, Any]] = field(default_factory=list)
    missing_masks: list[dict[str, Any]] = field(default_factory=list)
    daily_activity: list[dict[str, Any]] = field(default_factory=list)
    anon_map: dict[str, str] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def table_specs(self) -> list[tuple[str, list[dict[str, Any]], tuple[str, ...]]]:
        return [
            ("posts", self.posts, POST_NULLABLE),
            ("comments", self.comments, COMMENT_NULLABLE),
            ("users", self.users, USER_NULLABLE),
            ("user_window_behavior", self.user_window_behavior, BEHAVIOR_NULLABLE),
            ("interaction_edges", self.interaction_edges, EDGE_NULLABLE),
            ("daily_activity", self.daily_activity, ()),
            ("missing_masks", self.missing_masks, ()),
        ]


def _anon(
    raw: Any,
    config: Mapping[str, Any],
    cache: dict[str, str],
    kind: str = "user",
) -> str | None:
    """盐化伪名。kind 进入哈希，避免帖子号和用户号撞成同一个令牌。"""
    if is_missing(raw):
        return None
    from .util import anonymize_id

    key = f"{kind}:{raw}"
    if key not in cache:
        anon_cfg = config["anonymization"]
        prefix = {
            "user": str(anon_cfg.get("id_prefix", "u")),
            "post": "p",
            "comment": "c",
        }.get(kind, "x")
        cache[key] = anonymize_id(
            key, salt=str(anon_cfg["salt"]), prefix=prefix
        )
    return cache[key]


def build_normalized(data: SnapshotData, config: Mapping[str, Any]) -> Normalized:
    result = Normalized(config=config)
    cache = result.anon_map
    keep_text = bool(config["anonymization"].get("keep_raw_text", False))
    day_marker = str(config["source"].get("day_precision_marker", "00:00:00"))
    comment_file_ids = set(data.comment_files)
    comments_by_post: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for comment in data.comments:
        comments_by_post[str(comment.get("post_id"))].append(comment)

    post_by_id: dict[str, dict[str, Any]] = {}
    for post in data.posts:
        raw_pid = str(post.get("post_id"))
        post_by_id[raw_pid] = post
        collected = comments_by_post.get(raw_pid)
        file_exists = raw_pid in comment_file_ids
        published = _n(post.get("published_at"))
        content = _n(post.get("content"))
        title = _n(post.get("title"))
        text_observed = isinstance(content, str) or isinstance(title, str)
        post_token = _anon(raw_pid, config, cache, kind="post")
        result.posts.append({
            "post_id": post_token,
            "platform_post_id": post_token,
            "url": None,
            "published_at": published,
            "published_at_precision": time_precision(published, day_marker=day_marker),
            "published_day": day_of(published) or _n(post.get("day")),
            "captured_at": _n(post.get("captured_at")),
            "author_anon_id": _anon(post.get("author_id"), config, cache, kind="user"),
            "title": title if keep_text else None,
            "content": content if keep_text else None,
            "content_length": len(content) if isinstance(content, str) else None,
            "n_images": len(post.get("images") or []),
            "like_count": _int(post.get("like_count")),
            "favorite_count": _int(post.get("favorite_count")),
            "coin_count": _int(post.get("coin_count")),
            "share_count": _int(post.get("share_count")),
            "comment_count": _int(post.get("comment_count")),
            "comment_count_is_platform_reported": True,
            "comments_collected": len(collected) if file_exists else None,
            "comments_file_declared": None,
            "comments_file_exists": file_exists,
            "comments_truncated": bool(post.get("comments_truncated")),
            "html_sha256": None,
            "html_path": None,
            "source_file": None,
            "data_origin": "empirical",
            "text_observed": text_observed,
            "contains_raw_user_text": keep_text and text_observed,
            "text_access": config["anonymization"].get("raw_text_access"),
        })

    post_ids = set(post_by_id)
    for comment in data.comments:
        raw_cid = str(comment.get("comment_id"))
        raw_pid = str(comment.get("post_id"))
        published = _n(comment.get("published_at"))
        text = _n(comment.get("text"))
        text_observed = isinstance(text, str)
        post_token = _anon(raw_pid, config, cache, kind="post")
        result.comments.append({
            "comment_id": _anon(raw_cid, config, cache, kind="comment"),
            "platform_comment_id": _anon(raw_cid, config, cache, kind="comment"),
            "post_id": post_token,
            "platform_post_id": post_token,
            "post_record_exists": raw_pid in post_ids,
            "parent_id": _anon(comment.get("parent_id"), config, cache, kind="comment"),
            "reply_edge_observed": False,
            "published_at": published,
            "published_at_precision": time_precision(published, day_marker=day_marker),
            "published_day": day_of(published),
            "author_anon_id": _anon(comment.get("user_id"), config, cache, kind="user"),
            "text": text if keep_text else None,
            "text_length": len(text) if isinstance(text, str) else None,
            "like_count": _int(comment.get("like_count")),
            "html_sha256": None,
            "source_file": None,
            "source_line": None,
            "data_origin": "empirical",
            "text_observed": text_observed,
            "contains_raw_user_text": keep_text and text_observed,
        })

    # 用户级可观测行为画像；身份字段与昵称不进入输出。
    posts_by_user: dict[str, list[dict[str, Any]]] = defaultdict(list)
    comments_by_user: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in result.posts:
        if row["author_anon_id"]:
            posts_by_user[row["author_anon_id"]].append(row)
    for row in result.comments:
        if row["author_anon_id"]:
            comments_by_user[row["author_anon_id"]].append(row)

    all_users = sorted(set(posts_by_user) | set(comments_by_user))
    active_day_pools: dict[str, list[str]] = {u: [] for u in all_users}
    for row in result.posts:
        if row["author_anon_id"] and row["published_day"]:
            active_day_pools[row["author_anon_id"]].append(row["published_day"])
    for row in result.comments:
        if row["author_anon_id"] and row["published_day"]:
            active_day_pools[row["author_anon_id"]].append(row["published_day"])

    n_post_pool = [float(len(posts_by_user.get(u, []))) for u in all_users]
    n_comment_pool = [float(len(comments_by_user.get(u, []))) for u in all_users]
    active_pool = [float(len(set(active_day_pools[u]))) for u in all_users]
    conf_scale = float(config["population"].get("profile_confidence", {}).get("scale", 8.0))

    for user in all_users:
        uposts = posts_by_user.get(user, [])
        ucomments = comments_by_user.get(user, [])
        days = sorted(set(active_day_pools[user]))
        likes = [r["like_count"] for r in uposts if r["like_count"] is not None]
        evidence = len(uposts) + len(ucomments)
        import math

        confidence = round(min(1.0, math.log1p(evidence) / math.log1p(conf_scale)), 6)
        n_posts, n_comments, active_days = len(uposts), len(ucomments), len(days)
        result.users.append({
            "anon_id": user,
            "n_posts": n_posts,
            "n_comments": n_comments,
            "active_days": active_days,
            "first_day": days[0] if days else None,
            "last_day": days[-1] if days else None,
            "like_received_observed_sum": sum(likes) if likes else None,
            "like_received_n_observed": len(likes),
            "comment_count_platform_reported_sum": sum(
                r["comment_count"] for r in uposts if r["comment_count"] is not None
            ) if uposts else None,
            "activity": empirical_cdf_scale(float(active_days), active_pool),
            "posting": empirical_cdf_scale(float(n_posts), n_post_pool),
            "commenting": empirical_cdf_scale(float(n_comments), n_comment_pool),
            "helping": None,
            "evidence_orientation": None,
            "affect_expression": None,
            "cross_group_openness": None,
            "sharing": None,
            "evidence_count": evidence,
            "profile_confidence": confidence,
            "activity_stratum": _stratum(n_posts, n_comments, active_days),
            "data_origin": "empirical_aggregate",
            "contains_raw_user_identity": False,
        })
        # 行为向量不可观测的 5 维单独用掩码表登记（见 missing_masks）。

    # 用户—日窗口行为统计。
    window_posts: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    window_comments: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in result.posts:
        if row["author_anon_id"] and row["published_day"]:
            window_posts[(row["author_anon_id"], row["published_day"])].append(row)
    for row in result.comments:
        if row["author_anon_id"] and row["published_day"]:
            window_comments[(row["author_anon_id"], row["published_day"])].append(row)
    for key in sorted(set(window_posts) | set(window_comments)):
        wp, wc = window_posts.get(key, []), window_comments.get(key, [])
        likes = [r["like_count"] for r in wp if r["like_count"] is not None]
        result.user_window_behavior.append({
            "anon_id": key[0],
            "day": key[1],
            "n_posts": len(wp),
            "n_comments": len(wc),
            "like_count_observed_sum": sum(likes) if likes else None,
            "like_count_observed_n": len(likes),
            "evidence_count": len(wp) + len(wc),
            "data_origin": "empirical_aggregate",
        })

    # 代理互动边：帖子作者 -> 评论者，聚合去重；绝不生成评论者—评论者回复边。
    edge_counts: Counter = Counter()
    self_loops = 0
    author_by_post = {r["platform_post_id"]: r["author_anon_id"] for r in result.posts}
    for row in result.comments:
        src = author_by_post.get(row["platform_post_id"])
        dst = row["author_anon_id"]
        if not src or not dst:
            continue
        if src == dst:
            self_loops += 1
            continue
        edge_counts[(src, dst, row["post_id"])] += 1
    for index, ((src, dst, post_id), count) in enumerate(sorted(edge_counts.items())):
        result.interaction_edges.append({
            "edge_id": f"proxy-{index:06d}",
            "src_anon_id": src,
            "dst_anon_id": dst,
            "post_id": post_id,
            "edge_type": "author_commenter_proxy",
            "n_comments": count,
            "is_reply": False,
            "causal_claim": False,
            "reply_edges_observed": False,
            "data_origin": "empirical_proxy",
        })

    # 每日内容流（只用可靠观测量，缺失字段不参与求和）。
    days = sorted({
        d for d in (r["published_day"] for r in result.posts) if d
    } | {
        d for d in (r["published_day"] for r in result.comments) if d
    })
    for day in days:
        dp = [r for r in result.posts if r["published_day"] == day]
        dc = [r for r in result.comments if r["published_day"] == day]
        likes = [r["like_count"] for r in dp if r["like_count"] is not None]
        result.daily_activity.append({
            "day": day,
            "n_posts": len(dp),
            "n_collected_comments": len(dc),
            "posts_with_like_observed": len(likes),
            "like_count_observed_sum": sum(likes) if likes else None,
            "posts_with_comment_file": sum(1 for r in dp if r["comments_file_exists"]),
            "comments_with_timestamp": sum(
                1 for r in dc if r["published_at_precision"] in ("second", "day")
            ),
        })

    # 字段级缺失掩码总表。
    for name, rows, nullable in result.table_specs():
        for field_name, stats in coverage(rows, nullable).items():
            result.missing_masks.append({
                "table": name,
                "field": field_name,
                "n_rows": len(rows),
                **stats,
                "null_to_zero_forbidden": True,
            })
    for field_name in ("activity", "posting", "commenting"):
        result.missing_masks.append({
            "table": "users",
            "field": f"role_vector.{field_name}",
            "n_rows": len(result.users),
            "observed": len(result.users),
            "missing": 0,
            "observed_rate": 1.0,
            "missing_semantics": "empirically_calibrated from observable behavior only",
            "null_to_zero_forbidden": True,
        })
    for field_name in config["population"].get("unobservable_role_vector_fields", []):
        result.missing_masks.append({
            "table": "users",
            "field": f"role_vector.{field_name}",
            "n_rows": len(result.users),
            "observed": 0,
            "missing": len(result.users),
            "observed_rate": 0.0,
            "missing_semantics": "not_observed: requires annotation/projection; never inferred from short comments",
            "null_to_zero_forbidden": True,
        })

    result.meta = {
        "n_posts": len(result.posts),
        "n_comments": len(result.comments),
        "n_users": len(result.users),
        "n_user_day_windows": len(result.user_window_behavior),
        "n_proxy_edges": len(result.interaction_edges),
        "self_loop_edges_skipped": self_loops,
        "reply_edges_observed": any(
            row.get("parent_id") is not None for row in result.comments
        ),
        "posts_with_comment_file": sum(1 for r in result.posts if r["comments_file_exists"]),
        "distinct_days": len(days),
        "users_numeric_summary": {
            "n_posts": numeric_summary(r["n_posts"] for r in result.users),
            "n_comments": numeric_summary(r["n_comments"] for r in result.users),
            "active_days": numeric_summary(r["active_days"] for r in result.users),
        },
    }
    return result


def _stratum(n_posts: int, n_comments: int, active_days: int) -> str:
    if n_posts > 0 and n_comments > 0:
        return "poster_and_commenter"
    if n_posts > 0:
        return "poster_only"
    if n_comments > 0:
        return "commenter_only"
    return "no_dated_activity" if active_days == 0 else "observer_only"
