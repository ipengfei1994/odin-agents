"""CSV / Parquet 读写；Parquet 为可选能力，缺失依赖时给出明确错误。"""
from __future__ import annotations

import csv
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from ..utilities.errors import DataIOError, MissingDependencyError

__all__ = [
    "iter_csv_chunks",
    "read_csv",
    "read_parquet",
    "write_csv",
    "write_parquet",
]


def read_csv(path: str | Path, *, encoding: str = "utf-8") -> list[dict[str, str]]:
    file = Path(path)
    try:
        with file.open("r", encoding=encoding, newline="") as handle:
            return [dict(row) for row in csv.DictReader(handle)]
    except (OSError, csv.Error) as exc:
        raise DataIOError(f"读取 CSV 失败：{file}: {exc}") from exc


def write_csv(
    path: str | Path,
    rows: Sequence[Mapping[str, Any]],
    *,
    fieldnames: Sequence[str] | None = None,
    encoding: str = "utf-8",
) -> Path:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        keys: list[str] = []
        for row in rows:
            for key in row:
                if key not in keys:
                    keys.append(str(key))
        fieldnames = keys
    try:
        with file.open("w", encoding=encoding, newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(fieldnames), extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({str(k): _cell(v) for k, v in row.items()})
    except (OSError, csv.Error) as exc:
        raise DataIOError(f"写入 CSV 失败：{file}: {exc}") from exc
    return file


def _cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (dict, list, tuple)):
        from ..utilities.hashing import canonical_json
        return canonical_json(value)
    return value


def iter_csv_chunks(
    path: str | Path, size: int, *, encoding: str = "utf-8"
) -> Iterator[list[dict[str, str]]]:
    if size <= 0:
        raise ValueError("chunk size 必须为正")
    file = Path(path)
    try:
        handle = file.open("r", encoding=encoding, newline="")
    except OSError as exc:
        raise DataIOError(f"读取 CSV 失败：{file}: {exc}") from exc
    with handle:
        reader = csv.DictReader(handle)
        chunk: list[dict[str, str]] = []
        for row in reader:
            chunk.append(dict(row))
            if len(chunk) == size:
                yield chunk
                chunk = []
        if chunk:
            yield chunk


def _pyarrow_table():
    try:
        import pyarrow as pa  # type: ignore[import-not-found]
        import pyarrow.parquet as pq  # type: ignore[import-not-found]
    except ImportError as exc:
        raise MissingDependencyError(
            "Parquet 支持需要 pyarrow：pip install 'odin-foundation[parquet]'"
        ) from exc
    return pa, pq


def read_parquet(path: str | Path, *, columns: Sequence[str] | None = None) -> list[dict[str, Any]]:
    _, pq = _pyarrow_table()
    file = Path(path)
    try:
        table = pq.read_table(file, columns=list(columns) if columns else None)
        return table.to_pylist()
    except Exception as exc:
        raise DataIOError(f"读取 Parquet 失败：{file}: {exc}") from exc


def write_parquet(path: str | Path, rows: Iterable[Mapping[str, Any]]) -> Path:
    pa, pq = _pyarrow_table()
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    try:
        table = pa.Table.from_pylist([dict(row) for row in rows])
        pq.write_table(table, file)
    except Exception as exc:
        raise DataIOError(f"写入 Parquet 失败：{file}: {exc}") from exc
    return file
