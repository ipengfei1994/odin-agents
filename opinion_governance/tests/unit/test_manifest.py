"""输入版本 / 哈希 manifest 单元测试。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from odin_social.inputs import (
    InputFileRecord,
    InputManifest,
    canonical_json,
    sha256_file,
    sha256_text,
)


def test_sha256_file_matches_hashlib(tmp_path: Path) -> None:
    path = tmp_path / "input.bin"
    payload = b"odin\x00\x01\xff" * 100
    path.write_bytes(payload)
    assert sha256_file(path) == hashlib.sha256(payload).hexdigest()


def test_canonical_json_is_order_independent() -> None:
    first = canonical_json({"b": 2, "a": 1})
    second = canonical_json({"a": 1, "b": 2})
    assert first == second == '{"a":1,"b":2}'


def test_canonical_json_preserves_unicode() -> None:
    assert "议题" in canonical_json({"name": "议题"})


def test_sha256_text_is_deterministic() -> None:
    assert sha256_text("odin") == sha256_text("odin")
    assert sha256_text("odin") != sha256_text("odin2")


def test_input_file_record() -> None:
    record = InputFileRecord(
        logical_name="dimension_schema",
        path="configs/issues/dimension_schema.yaml",
        version="1.0",
        sha256="a" * 64,
        size_bytes=128,
        source="local_file",
    )
    assert record.model_dump(mode="json")["logical_name"] == "dimension_schema"


def test_input_file_record_rejects_short_hash() -> None:
    with pytest.raises(ValidationError):
        InputFileRecord(
            logical_name="x",
            path="x.yaml",
            sha256="abc",
            size_bytes=1,
        )


def test_input_manifest_roundtrip_and_write(tmp_path: Path) -> None:
    manifest = InputManifest(
        experiment_id="exp_1",
        project_root="/project",
        files=[
            InputFileRecord(
                logical_name="experiment_config",
                path="configs/experiments/exp.yaml",
                version="1.0",
                sha256="b" * 64,
                size_bytes=10,
            )
        ],
        config_hash="c" * 64,
    )
    out = tmp_path / "manifest.json"
    manifest.write_json(out)

    loaded = json.loads(out.read_text(encoding="utf-8"))
    assert loaded == manifest.to_dict()
    assert InputManifest.model_validate(loaded) == manifest


def test_input_manifest_rejects_empty_hash() -> None:
    with pytest.raises(ValidationError):
        InputManifest(experiment_id="e", project_root="/", files=[], config_hash="")
