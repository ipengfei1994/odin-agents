"""通用向量空间数值工具（纯标准库，不绑定 numpy）。

缺失分量一律用 ``None`` 表示；需要完整向量时显式调用 :func:`require_complete`，
绝不把缺失隐式替换成 0。
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from typing import Any

__all__ = [
    "DISTANCE_METRICS",
    "as_float_vector",
    "chebyshev",
    "clip",
    "cosine",
    "denormalize",
    "distance",
    "euclidean",
    "linear_project",
    "manhattan",
    "minkowski",
    "normalize",
    "pairwise_distances",
    "require_complete",
    "weighted_mean",
]

Vector = Sequence[float | None]
Bounds = Sequence[tuple[float, float]]


def as_float_vector(values: Iterable[Any]) -> tuple[float | None, ...]:
    out: list[float | None] = []
    for item in values:
        if item is None:
            out.append(None)
        elif isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"向量分量必须是数值或 None：{item!r}")
        else:
            value = float(item)
            if not math.isfinite(value):
                raise ValueError(f"向量分量必须是有限数值：{item!r}")
            out.append(value)
    return tuple(out)


def require_complete(values: Vector, *, where: str = "vector") -> tuple[float, ...]:
    if any(value is None for value in values):
        raise ValueError(f"{where} 含缺失分量，不能参与该运算；请显式处理缺失值")
    return tuple(float(value) for value in values if value is not None)


def clip(values: Vector, bounds: Bounds) -> tuple[float | None, ...]:
    if len(values) != len(bounds):
        raise ValueError(f"维度不匹配：values={len(values)}, bounds={len(bounds)}")
    out: list[float | None] = []
    for value, (lower, upper) in zip(values, bounds):
        out.append(None if value is None else min(max(float(value), lower), upper))
    return tuple(out)


def normalize(values: Vector, bounds: Bounds, *, target: tuple[float, float] = (0.0, 1.0)) -> tuple[float | None, ...]:
    """按各维值域线性映射到目标区间；缺省保持 ``None``。"""
    if len(values) != len(bounds):
        raise ValueError(f"维度不匹配：values={len(values)}, bounds={len(bounds)}")
    t_lo, t_hi = target
    out: list[float | None] = []
    for value, (lower, upper) in zip(values, bounds):
        if value is None:
            out.append(None)
            continue
        if upper <= lower:
            raise ValueError("值域 upper 必须大于 lower")
        out.append(t_lo + (float(value) - lower) / (upper - lower) * (t_hi - t_lo))
    return tuple(out)


def denormalize(values: Vector, bounds: Bounds, *, source: tuple[float, float] = (0.0, 1.0)) -> tuple[float | None, ...]:
    s_lo, s_hi = source
    if s_hi <= s_lo:
        raise ValueError("source 上界必须大于下界")
    if len(values) != len(bounds):
        raise ValueError("维度不匹配")
    out: list[float | None] = []
    for value, (lower, upper) in zip(values, bounds):
        if value is None:
            out.append(None)
            continue
        ratio = (float(value) - s_lo) / (s_hi - s_lo)
        out.append(lower + ratio * (upper - lower))
    return tuple(out)


def euclidean(a: Vector, b: Vector) -> float:
    x, y = require_complete(a, where="a"), require_complete(b, where="b")
    _same_dim(x, y)
    return math.sqrt(sum((p - q) ** 2 for p, q in zip(x, y)))


def manhattan(a: Vector, b: Vector) -> float:
    x, y = require_complete(a, where="a"), require_complete(b, where="b")
    _same_dim(x, y)
    return sum(abs(p - q) for p, q in zip(x, y))


def cosine(a: Vector, b: Vector) -> float:
    """余弦距离 = 1 - 余弦相似度；零向量时抛错而非返回伪造的 0。"""
    x, y = require_complete(a, where="a"), require_complete(b, where="b")
    _same_dim(x, y)
    na, nb = math.sqrt(sum(v * v for v in x)), math.sqrt(sum(v * v for v in y))
    if na == 0 or nb == 0:
        raise ValueError("零向量没有定义的余弦距离")
    return 1.0 - sum(p * q for p, q in zip(x, y)) / (na * nb)


def chebyshev(a: Vector, b: Vector) -> float:
    x, y = require_complete(a, where="a"), require_complete(b, where="b")
    _same_dim(x, y)
    return max((abs(p - q) for p, q in zip(x, y)), default=0.0)


def minkowski(a: Vector, b: Vector, p: float = 2.0) -> float:
    if p <= 0:
        raise ValueError("minkowski 的 p 必须为正")
    x, y = require_complete(a, where="a"), require_complete(b, where="b")
    _same_dim(x, y)
    return sum(abs(u - v) ** p for u, v in zip(x, y)) ** (1.0 / p)


def _same_dim(a: Sequence[Any], b: Sequence[Any]) -> None:
    if len(a) != len(b):
        raise ValueError(f"向量维度不一致：{len(a)} vs {len(b)}")


DISTANCE_METRICS: dict[str, Callable[[Vector, Vector], float]] = {
    "euclidean": euclidean,
    "manhattan": manhattan,
    "cosine": cosine,
    "chebyshev": chebyshev,
}


def distance(a: Vector, b: Vector, metric: str = "euclidean", *, p: float = 2.0) -> float:
    if metric == "minkowski":
        return minkowski(a, b, p)
    if metric not in DISTANCE_METRICS:
        raise ValueError(f"未知距离度量：{metric}；可用：{sorted(DISTANCE_METRICS)}、minkowski")
    return DISTANCE_METRICS[metric](a, b)


def pairwise_distances(
    vectors: Sequence[Vector], metric: str = "euclidean"
) -> list[list[float]]:
    n = len(vectors)
    return [
        [0.0 if i == j else distance(vectors[i], vectors[j], metric) for j in range(n)]
        for i in range(n)
    ]


def weighted_mean(
    vectors: Sequence[Vector],
    weights: Sequence[float] | None = None,
    *,
    ignore_missing: bool = True,
) -> tuple[float | None, ...]:
    """逐维加权均值；某维全缺失时返回 ``None``（不是 0）。"""
    if not vectors:
        return ()
    dims = len(vectors[0])
    if any(len(v) != dims for v in vectors):
        raise ValueError("向量维度不一致")
    w = [float(x) for x in weights] if weights is not None else [1.0] * len(vectors)
    if len(w) != len(vectors):
        raise ValueError("weights 长度必须与 vectors 一致")
    if not ignore_missing and any(v is None for vec in vectors for v in vec):
        raise ValueError("存在缺失分量且 ignore_missing=False")
    if sum(w) == 0:
        raise ValueError("权重之和不能为 0")
    out: list[float | None] = []
    for d in range(dims):
        pairs = [(float(vec[d]), weight) for vec, weight in zip(vectors, w)
                 if vec[d] is not None]
        if not pairs:
            out.append(None)
            continue
        total = sum(weight for _, weight in pairs)
        out.append(sum(value * weight for value, weight in pairs) / total)
    return tuple(out)


def linear_project(values: Vector, matrix: Sequence[Sequence[float]]) -> tuple[float, ...]:
    """通用线性投影 ``y = M x``；要求输入完整，列数等于向量维数。"""
    x = require_complete(values, where="projection input")
    if not matrix or any(len(row) != len(x) for row in matrix):
        raise ValueError("投影矩阵列数必须等于输入维数")
    return tuple(sum(coef * value for coef, value in zip(row, x)) for row in matrix)
