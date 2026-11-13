"""Foundation 统一异常类型。

所有异常都继承 :class:`FoundationError`，调用方可以用一个 except 捕获底座错误，
也可以按子类区分「契约不兼容」「数据不合法」「I/O 失败」等不同处置方式。
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

__all__ = [
    "ConfigError",
    "DataIOError",
    "FoundationError",
    "MissingDependencyError",
    "SchemaError",
    "SchemaVersionError",
    "StorageError",
    "ValidationError",
]


class FoundationError(Exception):
    """Foundation 所有异常的基类。"""


class SchemaError(FoundationError):
    """数据契约结构错误：字段缺失、类型不符、无法序列化等。"""


class SchemaVersionError(SchemaError):
    """Schema 主版本不兼容，需要显式迁移。"""


class ValidationError(FoundationError):
    """数据校验失败，附带结构化的问题列表。"""

    def __init__(self, message: str, *, issues: Sequence[Any] = ()) -> None:
        super().__init__(message)
        self.issues = list(issues)

    def to_dict(self) -> dict[str, Any]:
        out: list[Any] = []
        for issue in self.issues:
            out.append(issue.to_dict() if hasattr(issue, "to_dict") else issue)
        return {"message": str(self), "issues": out}


class DataIOError(FoundationError):
    """读写失败或格式不受支持。"""


class StorageError(DataIOError):
    """原子写、分片、checkpoint 相关失败。"""


class ConfigError(FoundationError):
    """配置规范化或合并失败。"""


class MissingDependencyError(FoundationError):
    """可选依赖未安装；错误信息中会给出安装命令。"""
