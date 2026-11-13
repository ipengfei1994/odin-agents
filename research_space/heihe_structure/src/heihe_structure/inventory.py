"""来源快照清单：逐文件哈希、快照指纹与自带校验文件的可验证性说明。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .foundation import sha256_file
from .util import json_dump, pseudonymize_relpath, write_table


@dataclass
class Inventory:
    root: Path
    rows: list[dict[str, Any]]
    snapshot_hash: str
    snapshot_time: str | None
    copy_manifest: str | None
    sha256sums: list[dict[str, str]]
    checksum_note: str


def _read_text_optional(path: Path) -> str | None:
    return path.read_text(encoding="utf-8").strip() if path.is_file() else None


def build_inventory(source_root: Path) -> Inventory:
    """扫描快照目录，输出稳定排序的 file/path/size/sha256 清单。"""
    root = source_root.resolve()
    rows: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        rows.append({
            "path": rel,
            "size_bytes": path.stat().st_size,
            "sha256": sha256_file(path),
        })
    digest_lines = "".join(f"{row['path']}:{row['sha256']}\n" for row in rows)
    import hashlib

    snapshot_hash = hashlib.sha256(digest_lines.encode("utf-8")).hexdigest()

    sums: list[dict[str, str]] = []
    sums_file = root / "SHA256SUMS.txt"
    if sums_file.is_file():
        for line in sums_file.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2:
                sums.append({"sha256": parts[0], "archive": parts[-1]})
    note = (
        "SHA256SUMS.txt 记录的是分卷压缩包哈希；解压目录中没有对应 .zip，"
        "因此无法从当前文件树复核压缩包哈希。本管线改为对每个解包文件计算 sha256 并给出快照指纹。"
        if sums else "快照未提供 SHA256SUMS.txt"
    )
    return Inventory(
        root=root,
        rows=rows,
        snapshot_hash=snapshot_hash,
        snapshot_time=_read_text_optional(root / "SNAPSHOT_TIME.txt"),
        copy_manifest=_read_text_optional(root / "COPY_MANIFEST.txt"),
        sha256sums=sums,
        checksum_note=note,
    )


def write_inventory(inventory: Inventory, tables_dir: Path, *, salt: str) -> dict[str, Any]:
    exported = [
        {**row, "path": pseudonymize_relpath(str(row["path"]), salt=salt)}
        for row in inventory.rows
    ]
    table = write_table(
        tables_dir,
        "source_inventory",
        exported,
        nullable_fields=(),
    )
    meta = {
        "root": "local-snapshot",
        "n_files": len(inventory.rows),
        "snapshot_sha256": inventory.snapshot_hash,
        "snapshot_time": inventory.snapshot_time,
        "copy_manifest_present": inventory.copy_manifest is not None,
        "declared_archive_checksums": inventory.sha256sums,
        "checksum_note": inventory.checksum_note,
        "exported_paths": "numeric filenames replaced with salted pseudonyms",
        "inventory_table": table,
    }
    json_dump(tables_dir.parent / "source_inventory.json", meta)
    return meta
