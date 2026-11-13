"""时间标准化与时序单调性工具。

时间戳允许三种形态：整数/浮点步序号、Unix 秒、ISO-8601 字符串。Foundation 不
猜测业务含义，只提供统一比较键与规范化输出，供 validation 层判断时序。
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime
from itertools import pairwise
from typing import Any

__all__ = [
    "UTC",
    "is_monotonic",
    "normalize_timestamp",
    "timestamp_order_key",
    "utc_now",
    "utc_now_iso",
]


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def normalize_timestamp(value: Any) -> Any:
    """把时间戳规范成可 JSON 序列化的稳定表示。

    * ``datetime`` / ``date`` -> ISO-8601 字符串（naive 视为 UTC）；
    * ISO 字符串 -> 解析后重新输出，消除 ``Z`` / ``+00:00`` 的写法差异；
    * 数字 -> 原样保留（步序号或 Unix 秒，由业务方声明）；
    * ``None`` -> ``None``（缺失不伪造）。
    """
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC).isoformat()
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        text = value.strip()
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError(f"非法 ISO-8601 时间戳：{value!r}") from exc
        return normalize_timestamp(parsed)
    raise TypeError(f"不支持的时间戳类型：{type(value).__name__}")


def timestamp_order_key(value: Any) -> float:
    """统一比较键；无法比较时抛 ValueError，绝不静默当作 0。"""
    normalized = normalize_timestamp(value)
    if normalized is None or isinstance(normalized, bool):
        raise ValueError("缺失或布尔型时间戳没有顺序含义")
    if isinstance(normalized, (int, float)):
        return float(normalized)
    parsed = datetime.fromisoformat(normalized)
    return parsed.timestamp()


def is_monotonic(values: Sequence[Any] | Iterable[Any], *, strict: bool = False) -> bool:
    """判断时间戳序列是否非递减（``strict`` 时要求严格递增）。"""
    keys: list[float] = []
    for value in values:
        try:
            keys.append(timestamp_order_key(value))
        except (TypeError, ValueError):
            return False
    if not keys:
        return True
    if strict:
        return all(b > a for a, b in pairwise(keys))
    return all(b >= a for a, b in pairwise(keys))
