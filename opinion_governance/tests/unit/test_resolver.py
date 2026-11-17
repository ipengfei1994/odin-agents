"""M01 配置解析、引用校验、manifest 与可复现性单元测试。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from odin_social.inputs import (
    ConfigReferenceError,
    ConfigValidationError,
    load_experiment,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROOT_CONFIG = PROJECT_ROOT / "configs" / "experiments" / "exp_demo.yaml"


def _copy_configs(tmp_path: Path) -> Path:
    shutil.copytree(PROJECT_ROOT / "configs", tmp_path / "configs")
    shutil.copytree(PROJECT_ROOT / "data", tmp_path / "data")
    return tmp_path / "configs" / "experiments" / "exp_demo.yaml"


def _rewrite_yaml(path: Path, mutate) -> None:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_load_complete_experiment_config() -> None:
    """验收：能读取一套完整测试配置，返回统一结构化对象。"""
    resolved = load_experiment(ROOT_CONFIG)
    loaded = resolved.loaded_experiment

    assert loaded.experiment_config.experiment_id == "exp_demo_001"
    assert loaded.experiment_config.rounds == 12
    assert loaded.experiment_config.seed_bundle.network == 101
    assert loaded.experiment_config.seed_bundle.feed_sampling == 303
    assert loaded.issue_spec.issue_id == "issue_demo_001"
    assert loaded.dimension_schema.dimension_names == ["economy", "environment"]
    assert len(loaded.persona_manifest.agents) == 3
    assert loaded.network_config.graph_type == "barabasi_albert"
    assert loaded.platform_config.max_actions_per_round == 2
    assert loaded.feed_config.feed_size == 10
    assert loaded.opinion_config.engine == "math"
    assert "polarization_score" in loaded.metric_config.metrics
    assert loaded.warning_config.rules[0].risk_level == "high"
    assert [arm.arm_id for arm in loaded.governance_arms] == [
        "control",
        "treat_counterspeech",
    ]


def test_manifest_records_every_input_file() -> None:
    """验收：记录每个输入文件的路径、版本、哈希与来源。"""
    manifest = load_experiment(ROOT_CONFIG).manifest
    names = {record.logical_name for record in manifest.files}

    assert len(manifest.files) == 13
    assert {
        "experiment_config",
        "dimension_schema",
        "issue_spec",
        "persona_manifest",
        "network_config",
        "platform_config",
        "feed_config",
        "opinion_config",
        "metric_config",
        "warning_config",
        "governance[control]",
        "governance[treat_counterspeech]",
    } <= names
    assert all(record.path for record in manifest.files)
    assert all(len(record.sha256) == 64 for record in manifest.files)
    assert all(record.source for record in manifest.files)


def test_same_config_loads_identically() -> None:
    """验收：同一配置重复加载，解析结果一致。"""
    first = load_experiment(ROOT_CONFIG)
    second = load_experiment(ROOT_CONFIG)

    assert first.manifest.config_hash == second.manifest.config_hash
    assert first.manifest.to_dict() == second.manifest.to_dict()
    assert (
        first.loaded_experiment.model_dump(mode="json")
        == second.loaded_experiment.model_dump(mode="json")
    )


def test_json_root_config_is_supported(tmp_path: Path) -> None:
    """验收：YAML/JSON 均可作为根配置。"""
    root_config = _copy_configs(tmp_path)
    data = yaml.safe_load(root_config.read_text(encoding="utf-8"))
    json_path = root_config.with_suffix(".json")
    json_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    resolved = load_experiment(json_path, project_root=tmp_path)
    assert resolved.loaded_experiment.experiment_config.experiment_id == "exp_demo_001"


def test_missing_required_field_gives_clear_error(tmp_path: Path) -> None:
    """验收：缺少必要字段时给出明确错误。"""
    root_config = _copy_configs(tmp_path)
    dimension_path = tmp_path / "configs" / "issues" / "dimension_schema.yaml"
    _rewrite_yaml(dimension_path, lambda data: data.pop("schema_id"))

    with pytest.raises(ConfigValidationError, match="dimension_schema 配置校验失败"):
        load_experiment(root_config, project_root=tmp_path)


def test_dimension_mismatch_is_rejected(tmp_path: Path) -> None:
    """验收：议题维度 Schema 与意见配置不匹配时拒绝运行。"""
    root_config = _copy_configs(tmp_path)
    opinion_path = tmp_path / "configs" / "opinions" / "opinion_update.yaml"
    _rewrite_yaml(
        opinion_path,
        lambda data: data["parameters"].__setitem__(
            "dimensions", ["economy", "health"]
        ),
    )

    with pytest.raises(ConfigReferenceError, match="不匹配"):
        load_experiment(root_config, project_root=tmp_path)


def test_dimension_schema_reference_mismatch_is_rejected(tmp_path: Path) -> None:
    root_config = _copy_configs(tmp_path)
    issue_path = tmp_path / "configs" / "issues" / "issue_demo.yaml"
    _rewrite_yaml(issue_path, lambda data: data.__setitem__("dimension_schema_ref", "dim_other"))

    with pytest.raises(ConfigReferenceError, match="不一致"):
        load_experiment(root_config, project_root=tmp_path)


def test_governance_arm_strategy_mismatch_is_rejected(tmp_path: Path) -> None:
    root_config = _copy_configs(tmp_path)
    strategy_path = tmp_path / "configs" / "governance" / "counter_speech.yaml"
    _rewrite_yaml(strategy_path, lambda data: data.__setitem__("strategy_id", "other"))

    with pytest.raises(ConfigReferenceError, match="strategy_id"):
        load_experiment(root_config, project_root=tmp_path)


def test_missing_input_file_gives_clear_error(tmp_path: Path) -> None:
    root_config = _copy_configs(tmp_path)
    (tmp_path / "configs" / "feeds" / "feed_config.yaml").unlink()

    from odin_social.inputs import ConfigFileNotFoundError

    with pytest.raises(ConfigFileNotFoundError):
        load_experiment(root_config, project_root=tmp_path)
