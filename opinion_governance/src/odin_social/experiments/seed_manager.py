"""M11：随机种子与独立子流管理（共同随机数 CRN 设计）。

同一 repeat 内的所有实验组共享同一份 ``SeedPlan``：
网络生成、意见初始化、Feed 抽样、治理与意见更新各自使用独立子流，
且配对组之间完全相同的外生随机输入；不同 repeat 之间种子不同，
用于估计均值、样本标准差与标准误（Sprint 6 专文 §10.3）。
"""

from __future__ import annotations

from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from odin_social.inputs.manifest import canonical_json, sha256_text

STREAMS: tuple[str, ...] = (
    "network",
    "opinion_init",
    "feed_sampling",
    "governance",
    "opinion_update",
)
DERIVATION_RULE = (
    "int(sha256(canonical_json([master_seed, repeat_index, stream]))[:16], 16)"
)


def derive_seed(master_seed: int, repeat_index: int, stream: str) -> int:
    """按用途派生互不相关的子流种子；同一三元组永远得到同一个值。"""
    if stream not in STREAMS:
        raise ValueError(f"未知随机子流 {stream!r}；可用: {list(STREAMS)}")
    digest = sha256_text(
        canonical_json([int(master_seed), int(repeat_index), stream])
    )
    return int(digest[:16], 16)


class SeedPlan(BaseModel):
    """一次实验重复的完整种子清单（写入 run_metadata / experiment_manifest）。"""

    model_config = ConfigDict(extra="forbid")

    master_seed: int
    repeat_index: int = Field(ge=0)
    streams: dict[str, int]
    derivation: str = DERIVATION_RULE

    def seed(self, stream: str) -> int:
        if stream not in self.streams:
            raise ValueError(f"种子清单缺少子流 {stream}")
        return int(self.streams[stream])

    def as_bundle(self) -> dict[str, Any]:
        """映射回 M00 ``SeedBundle`` 的字段结构。"""
        return {
            "network": self.seed("network"),
            "opinion_init": self.seed("opinion_init"),
            "feed_sampling": self.seed("feed_sampling"),
            "governance": self.seed("governance"),
            "extra": {"opinion_update": self.seed("opinion_update")},
        }


class SeedManager:
    """把显式种子列表 / repeat_count 转成一组可复现的 ``SeedPlan``。"""

    def __init__(
        self,
        seeds: Sequence[int] | None = None,
        *,
        repeat_count: int = 1,
        master_seed: int = 2026,
    ) -> None:
        if seeds:
            values = [int(seed) for seed in seeds]
            if len(values) != len(set(values)):
                raise ValueError("实验重复种子必须互不相同")
            self.master_seeds = values
        else:
            if repeat_count < 1:
                raise ValueError("repeat_count 必须 >= 1")
            self.master_seeds = [int(master_seed) + index * 9973 for index in range(repeat_count)]
        self.repeat_count = len(self.master_seeds)

    def plans(self) -> list[SeedPlan]:
        return [
            SeedPlan(
                master_seed=master_seed,
                repeat_index=index,
                streams={
                    stream: derive_seed(master_seed, index, stream) for stream in STREAMS
                },
            )
            for index, master_seed in enumerate(self.master_seeds)
        ]


__all__ = [
    "STREAMS",
    "DERIVATION_RULE",
    "SeedPlan",
    "SeedManager",
    "derive_seed",
]
