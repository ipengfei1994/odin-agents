# -*- coding: utf-8 -*-
"""与阶段 0 baseline 的只读对接层。

stage1 **不复制** baseline 的机制实现，只引用其中四个自洽模块：

    odin_g3.topology  —— 网络生成与布点（同一 seed 必须得到同一张图）
    odin_g3.metrics   —— extreme / joint / backfire 的口径（唯一口径来源）
    odin_g3.analysis  —— t 分位数、Wilson 区间（统计口径）
    odin_g3.config    —— 参数默认值（对锚用）

理由：阶段 1 的结论必须与阶段 0 逐项可比。如果重新实现网络或指标，
"cross 比 direct 好 0.26" 这句话就不在同一条尺子上了。

约定
----
- 只 import `config / topology / metrics / analysis`。**不要** import
  `odin_g3.runner`（它依赖 baseline 的 CONFIGS，stage1 不需要）与
  `odin_g3.plots`（会拉起 matplotlib 后端）。
- 若 `baseline/` 不在预期位置，可用环境变量 `ODIN_BASELINE_SRC` 指定
  `baseline/src` 的绝对路径。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

__all__ = ["BASE_SRC", "config", "topology", "metrics", "analysis"]

_ENV_VAR = "ODIN_BASELINE_SRC"


def _candidates() -> list[Path]:
    here = Path(__file__).resolve()
    # .../stage1/src/odin_g3_s1/_baseline.py -> parents[3] = 仓库根
    root = here.parents[3]
    out = [
        root / "baseline" / "src",
        Path.cwd() / "baseline" / "src",
        Path.cwd().parent / "baseline" / "src",
    ]
    env = os.environ.get(_ENV_VAR)
    if env:
        out.insert(0, Path(env))
    return out


def _ensure() -> Path:
    for cand in _candidates():
        if (cand / "odin_g3" / "config.py").is_file():
            resolved = str(cand.resolve())
            if resolved not in sys.path:
                sys.path.insert(0, resolved)
            return Path(resolved)
    tried = "\n  ".join(str(c) for c in _candidates())
    raise ImportError(
        "stage1 需要阶段 0 的 baseline 源码（只读引用网络生成与指标定义）。\n"
        f"已尝试：\n  {tried}\n"
        f"可用环境变量 {_ENV_VAR} 指向 baseline/src 的绝对路径。"
    )


BASE_SRC = _ensure()

import odin_g3.analysis as analysis  # noqa: E402
import odin_g3.config as config  # noqa: E402
import odin_g3.metrics as metrics  # noqa: E402
import odin_g3.topology as topology  # noqa: E402
