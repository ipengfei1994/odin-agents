# -*- coding: utf-8 -*-
"""pytest 公共夹具：小规模参数 + 路径引导。

约定：单元测试一律用 N=60 / steps=30 的小模型（<0.1 s），
不放任何"跑完整实验"的用例；需要真数据的检查走 `scripts` 而非测试。
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from odin_g3_s1.config import Params  # noqa: E402


@pytest.fixture()
def small() -> Params:
    """无同配、小网络、短窗口的参数集（机制测试用）。"""
    return Params(N=60, homophily=0.0, ba_m=3, steps=30)


@pytest.fixture()
def small_pol() -> Params:
    """保留同配与恶意源的小网络（角色/抗拒测试用）。"""
    return Params(N=60, homophily=0.85, ba_m=3, steps=30)


def make(**kw) -> Params:
    base = dict(N=60, homophily=0.0, ba_m=3, steps=30)
    base.update(kw)
    return Params(**base)
