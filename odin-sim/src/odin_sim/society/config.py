"""规则社会的配置。只使用 JSON，不依赖试点里的 YAML 加载器。"""

import copy
import json
from pathlib import Path


def package_root() -> Path:
    """``odin-sim/`` 目录。"""
    return Path(__file__).resolve().parents[3]


def repo_root() -> Path:
    """仓库根目录。数据文件放在这里的 ``data/``。"""
    return package_root().parent


def default_config_path() -> Path:
    return package_root() / "configs" / "society" / "default.json"


def resolve_config_path(path) -> Path:
    path = Path(path)
    if path.is_absolute():
        return path
    packaged = package_root() / path
    if packaged.is_file():
        return packaged
    return repo_root() / path


def set_dotted(cfg, key, value):
    node = cfg
    parts = key.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    node[parts[-1]] = value


def read_config(path=None):
    target = resolve_config_path(path) if path else default_config_path()
    if not target.is_file():
        raise FileNotFoundError(f"找不到社会模型配置：{target}")
    return json.loads(target.read_text(encoding="utf-8"))


def apply_overrides(cfg, overrides):
    out = copy.deepcopy(cfg)
    for key, value in overrides.items():
        set_dotted(out, key, value)
    return out


def parse_scalar(raw):
    """命令行里的值：JSON 能解析的用 JSON，其余保留为字符串。"""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def parse_overrides(items):
    out = {}
    for item in items or []:
        key, _, raw = item.partition("=")
        out[key.strip()] = parse_scalar(raw)
    return out
