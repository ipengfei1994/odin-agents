# ODIN Expand

可挂载到 `odin-sim` 的**外挂扩展包**（架构 `ODIN_独立通用底座与外挂扩展分离架构_v0.2.md`）。

```text
odin-foundation  ←  odin-expand  →  odin-sim（公开协议 / 注册表）
```

- 通过包依赖使用 `odin-foundation`，**不复制**任何通用 Schema / I/O / 随机性代码。
- 通过 `odin-sim` 的 `DYNAMICS` / `TOPOLOGY` / `METRICS` 注册表挂载，**不修改** `odin-sim/src`。
- 研究数据、实验配置与运行产物属于 `odin-research` 工作区，不写进本仓库。

## 安装

三个工程放在同一工作区、共用虚拟环境，但保持独立目录与版本：

```bash
pip install -e ../odin-foundation
pip install -e ../odin-sim
pip install -e .
# 或：pip install -e ".[dev]"
```

要求 Python 3.12+、`numpy>=2`。`pytest` 需要 `.venv/Scripts/python.exe -m pytest`。

## 快速开始

```bash
# 1. 只设置环境变量即可挂载（由 Expand 的桥接层读取）
export ODIN_PLUGINS="odin_expand.plugins.odin_sim_plugin"
odin-expand models                 # 列出注册表中的模型/拓扑/指标

# 2. 通过 Sim 的 sweep 运行（自动加载本包插件）
odin-expand sweep --config configs/example_sweep.json --out ./runs/demo \
    --metrics expand.polarization,expand.warning_lead,expand.governance_effect

# 3. 直接运行一次，产物写入研究工作区（不在源码仓库内）
odin-expand run --seed 7 --n-agents 40 --n-steps 25 --beta-gov 0.6 --tau 5 \
    --out ./runs/single

# 4. 最小端到端自检
odin-expand smoke
```

也可以把 `ODIN_PLUGINS` 指向独立 `.py` 路径：

```bash
export ODIN_PLUGINS="/abs/path/odin-expand/src/odin_expand/plugins/odin_sim_plugin.py"
```

### 关于 `ODIN_PLUGINS` 的重要说明

设计稿 §5.1 描述的是含内建 `ODIN_PLUGINS` 加载器的更新版本；**本工作区的
`odin-sim` v0.1.0 源码中没有该加载器**（`model/__init__.py` 只注册内建模型，
`cli.py` 也没有 `models` 子命令）。为遵守「不修改 odin-sim」的约束，本包在
`plugins/loader.py` 提供等价实现：读取 `ODIN_PLUGINS`、支持模块名与 `.py` 路径、
调用 `register()`、失败时给出明确错误。

因此：

- `odin-expand models` / `sweep` / `sim` 会先执行该桥接层，再委托给 Sim CLI；
- `odin-expand sim ...` 在**未设置** `ODIN_PLUGINS` 时不注入任何插件，原始 Sim 行为不变；
- 若将来上游 Sim 增加原生加载器，只需不再调用 `bootstrap()`，插件入口文件无需改动。

## 模块地图

| 目录 | 职责 |
|---|---|
| `plugins/` | `odin_sim_plugin.py` 的 `register()`、元数据、版本/API 兼容性声明、`ODIN_PLUGINS` 加载器 |
| `adapters/` | Foundation `CanonicalBundle` ↔ `RunRequest` / `NetworkSpec` / `Network` / `RunOutput` |
| `generators/` | 虚拟 Agent / 议题 / 多维意见 / 内容 / 网络生成器 |
| `dynamics/` | 配置、多维 BC/HK + FJ + 吸引排斥 + 跨维耦合、`DynamicsModel.run()` 包装器 |
| `feed/` | 时间序 / 同质性 / 热度排序与曝光机会 |
| `agents/` | 规则 Agent、LLM Agent 接口（不绑定任何 Provider SDK） |
| `warning/` | 风险特征、阈值预警、离线阈值校准、提前量评估 |
| `governance/` | 跨群桥接策略、`ActionEnvelope`、动作预算、动作应用边界 |
| `domain_metrics/` | 极化、极端占比、预警提前量、治理配对效应指标 |
| `runners/` | 直接运行、产物落盘、CLI |
| `configs/` | 可复用的扩展默认配置与示例 sweep（不含课题私有数据） |

## 能力边界（如实标记）

`odin-sim` v0.1.0 的公共协议只有 `run()` / `build()` / `compute()`，没有
`initialize()` / `step()` / `observe()` / `apply_action()` 等一等公民逐步 hook。
因此第一版把 **Feed → Agent → 预警 → 治理 → 意见更新** 的整段逐轮闭环封装在
`ExpandDynamics.run()` 内部，并在 `RunOutput.meta.capability_notes` 中标注：

- 预警只读取当前与历史状态，不窥探未来；
- 治理策略只提交 `ActionEnvelope`，经 `apply_actions()` 显式作用于状态，留审计链；
- `capabilities.stepwise=False`、`sim_native_stepwise=False`；
- 需要引擎原生调度多个外部组件时，应单独向上游提出 stepwise API 需求，不用 monkey patch。

## 可复现性

- 初始状态由 `(seed, init_signature)` 派生，随机流由 `(seed, random_signature)` 派生；
  治理剂量 `beta_gov` / 起始轮 `tau` 不参与二者，保证配对实验从同一初始状态分叉。
- 轨迹哈希沿用引擎口径 `sha1(traj.tobytes())[:16]`，网络哈希沿用 `sha1(src+dst)[:16]`。
- 每次运行记录 Run ID、配置哈希、seed、Foundation/Expand/Sim 版本、审计链与动作开销。
- `odin-expand smoke` 检查同 seed 哈希一致、不同 seed 有差异、配对初始状态一致、
  治理剂量响应、Bundle 校验、审计链完整、序列长度一致。

## 验证与回归

本次开发已用临时测试完成验证（配置、生成器、适配器、动力学、插件挂载、指标、
CLI 等 51 项），并通过 ruff 静态检查；真实 `odin-sim sweep` 6/6 运行成功、重跑
6/6 命中跳过。按项目约定，**测试代码在验证完成后不随工程保留**，`tests/` 仅
保留目录占位。

随包可用的持续自检：

```bash
ruff check src                 # 静态检查
odin-expand smoke              # 可复现性、配对初始状态、治理剂量响应、审计链自检
odin-expand models             # 插件挂载检查
```

如需回归，可在 `tests/` 临时重建用例后运行 `pytest -q`。
