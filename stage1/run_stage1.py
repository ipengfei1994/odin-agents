# -*- coding: utf-8 -*-
"""阶段 1 一键入口。

    python run_stage1.py design                    # 看规模、种子分配、预算账本（不跑）
    python run_stage1.py run  --exp A --seedset pilot      # 冒烟（5 个种子，非推断性）
    python run_stage1.py all  --exp A --seedset discovery  # 跑 + 分析 + 图 + 报告
    python run_stage1.py report --exp all                  # 只重装配报告

依赖：`../baseline/src`（只读）。若目录不同，设 ODIN_BASELINE_SRC=<...>/baseline/src
"""
from __future__ import annotations

import sys
from pathlib import Path

# Windows 控制台默认 cp936，打印 "−/Δ/≤" 等字符会 UnicodeEncodeError。
# 显式把标准流切到 UTF-8（VS Code / Windows Terminal 均可正常显示）。
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:      # pragma: no cover - 极老的流对象
            pass

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from odin_g3_s1.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
