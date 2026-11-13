"""插件命名、版本与 API 兼容性声明。

注册名唯一且带 ``-v1`` 后缀，避免与 ODIN-Sim 内建模型/指标静默冲突。
"""
from __future__ import annotations

from typing import Any

__all__ = [
    "DYNAMICS_NAME",
    "FOUNDATION_MIN_VERSION",
    "METRIC_NAMES",
    "PLUGIN_VERSION",
    "SIM_API_VERSION",
    "TOPOLOGY_NAME",
    "compatibility_notes",
    "plugin_metadata",
]

PLUGIN_VERSION = "0.1.0"
SIM_API_VERSION = "0.1.0"
FOUNDATION_MIN_VERSION = "0.1.0"

DYNAMICS_NAME = "expand-multidim-v1"
TOPOLOGY_NAME = "expand-blocks-v1"
METRIC_NAMES: tuple[str, ...] = (
    "expand.polarization",
    "expand.extreme_share",
    "expand.warning_lead",
    "expand.governance_effect",
)


def plugin_metadata() -> dict[str, Any]:
    return {
        "plugin_version": PLUGIN_VERSION,
        "sim_api_version": SIM_API_VERSION,
        "foundation_min_version": FOUNDATION_MIN_VERSION,
        "dynamics": DYNAMICS_NAME,
        "topology": TOPOLOGY_NAME,
        "metrics": list(METRIC_NAMES),
    }


def compatibility_notes() -> list[str]:
    """如实在运行产物中标注「哪些能力是引擎原生、哪些是模型内部闭环」。"""
    return [
        "通过 ODIN-Sim 公开注册表挂载 DynamicsModel / TopologyModel / Metric，未修改 odin-sim/src。",
        (
            "odin-sim v0.1.0 的公共协议只有 run()/build()/compute()，没有逐步 hook；"
            "Feed、Agent、预警、治理的逐轮闭环封装在 Expand 的 DynamicsModel.run() 内部。"
        ),
        "预警只读取当前与历史状态；治理动作只经 ActionEnvelope 提交，由模型显式应用。",
        "当前源码版本没有内建 ODIN_PLUGINS 加载器，见 runners/cli 的非侵入式桥接说明。",
    ]
