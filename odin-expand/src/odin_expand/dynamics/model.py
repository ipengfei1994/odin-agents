"""Expand 的 ``DynamicsModel`` 实现：一个 ``run()`` 内部完成整段逐轮闭环。

对应架构 v0.2 §5.3 / Phase 5：不修改 odin-sim、不 monkey patch、不假装引擎
提供了逐步 hook。所有领域行为都在 Expand 内部调度并记录审计。
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import odin_foundation

from .. import __version__ as EXPAND_VERSION
from ..adapters.bundle import (
    ExpandTopology,
    bundle_to_initial_state,
    network_spec_from_bundle,
)
from ..adapters.outputs import build_run_output
from ..adapters.sim_types import make_capabilities, sim_version
from ..generators.scenario import generate_bundle
from ..plugins.metadata import (
    DYNAMICS_NAME,
    PLUGIN_VERSION,
    SIM_API_VERSION,
    compatibility_notes,
)
from .config import ExpandConfig
from .multidimensional_bc import ExpandSimulation

__all__ = ["DYNAMICS_NAME", "ExpandDynamics"]


class ExpandDynamics:
    """实现 odin-sim 公开协议 ``DynamicsModel``（结构化类型，不需要继承）。"""

    __odin_expand__ = True
    name = DYNAMICS_NAME

    def __init__(
        self,
        base_config: ExpandConfig | None = None,
        *,
        components: Mapping[str, str] | None = None,
    ) -> None:
        self.base_config = base_config
        self.last_bundle: Any = None
        self.last_config: ExpandConfig | None = None
        self.components = {
            "odin_expand": EXPAND_VERSION,
            "odin_foundation": odin_foundation.__version__,
            "odin_sim": sim_version() or "unavailable",
            **(components or {}),
        }

    @property
    def capabilities(self) -> Any:
        return make_capabilities(
            stepwise=False,
            multi_dim=True,
            requires_control=False,
            deterministic_given_seed=True,
        )

    def run(self, request: Any) -> Any:
        config = ExpandConfig.from_request(request, base=self.base_config)
        bundle = generate_bundle(
            seed=int(request.seed), config=config, components=self.components
        )
        self.last_bundle = bundle
        self.last_config = config
        manifest = bundle.manifest
        if manifest is None:
            raise RuntimeError("生成 Bundle 时未写入 RunManifest")
        state = bundle_to_initial_state(bundle)
        simulation = ExpandSimulation(
            config=config,
            state=state,
            run_id=manifest.run_id,
            components=self.components,
        )
        result = simulation.run()

        spec = network_spec_from_bundle(bundle, seed=int(request.seed))
        network = ExpandTopology().build(spec)
        meta: dict[str, Any] = {
            "network_hash": str(network.hash),
            "run_id": manifest.run_id,
            "config_id": str(getattr(request, "config_id", "")),
            "config_hash": config.config_hash(),
            "bundle_id": bundle.bundle_id,
            "seed": int(request.seed),
            "plugin_version": PLUGIN_VERSION,
            "expand_version": EXPAND_VERSION,
            "foundation_version": odin_foundation.__version__,
            "odin_sim_version": sim_version() or "unavailable",
            "sim_api_version": SIM_API_VERSION,
            "schema_version": odin_foundation.SCHEMA_VERSION,
            "capability_notes": compatibility_notes(),
            "policies": result.extras,
            "audit": result.audit.to_dict(),
        }
        return build_run_output(
            trajectory=result.trajectory,
            is_adv=state.is_adv,
            is_gov=state.is_gov,
            series_ord=result.series_ord,
            series_all=result.series_all,
            cost=result.cost,
            params=result.params,
            meta=meta,
            model_name=self.name,
        )
