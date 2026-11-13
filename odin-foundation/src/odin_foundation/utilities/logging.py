"""结构化日志辅助：只约束字段形状，不接管应用的日志配置。"""
from __future__ import annotations

import logging
from typing import Any

from .hashing import canonical_json
from .time import utc_now_iso

__all__ = ["get_logger", "log_event", "structured_event"]


def get_logger(name: str = "odin_foundation") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    return logger


def structured_event(event: str, **fields: Any) -> dict[str, Any]:
    """生成一条结构化事件（可写 JSONL，也可直接交给日志系统）。"""
    payload = {"timestamp": utc_now_iso(), "event": event}
    payload.update(fields)
    return payload


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    **fields: Any,
) -> dict[str, Any]:
    record = structured_event(event, **fields)
    logger.log(level, canonical_json(record), extra={"odin_event": record})
    return record
