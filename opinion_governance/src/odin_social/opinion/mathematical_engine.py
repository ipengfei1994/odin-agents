"""M07：数学意见引擎（实施文档 §9.2 的 ``OpinionEngine`` 形态）。

本类把 ``OpinionState`` / ``SocialState`` 视图适配到 Sprint 4 专文 §1 的
N x K 统一更新接口；LLM 文本生成与意见抽取不属于本引擎职责，
后续后端只要输出同一个 :class:`OpinionUpdate` 即可替换。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from odin_social.contracts import DimensionSchema, OpinionState

from .base import (
    OpinionBounds,
    OpinionConfigurationError,
    OpinionMatrix,
    OpinionUpdateModel,
    OpinionValidationError,
    UpdateResult,
    ValidationResult,
    hash_matrix,
)
from .validators import OpinionValidator

_REF_ATTRIBUTES = (
    "exposure_id",
    "event_id",
    "interaction_id",
    "action_id",
    "content_id",
    "id",
)


def extract_refs(items: Sequence[Any] | None) -> list[str]:
    """从曝光 / 互动对象中提取稳定引用 ID，不编造不存在的 ID。"""
    refs: list[str] = []
    for item in items or ():
        if isinstance(item, str):
            refs.append(item)
            continue
        if isinstance(item, Mapping):
            for name in _REF_ATTRIBUTES:
                if name in item:
                    refs.append(str(item[name]))
                    break
            continue
        for name in _REF_ATTRIBUTES:
            value = getattr(item, name, None)
            if value is not None:
                refs.append(str(value))
                break
    return sorted(set(refs))


def _agent_ids(agents: Sequence[Any]) -> list[str]:
    ids: list[str] = []
    for agent in agents:
        if isinstance(agent, str):
            ids.append(agent)
        elif isinstance(agent, Mapping):
            agent_id = agent.get("agent_id")
            if agent_id is None:
                raise OpinionConfigurationError("Agent 记录缺少 agent_id")
            ids.append(str(agent_id))
        else:
            agent_id = getattr(agent, "agent_id", None)
            if agent_id is None:
                raise OpinionConfigurationError("Agent 记录缺少 agent_id")
            ids.append(str(agent_id))
    return ids


@dataclass
class OpinionUpdate:
    """统一意见更新结果（实施文档 §9.4）。

    包含新意见、更新前后差值、曝光/互动引用、模型版本与失败状态。
    """

    from_round: int
    round: int
    model_name: str
    model_version: str
    parameters_hash: str
    seed: int | None
    state: OpinionMatrix | None
    deltas: np.ndarray | None
    input_hash: str
    output_hash: str
    exposure_refs: list[str] = field(default_factory=list)
    interaction_refs: list[str] = field(default_factory=list)
    diagnostics: dict[str, float] = field(default_factory=dict)
    projections: list[dict[str, Any]] = field(default_factory=list)
    status: str = "ok"
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "from_round": self.from_round,
            "round": self.round,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "parameters_hash": self.parameters_hash,
            "seed": self.seed,
            "state": self.state.to_dict() if self.state is not None else None,
            "deltas": self.deltas.tolist() if self.deltas is not None else None,
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
            "exposure_refs": list(self.exposure_refs),
            "interaction_refs": list(self.interaction_refs),
            "diagnostics": dict(self.diagnostics),
            "projections": [dict(item) for item in self.projections],
            "status": self.status,
            "errors": list(self.errors),
        }


class MathematicalOpinionEngine:
    """包装一个 ``OpinionUpdateModel``，对外暴露统一引擎接口。"""

    def __init__(
        self,
        model: OpinionUpdateModel,
        *,
        schema: DimensionSchema,
        bounds: OpinionBounds,
        agent_ids: Sequence[str],
        issue_id: str,
        network: Any = None,
    ) -> None:
        self.model = model
        self.schema = schema
        self.bounds = bounds
        self.agent_ids = sorted(agent_ids)
        self.issue_id = issue_id
        self.network = network
        self.dimension_names = list(bounds.dimension_names)
        self.validator = OpinionValidator(
            bounds, agent_ids=self.agent_ids, dimension_names=self.dimension_names
        )
        self.initialization_hash: str | None = None

    def initialize(
        self,
        agents: Sequence[Any],
        issue_spec: Any,
        init_config: Any,
        rng: np.random.Generator | None = None,
    ) -> ValidationResult:
        """登记 S0 的 Agent / 议题上下文；不生成也不改写初始意见。"""
        del rng
        result = ValidationResult()
        ids = sorted(_agent_ids(agents))
        if ids != self.agent_ids:
            result.fail("initialize 的 Agent 列表与引擎登记的 agent_ids 不一致")
        schema_ref = getattr(issue_spec, "dimension_schema_ref", None) or (
            issue_spec.get("dimension_schema_ref") if isinstance(issue_spec, Mapping) else None
        )
        if schema_ref is not None and schema_ref != self.schema.schema_id:
            result.fail(
                f"issue_spec 引用维度 Schema '{schema_ref}'，与 '{self.schema.schema_id}' 不一致"
            )
        init_ref = getattr(init_config, "dimension_schema_ref", None) or (
            init_config.get("dimension_schema_ref") if isinstance(init_config, Mapping) else None
        )
        if init_ref is not None and init_ref != self.schema.schema_id:
            result.fail(
                f"初始意见配置引用维度 Schema '{init_ref}'，与 '{self.schema.schema_id}' 不一致"
            )
        if result.ok:
            self.initialization_hash = f"{self.schema.schema_id}:{self.issue_id}:{len(ids)}"
        return result

    def _coerce_state(self, current_state: Any) -> OpinionMatrix:
        if isinstance(current_state, OpinionMatrix):
            state = current_state.copy()
        elif isinstance(current_state, np.ndarray):
            state = OpinionMatrix(
                agent_ids=list(self.agent_ids),
                dimension_names=list(self.dimension_names),
                values=current_state,
                issue_id=self.issue_id,
                dimension_schema_version=self.schema.schema_version,
            )
        elif isinstance(current_state, Sequence) and all(
            isinstance(item, OpinionState) for item in current_state
        ):
            state = OpinionMatrix.from_opinion_states(current_state, self.dimension_names)
        else:
            raise OpinionConfigurationError(
                "current_state 必须是 OpinionMatrix / N x K 矩阵 / OpinionState 列表"
            )
        self.validator.validate_state(state).raise_for_errors()
        state.issue_id = state.issue_id or self.issue_id
        state.dimension_schema_version = (
            state.dimension_schema_version or self.schema.schema_version
        )
        return state

    def update(
        self,
        current_state: Any,
        exposures: Sequence[Any] | None = None,
        interactions: Sequence[Any] | None = None,
        issue_context: Mapping[str, Any] | None = None,
        rng: np.random.Generator | None = None,
    ) -> OpinionUpdate:
        """从 X_t 计算 X_{t+1}，返回统一结构；失败时明确报错而非补造数值。"""
        context = dict(issue_context or {})
        state = self._coerce_state(current_state)
        from_round = int(context.get("round", state.round))
        seed = context.get("seed")
        exposure_refs = extract_refs(exposures) + [
            str(item) for item in context.get("exposure_refs", [])
        ]
        interaction_refs = extract_refs(interactions) + [
            str(item) for item in context.get("interaction_refs", [])
        ]
        input_hash = hash_matrix(state.values)

        step_context: dict[str, Any] = {
            "bounds": context.get("bounds", self.bounds),
            "agent_ids": self.agent_ids,
            "dimension_names": self.dimension_names,
            "seed": seed,
            "exposure_refs": sorted(set(exposure_refs)),
            "interaction_refs": sorted(set(interaction_refs)),
        }
        step_context.update(
            {key: value for key, value in context.items() if key.startswith("step_")}
        )

        try:
            result: UpdateResult = self.model.update(
                state,
                network=context.get("network", self.network),
                exposure=exposures,
                agent_params=context.get("agent_params"),
                issue_params=context.get("issue_params"),
                rng=rng,
                step_context=step_context,
            )
        except (OpinionValidationError, OpinionConfigurationError, ValueError) as exc:
            return OpinionUpdate(
                from_round=from_round,
                round=from_round + 1,
                model_name=self.model.model_name,
                model_version=self.model.model_version,
                parameters_hash=self.model.parameters_hash,
                seed=int(seed) if seed is not None else None,
                state=None,
                deltas=None,
                input_hash=input_hash,
                output_hash="",
                exposure_refs=sorted(set(exposure_refs)),
                interaction_refs=sorted(set(interaction_refs)),
                status="failed",
                errors=[str(exc)],
            )

        next_state = OpinionMatrix(
            agent_ids=list(self.agent_ids),
            dimension_names=list(self.dimension_names),
            values=result.opinions_next,
            round=from_round + 1,
            issue_id=state.issue_id,
            dimension_schema_version=state.dimension_schema_version,
        )
        return OpinionUpdate(
            from_round=from_round,
            round=from_round + 1,
            model_name=result.model_name,
            model_version=result.model_version,
            parameters_hash=result.parameters_hash,
            seed=result.seed,
            state=next_state,
            deltas=result.opinions_next - state.values,
            input_hash=result.input_hash,
            output_hash=result.output_hash,
            exposure_refs=list(result.exposure_refs),
            interaction_refs=list(result.interaction_refs),
            diagnostics=dict(result.diagnostics),
            projections=list(result.projections),
            status="ok",
        )


__all__ = ["OpinionUpdate", "MathematicalOpinionEngine", "extract_refs"]
