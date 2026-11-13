"""安全持久化：原子写、分片、一实体一文件、checkpoint。"""
from .atomic import atomic_append_line, atomic_write_bytes, atomic_write_json, atomic_write_text
from .sharded import Checkpoint, EntityStore, ShardInfo, ShardWriter

__all__ = [
    "Checkpoint",
    "EntityStore",
    "ShardInfo",
    "ShardWriter",
    "atomic_append_line",
    "atomic_write_bytes",
    "atomic_write_json",
    "atomic_write_text",
]
