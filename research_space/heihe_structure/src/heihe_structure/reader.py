"""只读解析器：主帖 / 评论 / raw 响应 / 日志 / 采集状态 / 旧 schema 报告。

* 坏行不静默丢弃，登记到 ``parse_errors``；
* raw 响应中的 URL 含 session_id / nonce 等凭据，只抽取状态与结构元信息，
  不把 URL 写进任何输出文件；
* 评论 ``parent_id`` 全部保留为原始值（本快照为 null），不推断回复关系。
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

POST_FIELDS = (
    "post_id", "url", "published_at", "day", "author_id", "author_name", "title",
    "content", "images", "like_count", "favorite_count", "coin_count",
    "comment_count", "share_count", "author_archive", "commenter_archives",
    "comments_file", "comments_files", "comments_truncated", "html_sha256",
    "html_path", "captured_at",
)
COMMENT_FIELDS = (
    "comment_id", "post_id", "parent_id", "published_at", "user_id", "user_name",
    "text", "like_count", "html_sha256", "html_path",
)
POST_NULLABLE = (
    "favorite_count", "coin_count", "share_count", "html_sha256", "html_path",
    "author_name", "title", "content", "published_at",
)
COMMENT_NULLABLE = ("parent_id", "published_at", "user_name", "text", "like_count")


@dataclass
class SnapshotData:
    root: Path
    posts: list[dict[str, Any]] = field(default_factory=list)
    comments: list[dict[str, Any]] = field(default_factory=list)
    raw_responses: list[dict[str, Any]] = field(default_factory=list)
    log_event_counts: Counter = field(default_factory=Counter)
    log_files: list[str] = field(default_factory=list)
    state: dict[str, Any] = field(default_factory=dict)
    seen_by_kind: dict[str, set[str]] = field(default_factory=dict)
    existing_schema_report: dict[str, Any] = field(default_factory=dict)
    parse_errors: list[dict[str, Any]] = field(default_factory=list)
    post_files: list[str] = field(default_factory=list)
    comment_files: list[str] = field(default_factory=list)


def _load_json_file(path: Path, root: Path, errors: list[dict[str, Any]]) -> dict[str, Any] | None:
    rel = path.relative_to(root).as_posix()
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        errors.append({"file": rel, "error": f"{type(exc).__name__}: {exc}"})
        return None
    if not isinstance(data, dict):
        errors.append({"file": rel, "error": "顶层不是 JSON 对象"})
        return None
    return data


def _read_seen(root: Path, errors: list[dict[str, Any]]) -> dict[str, set[str]]:
    db = root / "topic-779045" / "state" / "seen.sqlite"
    if not db.is_file():
        return {}
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT kind, entity_id FROM seen").fetchall()
        finally:
            con.close()
    except sqlite3.Error as exc:
        errors.append({"file": db.name, "error": f"sqlite: {exc}"})
        return {}
    grouped: dict[str, set[str]] = {}
    for kind, entity_id in rows:
        grouped.setdefault(str(kind), set()).add(str(entity_id))
    return grouped


def read_snapshot(source_root: Path) -> SnapshotData:
    root = source_root.resolve()
    topic = root / "topic-779045"
    if not topic.is_dir():
        raise FileNotFoundError(f"快照根目录下找不到 topic-779045：{root}")
    data = SnapshotData(root=root)

    for path in sorted((topic / "posts").glob("*.json")):
        rel = path.relative_to(root).as_posix()
        post = _load_json_file(path, root, data.parse_errors)
        if post is None:
            continue
        post["_source_file"] = rel
        post["_file_stem"] = path.stem
        data.posts.append(post)
        data.post_files.append(path.stem)

    for path in sorted((topic / "comments").glob("*.jsonl")):
        rel = path.relative_to(root).as_posix()
        data.comment_files.append(path.stem)
        with path.open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    comment = json.loads(line)
                except json.JSONDecodeError as exc:
                    data.parse_errors.append(
                        {"file": rel, "line": line_no, "error": f"JSONDecodeError: {exc}"}
                    )
                    continue
                if not isinstance(comment, dict):
                    data.parse_errors.append({"file": rel, "line": line_no, "error": "行不是对象"})
                    continue
                comment["_source_file"] = rel
                comment["_source_line"] = line_no
                comment["_file_stem"] = path.stem
                data.comments.append(comment)

    for path in sorted((topic / "raw").glob("*.json")):
        rel = path.relative_to(root).as_posix()
        raw = _load_json_file(path, root, data.parse_errors)
        if raw is None:
            continue
        body = raw.get("body") if isinstance(raw.get("body"), dict) else {}
        data.raw_responses.append({
            "_source_file": rel,
            "status": body.get("status"),
            "body_keys": sorted(str(k) for k in body),
            "has_url_field": "url" in raw,
            "n_body_keys": len(body),
        })

    for path in sorted((topic / "logs").glob("*.log")):
        data.log_files.append(path.name)
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 5:
                    data.log_event_counts[parts[4]] += 1

    state_dir = topic / "state"
    checkpoint = _load_json_file(state_dir / "checkpoint.json", root, data.parse_errors) or {}
    captcha = _load_json_file(state_dir / "captcha_hits.json", root, data.parse_errors) or {}
    data.state = {
        "phase": checkpoint.get("phase"),
        "checkpoint_collected": len(checkpoint.get("collected", []) or []),
        "checkpoint_updated_at": checkpoint.get("updated_at"),
        "captcha_hits": captcha.get("hits"),
    }
    data.seen_by_kind = _read_seen(root, data.parse_errors)

    report_path = topic / "schema_report.json"
    if report_path.is_file():
        report = _load_json_file(report_path, root, data.parse_errors) or {}
        data.existing_schema_report = {
            "ok": report.get("ok"),
            "n_errors": len(report.get("errors", []) or []),
            "declared_counts": report.get("counts", {}),
            "error_samples": (report.get("errors", []) or [])[:5],
        }
    return data
