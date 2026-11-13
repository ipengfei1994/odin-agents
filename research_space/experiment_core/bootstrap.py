"""路径、依赖与版本引导。

三个工程按 src 布局放在同一工作区，但未必已 ``pip install -e``；这里统一把
它们的 ``src`` 目录加入 ``sys.path``，使实验脚本可以直接用工作区解释器运行。
不复制任何底座源码，也不修改三个工程。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
RESEARCH_SPACE = WORKSPACE_ROOT / "research_space"
DETERMINISTIC_TIMESTAMP = "1970-01-01T00:00:00+00:00"

_REQUIRED_PACKAGES = ("odin_foundation", "odin_sim", "odin_expand")


def setup_imports(*extra_src: str | Path) -> dict[str, str]:
    """把依赖包与实验代码目录加入 ``sys.path``，返回组件版本。"""
    roots = [
        WORKSPACE_ROOT / "odin-foundation" / "src",
        WORKSPACE_ROOT / "odin-sim" / "src",
        WORKSPACE_ROOT / "odin-expand" / "src",
        RESEARCH_SPACE,
        *(Path(item).resolve() for item in extra_src),
    ]
    for root in roots:
        text = str(root)
        if root.is_dir() and text not in sys.path:
            sys.path.insert(0, text)
    missing = [name for name in _REQUIRED_PACKAGES if _find_spec(name) is None]
    if missing:
        raise RuntimeError(
            f"无法导入 {missing}；请确认工作区内存在 odin-foundation / odin-sim / "
            "odin-expand 的 src 目录，或已在当前解释器安装这三个包"
        )
    import odin_expand
    import odin_foundation
    import odin_sim

    return {
        "odin_foundation": odin_foundation.__version__,
        "odin_sim": odin_sim.__version__,
        "odin_expand": odin_expand.__version__,
        "odin_experiment_core": __version__,
    }


def _find_spec(name: str) -> Any | None:
    from importlib.util import find_spec

    try:
        return find_spec(name)
    except (ImportError, ValueError):
        return None


def workspace_path(relative: str | Path) -> Path:
    """把配置中的相对路径解析到工作区；拒绝绝对路径与目录穿越。"""
    path = Path(relative)
    if path.is_absolute():
        raise ValueError(f"配置中不允许绝对路径：{relative}")
    resolved = (WORKSPACE_ROOT / path).resolve()
    if WORKSPACE_ROOT.resolve() not in resolved.parents and resolved != WORKSPACE_ROOT.resolve():
        raise ValueError(f"路径超出工作区：{relative}")
    return resolved


def environment_snapshot(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """调用 odin-sim 的复现性快照；采集不到的事实由底座记为 unknown。"""
    from odin_sim.reproducibility import snapshot

    return snapshot(
        packages=("numpy", "plotly", "pyarrow"),
        cwd=WORKSPACE_ROOT,
        extra={"experiment_core": __version__, **(extra or {})},
    )


def register_expand_plugin() -> dict[str, Any]:
    """通过公开注册表挂载 odin-expand，并把挂载事实写入实验 manifest。"""
    from odin_expand.plugins.odin_sim_plugin import register

    return dict(register(overwrite=False))


def registry_state() -> dict[str, Sequence[str]]:
    from odin_expand.adapters.sim_types import registry_names

    return {key: list(value) for key, value in registry_names().items()}
