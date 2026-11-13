# research_space

架构文档里的研究工作区（odin-research）放在这个目录。`experiment_core/bootstrap.py` 用文件夹名 `research_space` 定位工作区，请保持这个名字。

这里只有实验代码和配置。采集快照、构造结果、逐 Run 轨迹分别在仓库根的 `data/` 和 `output/`，这两处不入库。

| 目录 | 做什么 | 不做什么 |
| --- | --- | --- |
| [experiment_core/](experiment_core/__init__.py) | 两条实验线共用的导入、编排、指标、落盘 | 不读取真实帖子，也不生成虚拟世界 |
| [heihe_structure/](heihe_structure/README.md) | 把本机小黑盒快照收成表、基线和 Bundle | 不跑仿真，不补意见值 |
| [unreal_data_test/](unreal_data_test/README.md) | 纯虚拟线：自己构造输入，再仿真 | 不读真实采集 |
| [real_data_test/](real_data_test/README.md) | R / H 线：只读结构化真实数据 | R 线在投影完成前不仿真 |

从仓库根目录跑。命令和 Gate 见 [README.zh-CN.md](../README.zh-CN.md) 第 2 节。
