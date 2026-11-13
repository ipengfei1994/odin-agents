"""通用 I/O：JSON/JSONL/CSV/Parquet 与 Bundle 编解码。"""
from .codecs import (
    ID_FIELDS,
    RECORD_CLASSES,
    bundle_to_jsonl,
    decode_record,
    read_bundle,
    read_bundle_jsonl,
    write_bundle,
    write_bundle_jsonl,
)
from .jsonio import (
    iter_chunks,
    iter_jsonl,
    read_json,
    read_jsonl,
    write_json,
    write_jsonl,
)
from .tabular import (
    iter_csv_chunks,
    read_csv,
    read_parquet,
    write_csv,
    write_parquet,
)

__all__ = [
    "ID_FIELDS",
    "RECORD_CLASSES",
    "bundle_to_jsonl",
    "decode_record",
    "iter_chunks",
    "iter_csv_chunks",
    "iter_jsonl",
    "read_bundle",
    "read_bundle_jsonl",
    "read_csv",
    "read_json",
    "read_jsonl",
    "read_parquet",
    "write_bundle",
    "write_bundle_jsonl",
    "write_csv",
    "write_json",
    "write_jsonl",
    "write_parquet",
]
