"""M06：曝光日志、统计摘要与 Feed 对齐校验。"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .exposure_executor import ExposureRecord
from .feed_builder import FeedView


class ExposureLog(BaseModel):
    """跨轮次的实际曝光记录。"""

    model_config = ConfigDict(extra="forbid")

    records: list[ExposureRecord] = Field(default_factory=list)

    def add(self, records: Iterable[ExposureRecord]) -> None:
        self.records.extend(record.model_copy(deep=True) for record in records)

    def by_round(self, round: int) -> list[ExposureRecord]:
        return [record for record in self.records if record.round == round]

    def by_viewer(self, viewer_id: str) -> list[ExposureRecord]:
        return [record for record in self.records if record.viewer_id == viewer_id]

    def summary(self, round: int | None = None) -> dict[str, object]:
        rows = self.records if round is None else self.by_round(round)
        source_counts: dict[str, int] = {}
        for record in rows:
            key = record.source_type.value
            source_counts[key] = source_counts.get(key, 0) + 1
        return {
            "round": round,
            "exposure_count": len(rows),
            "unique_viewers": len({record.viewer_id for record in rows}),
            "unique_contents": len({record.content_id for record in rows}),
            "source_counts": dict(sorted(source_counts.items())),
        }

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "ExposureLog":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


class AlignmentReport(BaseModel):
    """Feed 与曝光记录的逐条对齐结果。"""

    model_config = ConfigDict(extra="forbid")

    expected_count: int
    actual_count: int
    missing: list[str] = Field(default_factory=list)
    unexpected: list[str] = Field(default_factory=list)
    mismatches: list[str] = Field(default_factory=list)
    is_consistent: bool = False


def _key(viewer_id: str, content_id: str, round: int) -> str:
    return f"{viewer_id}:{content_id}@r{round}"


def verify_feed_exposure_alignment(
    feeds: Iterable[FeedView],
    records: Iterable[ExposureRecord],
    *,
    round: int | None = None,
) -> AlignmentReport:
    """验证曝光与 Feed 内容逐条对应：无遗漏、无多余、顺序与来源一致。"""
    expected: dict[tuple[str, str, int], tuple[int, str, str, str]] = {}
    for feed in feeds:
        if round is not None and feed.round != round:
            continue
        for rank, item in enumerate(feed.items, start=1):
            expected[(feed.viewer_id, item.content_id, feed.round)] = (
                rank,
                item.source_type.value,
                feed.ranking_policy_version,
                item.intervention_id or "",
            )

    actual: dict[tuple[str, str, int], ExposureRecord] = {}
    mismatches: list[str] = []
    for record in records:
        if round is not None and record.round != round:
            continue
        key = (record.viewer_id, record.content_id, record.round)
        if key in actual:
            mismatches.append(f"重复曝光: {_key(*key)}")
            continue
        actual[key] = record

    missing: list[str] = []
    for key, (rank, source, policy_version, intervention_id) in expected.items():
        record = actual.get(key)
        if record is None:
            missing.append(_key(*key))
            continue
        label = _key(*key)
        if record.rank_in_feed != rank:
            mismatches.append(f"顺序不一致: {label} 期望 {rank}，实际 {record.rank_in_feed}")
        if record.source_type.value != source:
            mismatches.append(f"来源不一致: {label} 期望 {source}，实际 {record.source_type.value}")
        if record.ranking_policy_version != policy_version:
            mismatches.append(f"排序版本不一致: {label}")
        if (record.intervention_id or "") != intervention_id:
            mismatches.append(f"干预引用不一致: {label}")

    unexpected = [
        _key(*key) for key in actual if key not in expected
    ]

    return AlignmentReport(
        expected_count=len(expected),
        actual_count=len(actual),
        missing=sorted(missing),
        unexpected=sorted(unexpected),
        mismatches=mismatches,
        is_consistent=not missing
        and not unexpected
        and not mismatches
        and len(expected) == len(actual),
    )


def collect_exposures(
    feeds: Mapping[str, FeedView],
    **kwargs,
) -> list[ExposureRecord]:
    """按 viewer_id 排序汇总多个 Feed 的曝光记录。"""
    from .exposure_executor import create_exposures

    records: list[ExposureRecord] = []
    for viewer_id in sorted(feeds):
        records.extend(create_exposures(feeds[viewer_id], **kwargs))
    return records


__all__ = [
    "ExposureLog",
    "AlignmentReport",
    "verify_feed_exposure_alignment",
    "collect_exposures",
]
