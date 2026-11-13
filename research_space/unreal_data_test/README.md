# ODIN 纯虚拟（Synthetic-only）结构化数据实验

> 设计依据：`docs/ODIN_完整仿真实验设计与阶段实施路线图_v0.3_含纯虚拟实验线.md` 第二部分（§21–§33）
> 实验标识：`odin-unreal-data-experiment-v1` ｜ `track=V_synthetic_only`
> 性质：纯虚拟实验线 V。输入不含任何真实帖子、评论、用户属性或经验分布；结论只允许限定在「所定义的模型与参数条件下」，不得外推为现实平台效果或真实人群预测。

---

## 1. 目录结构

```text
research_space/unreal_data_test/
├── README.md                        本文件：输入输出、命令、Gate 与结论边界
├── run_unreal_experiment.py         入口：build-data / check / plan / run
├── configs/
│   └── unreal_experiment.json       实验规格（条件矩阵、种子、动力学/预警/治理参数）
└── src/unreal_data_experiment/
    ├── generator.py                 纯虚拟输入构造器（V-01…V-10 场景定义）
    ├── adapter.py                  只读输入适配器、哈希完整性、Gate 报告
    ├── bundle.py                   S0 初态快照（同场景各条件共享同一 Bundle）
    ├── conditions.py               A/B/C 系列条件、M0–M5 消融、动力学/治理配置
    └── pipeline.py                 构造 → 准入 → 计划 → 校准 → 配对 Run → 分析
```

共享依赖：`research_space/experiment_core`（引擎、指标、落盘、分析）与工作区本地 `odin-foundation` / `odin-sim` / `odin-expand`。本目录不修改三个底座工程源码。

---

## 2. 输入

### 2.1 配置文件

- `configs/unreal_experiment.json`，由入口 `--config` 覆盖。
- 关键字段：`data_root`、`output_root`、`analysis_root`、`master_seed=20261112`、`seeds=[201,202,203]`、`n_rounds=60`、`n_agents=100`、`n_dims=3`、`n_issues=3`、`materialize_scenarios=["V-01","V-03","V-05"]`、`exposure_budget_per_agent_round=5`。
- `conditions`：24 个条件（A 系列 M0–M5 消融、B 系列 F0–F3 / A0–A2、C 系列 W0–W2 / G0–G5，另含 2 个 calibration 条件）。
- `thresholds.threshold_status=candidate_not_locked_pending_pilot`：所有极化/预警阈值是**候选工程值**，未经先导实验锁定。

### 2.2 结构化输入数据

由 `build-data` 生成到 `data/unreal_structure_data`（相对工作区根目录）：

```text
data/unreal_structure_data/
├── build_manifest.json              文件清单 + sha256 + Gate（V1/G1/G2）
├── scenario_index.json              V-01…V-10 场景定义，标出已 materialize 的场景
├── validation_report.json           总体准入报告
├── parameter_registry.csv / .jsonl  参数登记表（source_type 只允许 design_scenario / engineering_default）
├── baselines/virtual_baseline.json  纯虚拟基线使用边界
├── world/fact_base.json             预声明虚拟世界事实库（治理代价评估用）
└── scenarios/<scenario_id>/
    ├── bundle.json / bundle.jsonl / run_manifest.json / config_resolved.json
    ├── validation_report.json / content_meta.json
    ├── initial/{agents,opinions,network_nodes,network_edges}.jsonl
    ├── initial/{issues.json,initial_posts.jsonl}
    └── platform/feed_policy.json
```

`check` / `run` 默认按 `build_manifest.json` 逐文件重算 sha256；`--skip-hash-verify` 可跳过（不推荐）。适配器要求 `build_manifest.json`、`scenario_index.json`、`validation_report.json`、`parameter_registry.jsonl`、`world/fact_base.json` 必须存在。

### 2.3 输入硬约束

| 约束 | 落点 |
|---|---|
| 不使用真实平台数据 | `data_origin=synthetic_only`；`no_real_platform_fields` Gate |
| 禁止经验校准参数 | Gate 扫描 `source_type=empirically_calibrated` |
| 初始协方差 `Sigma_issue` 与动态耦合 `C_issue` 分开登记 | `validation_report.json::matrix_separation` |
| 缺失不补 0 | 热度计数初值为 `null` + `engagement_counters_observed=false` |
| 同配置同 seed 可逐位重建 | `spawn_seeds` 派生子流；`created_at` 使用确定性占位值 |
| 同 seed 配对组共享完全相同的 S0 | `pairing_check.json` 校验 `initial_state_hash` 唯一 |

---

## 3. 运行命令

在工作区根目录执行（使用工作区解释器 `.venv/Scripts/python.exe`）：

```bash
.venv/Scripts/python.exe research_space/unreal_data_test/run_unreal_experiment.py build-data
.venv/Scripts/python.exe research_space/unreal_data_test/run_unreal_experiment.py check
.venv/Scripts/python.exe research_space/unreal_data_test/run_unreal_experiment.py plan
.venv/Scripts/python.exe research_space/unreal_data_test/run_unreal_experiment.py run
```

| 命令 | 作用 | 是否写产物 / 是否仿真 |
|---|---|---|
| `build-data` | 构造 `data/unreal_structure_data` | 写输入数据；**不仿真** |
| `check` | 规格校验 + Gate + 完整性重算 | 不写产物；**不仿真** |
| `plan` | 输出运行计划（dry-run） | 不写产物；**不仿真** |
| `run` | 校准 → 全部配对 Run → 落盘 → 分析 | 写 `output/` 与 `analysis/`；**执行仿真** |

可选参数：`--config`（配置路径）、`--out-root`（仅 `build-data`）、`--limit N`（只跑前 N 个计划，工程自检用）、`--no-auto-build`（输入缺失时直接报错）、`--skip-hash-verify`。

**执行顺序要求**：`build-data` → `check` → `plan` → `run`。`run` 在输入缺失时会自动调用构造器（可用 `--no-auto-build` 关闭）。`run` 会覆盖同 `run_id` 的既有结果目录，重复运行前请自行归档。

### 3.1 Gate（进入仿真的前置条件）

`check` 与 `run` 均要求 `gate.allow_simulation=true`，六项检查全部通过：

| 检查 | 含义 |
|---|---|
| `V1_generator_verification` | 各场景 Foundation 校验、值域、无自环/重复边、不同 seed 样本不同 |
| `G1_data_admission` | 数据准入 0 error、缺失不补 0、无真实平台字段 |
| `output_integrity` | 按 `build_manifest.json` 重算全部输入文件 sha256 |
| `no_empirically_calibrated_parameters` | 参数登记表无经验校准标签 |
| `no_real_platform_fields` | 场景边界检查 |
| `sigma_c_issue_separated` | `Sigma_issue` 与 `C_issue` 分开登记 |

`G2_projection_validity` 在纯虚拟线为 `not_applicable`：意见值由设计分布直接生成，不需要文本立场投影。Gate 未通过或条件本身被标记时，对应 Run 写 `run_status.json(status=blocked)`，不伪造结果。

---

## 4. 输出

### 4.1 顶层输出 `output/unreal_data_output/`

| 文件 | 内容 |
|---|---|
| `gate_report.json` | 准入 Gate 与结论边界 |
| `experiment_manifest.json` | 假设、估计对象、场景矩阵、条件、seed、组件版本、配置哈希 |
| `parameter_registry.csv` / `.jsonl` | 参数登记表副本 |
| `calibration_baseline.json` | 仅由 `run_split=calibration` 的 Run 生成的五域 median/MAD 基线 |
| `pairing_check.json` | 同 pair 的 `initial_state_hash` 一致性 |
| `experiment_summary.json` | completed / blocked 计数、配对检查、分析清单路径 |

单次 Run 目录：`output/unreal_data_output/V_synthetic_only/{scenario_id}/{condition_id}/run_{seed}/`

```text
run_{seed}/
├── run_manifest.json / status.json / quality_report.json / checkpoint.json
├── initial/            bundle.json(l) / files.json / run_manifest.json / validation_report.json / quality_report.json
├── events/             exposure_events / interaction_events / state_update_events /
│                       agent_decisions / governance_actions / warning_records / opinion_long (JSONL)
├── metrics/            macro_timeseries / polarization_state / risk_event_labels (JSONL)、
│                       network.json / governance_cost.json / warning_performance.json
├── snapshots/          s0_initial / s_pre_event / s_pre_warning / s_warn / s_pre_action /
│                       s_post_action / s_post_short / s_post_long / s_final
└── logs/audit.json
```

被阻塞的 Run 只写 `run_status.json`，并保留阻塞原因。

### 4.2 分析输出 `analysis/unreal/`

`analysis_report.json`、`analysis_manifest.json`、`run_summaries.{csv,json}`、`trajectory_summary.csv`、`paired_effects.{csv,json}`、`quality_summary.json`、`warning_eval_summary.json`、`governance_cost.json`、`calibration_baseline.json`、`figures/figure_status.json`。

当前工作区解释器未安装 `plotly`，综合图不会生成；`figures/figure_status.json` 记录 `plotly_available=false`，但 CSV/JSON 分析表完整。大表以 JSONL（权威）+ CSV 交付，未生成 Parquet（无 `pyarrow`，不静默降级格式）。

---

## 5. 其他要求与结论边界

1. **实验单位是一次完整 Run**（`scenario_id + master_seed + condition_id + seed`），不是单个 Agent 或单轮记录；配对分析以 seed 为单位。
2. **预警只用 ≤t 信息**；风险事件标签由完整轨迹事后回填并标 `post_hoc=true`；`CRITICAL/DETECTED` 不计入成功提前预警。
3. **治理只改曝光网络**，不直接改写 Agent 意见（`direct_opinion_intervention=false`）；动作 t 轮末生成、最早 t+1 轮生效。
4. **保护指标**：参与度、事实准确率（依赖 `world/fact_base.json`）、少数意见可见度必须同时报告；无评估条件时写 `evaluable=false`，不填 0。
5. **能力缺口显式标注**：A1/A2 LLM 后端需注入 client 并冻结 prompt/模型版本；G5 事实核查尚未接入状态/记忆模型；情感极化、回复级联、Agent 记忆/反思为 `not_implemented`。这些条件会写 `blocked`，禁止静默退化为规则 Agent。
6. **本次参数与统计口径**：3 个 seed、60 轮、100 Agent；`statistics_version=unlocked`，阈值 `candidate_not_locked_pending_pilot`。只能作为 pilot / 机制验证，不能作为确认性结论；不显著不等于无差异。
7. **禁止外推**：不得从纯虚拟结果推出「现实社区极化变化 X%」或「治理在真实平台必然有效」；结论只分实现层、模型内两层。
8. **环境与依赖**：Python 3.13 + 本地 `odin-foundation` / `odin-sim` / `odin-expand` / `experiment_core`；不引入真实数据目录作为输入。

---

## 6. 本次运行记录（2026-11-12）

| 步骤 | 结果 |
|---|---|
| `build-data` | 3 个场景（V-01 / V-03 / V-05）materialize；V1、G1 Gate 通过；Foundation 校验 0 error |
| `check` | 6 项 Gate 全通过；完整性 45/45 文件哈希一致；`allow_simulation=true` |
| `plan` | 24 条件 × 3 seed = 72 个计划 Run；`validation_errors=[]` |
| `run` | 63 `completed`、9 `blocked`（A1/A2 各 3 个、G5 3 个）；`output/` 2031 个文件、`analysis/` 12 个文件；63 个 `checkpoint.json` 均 `audit_verified=true`、`truncated=false` |
| 校准 | 6 个 calibration Run，五域各 360 个样本；`calibration_baseline.json` 已生成 |
| 配对 | 9 个 pair 的 `identical_initial_state=true` |
| 图表 | `plotly_available=false`，未生成 HTML 图 |

> 本次运行中暴露的问题（例如重复 `build-data` 时 `build_manifest.json` 自引用导致清单哈希不稳定、M1–M4 消融结果相同、治理目标固定、预警事件标签与评估口径不一致等）只在 `docs/opinions/` 的回顾与优化意见文档中记录，**未修改任何实验代码或配置**。
