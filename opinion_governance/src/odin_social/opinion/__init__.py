"""M07：意见演化引擎（Sprint 4 数学后端）。

典型用法::

    model = create_model(loaded.opinion_config)
    bounds = bounds_from_config(loaded.opinion_config, loaded.dimension_schema)
    engine = MathematicalOpinionEngine(
        model, schema=loaded.dimension_schema, bounds=bounds,
        agent_ids=agent_ids, issue_id=loaded.issue_spec.issue_id,
        network=s0.network_snapshot,
    )
    update = engine.update(matrix, issue_context={"round": 0, "seed": 42})

统一接口以 N x K 矩阵为准；``OpinionState`` 的字典视图通过
``OpinionMatrix.from_opinion_states()`` / ``to_opinion_states()`` 转换。
"""

from .base import (
    RANGE_POLICIES,
    OpinionBounds,
    OpinionConfigurationError,
    OpinionMatrix,
    OpinionUpdateModel,
    OpinionValidationError,
    UpdateResult,
    ValidationResult,
    hash_matrix,
    hash_payload,
)
from .bounded_confidence import MultiHKModel
from .degroot import DeGrootModel
from .mathematical_engine import (
    MathematicalOpinionEngine,
    OpinionUpdate,
    extract_refs,
)
from .network import resolve_adjacency
from .registry import (
    DEFAULT_MODEL_REGISTRY,
    MODEL_ALIASES,
    OpinionModelRegistry,
    bounds_from_config,
    create_model,
)
from .update_log import (
    OpinionUpdateLog,
    OpinionUpdateLogStore,
    build_update_log,
    build_update_log_from_update,
)
from .validators import OpinionValidator

__all__ = [
    "RANGE_POLICIES",
    "OpinionBounds",
    "OpinionConfigurationError",
    "OpinionValidationError",
    "OpinionMatrix",
    "OpinionUpdateModel",
    "UpdateResult",
    "ValidationResult",
    "hash_matrix",
    "hash_payload",
    "DeGrootModel",
    "MultiHKModel",
    "MathematicalOpinionEngine",
    "OpinionUpdate",
    "extract_refs",
    "resolve_adjacency",
    "OpinionValidator",
    "OpinionModelRegistry",
    "DEFAULT_MODEL_REGISTRY",
    "MODEL_ALIASES",
    "create_model",
    "bounds_from_config",
    "OpinionUpdateLog",
    "OpinionUpdateLogStore",
    "build_update_log",
    "build_update_log_from_update",
]
