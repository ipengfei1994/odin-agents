"""M11：完整状态对象与 ``clone_state`` 语义（Sprint 6 专文 §10.1–§10.2）。

``S_t = (X_t, G_t, F_t, Θ_t, H_t, R_t, C_t)`` 在本实现里对应：

* ``bundle``：``X_t``（意见）、``G_t``（网络快照）、Agent 静态 / 初始状态引用；
* ``loaded``：``Θ_t``（模型 / 指标 / 预警 / Feed 参数）与 ``C_t`` 配置；
* ``environment``：``F_t``（治理作用下的 Feed / 网络环境变量）；
* ``seed_plan``：``R_t``（随机流与派生种子）；
* ``platform`` / 事件历史由运行期逐轮 append，见 ``scheduler.py``。

所有实验组必须从同一个基线 ``S_0`` 深拷贝，不能在组间共享任何可变对象。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np
from pydantic import BaseModel

from odin_social.governance.environment import GovernanceEnvironment
from odin_social.initialization import S0Bundle
from odin_social.inputs import LoadedExperiment
from odin_social.opinion.base import hash_payload

from .seed_manager import SeedPlan


class StateIsolationError(ValueError):
    """实验组之间共享了可变对象引用。"""


@dataclass
class ExperimentState:
    """一个实验组在启动时刻持有的完整、独立状态。"""

    bundle: S0Bundle
    loaded: LoadedExperiment
    environment: GovernanceEnvironment
    seed_plan: SeedPlan
    group_labels: dict[str, str]
    project_root: Path
    config_hash: str
    design_hash: str
    group_label_source: str = "metric_config.parameters.group_labels"
    notes: list[str] = field(default_factory=list)

    def baseline_hash(self) -> str:
        """初始状态哈希：意见、网络、模型 / 指标 / 预警 / Feed 参数、种子与分组标签。"""
        loaded = self.loaded
        payload = {
            "opinions": [item.model_dump(mode="json") for item in self.bundle.opinions],
            "initial_agents": [
                item.model_dump(mode="json") for item in self.bundle.initial_agents
            ],
            "network_snapshot_id": self.bundle.network_snapshot.snapshot_id,
            "network_edges": [
                edge.model_dump(mode="json") for edge in self.bundle.network_snapshot.edges
            ],
            "group_labels": dict(self.group_labels),
            "seed_plan": self.seed_plan.model_dump(mode="json"),
            "config_hash": self.config_hash,
            "opinion_config": loaded.opinion_config.model_dump(mode="json"),
            "metric_config": loaded.metric_config.model_dump(mode="json"),
            "warning_config": loaded.warning_config.model_dump(mode="json"),
            "feed_config": loaded.feed_config.model_dump(mode="json"),
            "environment": self.environment.fingerprint(),
        }
        return hash_payload(payload)


def clone_state(state: ExperimentState) -> ExperimentState:
    """从一个基线状态创建完全独立的副本（所有可变对象深拷贝）。"""
    return ExperimentState(
        bundle=state.bundle.model_copy(deep=True),
        loaded=state.loaded.model_copy(deep=True),
        environment=state.environment.copy_deep(),
        seed_plan=state.seed_plan.model_copy(deep=True),
        group_labels=dict(state.group_labels),
        project_root=Path(state.project_root),
        config_hash=state.config_hash,
        design_hash=state.design_hash,
        group_label_source=state.group_label_source,
        notes=list(state.notes),
    )


def _collect_mutable_ids(obj: Any, seen: set[int], found: set[int]) -> None:
    if isinstance(obj, (str, bytes, int, float, bool, type(None), Enum, Path)):
        return
    oid = id(obj)
    if oid in seen:
        return
    if isinstance(obj, np.ndarray):
        seen.add(oid)
        found.add(oid)
        return
    if isinstance(obj, BaseModel):
        seen.add(oid)
        found.add(oid)
        children: Iterable[Any] = obj.__dict__.values()
    elif isinstance(obj, dict):
        seen.add(oid)
        found.add(oid)
        children = obj.values()
    elif isinstance(obj, (list, set)):
        seen.add(oid)
        found.add(oid)
        children = obj
    elif isinstance(obj, tuple):
        children = obj  # 元组本身不可变，但仍需检查其元素
    elif hasattr(obj, "__dict__"):
        seen.add(oid)
        found.add(oid)
        children = vars(obj).values()
    else:
        return
    for child in children:
        _collect_mutable_ids(child, seen, found)


def verify_isolation(states: Sequence[ExperimentState]) -> None:
    """任两组共享可变对象引用即报错；IT-12 / §13.7 的自动验收点。"""
    fingerprints: list[set[int]] = []
    for state in states:
        found: set[int] = set()
        for obj in (
            state.bundle,
            state.loaded,
            state.environment,
            state.seed_plan,
            state.group_labels,
        ):
            _collect_mutable_ids(obj, set(), found)
        fingerprints.append(found)
    for left in range(len(fingerprints)):
        for right in range(left + 1, len(fingerprints)):
            shared = fingerprints[left] & fingerprints[right]
            if shared:
                raise StateIsolationError(
                    f"实验组 {left} 与 {right} 共享 {len(shared)} 个可变对象引用"
                )


def assert_same_baseline(states: Sequence[ExperimentState]) -> str:
    """所有组从同一基线 S0 出发：初始状态哈希必须完全一致。"""
    if not states:
        raise ValueError("没有实验组可校验")
    hashes = [state.baseline_hash() for state in states]
    if len(set(hashes)) != 1:
        raise StateIsolationError(f"实验组初始状态哈希不一致: {hashes}")
    return hashes[0]


__all__ = [
    "StateIsolationError",
    "ExperimentState",
    "clone_state",
    "verify_isolation",
    "assert_same_baseline",
]
