"""通用距离指标：个体/群体层面的分布离散度。"""
from __future__ import annotations

from collections.abc import Sequence

from ..vectors.space import Vector, pairwise_distances
from .stats import mean

__all__ = ["dispersion", "distance_matrix", "mean_pairwise_distance", "nearest_neighbor_distances"]


def distance_matrix(vectors: Sequence[Vector], metric: str = "euclidean") -> list[list[float]]:
    return pairwise_distances(vectors, metric)


def mean_pairwise_distance(vectors: Sequence[Vector], metric: str = "euclidean") -> float | None:
    matrix = pairwise_distances(vectors, metric)
    upper = [matrix[i][j] for i in range(len(matrix)) for j in range(i + 1, len(matrix))]
    return mean(upper)


def nearest_neighbor_distances(
    vectors: Sequence[Vector], metric: str = "euclidean"
) -> list[float | None]:
    matrix = pairwise_distances(vectors, metric)
    out: list[float | None] = []
    for i, row in enumerate(matrix):
        others = [value for j, value in enumerate(row) if j != i]
        out.append(min(others) if others else None)
    return out


def dispersion(vectors: Sequence[Vector], metric: str = "euclidean") -> dict[str, float | None]:
    """群体离散度摘要：平均成对距离 + 最近邻距离均值。"""
    return {
        "mean_pairwise_distance": mean_pairwise_distance(vectors, metric),
        "mean_nearest_neighbor": mean(nearest_neighbor_distances(vectors, metric)),
    }
