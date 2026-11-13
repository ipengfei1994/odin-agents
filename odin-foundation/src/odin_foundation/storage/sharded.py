"""分片写入、一实体一文件与 checkpoint / 断点恢复。"""
from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

from ..schemas.base import encode_value
from ..utilities.errors import StorageError
from ..utilities.hashing import canonical_json, sha256_file
from ..utilities.paths import ensure_dir, entity_path
from ..utilities.time import utc_now_iso
from .atomic import atomic_append_line, atomic_write_json

__all__ = ["Checkpoint", "EntityStore", "ShardInfo", "ShardWriter"]


@dataclass(frozen=True)
class ShardInfo:
    file: str
    count: int
    sha256: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"file": self.file, "count": self.count, "sha256": self.sha256}


class ShardWriter:
    """按条数滚动的 JSONL 分片写入器；每行独立、可断点续接。"""

    def __init__(
        self,
        directory: str | Path,
        prefix: str,
        *,
        shard_size: int = 1000,
        suffix: str = ".jsonl",
    ) -> None:
        if shard_size <= 0:
            raise ValueError("shard_size 必须为正")
        self.directory = ensure_dir(directory)
        self.prefix = prefix
        self.shard_size = shard_size
        self.suffix = suffix
        self._index = 0
        self._count = 0
        self._total = 0
        self._current: Path | None = None
        self._closed_shards: list[ShardInfo] = []

    @property
    def current_path(self) -> Path:
        if self._current is None:
            self._current = self.directory / f"{self.prefix}-{self._index:05d}{self.suffix}"
        return self._current

    def write(self, record: Any) -> Path:
        if self._count >= self.shard_size:
            self._rollover()
        path = self.current_path
        atomic_append_line(path, canonical_json(encode_value(record)))
        self._count += 1
        self._total += 1
        return path

    def _rollover(self) -> None:
        if self._current is not None and self._count:
            self._closed_shards.append(ShardInfo(
                file=self._current.name,
                count=self._count,
                sha256=sha256_file(self._current),
            ))
        self._index += 1
        self._count = 0
        self._current = None

    def flush(self) -> None:
        """JSONL 每条都已 fsync；保留此方法以兼容常见写入器接口。"""

    def close(self) -> dict[str, Any]:
        self._rollover()
        return self.manifest()

    def manifest(self) -> dict[str, Any]:
        shards = list(self._closed_shards)
        if self._count and self._current is not None:
            shards.append(ShardInfo(
                file=self._current.name,
                count=self._count,
                sha256=sha256_file(self._current),
            ))
        return {
            "format": "odin_foundation.shards.v1",
            "prefix": self.prefix,
            "shard_size": self.shard_size,
            "total": self._total,
            "shards": [item.to_dict() for item in shards],
        }

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class EntityStore:
    """一实体一文件：``<root>/<kind>/<id>.json``，ID 经安全校验防穿越。"""

    def __init__(self, root: str | Path) -> None:
        self.root = ensure_dir(root)

    def put(self, kind: str, entity_id: str, record: Any) -> Path:
        path = entity_path(self.root, kind, entity_id)
        atomic_write_json(path, encode_value(record))
        return path

    def get(self, kind: str, entity_id: str) -> dict[str, Any]:
        path = entity_path(self.root, kind, entity_id)
        if not path.is_file():
            raise StorageError(f"实体文件不存在：{path}")
        return dict(json.loads(path.read_text(encoding="utf-8")))

    def iter_ids(self, kind: str) -> Iterator[str]:
        directory = self.root / kind
        if not directory.is_dir():
            return
        for path in sorted(directory.glob("*.json")):
            yield path.stem

    def manifest(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for directory in sorted(self.root.iterdir()):
            if not directory.is_dir():
                continue
            files = sorted(directory.glob("*.json"))
            out[directory.name] = {
                "count": len(files),
                "files": [
                    {"id": path.stem, "sha256": sha256_file(path)} for path in files
                ],
            }
        return {"format": "odin_foundation.entity_store.v1", "kinds": out}

    def write_manifest(self, name: str = "manifest.json") -> Path:
        return atomic_write_json(self.root / name, self.manifest())


@dataclass
class Checkpoint:
    """轻量断点：每个命名状态一个原子写 JSON；索引记录创建顺序。"""

    directory: Path
    _names: list[str] = field(default_factory=list)

    def __init__(self, directory: str | Path) -> None:
        self.directory = ensure_dir(directory)
        self._names = self._read_index()

    def _index_path(self) -> Path:
        return self.directory / "_index.json"

    def _read_index(self) -> list[str]:
        path = self._index_path()
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return list(data.get("names", []))

    def _write_index(self) -> None:
        atomic_write_json(self._index_path(), {
            "format": "odin_foundation.checkpoint_index.v1",
            "names": self._names,
            "updated_at": utc_now_iso(),
        })

    def save(self, name: str, state: Mapping[str, Any], *, meta: Mapping[str, Any] | None = None) -> Path:
        if not name or "/" in name or "\\" in name:
            raise StorageError(f"非法 checkpoint 名称：{name!r}")
        path = self.directory / f"{name}.json"
        atomic_write_json(path, {
            "format": "odin_foundation.checkpoint.v1",
            "name": name,
            "state": encode_value(dict(state)),
            "meta": encode_value(dict(meta or {})),
            "created_at": utc_now_iso(),
        })
        if name not in self._names:
            self._names.append(name)
            self._write_index()
        return path

    def load(self, name: str) -> dict[str, Any]:
        path = self.directory / f"{name}.json"
        if not path.is_file():
            raise StorageError(f"checkpoint 不存在：{name}")
        return dict(json.loads(path.read_text(encoding="utf-8")))

    def latest(self) -> str | None:
        return self._names[-1] if self._names else None

    def restore_latest(self) -> dict[str, Any] | None:
        name = self.latest()
        return self.load(name) if name else None

    def names(self) -> tuple[str, ...]:
        return tuple(self._names)
