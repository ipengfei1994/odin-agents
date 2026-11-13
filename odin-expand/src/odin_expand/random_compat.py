"""Expand 内部统一使用的随机流入口（基于 Foundation 的可复现工具）。

所有组件都从主 seed 派生独立子流；同一 (config, seed) 下，某个组件多抽一次
随机数不会改变其他组件的序列。
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

from odin_foundation.random import SeedStream, derive_seed

__all__ = ["SeedStreamProtocol", "component_seed", "component_streams", "init_stream"]


@runtime_checkable
class SeedStreamProtocol(Protocol):
    """各插件模块只依赖这个最小随机流接口。"""

    label: str

    def random(self) -> float: ...
    def uniform(self, a: float, b: float) -> float: ...
    def gauss(self, mu: float = 0.0, sigma: float = 1.0) -> float: ...
    def bernoulli(self, p: float) -> bool: ...
    def randint(self, a: int, b: int) -> int: ...
    def randrange(self, stop: int) -> int: ...
    def choice(self, seq: Sequence[Any]) -> Any: ...
    def sample(self, seq: Sequence[Any], k: int) -> list[Any]: ...
    def shuffle(self, seq: list[Any]) -> None: ...
    def spawn(self, label: str, *, salt: str = "") -> SeedStreamProtocol: ...


def component_seed(master_seed: int, config_hash: str) -> int:
    return derive_seed(master_seed, "expand", config_hash)


def component_streams(
    master_seed: int, config_hash: str, names: Sequence[str]
) -> dict[str, SeedStream]:
    """按名称派生互不干扰的随机流。"""
    root_seed = component_seed(master_seed, config_hash)
    root = SeedStream(root_seed, label="expand", master=root_seed)
    return {name: root.spawn(name) for name in names}


def init_stream(master_seed: int, init_signature: str) -> SeedStream:
    """只由「主 seed + 初始状态结构签名」派生的初始化流。

    治理剂量、预警阈值等干预参数不参与，保证配对实验从相同初始状态分叉。
    """
    seed = derive_seed(master_seed, "expand-init", init_signature)
    return SeedStream(seed, label="init", master=seed)
