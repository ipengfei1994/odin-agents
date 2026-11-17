"""六个初始分布预设：形状、范围、相关性与可复现性。"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from odin_social.contracts import DimensionSchema
from odin_social.initialization.opinion_initializer import initialize_opinions
from odin_social.inputs.config_models import InitialOpinionConfig
from odin_social.inputs.loader import ConfigLoader

ROOT = Path(__file__).resolve().parents[2]
PRESETS = ROOT / "configs" / "opinions" / "presets"
SCHEMA_PATH = ROOT / "configs" / "issues" / "dimension_schema_abc_3d.yaml"


@pytest.fixture(scope="module")
def schema() -> DimensionSchema:
    return DimensionSchema.model_validate(
        ConfigLoader(base_dir=str(ROOT)).load_file(str(SCHEMA_PATH))
    )


def _initialize(name: str, schema: DimensionSchema, seed: int = 42):
    config = InitialOpinionConfig.model_validate(
        ConfigLoader(base_dir=str(ROOT)).load_file(str(PRESETS / name))
    )
    states, _ = initialize_opinions(
        [f"agent_{index}" for index in range(256)], "issue", schema, config, seed
    )
    return config, np.asarray(
        [[state.values[dim] for dim in schema.dimension_names] for state in states],
        dtype=float,
    )


@pytest.mark.parametrize(
    "name",
    [
        "01_single_peak.yaml",
        "02_bimodal_symmetric.yaml",
        "03_bimodal_asymmetric.yaml",
        "04_multimodal.yaml",
        "05_multidim_correlated.yaml",
        "06_mixed_heterogeneous.yaml",
    ],
)
def test_preset_shape_and_bounds(name: str, schema: DimensionSchema) -> None:
    _, values = _initialize(name, schema)
    assert values.shape == (256, 3)
    assert np.isfinite(values).all()
    assert values.min() >= -1.0 and values.max() <= 1.0


def test_single_peak_is_low_dispersion(schema: DimensionSchema) -> None:
    _, values = _initialize("01_single_peak.yaml", schema)
    assert values.std(axis=0).max() < 0.25


def test_bimodal_presets_are_more_dispersed(schema: DimensionSchema) -> None:
    _, single = _initialize("01_single_peak.yaml", schema)
    _, symmetric = _initialize("02_bimodal_symmetric.yaml", schema)
    _, asymmetric = _initialize("03_bimodal_asymmetric.yaml", schema)
    assert symmetric.std(axis=0).mean() > single.std(axis=0).mean()
    assert asymmetric.std(axis=0).mean() > single.std(axis=0).mean()


def test_multidim_correlated_has_positive_correlation(schema: DimensionSchema) -> None:
    _, values = _initialize("05_multidim_correlated.yaml", schema)
    correlation = np.corrcoef(values[:, 0], values[:, 1])[0, 1]
    assert correlation > 0.8


def test_heterogeneous_mixture_runs(schema: DimensionSchema) -> None:
    config, values = _initialize("06_mixed_heterogeneous.yaml", schema)
    assert config.distribution == "heterogeneous_mixture"
    assert values.std(axis=0).mean() > 0.2


def test_same_seed_is_reproducible(schema: DimensionSchema) -> None:
    _, first = _initialize("04_multimodal.yaml", schema, seed=7)
    _, second = _initialize("04_multimodal.yaml", schema, seed=7)
    assert np.array_equal(first, second)
