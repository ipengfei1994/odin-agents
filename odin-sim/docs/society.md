# 规则社会（society-v1）

1000 名居民的规则意见模型，动力学在 `odin_sim.society`。ODIN-Sim 的协议、实验执行器和拓扑生成器没有改；`society-v1` 只把 `RunRequest` 译成这份配置，再把轨迹译成 `RunOutput`。

这一版的总体层是三类 agent。数值型负责规则更新和基础信息判断。认知型的接口已留下，`cognitive.backend` 只能是 `none`，不会调用语言模型，也不会把没发生的调用记成一次判断。治理型在 `governance.enabled`，默认关闭。平台请求里的 `mode=direct` 或非零 `beta_gov` 会报错：这两个字段不是这里的治理开关。

治理打开之后的顺序是固定的：低代价预警直接执行；高代价预警必须先有预测、再有代价判断；已经大规模极化时，低代价也不能跳过这两步。预测默认是最近两个观测的线性外推，外推结果回到预警线以下就不执行。默认关闭、且没有信息事件时，轨迹与只跑数值型规则相同。

职业、性别和年龄不写入初始意见，也不决定连边。画像只在 `trait_influence.enabled` 打开时，按显式系数影响固执程度和置信半径，默认关闭。

## 运行

在 `odin-sim/` 下：

```bash
PYTHONPATH=src python -m odin_sim.society --seed 1 --set experiment.steps=20 dynamics.model=extended network.kind=layered
python -m odin_sim.cli sweep --config configs/society/rule_baselines.json --out results/society_rule --metrics all
```

默认配置是 `configs/society/default.json`。人物表路径相对仓库根目录，默认 `data/person_model.csv`。

`placement` 选择网络：`layered`、`ba`、`ws`、`sbm`、`er`、`ring`。
`scenario` 选择初始意见分布：`centered`、`wide`、`polarized`。
`mode` 选择规则：`degroot`、`hk`、`extended`，或者 `none`（沿用 JSON 里的 `dynamics.model`）。

`society.summary` 同时给出极端比例、联合极端、分歧（离全体均值的距离）和身份社区分离。这几项不是同一个现象。
`society.network` 给出平均度、模块度、跨社区边比例、连通片和平均路径长度（最大连通片不超过 250 人时是精确值，更大时是 40 个等距起点的平均值）。

指标 `society.*` 只作用于 `society-v1`。参考模型和 G3 的指标不会套到这组取值在 [-1, 1] 的三维轨迹上。

信息流上的实验一到实验四不走这条默认社会循环。它们在 `feed_run.py`：同一份推送上比较原样写入、大步混入最初意见，以及要不要追加治理帖。2026-11-06 这一轮又让计算层按人格缩小步子，评论每人每天最多再补 6 条，改写贴追逐前作的评论率。说明和终态在仓库的 `docs/四组实验_计算层与流量追逐.md`。

各层交什么数据、两条循环怎么接线，写在 `docs/社会网络框架_层级与接口.md`。四组这一轮的数据变换和输出字段写在 `docs/4组实验-数据-技术补足.md`。治理门的锁定值写在 `docs/信息流治理_规格.md`。
