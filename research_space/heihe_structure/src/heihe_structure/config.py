"""配置加载、路径解析与深合并。所有路径默认值只指向本次任务指定的目录。"""
from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Mapping

WORKSPACE_ROOT = Path(__file__).resolve().parents[4]
PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PACKAGE_ROOT / "configs" / "structure_config.json"
DEFAULT_SOURCE = WORKSPACE_ROOT / "data" / "topic-779045-20261112-131526"
DEFAULT_OUTPUT = WORKSPACE_ROOT / "data" / "heihe_structure_data"


def _deep_merge(base: dict[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(base)
    for key, value in patch.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def load_config(
    path: str | Path | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    config_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not config_path.is_file():
        raise FileNotFoundError(f"找不到配置文件：{config_path}")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("配置文件顶层必须是对象")
    return _deep_merge(data, overrides or {})


def set_nested(config: dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    node = config
    for part in parts[:-1]:
        if not isinstance(node.get(part), dict):
            node[part] = {}
        node = node[part]
    node[parts[-1]] = value


def parse_overrides(pairs: list[str]) -> dict[str, Any]:
    """把 ``key.path=value`` 解析成嵌套配置；值用 JSON 解析，失败时当字符串。"""
    out: dict[str, Any] = {}
    for pair in pairs:
        if "=" not in pair:
            raise ValueError(f"覆盖项格式应为 key.path=value：{pair!r}")
        key, raw = pair.split("=", 1)
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            value = raw
        set_nested(out, key.strip(), value)
    return out


def resolve_paths(
    config: Mapping[str, Any], source: str | Path | None, out: str | Path | None
) -> tuple[Path, Path]:
    source_path = Path(source) if source else DEFAULT_SOURCE
    output_path = Path(out) if out else DEFAULT_OUTPUT
    return source_path.resolve(), output_path.resolve()


def validate_config(config: Mapping[str, Any]) -> list[str]:
    """配置层检查：只检查能在本阶段确定的约束，不预设研究阈值。"""
    problems: list[str] = []
    tracks = config.get("tracks")
    if not isinstance(tracks, list) or not set(tracks).issubset({"empirical", "synthetic"}):
        problems.append("tracks 只能是 empirical / synthetic 的子集")
    if not tracks:
        problems.append("tracks 不能为空")
    mixture = config.get("population", {}).get("role_mixture", {})
    if mixture and abs(sum(float(v) for v in mixture.values()) - 1.0) > 1e-6:
        problems.append("population.role_mixture 权重和必须为 1")
    dims = config.get("opinion_space", {}).get("dimensions", [])
    if len({d["dim_id"] for d in dims}) != len(dims):
        problems.append("opinion_space.dimensions 存在重复 dim_id")
    d_range = config.get("opinion_space", {}).get("design_range", [])
    e_range = config.get("opinion_space", {}).get("engine_range", [])
    if len(d_range) != 2 or len(e_range) != 2:
        problems.append("意见空间的设计值域/引擎值域必须是 [min, max]")
    return problems
