"""可复现随机性：主 seed、分组件子种子、独立随机流与抽样记录。

子种子由 ``sha256`` 内容派生（不依赖 Python 内置 ``hash``，跨进程/跨平台稳定）；
每个组件拿到独立 ``random.Random`` 流，避免「在 A 组件多抽一次随机数就改变 B
组件结果」。这也让「同 seed 的干预/对照从同一初始状态分叉」成为可能。
"""
from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ..utilities.hashing import canonical_json, sha256_text

__all__ = [
    "SamplingLog",
    "SeedStream",
    "derive_seed",
    "reproducible_stream",
    "spawn_seeds",
]

_SEED_SPACE = 2**32


def derive_seed(master: int | str, *parts: Any) -> int:
    """由主种子与任意标签派生稳定的 32 位子种子。"""
    payload = canonical_json({"master": str(master), "parts": [str(p) for p in parts]})
    return int(sha256_text(payload)[:8], 16) % _SEED_SPACE


def spawn_seeds(
    master: int | str, names: Sequence[str], *, salt: str = ""
) -> dict[str, int]:
    if len(set(names)) != len(names):
        raise ValueError("随机流名称不能重复")
    return {name: derive_seed(master, salt, name) for name in names}


@dataclass
class SamplingLog:
    """抽样记录：只登记「哪个流做了什么抽样」，不改变随机性。"""

    entries: list[dict[str, Any]] = field(default_factory=list)

    def append(self, stream: str, operation: str, result: Any, **extra: Any) -> None:
        self.entries.append({
            "index": len(self.entries),
            "stream": stream,
            "operation": operation,
            "result": result,
            **extra,
        })

    def to_dict(self) -> dict[str, Any]:
        return {"n_samples": len(self.entries), "entries": list(self.entries)}

    def clear(self) -> None:
        self.entries.clear()


class SeedStream:
    """具名独立随机流。所有抽样方法都可通过 ``log`` 留痕。"""

    def __init__(
        self,
        seed: int,
        *,
        label: str = "root",
        master: int | str | None = None,
        log: SamplingLog | None = None,
    ) -> None:
        self.seed = int(seed)
        self.label = label
        self.master = self.seed if master is None else master
        self.log = log
        self._rng = random.Random(self.seed)

    def __repr__(self) -> str:
        return f"SeedStream(label={self.label!r}, seed={self.seed})"

    def _record(self, operation: str, result: Any) -> Any:
        if self.log is not None:
            self.log.append(self.label, operation, result)
        return result

    def spawn(self, label: str, *, salt: str = "") -> SeedStream:
        """派生新的独立子流；同名同 salt 得到同一种子。"""
        return SeedStream(
            derive_seed(self.master, salt, self.label, label),
            label=f"{self.label}/{label}" if self.label != "root" else label,
            master=self.master,
            log=self.log,
        )

    def random(self) -> float:
        return self._record("random", self._rng.random())

    def uniform(self, a: float, b: float) -> float:
        return self._record("uniform", self._rng.uniform(a, b))

    def gauss(self, mu: float = 0.0, sigma: float = 1.0) -> float:
        return self._record("gauss", self._rng.gauss(mu, sigma))

    def randint(self, a: int, b: int) -> int:
        return self._record("randint", self._rng.randint(a, b))

    def randrange(self, stop: int) -> int:
        return self._record("randrange", self._rng.randrange(stop))

    def choice(self, seq: Sequence[Any]) -> Any:
        return self._record("choice", self._rng.choice(list(seq)))

    def choices(self, seq: Sequence[Any], k: int) -> list[Any]:
        return self._record("choices", self._rng.choices(list(seq), k=k))

    def sample(self, seq: Sequence[Any], k: int) -> list[Any]:
        return self._record("sample", self._rng.sample(list(seq), k))

    def shuffle(self, seq: list[Any]) -> None:
        self._rng.shuffle(seq)
        self._record("shuffle", list(seq))

    def bernoulli(self, p: float) -> bool:
        if not 0.0 <= p <= 1.0:
            raise ValueError("概率 p 必须在 [0, 1]")
        return bool(self._record("bernoulli", self._rng.random() < p))

    def get_state(self) -> Any:
        return self._rng.getstate()

    def set_state(self, state: Any) -> None:
        self._rng.setstate(state)


def reproducible_stream(master: int | str, *parts: Any,
                        log: SamplingLog | None = None) -> SeedStream:
    """便捷入口：由主种子 + 标签直接拿到一条可复现流。"""
    label = "/".join(str(part) for part in parts) or "root"
    return SeedStream(derive_seed(master, *parts), label=label,
                      master=master, log=log)
