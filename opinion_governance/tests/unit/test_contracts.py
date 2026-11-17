"""M00 核心 Schema 测试：合法 / 非法样例、序列化与边界。"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from odin_social.contracts import (
    AgentRef,
    ContentItem,
    ExperimentConfig,
    ExposureEvent,
    GovernanceTransition,
    InterventionPlan,
    IssueSpec,
    NetworkEdge,
    OpinionState,
    PlatformAction,
    PolarizationMetrics,
    SocialState,
    WarningEvent,
)
from tests.fixtures.samples import SAMPLES

MODEL_MAP = {
    "ExperimentConfig": ExperimentConfig,
    "IssueSpec": IssueSpec,
    "AgentRef": AgentRef,
    "OpinionState": OpinionState,
    "NetworkEdge": NetworkEdge,
    "PlatformAction": PlatformAction,
    "ContentItem": ContentItem,
    "ExposureEvent": ExposureEvent,
    "SocialState": SocialState,
    "PolarizationMetrics": PolarizationMetrics,
    "WarningEvent": WarningEvent,
    "InterventionPlan": InterventionPlan,
    "GovernanceTransition": GovernanceTransition,
}


@pytest.mark.parametrize("name,model", MODEL_MAP.items())
def test_valid_sample_roundtrip(name: str, model: type) -> None:
    """每个对象至少一份合法 JSON 样例，且序列化 / 反序列化稳定。"""
    sample = SAMPLES[name]["valid"]

    obj = model.model_validate(sample)
    dumped = obj.model_dump(mode="json")
    restored = model.model_validate(json.loads(json.dumps(dumped)))

    assert restored == obj
    assert restored.model_dump(mode="json") == dumped


@pytest.mark.parametrize("name,model", MODEL_MAP.items())
def test_invalid_samples_are_rejected(name: str, model: type) -> None:
    """每个对象至少一份非法 JSON 样例，且均被明确拒绝。"""
    cases = SAMPLES[name]["invalid"]
    assert cases, f"{name} 缺少非法样例"
    for case in cases:
        with pytest.raises(ValidationError):
            model.model_validate(case["data"])


@pytest.mark.parametrize("name,model", MODEL_MAP.items())
def test_unknown_fields_rejected(name: str, model: type) -> None:
    """未知字段一律拒绝（实施文档 2.4 节）。"""
    sample = dict(SAMPLES[name]["valid"])
    sample["totally_unknown_field"] = "should-not-pass"
    with pytest.raises(ValidationError):
        model.model_validate(sample)


def test_opinion_state_carries_dimension_version() -> None:
    obj = OpinionState.model_validate(SAMPLES["OpinionState"]["valid"])
    assert obj.dimension_schema_version == "1.0"
    assert set(obj.values) == {"economy", "environment"}


def test_opinion_state_rejects_nan() -> None:
    sample = dict(SAMPLES["OpinionState"]["valid"])
    sample["values"] = {"economy": float("nan")}
    with pytest.raises(ValidationError):
        OpinionState.model_validate(sample)


def test_agent_ref_hash_stable_through_rounds() -> None:
    ref = AgentRef.model_validate(SAMPLES["AgentRef"]["valid"])
    first = ref.persona_hash
    ref.round = 5
    ref.experiment_id = "exp_other"
    assert ref.persona_hash == first


@pytest.mark.parametrize("name,model", MODEL_MAP.items())
def test_schema_version_default_is_consistent(name: str, model: type) -> None:
    obj = model.model_validate(SAMPLES[name]["valid"])
    assert obj.schema_version == "1.0"


def test_governance_action_not_in_social_enum() -> None:
    from odin_social.contracts import ActionType, GovernanceActionType

    assert "counter_speech" not in {item.value for item in ActionType}
    assert "create_post" not in {item.value for item in GovernanceActionType}
