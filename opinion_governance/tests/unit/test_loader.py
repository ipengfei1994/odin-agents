"""M01 YAML / JSON 加载器单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from odin_social.inputs import (
    ConfigFileNotFoundError,
    ConfigLoader,
    ConfigParseError,
)


def test_load_yaml(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("experiment_id: exp_1\nrounds: 5\n", encoding="utf-8")
    data = ConfigLoader(base_dir=tmp_path).load_file("config.yaml")
    assert data == {"experiment_id": "exp_1", "rounds": 5}


def test_load_yml_suffix(tmp_path: Path) -> None:
    path = tmp_path / "config.yml"
    path.write_text("key: value\n", encoding="utf-8")
    assert ConfigLoader(base_dir=tmp_path).load_file("config.yml") == {"key": "value"}


def test_load_json(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"key": "value", "n": 1}), encoding="utf-8")
    assert ConfigLoader(base_dir=tmp_path).load_file("config.json") == {
        "key": "value",
        "n": 1,
    }


def test_relative_path_resolved_against_base_dir(tmp_path: Path) -> None:
    sub = tmp_path / "nested"
    sub.mkdir()
    (sub / "config.yaml").write_text("ok: true\n", encoding="utf-8")
    loader = ConfigLoader(base_dir=tmp_path)
    assert loader.resolve_path("nested/config.yaml") == sub / "config.yaml"


def test_absolute_path_allowed_without_base_dir(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("ok: true\n", encoding="utf-8")
    assert ConfigLoader().load_file(path) == {"ok": True}


def test_relative_path_without_base_dir_raises() -> None:
    with pytest.raises(ValueError):
        ConfigLoader().resolve_path("config.yaml")


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigFileNotFoundError):
        ConfigLoader(base_dir=tmp_path).load_file("missing.yaml")


def test_malformed_yaml_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("key: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigParseError):
        ConfigLoader(base_dir=tmp_path).load_file("bad.yaml")


def test_malformed_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ConfigParseError):
        ConfigLoader(base_dir=tmp_path).load_file("bad.json")


def test_unsupported_suffix_raises(tmp_path: Path) -> None:
    path = tmp_path / "config.txt"
    path.write_text("key: value\n", encoding="utf-8")
    with pytest.raises(ConfigParseError):
        ConfigLoader(base_dir=tmp_path).load_file("config.txt")


def test_top_level_must_be_mapping(tmp_path: Path) -> None:
    path = tmp_path / "list.yaml"
    path.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ConfigParseError):
        ConfigLoader(base_dir=tmp_path).load_file("list.yaml")
