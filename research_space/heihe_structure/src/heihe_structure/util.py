"""通用工具：落盘、缺失掩码、分位数、匿名化与时间精度。

关键约定：
* JSON/JSONL 是权威格式，缺失一律写 ``null``；
* CSV 只是便于阅读的投影，``None`` 会变成空串，因此每个可空字段额外写
  ``<field>_observed`` 布尔列，避免空串被下游误读成 0 或「已观测」；
* 不把缺失值填成 0，不把真实用户标识写入输出目录。
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from .foundation import canonical_json, content_hash, sha256_file, write_csv, write_json, write_jsonl

DAY_MARKER_DEFAULT = "00:00:00"


def is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def json_dump(path: str | Path, obj: Any) -> Path:
    return write_json(Path(path), obj)


def jsonl_dump(path: str | Path, rows: Iterable[Mapping[str, Any]]) -> Path:
    # atomic=True：整文件一次替换，避免逐行 fsync 造成的巨大开销。
    return write_jsonl(Path(path), rows, atomic=True)


def write_table(
    tables_dir: str | Path,
    name: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    nullable_fields: Sequence[str] = (),
    csv: bool = True,
) -> dict[str, Any]:
    """写 ``<name>.jsonl`` （权威）与 ``<name>.csv`` （带 observed 掩码列）。"""
    root = Path(tables_dir)
    root.mkdir(parents=True, exist_ok=True)
    jsonl_path = root / f"{name}.jsonl"
    jsonl_dump(jsonl_path, rows)
    result: dict[str, Any] = {
        "name": name,
        "n_rows": len(rows),
        "jsonl": jsonl_path.name,
        "nullable_fields": list(nullable_fields),
    }
    if csv:
        csv_rows = []
        for row in rows:
            projected = dict(row)
            for field in nullable_fields:
                projected[f"{field}_observed"] = row.get(field) is not None
            csv_rows.append(projected)
        csv_path = root / f"{name}.csv"
        write_csv(csv_path, csv_rows)
        result["csv"] = csv_path.name
    return result


def coverage(rows: Sequence[Mapping[str, Any]], fields: Sequence[str]) -> dict[str, Any]:
    """字段级覆盖率：observed / missing / observed_mask 语义。"""
    total = len(rows)
    out: dict[str, Any] = {}
    for field in fields:
        observed = sum(1 for row in rows if row.get(field) is not None)
        out[field] = {
            "observed": observed,
            "missing": total - observed,
            "observed_rate": round(observed / total, 6) if total else None,
            "missing_semantics": "null + observed_mask=false; never zero-filled",
        }
    return out


def redact_local(value: Any) -> Any:
    """去掉输出里的绝对路径和 URL，避免本机位置或会话链接落盘。"""
    import re

    if isinstance(value, str):
        value = re.sub(r"https?://\S+", "[url]", value, flags=re.IGNORECASE)
        value = re.sub(r"[A-Za-z]:\\[^\s\"']+", "[local-path]", value)
        value = re.sub(r"/Users/[^\s\"']+", "[local-path]", value)
        value = re.sub(r"/home/[^\s\"']+", "[local-path]", value)
        return value
    if isinstance(value, dict):
        return {str(key): redact_local(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_local(item) for item in value]
    if isinstance(value, tuple):
        return [redact_local(item) for item in value]
    return value


def pseudonymize_relpath(rel: str, *, salt: str) -> str:
    """文件名里的纯数字实体号换成伪名，目录名保持不变。"""
    parts: list[str] = []
    for part in rel.split("/"):
        stem, dot, ext = part.partition(".")
        if stem.isdigit():
            token = anonymize_id(f"file:{stem}", salt=salt, prefix="f")
            part = f"{token}.{ext}" if dot else token
        parts.append(part)
    return "/".join(parts)


def anonymize_id(raw_id: Any, *, salt: str, prefix: str = "u") -> str:
    """稳定单向伪名。盐由研究配置给出，输出目录不保存原始 ID。"""
    payload = f"{salt}:{raw_id}".encode("utf-8")
    return f"{prefix}-{hashlib.sha256(payload).hexdigest()[:16]}"


def time_precision(value: Any, *, day_marker: str = DAY_MARKER_DEFAULT) -> str:
    """区分「秒级时间」「只有日期」「完全缺失」，不把 00:00:00 当成真实时刻。"""
    if is_missing(value):
        return "missing"
    text = str(value)
    if len(text) >= 19 and text[11:19] == day_marker:
        return "day"
    if len(text) >= 19:
        return "second"
    return "date_or_unknown"


def day_of(value: Any) -> str | None:
    if is_missing(value):
        return None
    text = str(value)
    return text[:10] if len(text) >= 10 else None


def quantile(sorted_values: Sequence[float], p: float) -> float | None:
    """线性插值分位数；空输入返回 None，不返回 0。"""
    if not sorted_values:
        return None
    if not 0.0 <= p <= 1.0:
        raise ValueError("分位数 p 必须在 [0, 1]")
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    pos = p * (len(sorted_values) - 1)
    low = int(math.floor(pos))
    high = min(low + 1, len(sorted_values) - 1)
    weight = pos - low
    return float(sorted_values[low] * (1 - weight) + sorted_values[high] * weight)


def numeric_summary(values: Iterable[float | None]) -> dict[str, Any]:
    clean = sorted(float(v) for v in values if v is not None and not isinstance(v, bool))
    if not clean:
        return {"n_observed": 0, "note": "no observed values; no zero-fill"}
    mean = sum(clean) / len(clean)
    var = sum((x - mean) ** 2 for x in clean) / len(clean)
    return {
        "n_observed": len(clean),
        "min": clean[0],
        "max": clean[-1],
        "mean": round(mean, 6),
        "std": round(math.sqrt(var), 6),
        "q05": quantile(clean, 0.05),
        "q25": quantile(clean, 0.25),
        "q50": quantile(clean, 0.50),
        "q75": quantile(clean, 0.75),
        "q95": quantile(clean, 0.95),
    }


def empirical_cdf_scale(value: float, pool: Sequence[float]) -> float:
    """把观测量按经验分布映射到 [0,1]，仅用于可观测行为维度。"""
    if not pool:
        return 0.0
    ordered = sorted(pool)
    below = sum(1 for x in ordered if x <= value)
    return round(below / len(ordered), 6)


def stable_fingerprint(obj: Any) -> str:
    return content_hash(obj, length=32)


def file_digest(path: str | Path) -> str:
    return sha256_file(Path(path))


def canonical_line(obj: Any) -> str:
    return canonical_json(obj)
