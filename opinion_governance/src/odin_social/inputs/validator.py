"""配置校验：Pydantic 校验包装与跨配置引用关系检查。"""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from odin_social.contracts import DimensionSchema, IssueSpec

from .config_models import InitialOpinionConfig, OpinionConfig
from .errors import ConfigReferenceError, ConfigValidationError

T = TypeVar("T", bound=BaseModel)


def validate_config(model: type[T], data: dict[str, Any], *, logical_name: str) -> T:
    """用 Pydantic 模型校验配置，并转换为统一异常。"""
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise ConfigValidationError(f"{logical_name} 配置校验失败: {exc}") from exc


def validate_dimension_consistency(
    dimension_schema: DimensionSchema,
    issue_spec: IssueSpec,
    opinion_config: OpinionConfig,
    initial_opinion_config: InitialOpinionConfig,
) -> None:
    """检查议题维度 Schema 与意见相关配置是否一致（实施文档 3.6 节）。

    任一引用 ID 或维度名称集合不一致即拒绝运行。
    """
    expected_id = dimension_schema.schema_id
    expected_names = set(dimension_schema.dimension_names)

    refs = {
        "issue_spec": (issue_spec.dimension_schema_ref, expected_id),
        "opinion_config": (opinion_config.dimension_schema_ref, expected_id),
        "initial_opinion_config": (initial_opinion_config.dimension_schema_ref, expected_id),
    }
    for name, (actual, expected) in refs.items():
        if actual != expected:
            raise ConfigReferenceError(
                f"{name} 引用了维度 Schema '{actual}'，"
                f"与已加载的 '{expected}' 不一致"
            )

    for name, config in (
        ("opinion_config", opinion_config),
        ("initial_opinion_config", initial_opinion_config),
    ):
        declared = config.parameters.get("dimensions")
        if declared is None:
            continue
        if not isinstance(declared, list):
            raise ConfigReferenceError(f"{name}.parameters.dimensions 必须是列表")
        actual_names = set(declared)
        if actual_names != expected_names:
            raise ConfigReferenceError(
                f"{name} 的维度 {sorted(actual_names)} 与维度 Schema "
                f"{sorted(expected_names)} 不匹配"
            )
