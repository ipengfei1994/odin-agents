"""扩展模型配置：默认场景 JSON + RunRequest 覆盖 + 严格字段校验。

初始状态只用 :meth:`ExpandConfig.init_signature` 派生随机流（结构参数），
治理剂量 ``beta_gov`` / 起始轮 ``tau`` 不参与初始化。这样同 seed 的干预组与
对照组会从**完全相同的初始状态**分叉。
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

from odin_foundation.experiments import config_hash
from odin_foundation.utilities.hashing import content_hash

__all__ = ["ConfigIssue", "ExpandConfig", "load_default_config"]

_CONFIG_FILENAME = "default_scenario.json"
_PREFIX = "expand."


class ConfigIssue(ValueError):
    """扩展配置非法。"""


def _default_config_path() -> Path:
    # wheel / 已安装包：configs 被 force-include 到 odin_expand/_configs。
    try:
        from importlib.resources import files

        packaged = Path(str(files("odin_expand") / "_configs" / _CONFIG_FILENAME))
        if packaged.is_file():
            return packaged
    except (ImportError, TypeError, OSError, FileNotFoundError):
        pass
    # 源码树 / editable 安装：仓库根目录 configs/。
    source = Path(__file__).resolve().parents[3] / "configs" / _CONFIG_FILENAME
    if source.is_file():
        return source
    raise ConfigIssue(
        f"找不到默认配置文件 {_CONFIG_FILENAME}；已尝试包内 _configs/ 与仓库根目录 configs/"
    )


def load_default_config() -> dict[str, Any]:
    path = _default_config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigIssue(f"读取默认配置失败：{path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigIssue(f"默认配置顶层必须是对象：{path}")
    return data


@dataclass(frozen=True)
class ExpandConfig:
    # ---- 结构参数：影响初始状态 ----
    n_agents: int = 60
    n_dims: int = 3
    n_steps: int = 40
    blocks: int = 2
    scenario: str = "polarized"
    in_block_prob: float = 0.15
    cross_prob: float = 0.01
    # ---- 动力学 ----
    confidence: float = 0.45
    attraction: float = 0.35
    repulsion: float = 0.05
    repulsion_threshold: float = 0.75
    coupling: float = 0.05
    stubborn_fraction: float = 0.10
    susceptibility_spread: float = 1.5
    noise: float = 0.002
    # ---- Feed / Agent ----
    feed_policy: str = "homophily"
    feed_size: int = 6
    agent_policy: str = "rule"
    like_prob: float = 0.20
    comment_prob: float = 0.10
    share_prob: float = 0.05
    # ---- 预警与阈值 ----
    warning_threshold: float = 0.55
    warning_window: int = 5
    tau_ext: float = 0.80
    tau_joint: float = 0.75
    tau_event: float = 0.60
    # ---- 治理 ----
    governance_policy: str = "bridge"
    bridge_strength: float = 0.12
    budget_per_step: float = 2.0
    max_actions_per_step: int = 3
    # ---- 运行级字段（来自 RunRequest，不在默认 JSON 中）----
    mode: str = "governed"
    placement: str = "ba"
    beta_gov: float = 0.0
    tau: int = 0
    seed: int = 0

    def __post_init__(self) -> None:
        if self.n_agents < 4:
            raise ConfigIssue("n_agents 必须 >= 4")
        if self.n_dims < 1:
            raise ConfigIssue("n_dims 必须 >= 1")
        if self.n_steps < 2:
            raise ConfigIssue("n_steps 必须 >= 2")
        if not 1 <= self.blocks <= max(1, self.n_agents // 2):
            raise ConfigIssue("blocks 必须落在 [1, n_agents//2]")
        for name in ("in_block_prob", "cross_prob", "like_prob", "comment_prob",
                     "share_prob", "stubborn_fraction"):
            value = float(getattr(self, name))
            if not 0.0 <= value <= 1.0:
                raise ConfigIssue(f"{name} 必须在 [0, 1]，实际 {value}")
        for name in ("attraction", "repulsion", "coupling", "bridge_strength", "noise"):
            if float(getattr(self, name)) < 0:
                raise ConfigIssue(f"{name} 不能为负")
        for name in ("confidence", "repulsion_threshold", "warning_threshold",
                     "tau_ext", "tau_joint", "tau_event"):
            if not 0.0 <= float(getattr(self, name)) <= 1.0:
                raise ConfigIssue(f"{name} 必须在 [0, 1]")
        if self.feed_size < 1 or self.max_actions_per_step < 0:
            raise ConfigIssue("feed_size 必须 >= 1，max_actions_per_step 必须 >= 0")
        if self.tau < 0 or self.beta_gov < 0:
            raise ConfigIssue("tau / beta_gov 不能为负")
        if self.feed_policy not in ("chronological", "homophily", "engagement"):
            raise ConfigIssue(f"未知 feed_policy：{self.feed_policy}")
        if self.agent_policy not in ("rule", "llm"):
            raise ConfigIssue(f"未知 agent_policy：{self.agent_policy}")
        if self.governance_policy not in ("none", "bridge"):
            raise ConfigIssue(f"未知 governance_policy：{self.governance_policy}")
        if self.scenario not in ("polarized", "neutral"):
            raise ConfigIssue(f"未知 scenario：{self.scenario}")

    @classmethod
    def from_mapping(cls, overrides: Mapping[str, Any] | None = None,
                     *, use_defaults: bool = True) -> ExpandConfig:
        data = load_default_config() if use_defaults else {}
        data.update(dict(overrides or {}))
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ConfigIssue(
                f"扩展配置含未知字段 {unknown}；允许字段：{sorted(known)}"
            )
        typed: dict[str, Any] = {}
        for f in fields(cls):
            if f.name not in data:
                continue
            value = data[f.name]
            if f.type in ("int",) or f.name in ("n_agents", "n_dims", "n_steps", "blocks",
                                                "feed_size", "warning_window",
                                                "max_actions_per_step", "tau", "seed"):
                value = int(value)
            elif f.name not in ("scenario", "feed_policy", "agent_policy",
                               "governance_policy", "mode", "placement"):
                value = float(value)
            else:
                value = str(value)
            typed[f.name] = value
        return cls(**typed)

    @classmethod
    def from_request(cls, request: Any, *, overrides: Mapping[str, Any] | None = None,
                     base: ExpandConfig | None = None) -> ExpandConfig:
        """从 ``RunRequest`` 构造：读取引擎级字段 + ``param_overrides`` 中的扩展项。"""
        merged = dict(overrides or {})
        raw = dict(getattr(request, "param_overrides", {}) or {})
        nested = raw.get("expand")
        if isinstance(nested, Mapping):
            merged.update(dict(nested))
        for key, value in raw.items():
            if isinstance(key, str) and key.startswith(_PREFIX):
                merged[key[len(_PREFIX):]] = value
        seed_cfg = base or cls.from_mapping()
        data = {
            **{f.name: getattr(seed_cfg, f.name) for f in fields(cls)},
            **merged,
            "mode": str(getattr(request, "mode", seed_cfg.mode)),
            "placement": str(getattr(request, "placement", seed_cfg.placement)),
            "beta_gov": float(getattr(request, "beta_gov", 0.0)),
            "tau": int(getattr(request, "tau", 0)),
            "seed": int(getattr(request, "seed", 0)),
            "scenario": str(getattr(request, "scenario", seed_cfg.scenario)),
        }
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(merged) - known)
        if unknown:
            raise ConfigIssue(f"param_overrides 含未知扩展字段：{unknown}")
        return cls(**data)

    def with_overrides(self, **kwargs: Any) -> ExpandConfig:
        unknown = sorted(set(kwargs) - {f.name for f in fields(self)})
        if unknown:
            raise ConfigIssue(f"未知覆盖字段：{unknown}")
        return replace(self, **kwargs)

    def to_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def config_hash(self) -> str:
        return config_hash(self.to_dict())

    def init_signature(self) -> str:
        """只含结构参数：治理/预警/Feed 变化不会改变初始状态。"""
        return content_hash({
            "n_agents": self.n_agents,
            "n_dims": self.n_dims,
            "n_steps": self.n_steps,
            "blocks": self.blocks,
            "scenario": self.scenario,
            "in_block_prob": self.in_block_prob,
            "cross_prob": self.cross_prob,
            "stubborn_fraction": self.stubborn_fraction,
            "susceptibility_spread": self.susceptibility_spread,
        })

    def random_signature(self) -> str:
        """随机流派生签名：排除治理剂量/起始轮等干预字段，保证配对实验共用随机序列。"""
        data = self.to_dict()
        for key in ("beta_gov", "tau", "mode", "placement", "seed"):
            data.pop(key, None)
        return config_hash(data)

    def governance_active(self, step: int) -> bool:
        return (
            self.governance_policy != "none"
            and self.beta_gov > 0.0
            and step >= self.tau
            and self.max_actions_per_step > 0
        )
