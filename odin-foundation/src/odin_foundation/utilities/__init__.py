"""通用工程工具：错误、哈希、时间、日志、配置、路径。"""
from .config import load_config, merge_config, normalize_config, require_keys
from .errors import (
    ConfigError,
    DataIOError,
    FoundationError,
    MissingDependencyError,
    SchemaError,
    SchemaVersionError,
    StorageError,
    ValidationError,
)
from .hashing import (
    canonical_bytes,
    canonical_json,
    composite_id,
    content_hash,
    sha256_bytes,
    sha256_file,
    sha256_text,
)
from .logging import get_logger, log_event, structured_event
from .paths import ensure_dir, entity_path, safe_join, validate_id
from .time import (
    UTC,
    is_monotonic,
    normalize_timestamp,
    timestamp_order_key,
    utc_now,
    utc_now_iso,
)

__all__ = [
    "UTC",
    "ConfigError",
    "DataIOError",
    "FoundationError",
    "MissingDependencyError",
    "SchemaError",
    "SchemaVersionError",
    "StorageError",
    "ValidationError",
    "canonical_bytes",
    "canonical_json",
    "composite_id",
    "content_hash",
    "ensure_dir",
    "entity_path",
    "get_logger",
    "is_monotonic",
    "load_config",
    "log_event",
    "merge_config",
    "normalize_config",
    "normalize_timestamp",
    "require_keys",
    "safe_join",
    "sha256_bytes",
    "sha256_file",
    "sha256_text",
    "structured_event",
    "timestamp_order_key",
    "utc_now",
    "utc_now_iso",
    "validate_id",
]
