"""数据契约基类：版本号、规范化序列化、字段解码器。

约定
----
* 所有顶层对象继承 :class:`VersionedRecord`，必须携带 ``schema_version``；
  主版本不同一律拒绝读取（需显式迁移），小版本差异允许读取并保留未知语义。
* 值对象（Provenance、MissingValue 等）继承 :class:`ValueObject`，不带版本号。
* ``from_dict`` 对未知字段**报错而非丢弃**，避免升级时悄悄丢数据；扩展信息请放进
  各记录自带的 ``attributes`` / ``metadata`` 字典。
* 值为 ``None`` 表示「缺失」，任何层都不得把缺失值补成 0。
"""
from __future__ import annotations

import dataclasses
from collections.abc import Callable, Mapping
from dataclasses import MISSING, dataclass, fields
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Any, ClassVar, Self, TypeVar

from ..utilities.errors import SchemaError, SchemaVersionError

__all__ = [
    "SCHEMA_MAJOR",
    "SCHEMA_VERSION",
    "Serializable",
    "ValueObject",
    "VersionedRecord",
    "as_float_tuple",
    "as_record",
    "as_record_list",
    "as_string_tuple",
    "decode_record",
    "decode_records",
    "encode_value",
]

SCHEMA_VERSION = "1.0.0"
SCHEMA_MAJOR = SCHEMA_VERSION.split(".", 1)[0]

T = TypeVar("T", bound="Serializable")


def encode_value(value: Any) -> Any:
    """把任意受支持的值编码成 JSON 友好结构。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, Serializable):
        return value.to_dict()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, Mapping):
        return {str(k): encode_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = sorted(value, key=str) if isinstance(value, (set, frozenset)) else value
        return [encode_value(v) for v in items]
    if hasattr(value, "tolist") and callable(value.tolist):
        return encode_value(value.tolist())
    if hasattr(value, "item") and callable(value.item):
        try:
            return encode_value(value.item())
        except (ValueError, TypeError):
            pass
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: encode_value(getattr(value, f.name)) for f in fields(value)}
    raise SchemaError(f"无法序列化字段值：{type(value).__name__}")


def _check_schema_version(data: Mapping[str, Any], cls: type) -> None:
    raw = data.get("schema_version")
    if raw is None or str(raw) == "":
        raise SchemaError(f"{cls.__name__} 缺少 schema_version")
    version = str(raw)
    if version.split(".", 1)[0] != SCHEMA_MAJOR:
        raise SchemaVersionError(
            f"{cls.__name__} 的 schema_version={version!r} 与当前主版本 "
            f"{SCHEMA_MAJOR}.x 不兼容；请提供迁移脚本后再读取"
        )


class Serializable:
    """通用序列化 mixin。子类必须是 ``@dataclass``。"""

    FIELD_DECODERS: ClassVar[dict[str, Callable[[Any], Any]]] = {}
    VERSIONED: ClassVar[bool] = False

    def to_dict(self) -> dict[str, Any]:
        if not dataclasses.is_dataclass(self):
            raise SchemaError(f"{type(self).__name__} 必须是 dataclass 才能序列化")
        return {f.name: encode_value(getattr(self, f.name)) for f in fields(self)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        if not isinstance(data, Mapping):
            raise SchemaError(f"{cls.__name__}.from_dict 需要映射，实际：{type(data).__name__}")
        if cls.VERSIONED:
            _check_schema_version(data, cls)

        known = {f.name for f in fields(cls)}
        unknown = sorted(str(k) for k in data if str(k) not in known)
        if unknown:
            raise SchemaError(
                f"{cls.__name__} 含未知字段 {unknown}；"
                "请把扩展信息放入 attributes/metadata，或提升 schema 版本"
            )

        values: dict[str, Any] = {}
        for item in fields(cls):
            if item.name not in data:
                if item.default is MISSING and item.default_factory is MISSING:
                    raise SchemaError(f"{cls.__name__} 缺少必填字段：{item.name}")
                continue
            decoder = cls.FIELD_DECODERS.get(item.name)
            values[item.name] = decoder(data[item.name]) if decoder else data[item.name]
        return cls(**values)  # type: ignore[call-arg,return-value]


@dataclass(kw_only=True)
class VersionedRecord(Serializable):
    """带 ``schema_version`` 的顶层记录基类。

    ``kw_only=True`` 让继承的带默认值字段排到签名末尾，子类仍可声明必填字段。
    """

    VERSIONED: ClassVar[bool] = True
    schema_version: str = SCHEMA_VERSION


class ValueObject(Serializable):
    """无版本号的值对象基类；子类需自行加 ``@dataclass`` 装饰器。"""

    VERSIONED: ClassVar[bool] = False


def decode_record(record_cls: type[T], value: Any, *, allow_none: bool = False) -> T | None:
    if value is None and allow_none:
        return None
    if isinstance(value, record_cls):
        return value
    if isinstance(value, Mapping):
        return record_cls.from_dict(value)
    raise SchemaError(
        f"{record_cls.__name__} 需要对象/映射，实际：{type(value).__name__}"
    )


def decode_records(record_cls: type[T], value: Any) -> tuple[T, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise SchemaError(f"{record_cls.__name__} 集合需要列表，实际：{type(value).__name__}")
    return tuple(
        item for item in (decode_record(record_cls, entry) for entry in value) if item is not None
    )


def as_record(record_cls: type[Serializable]) -> Callable[[Any], Any]:
    """字段解码器工厂：单个嵌套记录（可为 ``None``）。"""
    return lambda value: decode_record(record_cls, value, allow_none=True)


def as_record_list(record_cls: type[Serializable]) -> Callable[[Any], tuple[Any, ...]]:
    """字段解码器工厂：嵌套记录列表，统一解码为 tuple。"""
    return lambda value: decode_records(record_cls, value)


def as_string_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    return tuple(str(item) for item in value)


def as_float_tuple(value: Any) -> tuple[float | None, ...]:
    """向量解码：``None`` 保留为缺失，绝不转成 0.0。"""
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise SchemaError(f"向量需要列表，实际：{type(value).__name__}")
    out: list[float | None] = []
    for item in value:
        if item is None:
            out.append(None)
        elif isinstance(item, bool) or not isinstance(item, (int, float)):
            raise SchemaError(f"向量分量必须是数值或 None，实际：{item!r}")
        else:
            out.append(float(item))
    return tuple(out)
