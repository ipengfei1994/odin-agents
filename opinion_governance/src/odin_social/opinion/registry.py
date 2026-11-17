"""M07：数学模型注册表与配置装配。

``OpinionConfig`` 中的 ``parameters.model`` 决定具体更新规则；
代码不把不同模型混成一条不透明公式（实施文档 §9.3）。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from odin_social.contracts import DimensionSchema
from odin_social.inputs.config_models import OpinionConfig

from .base import (
    OpinionBounds,
    OpinionConfigurationError,
    OpinionUpdateModel,
)
from .bounded_confidence import MultiHKModel
from .degroot import DeGrootModel

MODEL_ALIASES: dict[str, str] = {
    "degroot": "degroot",
    "de_groot": "degroot",
    "weighted_average": "degroot",
    "multi_hk": "multi_hk",
    "hk": "multi_hk",
    "bounded_confidence": "multi_hk",
    "hegselmann_krause": "multi_hk",
    "hk_multidimensional": "multi_hk",
}


class OpinionModelRegistry:
    """模型名 -> 模型类；同一名字重复注册必须显式拒绝。"""

    def __init__(self) -> None:
        self._models: dict[str, type[OpinionUpdateModel]] = {}

    def register(self, name: str, model_cls: type[OpinionUpdateModel]) -> None:
        if name in self._models and self._models[name] is not model_cls:
            raise OpinionConfigurationError(f"模型 '{name}' 已注册且实现不同")
        self._models[name] = model_cls

    def names(self) -> list[str]:
        return sorted(self._models)

    def create(self, name: str, config: Mapping[str, Any] | None = None) -> OpinionUpdateModel:
        canonical = MODEL_ALIASES.get(name.lower().replace("-", "_"), name)
        model_cls = self._models.get(canonical)
        if model_cls is None:
            raise OpinionConfigurationError(
                f"未注册的数学意见模型 '{name}'；可用: {self.names()}"
            )
        model = model_cls(config)
        validation = model.validate_config()
        if not validation.ok:
            raise OpinionConfigurationError("；".join(validation.errors))
        return model


DEFAULT_MODEL_REGISTRY = OpinionModelRegistry()
DEFAULT_MODEL_REGISTRY.register("degroot", DeGrootModel)
DEFAULT_MODEL_REGISTRY.register("multi_hk", MultiHKModel)


def create_model(
    config: OpinionConfig | Mapping[str, Any],
    *,
    registry: OpinionModelRegistry | None = None,
) -> OpinionUpdateModel:
    """从意见配置构造已校验的数学模型。"""
    active_registry = registry or DEFAULT_MODEL_REGISTRY
    if isinstance(config, BaseModel):
        opinion_config = config if isinstance(config, OpinionConfig) else None
        parameters = dict(getattr(config, "parameters", {}))
        engine = str(getattr(config, "engine", "math"))
        if opinion_config is not None and "range_policy" not in parameters:
            parameters["range_policy"] = opinion_config.range_policy
    else:
        parameters = dict(config)
        engine = str(parameters.get("engine", "math"))

    if engine.lower() != "math":
        raise OpinionConfigurationError(
            f"Sprint 4 仅实现数学意见引擎，engine='{engine}' 尚未支持"
        )
    model_name = str(parameters.get("model", "bounded_confidence"))
    return active_registry.create(model_name, parameters)


def bounds_from_config(
    config: OpinionConfig,
    schema: DimensionSchema,
) -> OpinionBounds:
    """从维度 Schema + 全局 opinion_min/opinion_max 解析唯一范围定义。"""
    if config.dimension_schema_ref != schema.schema_id:
        raise OpinionConfigurationError(
            f"意见配置引用 {config.dimension_schema_ref}，与维度 Schema {schema.schema_id} 不一致"
        )
    declared = config.parameters.get("dimensions")
    if declared is not None and list(declared) != schema.dimension_names:
        raise OpinionConfigurationError(
            f"意见配置的维度顺序 {list(declared)} 与 Schema {schema.dimension_names} 不一致"
        )
    return OpinionBounds.from_schema(
        schema,
        opinion_min=config.opinion_min,
        opinion_max=config.opinion_max,
        policy=config.range_policy,
    )


__all__ = [
    "MODEL_ALIASES",
    "OpinionModelRegistry",
    "DEFAULT_MODEL_REGISTRY",
    "create_model",
    "bounds_from_config",
]
