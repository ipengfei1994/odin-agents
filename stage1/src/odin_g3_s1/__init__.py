# -*- coding: utf-8 -*-
"""odin_g3_s1：G3 阶段 1 仿真与推断包（跨维桥接的机制与边界）。

目录约定
--------
config   参数与干预配置（唯一事实来源）
model    动力学内核（baseline 机制 + 三个可关开关 + 中介量埋点）
metrics  指标层（baseline 口径 re-export + 时间/中介量）
design   实验设计（cell × seed，四张设计卡）
runner   执行与落盘（逐次运行一行）
stats    推断工具箱（配对、等价、趋势、阈值、RMST）
exp_a/b/c/d  四组实验的分析与判定
plots    图表
report   报告装配
cli      命令行入口

依赖：baseline/src（只读引用网络生成与指标口径）。
"""
from .config import MODEL_VERSION, PREREG_ID, Config, Params

__all__ = ["MODEL_VERSION", "PREREG_ID", "Config", "Params"]
