"""小黑盒 topic-779045 快照的结构化数据构造管线（ODIN R 线 + V 线输入构造）。

设计依据：ODIN 完整仿真实验设计与阶段实施路线图 v0.3。
只做「数据准入 / 结构化 / 经验基线 / 合成群体初始化 / 纯虚拟场景生成」，
不做立场投影、人工标注、预警建模或仿真运行。

odin-foundation 的定位在 ``foundation.py`` 中完成，可用环境变量
``ODIN_FOUNDATION_SRC`` 或命令行 ``--foundation-src`` 指定其 src 目录。
"""
__version__ = "0.1.0"
__all__ = ["__version__"]
