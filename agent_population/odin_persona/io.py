"""Dataset ingestion IO: JSON / JSONL / CSV / Parquet.

Standard library first; pyarrow is imported lazily and only for Parquet so the
rest of the pipeline runs without it. No pandas/polars dependency is required.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Iterator

SUPPORTED_FORMATS = ("json", "jsonl", "csv", "parquet")


def detect_format(path: str | Path) -> str:
    suffix = Path(path).suffix.lower().lstrip(".")
    mapping = {"jsonl": "jsonl", "ndjson": "jsonl", "json": "json", "csv": "csv",
               "tsv": "csv", "parquet": "parquet", "pq": "parquet"}
    if suffix not in mapping:
        raise ValueError(f"Unsupported file extension '.{suffix}' for {path}; supported: {SUPPORTED_FORMATS}")
    return mapping[suffix]


def read_records(path: str | Path, fmt: str | None = None, encoding: str = "utf-8") -> Iterator[dict[str, Any]]:
    """Yield one dict per source record. Parquet columns become dict keys."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")
    fmt = fmt or detect_format(path)

    if fmt == "jsonl":
        with path.open("r", encoding=encoding) as fh:
            for lineno, line in enumerate(fh, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{lineno} invalid JSON: {exc}") from exc
                if not isinstance(obj, dict):
                    raise ValueError(f"{path}:{lineno} expected an object, got {type(obj).__name__}")
                yield obj

    elif fmt == "json":
        with path.open("r", encoding=encoding) as fh:
            obj = json.load(fh)
        if isinstance(obj, list):
            for item in obj:
                if not isinstance(item, dict):
                    raise ValueError(f"{path}: list elements must be objects")
                yield item
        elif isinstance(obj, dict):
            yield obj
        else:
            raise ValueError(f"{path}: top-level JSON must be an object or array of objects")

    elif fmt == "csv":
        delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
        with path.open("r", encoding=encoding, newline="") as fh:
            yield from (dict(row) for row in csv.DictReader(fh, delimiter=delimiter))

    elif fmt == "parquet":
        try:
            import pyarrow.parquet as pq  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Parquet support requires pyarrow: uv pip install pyarrow") from exc
        table = pq.read_table(path)
        yield from (row for row in table.to_pylist())

    else:
        raise ValueError(f"Unsupported format '{fmt}'; supported: {SUPPORTED_FORMATS}")


def write_jsonl(path: str | Path, records: Iterable[dict[str, Any]], encoding: str = "utf-8") -> int:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding=encoding, newline="\n") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False, separators=(",", ":"), sort_keys=False))
            fh.write("\n")
            count += 1
    return count


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_personas(path: str | Path) -> Iterator[dict[str, Any]]:
    """Read exported Persona JSONL (convenience wrapper)."""
    yield from read_records(path, fmt="jsonl")


__all__ = ["SUPPORTED_FORMATS", "detect_format", "read_records", "write_jsonl",
           "sha256_file", "sha256_text", "read_personas"]
