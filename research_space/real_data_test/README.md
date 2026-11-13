# ODIN 真实数据实验（R / H 双线）：I/O 契约与运行说明

> 版本：v1 ｜ 日期：2026-11-13
> 本文件补齐本实验目录的**输入、输出及其他要求**（I/O 契约），并附本次实际运行结果摘要。内容依据 `configs/real_experiment.json`、`run_real_experiment.py`、`src/real_data_experiment/*.py` 以及两份设计稿；不改动任何代码或配置。
> 设计依据：`docs/ODIN_小黑盒数据驱动输入输出与分析设计_v0.1.md`、`docs/ODIN_完整仿真实验设计与阶段实施路线图_v0.2.md`。
> 结论口径：本次为 **pilot 级实现层 / 模型内运行**，结果不得解释为现实平台效果或真实人群行为预测。

---

## 1. 定位与边界

| 项 | 内容 |
|---|---|
| 实验标识 | `odin-real-data-experiment-v1`，`master_seed=20261112` |
| 两条线 | `R_empirical_data_driven`（R 线，经验数据驱动）；`H_empirically_anchored`（H 线，经验锚定半合成，`active_line=H`） |
| R 线口径 | 意见/立场必须由人工标注 + 立场投影器给出；`G2` 未通过时**禁止运行仿真、禁止伪造意见值** |
| H 线口径 | 行为参数、初始热度来自真实聚合分布；**意见初值、内容、补充网络均为显式声明的虚拟设定**（`design_scenario`），逐条带 `data_origin` / `parameter_origin` |
| 场景 | `scenario_id=R_topic_779045`，3 个候选意见维度（平衡性改动 / 经济系统 / 难度曲线），`annotation_status=candidate_not_annotated` |
| 规模 | `n_agents=200`、`n_rounds=60`、`n_dims=3`、13 条件 × 3 seed（101/102/103）= 39 个计划 Run；`exposure_budget_per_agent_round=5` |
| 更新协议 | 同步轮次 `t → t+1`；治理动作最早在预警下一轮生效；预警特征只使用 `≤ t` 数据 |

---

## 2. 输入

所有相对路径均以**工作区根目录**为基准；运行命令必须在工作区根目录执行。

### 2.1 结构化真实数据：`data/heihe_structure_data`（`data_root`）

由 `src/real_data_experiment/adapter.py::load_real_dataset` 只读加载，不做立场投影、不推断缺失、不运行仿真。

| 类别 | 必需文件 |
|---|---|
| 顶层报告 | `build_manifest.json`、`source_data_audit.json`、`validation_report.json`、`verify_report.json` |
| 基线与抽样报告 | `baselines/empirical_baseline.json`、`population/sampling_recipe.json`、`population/initial_state_report.json` |
| 表（`tables/*.jsonl`） | `posts`、`comments`、`users`、`interaction_edges`、`missing_masks`、`daily_activity` |
| 人口快照（JSONL） | `population/population_seed.jsonl`、`population/population_opinion_states.jsonl` |
| 完整性清单 | `build_manifest.outputs` 中每项 `sha256` 逐文件重算；本次 `n_declared=75, n_ok=75, n_bad=0` |

> `adapter.py` 的 `REQUIRED_REPORTS` 常量另外声明了 `source_inventory.json`，但 `load_real_dataset` 实际未读取该文件；若后续要求 5 项报告全部强制存在，需同步补上读取或校验逻辑（见意见文档 O-15）。

本次输入数据指纹（`check` 输出）：

- `data_fingerprint = 025a0f72410c6bd721b5451bfcefedbced4e008c416b769ea5d0b4de815ea23c`
- `snapshot_sha256 = d4d29209e81d50f86b0eeacc387cfe10b954a100c859a536b924ecc9b04b7392`

字段级观测覆盖（主帖 `n_total=1745`，来自 `field_coverage`）：

| 字段 | 观测数 | 覆盖率 | 处理要求 |
|---|---:|---:|---|
| `like_count` | 1745 | 1.0 | 可用于热度校准，长尾需 `log1p` / 分位数 |
| `comment_count` | 1745 | 1.0 | 可用于热度校准 |
| `published_at` | 1745 | 1.0 | 记录时间精度 |
| `comments_collected` | 89 | 0.051003 | 声明评论文件不存在时置 `null`，不写 0 |
| `favorite_count` | 37 | 0.021203 | 缺失保留 `null + observed_mask=false` |
| `share_count` | 3 | 0.001719 | 同上，不纳入排序总分 |
| `coin_count` | 0 | 0.0 | 不可用于建模 |

数据审计警告（本次保留）：1656 个主帖声明 `comments_file` 但文件不存在；快照自带 `schema_report.json` counts 过期；评论 `parent_id` 全为 `null`；跳过 230 条作者自评自环；采集期 `captcha_hits=64`。

### 2.2 实验配置：`configs/real_experiment.json`

固定 `track_by_line`、`seeds`、`conditions`（E2/E3/E4/E5 + `CAL_monitor_only`）、`dynamics`、`warning`、`governance`、`thresholds`、`analysis`、`parameter_registry`。阈值状态为 `candidate_not_locked_pending_pilot`，统计口径 `statistics_version=unlocked`：只报效应量与置信区间，不做达标判定。

### 2.3 代码与运行环境

| 依赖 | 说明 |
|---|---|
| 入口 | `run_real_experiment.py`（`check` / `plan` / `run`） |
| 实验包 | `src/real_data_experiment/{adapter,bundle,conditions,pipeline}.py` |
| 底座 | `experiment_core`、`odin_foundation`、`odin_sim`、`odin_expand`（均 0.1.0），由 `bootstrap.setup_imports` 注入搜索路径 |
| 解释器 | 工作区 `.venv/Scripts/python.exe`（Python 3.13.15、`numpy 2.3.4`）；系统 `python` 3.12 缺 `numpy`，不可直接用 |
| 可选依赖 | `plotly`、`pyarrow` 本次不可用；图表不生成，只输出 CSV/JSON 与 `figures/figure_status.json` |

### 2.4 准入 Gate 与其他要求

| Gate | 本次结果 | 要求 |
|---|---|---|
| `G1_data_admission` | `true` | 去重、空值、时间精度、交叉引用、快照清单通过；`forbid_null_to_zero=true` |
| `output_integrity` | `true`（75/75） | 输入文件哈希与 `build_manifest` 一致；仅明确调试场景可用 `--skip-hash-verify` |
| `G2_projection_validity` | `false`（`deferred`） | R 线硬门槛；未完成 P1 人工标注与投影器评测前，`OpinionState.values` 保持全缺失 |
| `G4_initial_population_calibration` | `null`（`partially_evaluable`） | 行为边际可报，意见边际 `not_evaluable_missing` |

其他强制要求（违反即不得称为本实验结果）：

1. 真实用户 ID / 昵称不进入任何实验输出；Agent 不冒充真实账号。
2. 收藏 / 盒电 / 分享为**未观测**，保留 `null` 与缺失掩码，不得补 0；不得据缺失字段构造综合热度。
3. `parent_id` 缺失，只建立「帖子作者—评论者—帖子」共现代理边，不补造评论者之间的回复边；代理边 `causal_claim=false`。
4. 仿真产生的点赞 / 评论 / 曝光一律标记为 `simulated_*`，不伪装成真实平台流量。
5. 潜在网络、曝光网络、影响证据网络分开记录；固定每 Agent 每轮曝光预算；滞后热度 `Pop(t-1)`，不使用未来信息。
6. 预警只读监测数据；`WARNING` 与 `CRITICAL/DETECTED` 区分；治理只改变曝光/互动机会，不直接改写 `X_i(t)`；`direct_opinion_intervention=false`。
7. A1/A2 生成式后端必须显式注入 LLM client 并冻结模型 / prompt / 温度，否则明确 `blocked`，禁止静默退化为规则 Agent。
8. 同 seed 的对照组必须从相同 S0 分叉（`pairing_check.json`）；所有组终止轮次一致。
9. 没有预警的组不得伪造 `S_warn`，应保存匹配时点的 placebo 快照并标 `warning_occurred=false`。

---

## 3. 输出

### 3.1 顶层汇总：`output/real_data_output`（`output_root`）

| 文件 | 内容 |
|---|---|
| `gate_report.json` | 本次 line 的 G1/G2/G4、完整性、阻塞原因与 `allow_simulation` |
| `experiment_manifest.json` | 假设、估计对象、条件矩阵、seed、参数、组件版本、数据版本、输出布局 |
| `experiment_summary.json` | Run 总数 / 完成数 / 阻塞数、校准基线可用性、配对检查 |
| `calibration_baseline.json` | 仅由 calibration runs 的五域信号导出的稳健基线 |
| `pairing_check.json` | 每 pair 的初态一致性 |
| `parameter_registry.csv` / `.jsonl` | 参数定义、量纲、来源类型、是否随实验改变 |

> 顶层汇总文件**未按 line / track / batch 分区**：重复运行或改跑 `--line R` 会覆盖 H 线汇总与分析结果。本次据此只执行 `check --line R`，不执行 `run --line R`。

### 3.2 Run 目录布局

```
output/real_data_output/{track}/{scenario_id}/{condition_id}/run_{seed}/
├── checkpoint.json, run_manifest.json, status.json, quality_report.json
├── initial/                 # S0 Bundle、files.json、run_manifest、validation_report、quality_report
├── events/                  # 7 类事件 JSONL
├── metrics/                 # 宏观/网络/极化/风险/预警/治理代价
├── snapshots/               # 8 个关键时点快照
└── logs/audit.json
```

本次单个完成 Run 共 **32 个文件**：

| 类别 | 文件 |
|---|---|
| 事件（7） | `exposure_events`、`agent_decisions`、`interaction_events`、`state_update_events`、`opinion_long`、`warning_records`、`governance_actions`（`.jsonl`） |
| 指标（5） | `macro_timeseries.jsonl`、`polarization_state.jsonl`、`risk_event_labels.jsonl`、`network.json`、`warning_performance.json`，另有 `governance_cost.json` |
| 快照（8） | `s0_initial`、`s_pre_event`、`s_warn`、`s_pre_action`、`s_post_action`、`s_post_short`、`s_post_long`、`s_final` |
| 初始（6） | `bundle.json`、`bundle.jsonl`、`files.json`、`run_manifest.json`、`validation_report.json`、`quality_report.json` |
| 其余（6） | `checkpoint.json`、`run_manifest.json`、`status.json`、`quality_report.json`、`logs/audit.json`、被阻塞 Run 的 `run_status.json` |

样本 Run（`E2_A0_F0_G0_baseline/run_101`）事件行数：曝光/决策各 60000（200×5×60）、意见长表 36600（200×3×61 含 S0）、状态更新 12000、互动 21081、预警记录 60、治理调度 60。

### 3.3 分析产物：`analysis/real`（`analysis_root`）

`analysis_manifest.json`、`analysis_report.json`、`run_summaries.csv/.json`、`paired_effects.csv/.json`、`trajectory_summary.csv`、`warning_eval_summary.json`、`governance_cost.json`、`quality_summary.json`、`calibration_baseline.json`、`figures/figure_status.json`。

主终点：`final_mean_pairwise_distance`；对照组 `E2_A0_F0_G0_baseline`；配对分析以 **Run/seed** 为统计单位，不把 200 个 Agent 当作 200 次独立重复。

---

## 4. 运行方式

在工作区根目录执行：

```bash
PY=.venv/Scripts/python.exe
ENTRY=research_space/real_data_test/run_real_experiment.py

$PY $ENTRY check --line H          # 只校验环境与准入，不写文件、不运行仿真
$PY $ENTRY plan  --line H --limit 2  # dry-run，只输出计划
$PY $ENTRY run   --line H          # 执行全量运行（默认 active_line=H）
$PY $ENTRY check --line R          # 检查 R 线；G2 未通过时 allow_simulation=false
```

可选参数：`--config`（默认 `configs/real_experiment.json`）、`--limit N`（只跑前 N 个计划，工程自检）、`--skip-hash-verify`（仅调试）。

Windows 下若要把 stdout 重定向到文件，建议设置 `PYTHONIOENCODING=utf-8`；否则 `print(json.dumps(..., ensure_ascii=False))` 会按系统 locale 写成 GBK，读取时需用 `gbk` 解码。程序自身写出的 JSON/CSV 均为 UTF-8。

重跑会使用固定 `run_id` 覆盖同名目录；如需保留多批次结果，应先备份或引入 `run_batch_id`。

---

## 5. 本次运行结果摘要（2026-11-13）

| 项 | 结果 |
|---|---|
| 环境 | `.venv/Scripts/python.exe`；`run` 退出码 0、stderr 空；`validation_errors=[]` |
| R 线 | 仅 `check`：`G2=false`、`allow_simulation=false`，按设计阻塞，未运行仿真、未伪造意见值 |
| H 线 | 13 条件 × 3 seed = 39 个计划 Run；**36 completed / 3 blocked**；全部 `finish_reason=reached_preset_rounds`、`truncated=false`、`audit_verified=true` |
| blocked | 3 个均为 `E2_A1_F0_G0_llm_behavior`：A1 需注入 LLM client 并冻结 prompt/模型版本，禁止静默降级 |
| 质量 | 每个完成 Run：`dropped_events=0`、`duplicate_ids=0`、`schema_errors=0`、`invalid_actions=0`、`warning_leakage_check=features_use_history_up_to_current_round` |
| 配对 | 3 个 pair 的 `identical_initial_state=true`；`n_exposures=60000` 在所有条件下一致（固定曝光预算） |
| 分析 | `analysis/real` 12 个文件；`paired_effects.csv` 88 行、`n_pairs=3`、`statistics_version=unlocked`；`trajectory_summary.csv` 2160 行 = 36×60 |
| 已知退化 | 36/36 Run 预警起点 0、匹配事件 0、治理动作 0、注入曝光 0；事实准确率与少数意见可见度 `evaluable=false`；`plotly_available=false` 未生成图 |
| 主结果量级 | `final_mean_pairwise_distance`：基线 / 预警 / 治理条件均约 `0.141022`；Feed 组 `0.141029`（F1）、`0.141137`（F2）、`0.141120`（F3） |

以上仅为 pilot 观察。详细事实、关键发现与优化意见见 `docs/opinions/ODIN_真实数据实验运行回顾与优化意见_v1.md`。

---

## 6. 复现检查清单

- [ ] 输入目录报告/表齐全，`build_manifest.outputs` 哈希 75/75 通过。
- [ ] `check --line H` 的 `G1=true`、`output_integrity=true`、`allow_simulation=true`。
- [ ] 配置未改（`config_hash` 一致）；同 seed 的对照组 `initial_state_hash` 唯一。
- [ ] 每个 Run 的 `status.json`、`quality_report.json`、8 个快照、7 类事件表齐全。
- [ ] `experiment_summary.json` 与 `analysis_report.json` 的 Run 计数一致。
- [ ] 报告中标明 H 线半合成口径、阈值未锁定、3 seed pilot、未做外部效度宣称。
