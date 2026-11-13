"""ODIN 真实/虚拟两条实验线共享的实验实现层。

本包不是实验本身，只提供：路径与版本引导、实验条件/运行计划、Bundle 契约、
逐轮仿真编排、指标与预警/治理评估、产物落盘与分析。
真实线在 ``research_space/real_data_test``，虚拟线在
``research_space/unreal_data_test``，两条线的输入适配器与结论边界严格分开。
"""
from __future__ import annotations

__version__ = "0.1.0"
CORE_VERSION = "odin_experiment_core@0.1.0"

__all__ = ["__version__", "CORE_VERSION"]
