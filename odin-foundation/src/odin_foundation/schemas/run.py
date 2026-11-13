"""运行 Manifest：配置哈希、seed、组件版本与数据版本。

只登记「这次运行由什么产生」，不解释研究含义，也不存放原始数据集。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..provenance.models import Provenance
from ..utilities.time import utc_now_iso
from .base import VersionedRecord, as_record

__all__ = ["RunManifest"]


@dataclass
class RunManifest(VersionedRecord):
    run_id: str
    config_hash: str
    seed: int | None = None
    created_at: str = field(default_factory=utc_now_iso)
    components: dict[str, str] = field(default_factory=dict)
    """组件版本，例如 ``{"odin_foundation": "0.1.0", "odin_expand": "0.1.0",
    "odin_sim": "0.1.0"}``；commit 可写成 ``"<name>_commit"`` 键。"""
    data_versions: dict[str, str] = field(default_factory=dict)
    schema_versions: dict[str, str] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)
    group: str | None = None
    pair_id: str | None = None
    notes: str | None = None
    provenance: Provenance | None = None

    FIELD_DECODERS = {"provenance": as_record(Provenance)}

    @classmethod
    def create(
        cls,
        config: Mapping[str, Any],
        *,
        seed: int | None = None,
        components: Mapping[str, str] | None = None,
        data_versions: Mapping[str, str] | None = None,
        group: str | None = None,
        pair_id: str | None = None,
        salt: str = "",
    ) -> RunManifest:
        """由规范配置构造 Manifest；``run_id`` 只由配置、seed、组件版本决定。"""
        from ..experiments.config import config_hash  # 局部导入避免包循环
        from ..experiments.run import make_run_id

        cfg_hash = config_hash(config, salt=salt)
        return cls(
            run_id=make_run_id(config, seed=seed, components=components, salt=salt),
            config_hash=cfg_hash,
            seed=seed,
            created_at=utc_now_iso(),
            components=dict(components or {}),
            data_versions=dict(data_versions or {}),
            schema_versions={"odin_foundation": "1.0.0"},
            params=dict(config),
            group=group,
            pair_id=pair_id,
        )

    def with_component(self, name: str, version: str) -> RunManifest:
        self.components[name] = version
        return self
