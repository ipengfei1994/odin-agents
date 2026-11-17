"""M10 策略插件清单与闭环配置的加载（独立于 M01 实验组 arms）。

Sprint 5 只装配单臂闭环；``configs/governance/loop_config.yaml`` 不属于 M01
``ExperimentConfigFile.governance.arms``，因此不会改变既有输入 manifest 的文件集合
（实验组工厂 M11 属于 Sprint 6）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from odin_social.inputs import ConfigLoader, GovernanceConfigFile, GovernanceLoopConfig
from odin_social.inputs.manifest import canonical_json, sha256_text

from .policies import GovernancePolicy, build_policies

DEFAULT_LOOP_CONFIG = "configs/governance/loop_config.yaml"


@dataclass
class GovernanceSetup:
    """闭环调度口径 + 各策略独立配置 + 整体配置哈希。"""

    loop: GovernanceLoopConfig
    policy_configs: dict[str, GovernanceConfigFile]
    config_hash: str

    def policies(self) -> dict[str, GovernancePolicy]:
        return build_policies(self.policy_configs)

    def policy(self, policy_id: str) -> GovernancePolicy:
        policies = self.policies()
        if policy_id not in policies:
            raise KeyError(f"策略清单中没有 {policy_id}")
        return policies[policy_id]


def load_governance_setup(
    path: str | Path = DEFAULT_LOOP_CONFIG,
    project_root: str | Path | None = None,
) -> GovernanceSetup:
    """加载闭环配置与所有被引用的策略配置，并生成可追溯的 ``config_hash``。"""
    config_path = Path(path).resolve()
    root = (
        Path(project_root).resolve()
        if project_root is not None
        else config_path.parents[2]
    )
    loader = ConfigLoader(base_dir=root)
    loop_data = loader.load_file(config_path)
    loop = GovernanceLoopConfig.model_validate(loop_data)

    payload: dict[str, Any] = {"loop": loop_data, "policies": {}}
    policy_configs: dict[str, GovernanceConfigFile] = {}
    for ref in loop.policies:
        data = loader.load_file(ref.path)
        config = GovernanceConfigFile.model_validate(data)
        if config.strategy_id != ref.strategy_id:
            raise ValueError(
                f"策略 {ref.policy_id} 声明 strategy_id='{ref.strategy_id}'，"
                f"配置文件中为 '{config.strategy_id}'"
            )
        policy_configs[ref.policy_id] = config
        payload["policies"][ref.policy_id] = data

    return GovernanceSetup(
        loop=loop,
        policy_configs=policy_configs,
        config_hash=sha256_text(canonical_json(payload)),
    )


__all__ = ["DEFAULT_LOOP_CONFIG", "GovernanceSetup", "load_governance_setup"]
