"""通用统计函数（纯标准库）。

所有函数都把 ``None`` 当作缺失：默认跳过并在结果中报告缺失数；全缺失时返回
``None``（无定义），不会返回 0 伪装成「算出来了」。
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any

__all__ = [
    "clean",
    "correlation",
    "covariance",
    "describe",
    "entropy",
    "gini",
    "mean",
    "median",
    "moving_average",
    "quantile",
    "rms",
    "safe_divide",
    "std",
    "variance",
]


def clean(values: Iterable[float | None]) -> list[float]:
    out: list[float] = []
    for value in values:
        if value is None:
            continue
        number = float(value)
        if not math.isfinite(number):
            continue
        out.append(number)
    return out


def mean(values: Iterable[float | None]) -> float | None:
    data = clean(values)
    return sum(data) / len(data) if data else None


def variance(values: Iterable[float | None], *, ddof: int = 0) -> float | None:
    data = clean(values)
    n = len(data)
    if n - ddof <= 0:
        return None
    avg = sum(data) / n
    return sum((x - avg) ** 2 for x in data) / (n - ddof)


def std(values: Iterable[float | None], *, ddof: int = 0) -> float | None:
    var = variance(values, ddof=ddof)
    return math.sqrt(var) if var is not None else None


def covariance(
    xs: Sequence[float | None], ys: Sequence[float | None], *, ddof: int = 0
) -> float | None:
    if len(xs) != len(ys):
        raise ValueError("covariance 要求两个序列等长")
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys) if x is not None and y is not None]
    n = len(pairs)
    if n - ddof <= 0:
        return None
    mx = sum(x for x, _ in pairs) / n
    my = sum(y for _, y in pairs) / n
    return sum((x - mx) * (y - my) for x, y in pairs) / (n - ddof)


def correlation(xs: Sequence[float | None], ys: Sequence[float | None]) -> float | None:
    cov = covariance(xs, ys)
    sx, sy = std(xs), std(ys)
    if cov is None or sx is None or sy is None or sx == 0 or sy == 0:
        return None
    return cov / (sx * sy)


def quantile(values: Iterable[float | None], q: float) -> float | None:
    if not 0.0 <= q <= 1.0:
        raise ValueError("q 必须在 [0, 1]")
    data = sorted(clean(values))
    if not data:
        return None
    if len(data) == 1:
        return data[0]
    pos = q * (len(data) - 1)
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return data[lower]
    return data[lower] + (pos - lower) * (data[upper] - data[lower])


def median(values: Iterable[float | None]) -> float | None:
    return quantile(values, 0.5)


def entropy(counts: Iterable[float | None], *, base: float = math.e,
            normalize: bool = False, probabilities: bool = False) -> float | None:
    """香农熵；``counts`` 可为计数或概率（``probabilities=True``）。"""
    data = [float(v) for v in clean(counts)]
    if not data or any(v < 0 for v in data):
        return None
    total = sum(data)
    if total <= 0:
        return None
    # probabilities=True 时也做归一化，容忍调用方给出的未归一化权重。
    probs = [v / total for v in data]
    value = -sum(p * math.log(p) for p in probs if p > 0)
    if base != math.e:
        value /= math.log(base)
    if normalize and len(probs) > 1:
        value /= math.log(len(probs), base)
    return value


def gini(values: Iterable[float | None]) -> float | None:
    data = sorted(clean(values))
    n = len(data)
    if n == 0:
        return None
    total = sum(data)
    if total == 0:
        return 0.0
    weighted = sum((2 * (i + 1) - n - 1) * x for i, x in enumerate(data))
    return weighted / (n * total)


def rms(values: Iterable[float | None]) -> float | None:
    data = clean(values)
    return math.sqrt(sum(x * x for x in data) / len(data)) if data else None


def moving_average(values: Sequence[float | None], window: int) -> list[float | None]:
    if window <= 0:
        raise ValueError("window 必须为正")
    out: list[float | None] = []
    for index in range(len(values)):
        chunk = values[max(0, index - window + 1): index + 1]
        out.append(mean(chunk))
    return out


def describe(values: Iterable[float | None]) -> dict[str, Any]:
    raw = list(values)
    data = clean(raw)
    return {
        "n": len(raw),
        "n_valid": len(data),
        "n_missing": len(raw) - len(data),
        "mean": mean(data),
        "std": std(data),
        "min": min(data) if data else None,
        "p25": quantile(data, 0.25),
        "median": median(data),
        "p75": quantile(data, 0.75),
        "max": max(data) if data else None,
    }


def safe_divide(numerator: float, denominator: float, *, default: float | None = None) -> float | None:
    return numerator / denominator if denominator else default
