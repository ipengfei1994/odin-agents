"""Sprint 4：M07 数学意见引擎与 M08 极化指标的独立验收。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from odin_social.analysis import (
    DimensionVarianceMetric,
    FormulaVersionConflict,
    FormulaVersionRegistry,
    MetricContext,
    PolarizationTimeSeries,
    build_default_registry,
    build_timeseries,
    compute_snapshot,
    formula_reference,
    formula_version,
    validate_result,
)
from odin_social.contracts import DimensionSchema, DimensionSpec, IssueSpec
from odin_social.inputs.config_models import OpinionConfig
from odin_social.opinion import (
    DeGrootModel,
    MathematicalOpinionEngine,
    MultiHKModel,
    OpinionBounds,
    OpinionConfigurationError,
    OpinionMatrix,
    OpinionModelRegistry,
    OpinionUpdateModel,
    OpinionValidationError,
    OpinionValidator,
    bounds_from_config,
    create_model,
    hash_matrix,
)

DIMENSIONS = ["economy", "environment"]


def _schema() -> DimensionSchema:
    return DimensionSchema(
        schema_version="1.0",
        schema_id="dim_test_v1",
        dimensions=[DimensionSpec(name=name, min_value=-1.0, max_value=1.0) for name in DIMENSIONS],
    )


def _bounds(policy: str = "strict") -> OpinionBounds:
    return OpinionBounds.from_schema(
        _schema(), opinion_min=-1.0, opinion_max=1.0, policy=policy
    )


def _state(values: Any, agent_ids: list[str] | None = None, round: int = 0) -> OpinionMatrix:
    array = np.asarray(values, dtype=float)
    ids = agent_ids or [f"a{index}" for index in range(array.shape[0])]
    return OpinionMatrix(
        agent_ids=sorted(ids),
        dimension_names=list(DIMENSIONS),
        values=array,
        round=round,
        issue_id="issue_test",
        dimension_schema_version="1.0",
    )


def _step_context(bounds: OpinionBounds, state: OpinionMatrix, seed: int = 11) -> dict[str, Any]:
    return {
        "bounds": bounds,
        "agent_ids": state.agent_ids,
        "dimension_names": state.dimension_names,
        "seed": seed,
    }


def _context(
    opinions: Any,
    *,
    round: int = 0,
    group_labels: dict[str, str] | None = None,
    edges: list[tuple[str, str, float]] | None = None,
    parameters: dict[str, Any] | None = None,
) -> MetricContext:
    array = np.asarray(opinions, dtype=float).reshape(-1, len(DIMENSIONS))
    ids = [f"a{index}" for index in range(array.shape[0])]
    return MetricContext(
        round=round,
        opinions=array,
        agent_ids=ids,
        dimension_names=list(DIMENSIONS),
        group_labels=group_labels,
        edges=edges,
        parameters=parameters or {},
    )


class OvershootModel(OpinionUpdateModel):
    """测试用模型：故意产生越界输出。"""

    model_name = "overshoot"
    model_version = "1.0.0"

    def _compute(self, matrix, adjacency, params, agent_params, rng, context):
        return matrix + 2.0, None, {"interaction_count": 0.0}


# ------------------------------- M07 ------------------------------------


def test_degroot_consensus_is_reproducible_and_does_not_mutate_input() -> None:
    state = _state([[-1.0, -1.0], [1.0, 1.0]])
    original = state.values.copy()
    model = DeGrootModel({"self_weight": 1.0})
    context = _step_context(_bounds(), state)

    first = model.update(state, network=None, step_context=context)
    second = model.update(state, network=None, step_context=context)

    assert first.opinions_next.shape == state.shape
    np.testing.assert_allclose(first.opinions_next, np.zeros((2, 2)))
    np.testing.assert_array_equal(state.values, original)
    np.testing.assert_array_equal(first.opinions_next, second.opinions_next)
    assert first.model_name == "degroot" and first.model_version == "1.0.0"
    assert first.parameters_hash and first.input_hash != first.output_hash
    assert first.seed == 11
    assert first.diagnostics["max_abs_delta"] == pytest.approx(1.0)
    assert first.diagnostics["invalid_value_count"] == 0.0
    assert first.interaction_count == 2


def test_multi_hk_keeps_distant_clusters_separate() -> None:
    state = _state([[-0.8, -0.8], [-0.7, -0.7], [0.8, 0.8]])
    model = MultiHKModel(
        {
            "confidence_threshold": 0.3,
            "convergence_rate": 1.0,
            "dimension_weights": [0.5, 0.5],
            "include_self": True,
        }
    )
    result = model.update(state, network=None, step_context=_step_context(_bounds(), state))

    np.testing.assert_allclose(result.opinions_next[0], [-0.75, -0.75])
    np.testing.assert_allclose(result.opinions_next[1], [-0.75, -0.75])
    np.testing.assert_allclose(result.opinions_next[2], [0.8, 0.8])
    assert result.diagnostics["confidence_rejected_count"] > 0
    assert result.diagnostics["network_restricted_count"] == 0.0
    assert result.effective_weights is not None
    np.testing.assert_allclose(result.effective_weights.sum(axis=1), np.ones(3))


def test_hk_records_network_and_confidence_constraints_separately() -> None:
    state = _state([[0.0, 0.0], [0.9, 0.9]])
    adjacency = np.array([[0.0, 1.0], [0.0, 0.0]])
    model = MultiHKModel(
        {"confidence_threshold": 2.0, "convergence_rate": 1.0, "include_self": True}
    )
    result = model.update(
        state, network=adjacency, step_context=_step_context(_bounds(), state)
    )
    assert result.diagnostics["network_restricted_count"] == 1.0
    assert result.diagnostics["confidence_rejected_count"] == 0.0
    assert result.diagnostics["interaction_count"] == 1.0


def test_range_validation_rejects_invalid_values_and_shape() -> None:
    validator = OpinionValidator(
        _bounds(), agent_ids=["a0", "a1"], dimension_names=DIMENSIONS
    )
    _, nan_result = validator.validate(np.array([[np.nan, 0.0], [0.0, 0.0]]))
    assert not nan_result.ok and nan_result.invalid_value_count == 1

    _, range_result = validator.validate(np.array([[1.5, 0.0], [0.0, 0.0]]))
    assert not range_result.ok and "超出" in range_result.errors[0]

    _, shape_result = validator.validate(np.zeros((3, 2)))
    assert not shape_result.ok

    valid_state = _state(np.zeros((2, 2)))
    assert validator.validate_state(valid_state).ok
    swapped = OpinionMatrix(
        agent_ids=["a0", "a1"],
        dimension_names=["environment", "economy"],
        values=np.zeros((2, 2)),
    )
    assert not validator.validate_state(swapped).ok
    other_validator = OpinionValidator(
        _bounds(), agent_ids=["a0", "a9"], dimension_names=DIMENSIONS
    )
    assert not other_validator.validate_state(valid_state).ok
    with pytest.raises(OpinionValidationError):
        other_validator.validate_state(valid_state).raise_for_errors()


def test_projection_records_before_after_and_reason() -> None:
    validator = OpinionValidator(
        _bounds(policy="project"), agent_ids=["a0", "a1"], dimension_names=DIMENSIONS
    )
    projected, result = validator.validate(
        np.array([[1.5, -2.0], [0.0, 0.0]]),
        model_name="overshoot",
        model_version="1.0.0",
        reason="测试边界投影",
    )
    assert result.ok and result.projected_count == 2
    assert projected[0, 0] == 1.0 and projected[0, 1] == -1.0
    assert result.projections[0]["before"] == 1.5
    assert result.projections[0]["after"] == 1.0
    assert result.projections[0]["reason"] == "测试边界投影"
    assert result.projections[0]["model_version"] == "1.0.0"


def test_model_output_range_policy_strict_and_project() -> None:
    state = _state([[0.0, 0.0], [0.0, 0.0]])
    model = OvershootModel()
    with pytest.raises(OpinionValidationError, match="超出"):
        model.update(state, network=None, step_context=_step_context(_bounds(), state))

    result = model.update(
        state, network=None, step_context=_step_context(_bounds("project"), state)
    )
    assert np.all(result.opinions_next == 1.0)
    assert result.diagnostics["projected_count"] == 4.0
    assert len(result.projections) == 4


def test_engine_update_has_unified_structure_and_traceable_refs() -> None:
    schema = _schema()
    state = _state([[-1.0, -1.0], [1.0, 1.0]])
    engine = MathematicalOpinionEngine(
        DeGrootModel({"self_weight": 1.0}),
        schema=schema,
        bounds=_bounds(),
        agent_ids=state.agent_ids,
        issue_id="issue_test",
    )
    initialization = engine.initialize(
        state.agent_ids,
        IssueSpec(issue_id="issue_test", dimension_schema_ref="dim_test_v1"),
        {"dimension_schema_ref": "dim_test_v1"},
    )
    initialization.raise_for_errors()

    update = engine.update(
        state,
        exposures=[SimpleNamespace(exposure_id="exp_1")],
        interactions=[SimpleNamespace(event_id="evt_1")],
        issue_context={"round": 0, "seed": 3},
    )
    assert update.status == "ok" and update.state is not None
    assert update.round == 1 and update.from_round == 0
    assert update.exposure_refs == ["exp_1"] and update.interaction_refs == ["evt_1"]
    assert update.parameters_hash and update.output_hash
    assert update.deltas is not None and np.allclose(update.state.values, 0.0)
    assert update.state.to_opinion_states()[0].round == 1
    assert update.to_dict()["status"] == "ok"

    failed = engine.update(
        np.array([[np.nan, 0.0], [0.0, 0.0]]), issue_context={"round": 1, "seed": 3}
    )
    assert failed.status == "failed" and failed.state is None
    assert failed.errors


def test_model_registry_and_bounds_from_config() -> None:
    config = OpinionConfig(
        schema_version="1.0",
        dimension_schema_ref="dim_test_v1",
        engine="math",
        parameters={"model": "bounded_confidence", "confidence_threshold": 0.4},
        opinion_min=-0.5,
        opinion_max=0.5,
    )
    assert isinstance(create_model(config), MultiHKModel)
    assert isinstance(create_model({"engine": "math", "model": "degroot"}), DeGrootModel)
    with pytest.raises(OpinionConfigurationError, match="未注册"):
        create_model({"engine": "math", "model": "unknown_model"})

    bounds = bounds_from_config(config, _schema())
    assert bounds.lower.tolist() == [-0.5, -0.5]
    assert bounds.upper.tolist() == [0.5, 0.5]
    assert bounds.dimension_names == tuple(DIMENSIONS)

    mismatched = config.model_copy(
        update={"parameters": {"dimensions": ["environment", "economy"]}}
    )
    with pytest.raises(OpinionConfigurationError, match="维度顺序"):
        bounds_from_config(mismatched, _schema())

    registry = OpinionModelRegistry()
    registry.register("degroot", DeGrootModel)
    with pytest.raises(OpinionConfigurationError, match="已注册"):
        registry.register("degroot", MultiHKModel)


def test_matrix_view_round_trip_and_stable_index() -> None:
    state = _state([[-0.5, 0.2], [0.4, -0.1]], agent_ids=["a1", "a0"])
    states = state.to_opinion_states()
    restored = OpinionMatrix.from_opinion_states(states, DIMENSIONS)
    assert restored.agent_ids == ["a0", "a1"]
    np.testing.assert_allclose(restored.values, state.values)
    with pytest.raises(OpinionValidationError, match="字典序"):
        OpinionMatrix(agent_ids=["a1", "a0"], dimension_names=DIMENSIONS, values=np.zeros((2, 2)))
    assert hash_matrix(state.values) == hash_matrix(restored.values)


# ------------------------------- M08 ------------------------------------


def test_registry_metadata_and_formula_version_history() -> None:
    versions = FormulaVersionRegistry.with_defaults()
    original = versions.get("dimension_variance", "1.0.0")
    assert original.formula_ref == formula_reference("dimension_variance")
    assert original.version == formula_version("dimension_variance")

    with pytest.raises(FormulaVersionConflict, match="不可覆盖"):
        versions.register(original.model_copy(update={"formula": "changed"}))
    new_version = original.model_copy(
        update={
            "version": "1.1.0",
            "formula_ref": "formula/dimension_variance/v1.1",
            "formula": "new formula",
            "change_note": "口径变更",
        }
    )
    versions.register(new_version)
    assert versions.versions("dimension_variance") == ["1.0.0", "1.1.0"]
    assert versions.latest("dimension_variance").version == "1.1.0"

    class DummyVariance(DimensionVarianceMetric):
        definition = DimensionVarianceMetric.definition.model_copy(
            update={"version": "1.1.0", "formula_ref": "formula/dimension_variance/v1.1"}
        )

    registry = build_default_registry(formula_versions=versions)
    registry.register(DummyVariance(), formula=new_version)
    assert registry.metric_ids() == build_default_registry().metric_ids()
    assert registry.get("dimension_variance").definition.version == "1.1.0"
    assert registry.versions("dimension_variance") == ["1.0.0", "1.1.0"]
    with pytest.raises(KeyError):
        registry.get("not_registered")
    assert all(item.formula_ref for item in registry.definitions())


def test_variance_and_std_are_dimension_specific() -> None:
    registry = build_default_registry()
    context = _context([[-1, -1], [1, 1], [0, 0], [0, 0]])
    variance = registry.get("dimension_variance").compute(context)
    std = registry.get("opinion_std").compute(context)

    assert variance.values["variance.economy"] == pytest.approx(0.5)
    assert variance.values["variance.environment"] == pytest.approx(0.5)
    assert variance.values["variance_weighted"] == pytest.approx(0.5)
    assert std.values["std.economy"] == pytest.approx(np.sqrt(0.5))
    assert variance.version == "1.0.0" and variance.formula_ref
    assert variance.sample_size == 4
    assert variance.missing_value_policy == "strict"
    assert registry.get("dimension_variance").definition.category == "opinion_dispersion"

    with pytest.raises(ValueError, match="ddof"):
        registry.get("dimension_variance").compute(
            _context([[-1, -1], [1, 1]], parameters={"ddof": 1})
        )


def test_group_and_network_metrics_separate_concepts() -> None:
    labels = {"a0": "g1", "a1": "g1", "a2": "g2", "a3": "g2"}
    edges = [("a0", "a1", 1.0), ("a0", "a2", 1.0), ("a1", "a3", 2.0)]
    context = _context(
        [[-0.8, -0.8], [-0.6, -0.6], [0.6, 0.6], [0.8, 0.8]],
        group_labels=labels,
        edges=edges,
        parameters={"group_label_source": "experiment_config"},
    )
    registry = build_default_registry()
    between = registry.get("group_between_variance").compute(context)
    center = registry.get("group_center_distance").compute(context)
    cross = registry.get("cross_group_edge_ratio").compute(context)
    edge_distance = registry.get("edge_opinion_distance").compute(context)
    modularity = registry.get("modularity").compute(context)

    assert between.values["between.economy"] > between.values["within.economy"]
    assert 0.0 <= between.values["between_ratio.economy"] <= 1.0
    assert between.details["group_sizes"] == {"g1": 2, "g2": 2}
    assert center.values["max_center_distance"] > 0
    assert cross.values["cross_group_edge_ratio"] == pytest.approx(2 / 3)
    assert registry.get("cross_group_edge_ratio").definition.category == "network_separation"
    assert edge_distance.values["edge_distance.economy"] > 0
    assert -1.0 <= modularity.values["modularity"] <= 1.0

    missing = _context([[-0.8, -0.8], [0.8, 0.8]], edges=[("a0", "a1", 1.0)])
    skipped = registry.compute(
        ["group_between_variance", "cross_group_edge_ratio", "modularity"], missing
    )
    assert all(item.status == "skipped" and not item.values for item in skipped)
    assert all(item.notes for item in skipped)


def test_distribution_shape_distinguishes_bimodal_from_unimodal() -> None:
    rng = np.random.default_rng(7)
    unimodal = np.clip(rng.normal(0.0, 0.15, 200), -1, 1)
    bimodal = np.concatenate(
        [
            np.clip(rng.normal(-0.6, 0.06, 100), -1, 1),
            np.clip(rng.normal(0.6, 0.06, 100), -1, 1),
        ]
    )
    metric = build_default_registry().get("distribution_shape")
    single = metric.compute(_context(np.column_stack([unimodal, unimodal])))
    double = metric.compute(_context(np.column_stack([bimodal, bimodal])))

    assert double.values["bimodality_coefficient.economy"] > single.values[
        "bimodality_coefficient.economy"
    ]
    assert double.values["peak_count.economy"] >= 2
    assert single.values["peak_count.economy"] == 1
    assert "诊断" in metric.definition.description


def test_polarization_score_uses_fixed_baseline_and_skips_without_it() -> None:
    baseline = {
        "composite": {
            "weights": {"variance_weighted": 0.5, "between_weighted": 0.5},
            "reference": {
                "variance_weighted": {"mean": 0.0, "std": 1.0},
                "between_weighted": {"mean": 0.0, "std": 1.0},
            },
        }
    }
    labels = {"a0": "g1", "a1": "g1", "a2": "g2", "a3": "g2"}
    metric = build_default_registry().get("polarization_score")
    first = metric.compute(
        _context(
            [[-0.8, -0.8], [-0.6, -0.6], [0.6, 0.6], [0.8, 0.8]],
            group_labels=labels,
            parameters=baseline,
        )
    )
    second = metric.compute(
        _context(
            [[-0.4, -0.4], [-0.2, -0.2], [0.2, 0.2], [0.4, 0.4]],
            round=1,
            group_labels=labels,
            parameters=baseline,
        )
    )
    assert first.values["score"] > second.values["score"]
    assert first.details["fixed_reference"] == second.details["fixed_reference"]

    skipped = metric.compute(
        _context([[-0.8, -0.8], [0.8, 0.8]], group_labels={"a0": "g1", "a1": "g2"})
    )
    assert skipped.status == "skipped" and skipped.notes


def test_metric_result_validation_rejects_non_finite_values() -> None:
    definition = DimensionVarianceMetric.definition
    result = build_default_registry().get("dimension_variance").compute(
        _context([[-1, -1], [1, 1]])
    )
    assert validate_result(result, definition).ok
    invalid = result.model_copy(update={"values": {"variance.economy": float("nan")}})
    assert not validate_result(invalid, definition).ok


def test_p0_and_pt_timeseries_keep_formula_versions(tmp_path: Any) -> None:
    versions = FormulaVersionRegistry.with_defaults()
    registry = build_default_registry(formula_versions=versions)
    ids = ["dimension_variance", "opinion_std", "group_between_variance"]
    series = build_timeseries(
        registry,
        experiment_id="exp_test",
        run_id="run_test",
        model_name="multi_hk",
        model_version="1.0.0",
        metric_ids=ids,
    )
    p0_context = _context(
        [[-1, -1], [1, 1], [0, 0], [0, 0]],
        group_labels={"a0": "g1", "a1": "g1", "a2": "g2", "a3": "g2"},
    )
    p1_context = _context(
        [[-0.5, -0.5], [0.5, 0.5], [0, 0], [0, 0]],
        round=1,
        group_labels={"a0": "g1", "a1": "g1", "a2": "g2", "a3": "g2"},
    )
    series.append(compute_snapshot(registry, p0_context, ids))
    series.append(compute_snapshot(registry, p1_context, ids))

    assert series.snapshot_rounds == [0, 1] and series.p0.round == 0
    assert len(series.pt("dimension_variance", "variance.economy")) == 2
    assert series.get(1).values["dimension_variance.variance.economy"] < series.p0.values[
        "dimension_variance.variance.economy"
    ]
    contract = series.p0.to_contract()
    assert contract.metric_id == "polarization_vector" and contract.overall_score is None
    rows = series.rows()
    assert rows and all(row["version"] and row["formula_ref"] for row in rows)
    assert {record.version for record in series.formula_versions} == {"1.0.0"}

    with pytest.raises(ValueError, match="严格递增"):
        series.append(compute_snapshot(registry, p1_context, ids))

    path = tmp_path / "timeseries.json"
    series.save_json(path)
    saved = PolarizationTimeSeries.load_json(path)

    upgraded = versions.get("dimension_variance", "1.0.0").model_copy(
        update={"version": "2.0.0", "formula_ref": "formula/dimension_variance/v2"}
    )
    versions.register(upgraded)
    assert versions.latest("dimension_variance").version == "2.0.0"
    assert {record.version for record in saved.formula_versions} == {"1.0.0"}
    assert saved.metric_definitions[0].version == "1.0.0"
