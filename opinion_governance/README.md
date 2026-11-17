# ODIN 社会网络意见演化仿真平台

> 下游仿真工程，对应 `设计/ODIN_分模块开发实施文档_v1.0.md`。
> 本目录即实施文档中建议放置于协作方目录 `partner/opinion_governance/` 的工程；
> 在本工作区内以工程根 `opinion_governance/` 的形式落地，不改动上游 Persona / Agent Runtime 交付。

## 当前进度

- [x] Sprint 1：公共结构与输入底座
  - [x] M00 公共接口与数据契约（`src/odin_social/contracts/`）
  - [x] M01 输入与配置管理（`src/odin_social/inputs/`）
  - [x] 输入版本 / 哈希 manifest
  - [x] 每个核心 Schema 的合法 / 非法样例与单元测试
- [x] Sprint 2：Agent、初始意见与网络
  - [x] M02 Persona / Agent 适配（只读哈希校验、Mock 与上游 Runtime 两种适配器）
  - [x] M02 双模型后端：本机 Ollama / 其他 OpenAI 兼容模型
  - [x] M03 初始意见生成（高斯混合等）与 S0 初始状态快照
  - [x] M04 网络生成、Network Snapshot、基础统计与网络事件
  - [x] S0 保存 / 加载与 Persona 哈希不变验证
- [x] Sprint 3：平台和 Feed
  - [x] M05 内容数据结构、动作执行器、平台事件日志（`src/odin_social/platform/`）
  - [x] M06 关注流候选、时间排序、曝光记录与逐条对齐校验（`src/odin_social/feed/`）
  - [x] Mock Agent 看到帖子并发出社交动作、平台执行并记录事件的联调测试
- [x] Sprint 4：意见演化和极化测量
  - [x] M07 数学引擎统一接口、DeGroot / 多维 HK、意见范围校验与更新日志（`src/odin_social/opinion/`）
  - [x] M08 指标注册表、公式版本记录与第一版指标组（`src/odin_social/analysis/`）
  - [x] P0 / 逐轮 Pt 时间序列、多轮仿真驱动与 CLI（`src/odin_social/simulation.py`）
  - [x] 单元 / 集成测试：确定性、范围校验、单峰双峰诊断、公式版本历史保留
- [x] Sprint 5：预警和治理
  - [x] M09 滚动均值 / OLS 斜率 / 固定 ddof 方差 / AC1、窗口不足状态与规则引擎（`src/odin_social/warning/`）
  - [x] M10 `no_op`、`exposure_diversification`、`bridge_contact`、`counter_speech` 与动作生命周期日志（`src/odin_social/governance/`）
  - [x] M08 → M09 → M10 → M06 最小闭环驱动与 `run-governance` CLI
  - [x] 生效轮次、持续时长、幂等、before/after 环境哈希与反馈分项的验证测试
- [x] Sprint 6：实验对照与训练数据
  - [x] M11 状态复制、实验组工厂、独立随机子流与多 seed 重复（`src/odin_social/experiments/`）
  - [x] 统一轮次调度：M06 → M02/M05 → M07 → M08 → M09 → M10 与配对组间比较
  - [x] M12 追加式全链路记录、原始快照引用与稳定 schema 的 Parquet 导出（`src/odin_social/storage/`）
  - [x] M13 Transition Builder、反馈窗口、`(s_t, a_t, r_t, s_{t+1}, done)` 与 JSONL/Parquet（`src/odin_social/dataset/`）
  - [x] `run-experiment` CLI、最小端到端配置（20 Agent / 2 维 / 30 轮 / 5 seed）与 IT-12～IT-14 测试

Sprint 3 交接说明见 `设计/交接/Sprint3_平台与Feed_交接文档.md`；Sprint 4 交接说明见
`设计/交接/Sprint4_意见演化与极化测量_交接文档.md`；Sprint 5 交接说明见
`设计/交接/Sprint5_预警与治理_交接文档.md`，规格见 `设计/sptin4--.md` §6–§13。

## 议题数据与三维实验

议题发现流水线的原始数据、v2 修复结果与交接包已放入本工程：

- `data/issue_content/issue_spec_bundle.json`：1,287 条可实验议题，三维 `IssueSpec`
- `data/issue_content/dimension_schema_abc_3d.v1.json`：认知/情感/行为三维 Schema
- `configs/issues/generated/`：244 个推荐议题的 IssueSpec YAML
- `configs/opinions/presets/`：单峰、对称双峰、非对称双峰、多峰、多维相关、混合异质六个独立预设
- `configs/experiments/exp_issue_0*.yaml`：六个独立实验（不可混用），`issue_smoke_ollama.yaml` 为 Qwen 4B 冒烟配置
- `scripts/run_issue_experiments.py`：批量运行实验并汇总 P0/PT 指标

`设计/` 目录只读，未做修改。完整交接说明见 `docs/ISSUE_DATA_HANDOFF.md`。

## 安装

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

## 运行测试

```bash
pytest
```

## 加载一套实验配置

```python
from odin_social.inputs import load_experiment

resolved = load_experiment("configs/experiments/exp_demo.yaml")
loaded = resolved.loaded_experiment        # 结构化对象
manifest = resolved.manifest               # 每个输入文件的路径 / 版本 / 哈希 / 来源
print(loaded.experiment_config.experiment_id)
print(manifest.config_hash)
```

示例配置位于 `configs/`，覆盖议题、意见维度、网络、平台、Feed、意见演化、指标、预警与治理策略。

## 生成 S0（Sprint 2）

```bash
# 离线 Mock：不调用模型，最快验证链路
python -m odin_social.cli build-s0 \
  --config configs/experiments/exp_demo.yaml \
  --runtime-config configs/agents/agent_runtime.mock.yaml \
  --output data/output/s0.demo.json

# 方案 1：本机 Ollama（先 ollama list 查看已下载模型，填入配置/ODIN_LLM_MODEL，并启动 ollama serve）
python -m odin_social.cli build-s0 \
  --config configs/experiments/exp_demo.yaml \
  --runtime-config configs/agents/agent_runtime.ollama.yaml \
  --output data/output/s0.ollama.json

# 方案 2：其他 OpenAI 兼容模型（先设置 ODIN_LLM_API_KEY）
python -m odin_social.cli build-s0 \
  --config configs/experiments/exp_demo.yaml \
  --runtime-config configs/agents/agent_runtime.openai.yaml \
  --output data/output/s0.openai.json
```

输出为主快照 `s0.*.json` 与同名网络快照 `s0.*_network.json`。代码中也可直接调用
`build_s0_from_experiment(...)`，返回的 `S0Bundle` 可用 `save_json()` / `load_json()` 持久化与恢复。

演示库 `data/raw/personas.demo.jsonl` 从上游正式 Persona Library 抽取 3 条记录，
manifest 中的哈希与上游 `persona_digest` 逐字节一致；仅用于工程链路验证，不用于研究结论。

### 两种模型方案

| 方案 | 配置 | 端点 | 凭证 |
|---|---|---|---|
| 本机 Ollama | `configs/agents/agent_runtime.ollama.yaml` | `http://127.0.0.1:11434/api/chat` | 不需要 |
| 其他模型 | `configs/agents/agent_runtime.openai.yaml` | `{ODIN_LLM_BASE_URL}/chat/completions` | `ODIN_LLM_API_KEY` |

`agent_adapter: "upstream"` 会把本工程的 LLM 适配器注入上游 `AgentRuntime`；
`agent_adapter: "mock"` 使用固定脚本且不发起网络请求。凭证只从环境变量读取，
不写入输入 manifest 或 S0。两者都保持 Persona 只读，治理 / 干预动作不会进入普通 Agent 的
`action_space`。另有 `agent_runtime.upstream_mock.yaml` 用于不依赖模型端点的联调。

## 运行多轮仿真（Sprint 4）

```bash
python -m odin_social.cli run-simulation \
  --config configs/experiments/exp_demo.yaml \
  --runtime-config configs/agents/agent_runtime.mock.yaml \
  --rounds 12 \
  --output data/output/simulation.demo.json
```

输出为单个 JSON：`run_metadata`（模型版本、参数哈希、独立随机种子、意见范围）、
`opinion_history`（X0..XT）、`metric_timeseries`（P0..PT 指标向量、指标定义与公式版本清单）
和 `update_logs`（逐轮模型版本、输入输出状态哈希、曝光/互动引用与诊断）。
代码中也可直接调用 `run_simulation_from_experiment(...)`，或传入已有的 `S0Bundle`
调用 `run_simulation(s0_bundle, loaded_experiment, ...)`。

- M07：`src/odin_social/opinion/`，统一 N×K 接口 + DeGroot / 多维 HK；意见范围由
  `opinion_min` / `opinion_max` 与 `DimensionSchema` 共同解析，默认 strict error。
- M08：`src/odin_social/analysis/`，指标注册表、append-only 公式版本库、第一版指标组与
  P0 / Pt 时间序列。方差、群体分离、网络分隔、分布形态分开输出；综合分数仅作固定基线对照。

## 运行预警治理闭环（Sprint 5）

```bash
python -m odin_social.cli run-governance \
  --config configs/experiments/exp_demo.yaml \
  --runtime-config configs/agents/agent_runtime.mock.yaml \
  --policy-id exposure_diversification \
  --rounds 12 \
  --output data/output/governance.demo.json

# 其余策略：--policy-id bridge_contact / --policy-id counter_speech / --policy-id no_op
```

`--loop-config` 默认指向 `configs/governance/loop_config.yaml`，其中统一声明
「第 t 轮决策、第 t+1 轮生效」的口径与各策略的独立配置。输出为单个 JSON：
`warnings`（逐轮滚动特征、规则证据、阈值版本）、`governance_actions`
（proposed → validated → scheduled → applied → measured → expired 的完整日志）、
`environment_history`（每轮环境变量与哈希）、`feed_history`（M06 实际曝光与跨群体曝光率）、
`feedback`（分项反馈，不合成单一奖励）与 `run_metadata`。

代码中也可直接调用 `run_governance_from_experiment(...)`，或用
`run_governance_loop(timeseries, ...)` 传入已有的 `P_t` 时间序列。

- M09：`src/odin_social/warning/`，滑动均值 / OLS 斜率（含标准误与 CI）/ 固定 `ddof` 方差 /
  AC1；窗口不足返回 `insufficient_history`，不填充 0；阈值与基线全部来自配置。
- M10：`src/odin_social/governance/`，策略插件只改变明确的环境变量
  （`feed.*` 或 `network.*`），不直接改写意见值或 Persona；`no_op` 也留下完整日志。

**边界**：治理影响的是后续 Feed / 曝光 / 网络边。Sprint 6 已把生效的桥接边接入
M07 可接触集合与 M08 网络指标；曝光 / 互动仍只以 ID 引用进入意见更新日志，
内容立场尚未映射为意见影响。因此 `P_t` 变化不得单独归因于曝光干预。

## 运行 Sprint 6 对照实验（M11–M13）

```bash
python -m odin_social.cli run-experiment \
  --config configs/experiments/exp_sprint6.yaml \
  --project-root . \
  --design configs/experiments/sprint6_design.yaml
# 快速缩小：追加 --rounds 8 --seeds 7001 7002
```

默认配置：20 个合成 Agent（仅工程验收用 `data/raw/personas.sprint6.jsonl`，不是研究数据）、
2 维意见、30 轮、5 个 seed、1 个 `no_op` 对照组 + 2 个治理组；输出目录
`data/output/sprint6/`。三份输入配置的哈希（M01 根配置、M11 实验设计、M10 策略清单）
分别写入 `experiment_manifest`。代码入口是 `run_experiment(...)`，
返回 `ExperimentResult`（`completion_flag`、`comparison`、`transitions`、`validation`）。

输出包含：

- `*.jsonl`：17 张追加式主表（状态、指标、事件、曝光、决策、动作、反馈、转移等），
  每行都带 `run_id` / `arm_id` / `seed` / `repeat_index` / `step`；
- `*.parquet`：大表的分析副本（含 `governance_transitions.parquet`），列与类型固定；
  `transitions.jsonl` / `transitions.parquet` 是便于离线 RL 使用的别名；
- `snapshots/<run_id>/state_*.json`：完整 `X_t`、网络边、环境与种子快照，主表只存引用与 hash；
- `experiment_summary.json`：组间比较（终值、均值、AUC、峰值、预警时刻、动作次数、
  配对差值 / 标准误 / CRN 相关性）与两类校验报告。

轮次口径：第 `t` 轮先还原到期动作并应用 `effective_from_step == t` 的计划，再计算
`P_t` / `W_t` 并决策 `A_t`；`A_t` 在第 `t+1` 轮生效；第 `T` 轮只记录终态。
`observation` 只含决策时可见信息，`full_state` 只通过 `full_state_ref` 引用；
反馈窗口未满足或分量缺失时写 `null` / `feedback_valid=false`，不用 0 补齐；
未预注册奖励权重时只导出各分项，`reward=null`。

```bash
# 完整 30 轮 × 5 seed 验收（默认跳过，约 30 秒）
ODIN_SPRINT6_FULL_E2E=1 .venv/Scripts/python.exe -m pytest \
  -o addopts="" -q tests/integration/test_sprint6_pipeline.py::test_full_scale_end_to_end
```

- M11：`src/odin_social/experiments/`，`clone_state` 深拷贝 + `verify_isolation`，
  `SeedManager` 派生 network / opinion_init / feed_sampling / governance / opinion_update
  独立子流；同一 repeat 内各组共享同一基线 S0 与种子（CRN）。
- M12：`src/odin_social/storage/`，`RunStore.append()` 主键唯一且不覆盖历史，
  `load_trace()` 从落盘 JSONL 重建轨迹，`validate_dataset()` 校验轮次 / 引用 / 时间顺序。
- M13：`src/odin_social/dataset/`，`TransitionBuilder` 只消费 M12 轨迹；`no_op` 也生成
  转移样本并显式标记 `is_no_op`；`to_contract()` 投影到 M00 `GovernanceTransition`。

## 设计边界

- Persona 只读；意见初值、连边、曝光与治理动作不写回 Persona。
- 意见维度由外部 `DimensionSchema` 提供，代码不硬编码具体议题维度。
- 关注 / 行为 / 曝光关系分别记录，不合并为单一网络。
- 极化测量与风险预警分离；治理动作与普通社交行动分离。

目录结构与模块划分详见 `设计/ODIN_分模块开发实施文档_v1.0.md` 第 1.2 节与第 1 节。
