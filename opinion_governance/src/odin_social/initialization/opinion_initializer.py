"""M03：初始意见生成器。

意见由外部配置与种子独立产生，不读取 Persona 背景文本中的立场。
"""

from __future__ import annotations

from typing import Any

import numpy as np
from pydantic import ValidationError

from odin_social.contracts import DimensionSchema, OpinionState
from odin_social.inputs.config_models import InitialOpinionConfig
from odin_social.inputs.manifest import canonical_json, sha256_text


def _numeric_list(value: Any, name: str) -> list[float]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name} 必须是非空列表")
    try:
        result = [float(item) for item in value]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须是数值列表") from exc
    if not all(np.isfinite(result)):
        raise ValueError(f"{name} 不能含 NaN 或无穷大")
    return result


def _matrix(value: Any, name: str, rows: int, cols: int) -> np.ndarray:
    if not isinstance(value, list) or len(value) != rows:
        raise ValueError(f"{name} 必须有 {rows} 行")
    matrix: list[list[float]] = []
    for row in value:
        parsed = _numeric_list(row, name)
        if len(parsed) != cols:
            raise ValueError(f"{name} 每行必须有 {cols} 个值")
        matrix.append(parsed)
    return np.asarray(matrix, dtype=float)


def _clip(values: np.ndarray, schema: DimensionSchema) -> np.ndarray:
    lower = np.asarray([d.min_value for d in schema.dimensions], dtype=float)
    upper = np.asarray([d.max_value for d in schema.dimensions], dtype=float)
    clipped = np.clip(values, lower, upper)
    if not np.allclose(clipped, values):
        raise ValueError("生成的意见超出维度 Schema 范围；请设置 clip_to_schema_range=true 或调整参数")
    return clipped


def initialize_opinions(
    agent_ids: list[str],
    issue_id: str,
    schema: DimensionSchema,
    config: InitialOpinionConfig,
    seed: int,
) -> tuple[list[OpinionState], dict[str, Any]]:
    """按配置生成 S0 意见向量，返回意见列表与方法摘要。"""
    if config.dimension_schema_ref != schema.schema_id:
        raise ValueError(
            f"初始意见配置引用 {config.dimension_schema_ref}，与维度 Schema {schema.schema_id} 不一致"
        )
    names = schema.dimension_names
    declared = config.parameters.get("dimensions")
    if declared is not None and list(declared) != names:
        raise ValueError(
            f"初始意见配置的维度 {list(declared)} 与 Schema {names} 不一致"
        )

    n = len(agent_ids)
    dim = len(names)
    params = dict(config.parameters)
    distribution = config.distribution.lower().replace("-", "_")
    rng = np.random.default_rng(seed)
    should_clip = bool(params.get("clip_to_schema_range", True))

    if distribution in {"gaussian_mixture", "gaussian-mixture", "mixture"}:
        weights = np.asarray(_numeric_list(params.get("weights", [1.0]), "weights"), dtype=float)
        if np.any(weights < 0) or float(weights.sum()) <= 0:
            raise ValueError("weights 必须非负且总和大于 0")
        weights = weights / weights.sum()
        k = int(params.get("components", len(weights)))
        if len(weights) != k:
            raise ValueError("weights 长度必须等于 components")
        means = _matrix(params.get("means"), "means", k, dim)
        stds = _matrix(params.get("stds"), "stds", k, dim)
        if np.any(stds <= 0):
            raise ValueError("stds 必须为正数")
        components = rng.choice(k, size=n, p=weights)
        values = rng.normal(loc=means[components], scale=stds[components])
    elif distribution in {"multivariate_gaussian_mixture", "correlated_gaussian_mixture"}:
        """多维相关：每个混合成分带自己的 K×K 协方差矩阵。"""
        weights = np.asarray(_numeric_list(params.get("weights", [1.0]), "weights"), dtype=float)
        if np.any(weights < 0) or float(weights.sum()) <= 0:
            raise ValueError("weights 必须非负且总和大于 0")
        weights = weights / weights.sum()
        k = int(params.get("components", len(weights)))
        if len(weights) != k:
            raise ValueError("weights 长度必须等于 components")
        means = _matrix(params.get("means"), "means", k, dim)
        raw_covariances = params.get("covariances")
        if not isinstance(raw_covariances, list) or len(raw_covariances) != k:
            raise ValueError("covariances 必须是长度为 components 的矩阵列表")
        covariances: list[np.ndarray] = []
        for index, raw in enumerate(raw_covariances):
            covariance = np.asarray(raw, dtype=float)
            if covariance.shape != (dim, dim):
                raise ValueError(f"covariances[{index}] 必须是 {dim}×{dim} 矩阵")
            if not np.allclose(covariance, covariance.T, atol=1e-8):
                raise ValueError(f"covariances[{index}] 必须对称")
            eigenvalues = np.linalg.eigvalsh(covariance)
            if np.any(eigenvalues <= 0):
                raise ValueError(f"covariances[{index}] 必须是正定矩阵")
            covariances.append(covariance)
        components = rng.choice(k, size=n, p=weights)
        values = np.empty((n, dim), dtype=float)
        for component in range(k):
            mask = components == component
            count = int(mask.sum())
            if count:
                values[mask] = rng.multivariate_normal(
                    means[component], covariances[component], size=count
                )
    elif distribution in {"heterogeneous_mixture", "mixed_heterogeneous"}:
        """混合异质：各成分可来自不同分布族（gaussian / uniform / beta / constant）。"""
        raw_components = params.get("components")
        if not isinstance(raw_components, list) or not raw_components:
            raise ValueError("heterogeneous_mixture 需要非空 components 列表")
        weights = np.asarray(
            [float(component.get("weight", 0.0)) for component in raw_components], dtype=float
        )
        if np.any(weights < 0) or float(weights.sum()) <= 0:
            raise ValueError("components[].weight 必须非负且总和大于 0")
        weights = weights / weights.sum()
        lower = np.asarray([d.min_value for d in schema.dimensions], dtype=float)
        upper = np.asarray([d.max_value for d in schema.dimensions], dtype=float)
        chosen = rng.choice(len(raw_components), size=n, p=weights)
        values = np.empty((n, dim), dtype=float)
        for index, component in enumerate(raw_components):
            mask = chosen == index
            count = int(mask.sum())
            if not count:
                continue
            kind = str(component.get("distribution", "gaussian")).lower()
            if kind == "gaussian":
                means = _numeric_list(component.get("means"), f"components[{index}].means")
                stds = _numeric_list(component.get("stds"), f"components[{index}].stds")
                if len(means) != dim or len(stds) != dim:
                    raise ValueError(f"components[{index}] 的 means/stds 长度必须为 {dim}")
                if any(value <= 0 for value in stds):
                    raise ValueError(f"components[{index}].stds 必须为正数")
                values[mask] = rng.normal(loc=means, scale=stds, size=(count, dim))
            elif kind == "uniform":
                low = _numeric_list(component.get("low"), f"components[{index}].low")
                high = _numeric_list(component.get("high"), f"components[{index}].high")
                if len(low) != dim or len(high) != dim or any(h <= l for l, h in zip(low, high)):
                    raise ValueError(f"components[{index}] 的 low/high 必须是长度 {dim} 且 high > low")
                values[mask] = rng.uniform(np.asarray(low), np.asarray(high), size=(count, dim))
            elif kind == "beta":
                a = np.asarray(_numeric_list(component.get("a"), f"components[{index}].a"), dtype=float)
                b = np.asarray(_numeric_list(component.get("b"), f"components[{index}].b"), dtype=float)
                if a.shape != (dim,) or b.shape != (dim,) or np.any(a <= 0) or np.any(b <= 0):
                    raise ValueError(f"components[{index}] 的 beta a/b 必须是长度 {dim} 的正数")
                low = np.asarray(
                    _numeric_list(component.get("low", lower.tolist()), f"components[{index}].low")
                )
                high = np.asarray(
                    _numeric_list(component.get("high", upper.tolist()), f"components[{index}].high")
                )
                if low.shape != (dim,) or high.shape != (dim,) or np.any(high <= low):
                    raise ValueError(f"components[{index}] 的 beta 映射范围非法")
                unit = rng.beta(a, b, size=(count, dim))
                values[mask] = low + unit * (high - low)
            elif kind == "constant":
                fixed = _numeric_list(component.get("values"), f"components[{index}].values")
                if len(fixed) != dim:
                    raise ValueError(f"components[{index}].values 长度必须为 {dim}")
                values[mask] = np.asarray(fixed, dtype=float)
            else:
                raise ValueError(f"components[{index}] 不支持的分布族: {kind}")
    elif distribution in {"uniform", "constant"}:
        if distribution == "uniform":
            low = _numeric_list(params.get("low"), "low")
            high = _numeric_list(params.get("high"), "high")
            if len(low) != dim or len(high) != dim or any(h <= l for l, h in zip(low, high)):
                raise ValueError("uniform 的 low / high 必须是长度为维度数且 high > low 的列表")
            values = rng.uniform(np.asarray(low), np.asarray(high), size=(n, dim))
        else:
            fixed = _numeric_list(params.get("values"), "values")
            if len(fixed) != dim:
                raise ValueError("constant.values 长度必须等于维度数")
            values = np.tile(np.asarray(fixed, dtype=float), (n, 1))
    else:
        raise ValueError(f"不支持的初始意见分布: {config.distribution}")

    if should_clip:
        lower = np.asarray([d.min_value for d in schema.dimensions], dtype=float)
        upper = np.asarray([d.max_value for d in schema.dimensions], dtype=float)
        values = np.clip(values, lower, upper)
    else:
        values = _clip(values, schema)

    opinions: list[OpinionState] = []
    for agent_id, vector in zip(agent_ids, values):
        try:
            opinions.append(
                OpinionState(
                    agent_id=agent_id,
                    issue_id=issue_id,
                    round=0,
                    dimension_schema_version=schema.schema_version,
                    values={name: float(number) for name, number in zip(names, vector)},
                )
            )
        except ValidationError as exc:
            raise ValueError(f"agent {agent_id} 的初始意见非法: {exc}") from exc

    summary: dict[str, Any] = {
        "distribution": config.distribution,
        "method": "initialization/opinion_initializer.v1",
        "seed": seed,
        "agent_count": n,
        "dimensions": names,
        "parameters_hash": sha256_text(
            canonical_json({"distribution": config.distribution, "parameters": params, "seed": seed})
        ),
    }
    return opinions, summary


__all__ = ["initialize_opinions"]
