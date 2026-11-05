# -*- coding: utf-8 -*-
"""分析层的通用表格工具：索引、分组、配对数取、Markdown 渲染。

刻意保持"薄"：所有口径判断都在 `stats.py` 与各 `exp_*.py` 里显式写出，
这里不藏任何统计假设。
"""
from __future__ import annotations

import math
from collections import defaultdict

import numpy as np

__all__ = ["load_rows", "index", "where", "uniq", "group_by", "pairs", "as_float",
           "rate_with_ci", "to_md", "nan_to_none", "fmt"]

def load_rows(path) -> list[dict]:
    """读逐次运行 CSV 并做类型还原（空字符串 → None，True/False → bool）。"""
    import csv
    from pathlib import Path

    p = Path(path)
    if not p.is_file():
        return []
    out = []
    with open(p, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rec = {}
            for k, v in r.items():
                if v == "":
                    rec[k] = None
                elif v in ("True", "False"):
                    rec[k] = (v == "True")
                else:
                    try:
                        rec[k] = float(v)
                    except ValueError:
                        rec[k] = v
            out.append(rec)
    return out


def index(rows: list[dict]) -> dict[str, dict[int, dict]]:
    """{cell_id: {seed: row}}。重复键会静默覆盖——由 `check_duplicates` 另行校验。"""
    out: dict[str, dict[int, dict]] = defaultdict(dict)
    for r in rows:
        out[r["cell_id"]][int(r["seed"])] = r
    return {k: dict(v) for k, v in out.items()}


def where(rows: list[dict], **cond) -> list[dict]:
    out = []
    for r in rows:
        ok = True
        for k, v in cond.items():
            if isinstance(v, (tuple, list, set)):
                if r.get(k) not in v:
                    ok = False
                    break
            elif isinstance(v, float):
                if not (r.get(k) is not None and abs(float(r[k]) - v) < 1e-9):
                    ok = False
                    break
            elif r.get(k) != v:
                ok = False
                break
        if ok:
            out.append(r)
    return out


def uniq(rows: list[dict], key: str) -> list:
    vals = {r.get(key) for r in rows if r.get(key) is not None}
    try:
        return sorted(vals)
    except TypeError:
        return sorted(vals, key=str)


def group_by(rows: list[dict], keys: tuple) -> dict[tuple, list[dict]]:
    out: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        out[tuple(r.get(k) for k in keys)].append(r)
    return dict(out)


def as_float(v, default=None):
    if v is None or v == "":
        return default
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def pairs(idx: dict, t_id: str, c_id: str, field: str) -> tuple[list[int], list[float], list[float]]:
    """取同种子配对的两个序列（缺失/非数自动剔除）。"""
    if t_id not in idx or c_id not in idx:
        return [], [], []
    common = sorted(set(idx[t_id]) & set(idx[c_id]))
    t, c = [], []
    seeds_ok = []
    for s in common:
        a = as_float(idx[t_id][s].get(field))
        b = as_float(idx[c_id][s].get(field))
        if a is None or b is None:
            continue
        seeds_ok.append(s)
        t.append(a)
        c.append(b)
    return seeds_ok, t, c


def rate_with_ci(flags) -> dict:
    from .stats import wilson

    vals = [bool(v) for v in flags if v is not None]
    if not vals:
        return {"n": 0, "p": float("nan"), "lo": float("nan"), "hi": float("nan")}
    k = sum(1 for v in vals if v)
    return wilson(k, len(vals))


def nan_to_none(v):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return v
    return None if not math.isfinite(f) else f


def fmt(v, nd: int = 3) -> str:
    if v is None:
        return "—"
    if isinstance(v, (bool, np.bool_)):
        return "是" if v else "否"
    if isinstance(v, (int, np.integer)):
        return str(int(v))
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if not math.isfinite(f):
        return "—"
    if abs(f) >= 100:
        return f"{f:.1f}"
    return f"{f:.{nd}f}"


def to_md(rows: list[dict], cols: list[str], headers: list[str] | None = None,
          max_rows: int | None = None, nd: int = 3) -> str:
    """把表格行渲染成 Markdown（报告用；只做人读摘要，权威数据在 CSV）。"""
    if not rows:
        return "_（无数据）_\n"
    headers = headers or cols
    sel = rows[:max_rows] if max_rows else rows
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in sel:
        cells = []
        for c in cols:
            v = r.get(c)
            cells.append(v if isinstance(v, str) else fmt(v, nd))
        out.append("| " + " | ".join(cells) + " |")
    if max_rows and len(rows) > max_rows:
        out.append(f"| … | 共 {len(rows)} 行，完整数据见 CSV |" + " |" * (len(headers) - 2))
    return "\n".join(out) + "\n"
