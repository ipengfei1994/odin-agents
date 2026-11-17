"""M07：意见演化数学引擎的统一接口与核心数据结构。

对应实施文档 §9.2 与 ``设计/sptin4--.md`` §1：

    X_{t+1} = M(X_t, G, F_t, theta, xi_t)

统一接口以 N x K 意见矩阵为主，同时提供 ``OpinionState`` 的字典视图转换。
数学引擎只更新意见数值，不写回 Persona，也不生成 LLM 文本。
"""

from __future__ import annotations

import abc
import math
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from odin_social.contracts import DimensionSchema, OpinionState
from odin_social.inputs.manifest import canonical_json, sha256_text

RANGE_POLICIES = ("strict", "project")


class OpinionValidationError(ValueError):
    """意见矩阵或更新结果未通过校验。"""


class OpinionConfigurationError(ValueError):
    """意见模型配置缺失或非法。"""


def to_jsonable(value: Any) -> Any:
    """把 numpy / 序列 / 映射递归转换为 JSON 可序列化对象。"""
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(item) for item in value]
    return value


def hash_payload(payload: Any) -> str:
    """对任意可序列化载荷生成确定性 SHA-256。"""
    return sha256_text(canonical_json(to_jsonable(payload)))


def hash_matrix(values: np.ndarray) -> str:
    """对 N x K 意见矩阵生成确定性哈希（用于更新前后状态溯源）。"""
    return hash_payload(np.round(np.asarray(values, dtype=float), 12).tolist())


@dataclass
class ValidationResult:
    """配置 / 输入 / 输出的校验结果。"""

    ok: bool = True
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    invalid_value_count: int = 0
    projected_count: int = 0
    projections: list[dict[str, Any]] = field(default_factory=list)

    def fail(self, message: str) -> "ValidationResult":
        self.ok = False
        self.errors.append(message)
        return self

    def warn(self, message: str) -> "ValidationResult":
        self.warnings.append(message)
        return self

    def merge(self, other: "ValidationResult") -> "ValidationResult":
        self.ok = self.ok and other.ok
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)
        self.invalid_value_count += other.invalid_value_count
        self.projected_count += other.projected_count
        self.projections.extend(other.projections)
        return self

    def raise_for_errors(self) -> None:
        if not self.ok:
            raise OpinionValidationError("；".join(self.errors))


@dataclass(frozen=True)
class OpinionBounds:
    """逐维意见取值范围。

    范围只在一处解析：维度 Schema 提供逐维上下界，配置项
    ``opinion_min`` / ``opinion_max`` 提供全局上下界，二者取交集。
    代码其它位置不得再硬编码 -1 / 1（Sprint 4 专文 §3.1）。
    """

    dimension_names: tuple[str, ...]
    lower: np.ndarray
    upper: np.ndarray
    opinion_min: float | None = None
    opinion_max: float | None = None
    policy: str = "strict"

    @classmethod
    def from_schema(
        cls,
        schema: DimensionSchema,
        *,
        opinion_min: float | None = None,
        opinion_max: float | None = None,
        policy: str = "strict",
    ) -> "OpinionBounds":
        if policy not in RANGE_POLICIES:
            raise OpinionConfigurationError(
                f"range_policy 必须是 {RANGE_POLICIES} 之一，收到 {policy!r}"
            )
        if opinion_min is not None and opinion_max is not None and opinion_min >= opinion_max:
            raise OpinionConfigurationError("opinion_min 必须小于 opinion_max")
        names = tuple(schema.dimension_names)
        lower = np.asarray([d.min_value for d in schema.dimensions], dtype=float)
        upper = np.asarray([d.max_value for d in schema.dimensions], dtype=float)
        if opinion_min is not None:
            lower = np.maximum(lower, float(opinion_min))
        if opinion_max is not None:
            upper = np.minimum(upper, float(opinion_max))
        if np.any(lower >= upper):
            raise OpinionConfigurationError(
                "全局 opinion_min/opinion_max 与维度 Schema 范围交集为空"
            )
        return cls(
            dimension_names=names,
            lower=lower,
            upper=upper,
            opinion_min=opinion_min,
            opinion_max=opinion_max,
            policy=policy,
        )

    def contains(self, values: np.ndarray) -> np.ndarray:
        """返回逐元素布尔矩阵，标记是否落在合法范围内。"""
        return (values >= self.lower) & (values <= self.upper)

    def project(self, values: np.ndarray) -> np.ndarray:
        """投影 Pi_[a,b](x)，调用方必须同时记录投影前后值及数量。"""
        return np.clip(values, self.lower, self.upper)

    def to_dict(self) -> dict[str, Any]:
        return {
            "dimension_names": list(self.dimension_names),
            "lower": self.lower.tolist(),
            "upper": self.upper.tolist(),
            "opinion_min": self.opinion_min,
            "opinion_max": self.opinion_max,
            "range_policy": self.policy,
        }


@dataclass
class OpinionMatrix:
    """N x K 意见矩阵及其稳定索引。

    ``agent_ids`` 固定按字典序排列，行索引在整个仿真过程中不变；
    ``dimension_names`` 的顺序来自外部 DimensionSchema。
    """

    agent_ids: list[str]
    dimension_names: list[str]
    values: np.ndarray
    round: int = 0
    issue_id: str = ""
    dimension_schema_version: str = "1.0"

    def __post_init__(self) -> None:
        self.values = np.asarray(self.values, dtype=float).copy()
        if self.values.ndim != 2:
            raise OpinionValidationError("意见矩阵必须是二维 N x K 数组")
        expected_shape = (len(self.agent_ids), len(self.dimension_names))
        if self.values.shape != expected_shape:
            raise OpinionValidationError(
                f"意见矩阵形状 {self.values.shape} 与索引 {expected_shape} 不一致"
            )
        if len(set(self.agent_ids)) != len(self.agent_ids):
            raise OpinionValidationError("agent_ids 不能重复")
        if self.agent_ids != sorted(self.agent_ids):
            raise OpinionValidationError("agent_ids 必须按字典序稳定排列")
        if len(set(self.dimension_names)) != len(self.dimension_names):
            raise OpinionValidationError("dimension_names 不能重复")
        if self.round < 0:
            raise OpinionValidationError("round 不能为负数")

    @property
    def shape(self) -> tuple[int, int]:
        return self.values.shape

    def copy(self) -> "OpinionMatrix":
        return OpinionMatrix(
            agent_ids=list(self.agent_ids),
            dimension_names=list(self.dimension_names),
            values=self.values.copy(),
            round=self.round,
            issue_id=self.issue_id,
            dimension_schema_version=self.dimension_schema_version,
        )

    @classmethod
    def from_opinion_states(
        cls,
        states: Sequence[OpinionState],
        dimension_names: Sequence[str],
    ) -> "OpinionMatrix":
        """把 M00 的字典视图转换为 N x K 矩阵视图。"""
        if not states:
            raise OpinionValidationError("意见状态列表不能为空")
        names = list(dimension_names)
        ordered = sorted(states, key=lambda item: item.agent_id)
        rounds = {item.round for item in ordered}
        issue_ids = {item.issue_id for item in ordered}
        versions = {item.dimension_schema_version for item in ordered}
        if len(rounds) != 1 or len(issue_ids) != 1 or len(versions) != 1:
            raise OpinionValidationError(
                "同一批意见状态必须拥有相同的 round / issue_id / dimension_schema_version"
            )
        values: list[list[float]] = []
        for state in ordered:
            if set(state.values) != set(names):
                raise OpinionValidationError(
                    f"agent {state.agent_id} 的维度 {sorted(state.values)} 与 Schema {names} 不一致"
                )
            values.append([float(state.values[name]) for name in names])
        return cls(
            agent_ids=[item.agent_id for item in ordered],
            dimension_names=names,
            values=np.asarray(values, dtype=float),
            round=ordered[0].round,
            issue_id=ordered[0].issue_id,
            dimension_schema_version=ordered[0].dimension_schema_version,
        )

    def to_opinion_states(self) -> list[OpinionState]:
        """把矩阵视图转换回 M00 契约的字典视图。"""
        return [
            OpinionState(
                agent_id=agent_id,
                issue_id=self.issue_id,
                round=self.round,
                dimension_schema_version=self.dimension_schema_version,
                values={
                    name: float(number)
                    for name, number in zip(self.dimension_names, self.values[index])
                },
            )
            for index, agent_id in enumerate(self.agent_ids)
        ]

    def to_dict(self) -> dict[str, Any]:
        """完整矩阵的可序列化表达（用于状态快照）。"""
        return {
            "round": self.round,
            "agent_ids": list(self.agent_ids),
            "dimension_names": list(self.dimension_names),
            "issue_id": self.issue_id,
            "dimension_schema_version": self.dimension_schema_version,
            "values": self.values.tolist(),
        }


@dataclass
class UpdateResult:
    """一次数学更新的统一输出（Sprint 4 专文 §1.2）。"""

    opinions_next: np.ndarray
    model_name: str
    model_version: str
    effective_weights: np.ndarray | None = None
    interaction_count: int = 0
    diagnostics: dict[str, float] = field(default_factory=dict)
    parameters_hash: str = ""
    seed: int | None = None
    exposure_refs: list[str] = field(default_factory=list)
    interaction_refs: list[str] = field(default_factory=list)
    input_hash: str = ""
    output_hash: str = ""
    projections: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self, *, include_matrix: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "model_name": self.model_name,
            "model_version": self.model_version,
            "effective_weights": (
                self.effective_weights.tolist() if self.effective_weights is not None else None
            ),
            "interaction_count": self.interaction_count,
            "diagnostics": dict(self.diagnostics),
            "parameters_hash": self.parameters_hash,
            "seed": self.seed,
            "exposure_refs": list(self.exposure_refs),
            "interaction_refs": list(self.interaction_refs),
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
            "projections": [dict(item) for item in self.projections],
        }
        if include_matrix:
            data["opinions_next"] = self.opinions_next.tolist()
        return data


class OpinionUpdateModel(abc.ABC):
    """数学意见更新模型的统一接口。

    子类只需实现 :meth:`_compute`；基类负责输入复制、范围校验、
    完整 X_{t+1} 输出、确定性诊断、参数哈希与随机种子记录。
    """

    model_name: str = "base"
    model_version: str = "1.0.0"

    def __init__(self, config: Mapping[str, Any] | None = None) -> None:
        self.config: dict[str, Any] = to_jsonable(dict(config or {}))
        self.parameters_hash = hash_payload(
            {
                "model_name": self.model_name,
                "model_version": self.model_version,
                "config": self.config,
            }
        )

    def validate_config(self, config: Mapping[str, Any] | None = None) -> ValidationResult:
        """校验模型参数；子类可覆写并先调用 ``super()``。"""
        cfg = self.config if config is None else to_jsonable(dict(config))
        result = ValidationResult()
        for key in ("convergence_rate", "self_weight", "confidence_threshold"):
            if key in cfg and isinstance(cfg[key], (int, float)):
                if not math.isfinite(float(cfg[key])):
                    result.fail(f"{key} 必须是有限数值")
        policy = cfg.get("range_policy", "strict")
        if policy not in RANGE_POLICIES:
            result.fail(f"range_policy 必须是 {RANGE_POLICIES} 之一")
        return result

    def update(
        self,
        opinions: np.ndarray | OpinionMatrix,
        network: Any = None,
        exposure: Any = None,
        agent_params: Mapping[str, Any] | None = None,
        issue_params: Mapping[str, Any] | None = None,
        rng: np.random.Generator | None = None,
        step_context: Mapping[str, Any] | None = None,
    ) -> UpdateResult:
        """执行一轮更新，返回完整的 X_{t+1} 与可追溯诊断。

        ``step_context`` 必须提供 ``bounds``；建议同时提供 ``agent_ids``、
        ``dimension_names``、``seed``、``exposure_refs``、``interaction_refs``。
        """
        from .network import resolve_adjacency
        from .validators import OpinionValidator

        context: dict[str, Any] = dict(step_context or {})
        bounds: OpinionBounds | None = context.get("bounds")
        if bounds is None:
            raise OpinionConfigurationError("step_context 必须提供 OpinionBounds")

        state = opinions if isinstance(opinions, OpinionMatrix) else None
        agent_ids: list[str] = list(context.get("agent_ids") or (state.agent_ids if state else []))
        dimension_names: list[str] = list(
            context.get("dimension_names")
            or (state.dimension_names if state else list(bounds.dimension_names))
        )
        if not agent_ids:
            if state is None:
                raise OpinionConfigurationError(
                    "传入裸矩阵时必须通过 step_context 提供 agent_ids"
                )
            agent_ids = list(state.agent_ids)
        if tuple(dimension_names) != bounds.dimension_names:
            raise OpinionValidationError("意见维度顺序与范围定义的维度顺序不一致")

        raw = state.values.copy() if state is not None else np.array(opinions, dtype=float, copy=True)
        validator = OpinionValidator(bounds, agent_ids=agent_ids, dimension_names=dimension_names)
        if state is not None:
            validator.validate_state(state).raise_for_errors()
        matrix, input_validation = validator.validate(raw, model_name=self.model_name)
        input_validation.raise_for_errors()

        adjacency = resolve_adjacency(network, agent_ids)
        seed = context.get("seed")
        generator = rng if rng is not None else np.random.default_rng(seed)

        params: dict[str, Any] = dict(self.config)
        params.update(dict(issue_params or {}))
        agent_parameters: dict[str, Any] = dict(agent_params or {})
        exposure_refs = [str(item) for item in context.get("exposure_refs", [])]
        interaction_refs = [str(item) for item in context.get("interaction_refs", [])]

        next_raw, weights, extra_diagnostics = self._compute(
            matrix,
            adjacency,
            params,
            agent_parameters,
            generator,
            context,
        )
        next_matrix = np.asarray(next_raw, dtype=float).copy()
        if next_matrix.shape != matrix.shape:
            raise OpinionValidationError(
                f"模型输出形状 {next_matrix.shape} 与输入 {matrix.shape} 不一致"
            )

        projected, output_validation = validator.validate(
            next_matrix,
            policy=bounds.policy,
            model_name=self.model_name,
            model_version=self.model_version,
            reason="模型输出越界后的边界投影",
        )
        output_validation.raise_for_errors()

        deltas = projected - matrix
        diagnostics: dict[str, float] = {
            "max_abs_delta": float(np.max(np.abs(deltas))) if deltas.size else 0.0,
            "mean_abs_delta": float(np.mean(np.abs(deltas))) if deltas.size else 0.0,
            "invalid_value_count": float(
                input_validation.invalid_value_count + output_validation.invalid_value_count
            ),
            "projected_count": float(output_validation.projected_count),
        }
        diagnostics.update({key: float(value) for key, value in extra_diagnostics.items()})

        interaction_count = int(extra_diagnostics.get("interaction_count", 0))
        return UpdateResult(
            opinions_next=projected,
            model_name=self.model_name,
            model_version=self.model_version,
            effective_weights=weights,
            interaction_count=interaction_count,
            diagnostics=diagnostics,
            parameters_hash=self.parameters_hash,
            seed=int(seed) if seed is not None else None,
            exposure_refs=exposure_refs,
            interaction_refs=interaction_refs,
            input_hash=hash_matrix(matrix),
            output_hash=hash_matrix(projected),
            projections=list(output_validation.projections),
        )

    @abc.abstractmethod
    def _compute(
        self,
        matrix: np.ndarray,
        adjacency: np.ndarray,
        params: dict[str, Any],
        agent_params: dict[str, Any],
        rng: np.random.Generator,
        context: dict[str, Any],
    ) -> tuple[np.ndarray, np.ndarray | None, dict[str, float]]:
        """返回 (X_{t+1} 候选, 有效权重矩阵, 模型自定义诊断)。"""


__all__ = [
    "RANGE_POLICIES",
    "OpinionValidationError",
    "OpinionConfigurationError",
    "ValidationResult",
    "OpinionBounds",
    "OpinionMatrix",
    "UpdateResult",
    "OpinionUpdateModel",
    "hash_payload",
    "hash_matrix",
    "to_jsonable",
]
