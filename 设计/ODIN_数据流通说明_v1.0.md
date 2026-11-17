# ODIN 数据流通说明（Data Flow）

## 社会网络意见演化、极化预警与多策略治理仿真平台

- **文档版本**：v1.0
- **日期**：2026-11-16
- **工程根**：`opinion_governance/`（源码 `src/odin_social/`）
- **对应规格**：`设计/ODIN_分模块开发实施文档_v1.0.md`（M00–M13、§16 轮次定义）、`设计/sptin4--.md`
- **文档目的**：把一次仿真从「配置文件」到「治理训练样本」的**每一阶段数据**逐段写清：**调用哪个函数、进出哪些字段、字段含义、以及本阶段数据发生了什么变化**。
- **阅读约定**：本文所有字段名、函数名、文件名均与源码一致，可直接对照检索；`→` 表示数据流向，`Δ` 表示本阶段发生的变化。

---

# 0. 阅读方式与通用约定

## 0.1 阶段划分粒度

本文把整条链路划分为 **11 个数据阶段**（P0–P10），与实施文档的 14 个模块并非一一对应，而是按**数据形态的切换点**划分：

| 阶段 | 名称 | 主导模块 | 数据形态 |
|---|---|---|---|
| P0 | 配置装配 | M01 | 文件文本 → 强类型配置对象 + `config_hash` |
| P1 | Persona / Agent 只读适配 | M02 | JSONL → 只读 Persona + `AgentRef` + `NormalizedAgentAction` |
| P2 | 初始状态 S₀ | M03 + M04 | 意见向量 + 关注图 + 状态引用 |
| P3 | 指标与预警（决策前观测） | M08 + M09 | 意见矩阵 → `P_t` 扁平指标向量 → `W_t` 风险事件 |
| P4 | 治理决策与计划 | M10 | 观测 → `GovernancePlan` → 环境补丁 |
| P5 | Feed 与曝光 | M06 | 平台内容 → 候选 → 排序 → `ExposureRecord` |
| P6 | 普通社交行动执行 | M02(Mock) + M05 | `PlatformAction` → `PlatformEvent` + 内容对象 |
| P7 | 意见演化 | M07 | `X_t` → `X_{t+1}` + 更新日志 |
| P8 | 治理反馈分项 | M10 | 前后观测 → `FeedbackRecord.components` |
| P9 | 状态与事件落盘 | M12 | 内存对象 → 17 张 JSONL/Parquet 表 |
| P10 | 训练样本构建 | M13 | 落盘轨迹 → `Transition`（O-A-O'-F） |

## 0.2 三类「轮次字段」不要混用

源码中同一时间语义有三种写法，跨表关联时必须区分：

| 字段名 | 出现位置 | 语义 |
|---|---|---|
| `round` | M00 契约、`ExposureEvent`、`MetricContext`、`WarningResult`、`PolarizationSnapshot`、`GovernanceObservation` | 仿真轮次，**从 0 开始**；`round=0` 即 S₀ |
| `step` | M12 全部表（`common_fields`）、`Transition`、`GovernancePlan.planned_at_step` | 与 `round` 同值，落盘列名统一为 `step` |
| `rounds` | `ExperimentConfig.rounds`、run metadata | 总轮数 T；实际记录 `T+1` 个状态（含 S₀） |

## 0.3 五类确定性 ID（无时间戳、无 UUID）

| ID 前缀 | 生成函数 | 组成 |
|---|---|---|
| `s0_` / `op_` / `agent_` | `initialization/agent_initializer.py: stable_id` | `sha256(canonical_json(parts))[:16]` |
| `net_s{round}_` | `network/snapshot.py: create_network_snapshot` | `parameters_hash[:16]` |
| `act_` / `evt_` / `post_` / `cmt_` / `rp_` / `qt_` / `like_` / `exposure_` | `platform/ids.py: stable_id` | 业务字段 + `nonce`（事件序号） |
| `run_` | `experiments/arm_factory.py: run_id_for` | design/arm/seed/config/baseline 哈希 |
| `warn_` / `state_` / `obs_` / `act_`(治理) / `dec_` / `fb_` / `tr_` | 各模块 `hash_payload` / `sha256_text` | 业务字段哈希（预警/状态/观测/治理动作/决策/反馈/转移） |

**校验含义**：同一配置重复运行，上述 ID 必须逐字节一致；这是「可复现」的机器可判定判据。

## 0.4 字段表图例

| 标记 | 含义 |
|---|---|
| 类型 `dict[str,float]` | Pydantic / Python 原生字典，键为字符串、值为浮点 |
| 类型 `enum` | M00 `contracts/enums.py` 中的 `str, Enum` |
| 「来源」列 | 该字段在**上游**由哪个函数/对象产生 |
| `-` | 该字段无默认值，必填 |

---

# 1. 全局数据流总览

## 1.1 初始化阶段（一次性）

```text
configs/**/*.yaml
   │  P0  ConfigLoader.load_file → validate_config → ConfigResolver.resolve
   ▼
ResolvedConfig { LoadedExperiment, InputManifest(config_hash) }
   │
   ├─ P1  PersonaAdapter(JSONL) ─────────► AgentRef[] + persona_hash（只读、冻结）
   │      build_agent_adapter            ─► AgentAdapter（mock / upstream）
   │      build_runtime_manifest         ─► RuntimeManifest
   ▼
   ├─ M04 create_network_snapshot(seed=seed_bundle.network)
   │      generate_follow_graph → edges_from_graph → compute_network_stats
   │                                      ─► NetworkSnapshot(S₀ 关注图)
   ├─ M03 initialize_opinions(seed=seed_bundle.opinion_init)
   │                                      ─► OpinionState[]（round=0，按维度名建字典）
   ├─ M03 build_initial_agent_states     ─► InitialAgentState[]
   ├─ M03 build_initial_social_state     ─► SocialState(state_id="s0_…")
   └─ M03 InitializationManifest         ─► 方法/参数/种子/哈希登记
   ▼
S0Bundle { state, opinions, initial_agents, network_snapshot, runtime_manifest, initialization_manifest }
   │  （可选）save_json → S0 JSON + <stem>_network.json
   ▼
   M11 state_forker.clone_state × 每组 → ExperimentState（深拷贝，互不共享可变对象）
```

## 1.2 每轮阶段（第 t = 0…T 轮，`experiments/scheduler.py: run_arm`）

```text
 [t 轮开始] env.round = t
   ① executor.expire(t)          → 到期动作还原环境，记 expired
   ② executor.apply_due(t)       → effective_from_step == t 的计划应用，记 applied
   ③ edges_t = base_edges + env.network.bridge_edges
      network_version = "net_" + sha256(snapshot_id, edges)[:16]
   ④ P3  X_t → compute_snapshot → P_t（只含 ≤ t 的历史）
           P_0..P_t → FeatureExtractor → RuleBasedWarningModel → W_t
   ⑤ state_id / observation / 快照落盘 + metrics/warning/network/agent_state 表
   ⑥ if t == T: 写 step_state(is_terminal=True) 并 break
   ⑦ P4  GovernanceObservation(O_t, W_t) → executor.decide → GovernancePlan(A_t)
           计划声明在 t+1 生效（effective_offset=1）
   ⑧ P5  build_round_feeds(extra_content_ids / intervention_enabled / follow_edges=edges_t)
           → collect_exposures → ExposureRecord[]
   ⑨ P6  MockAgentAdapter.act(feed) → PlatformAction → PlatformActionExecutor.execute
           → PlatformEvent + Post / NetworkEvent
   ⑩ P7  MathematicalOpinionEngine.update(X_t, edges_t, exposures, interactions)
           → OpinionUpdate → X_{t+1}（校验后成为下一轮 X）
   ⑪ P8  compute_feedback(前一轮观测, 本轮观测) → components → executor.measure
   ⑫ P9  step_state / social_state / exposure_log / opinion_trajectory / feedback 追加
 [t+1 轮开始]
```

## 1.3 收尾与导出

```text
run 结束
  └─ intervention_log（补齐 applied_at_step / changed_fields / 环境前后哈希）
  └─ governance_decisions（补齐执行结果）
  └─ experiment_manifest（每个 run 一行，含全部版本与种子）

实验结束（experiments/experiment_runner.py: run_experiment）
  ├─ compare_arms(runs, design)                  → 组间比较
  ├─ P10 build_dataset(store, …)                 → Transition[]（只来自落盘 JSONL）
  ├─ validate_transitions(transitions)           → 时间顺序/反馈口径校验
  ├─ store.export_parquet()                      → 13 张表 Parquet
  ├─ validate_dataset(store)                     → ValidationReport
  └─ store.write_summary()                       → experiment_summary.json
```

## 1.4 阶段清单（函数级）

| 阶段 | 主要函数 | 源文件 | 产物对象 |
|---|---|---|---|
| P0 | `load_experiment` → `ConfigResolver.resolve` / `_load` / `_record` | `inputs/resolver.py` | `ResolvedConfig` |
| P0 | `ConfigLoader.load_file` / `resolve_path` | `inputs/loader.py` | `dict[str, Any]` |
| P0 | `validate_config` / `validate_dimension_consistency` | `inputs/validator.py` | 强类型配置对象 / 抛错 |
| P0 | `sha256_file` / `canonical_json` / `sha256_text` | `inputs/manifest.py` | `InputManifest.config_hash` |
| P1 | `PersonaAdapter.__init__` / `agent_refs` / `load_persona` / `verify_unchanged` | `population/persona_adapter.py` | `AgentRef[]`、只读记录 |
| P1 | `MockAgentAdapter.act` / `UpstreamAgentAdapter.act` / `normalize_agent_action` | `population/runtime_adapter.py`、`action_normalizer.py` | `NormalizedAgentAction` |
| P1 | `build_runtime_manifest` | `population/runtime_manifest.py` | `RuntimeManifest` |
| P2 | `create_network_snapshot` / `generate_follow_graph` / `edges_from_graph` / `compute_network_stats` | `network/*.py` | `NetworkSnapshot` |
| P2 | `initialize_opinions` | `initialization/opinion_initializer.py` | `OpinionState[]` |
| P2 | `build_initial_agent_states` / `build_initial_social_state` / `build_s0` | `initialization/*.py` | `S0Bundle` |
| P3 | `build_default_registry` / `build_timeseries` / `compute_snapshot` / `Metric.compute` | `analysis/*.py` | `PolarizationSnapshot` |
| P3 | `FeatureExtractor.extract_round` / `compute_rolling` / `RuleBasedWarningModel.evaluate` | `warning/*.py` | `WarningResult` |
| P4 | `executor.decide` / `policy.plan` / `executor.apply_due` / `apply_patch` | `governance/*.py` | `GovernancePlan`、`EnvironmentPatch` |
| P5 | `build_round_feeds` / `generate_candidates` / `sample_candidates` / `rank_candidates` / `collect_exposures` | `feed/*.py` | `FeedView`、`ExposureRecord[]` |
| P6 | `MockAgentAdapter.act` → `to_platform_action` → `PlatformActionExecutor.execute` | `population/*`、`platform/*` | `PlatformEvent`、`ContentRecord` |
| P7 | `MathematicalOpinionEngine.update` → `OpinionUpdateModel.update` → `_compute` | `opinion/*.py` | `OpinionUpdate`（含 `X_{t+1}`） |
| P8 | `compute_feedback` / `cross_group_exposure_rate` | `governance/feedback.py` | `FeedbackRecord` |
| P9 | `RunStore.append` / `write_snapshot` / `export_parquet` / `load_trace` | `storage/*.py` | 17 表 + 快照目录 |
| P10 | `TransitionBuilder.build` / `_build_one` / `export_transitions` / `validate_transitions` | `dataset/*.py` | `Transition[]`、JSONL/Parquet |

---

# 2. P0：配置装配（M01）

## 2.1 职责

把散落在 `configs/` 下的 11 份配置文件解析为**一个强类型对象** `LoadedExperiment`，同时登记每份文件的路径、版本、SHA-256、大小、来源，并生成确定性的 `config_hash`。

## 2.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `load_experiment(root_config_path, project_root=None)` | `inputs/resolver.py` | 根配置路径 → `ResolvedConfig` |
| 2 | `ConfigResolver.resolve()` | `inputs/resolver.py` | 读根配置 → 逐个子配置加载 → `LoadedExperiment` + `InputManifest` |
| 3 | `ConfigResolver._load(logical_name, ref, model)` | `inputs/resolver.py` | `ConfigRef` + Pydantic 模型 → `(原始 dict, 对象, InputFileRecord)` |
| 4 | `ConfigResolver._record(...)` | `inputs/resolver.py` | 路径 → `InputFileRecord`（含 `sha256`、`size_bytes`） |
| 5 | `ConfigLoader.load_file(path)` | `inputs/loader.py` | `.yaml/.yml/.json` → `dict[str, Any]`（顶层必须是映射） |
| 6 | `validate_config(model, data, logical_name)` | `inputs/validator.py` | dict → `T`，失败抛 `ConfigValidationError` |
| 7 | `validate_dimension_consistency(...)` | `inputs/validator.py` | 校验 维度 Schema / 议题 / 意见配置 / 初始意见 四处 `dimension_schema_ref` 一致 |
| 8 | `canonical_json` + `sha256_text` | `inputs/manifest.py` | 12 块配置原文 → `config_hash` |

**`config_hash` 的取值口径**（`resolver.py: resolve`）：

```text
config_hash = sha256_text(canonical_json({
    "experiment_config": <根配置原文>,
    "dimension_schema":  …,  "issue_spec": …,
    "persona_manifest":  …,  "initial_opinion": …,
    "network_config":    …,  "platform_config": …,
    "feed_config":       …,  "opinion_config": …,
    "metric_config":     …,  "warning_config": …,
    "governance_arms":   {arm_id: <策略配置原文>},
}))
```

注意：哈希对象是**原始文件文本解析后的 dict**，不是 Pydantic 对象；因此字段顺序无关、注释与空白不影响哈希。

## 2.3 输入：11 类配置文件

| logical_name | 配置字段（根配置内） | 建议路径 | 目标模型 |
|---|---|---|---|
| `experiment_config` | 根文件自身 | `configs/experiments/exp_*.yaml` | `ExperimentConfigFile` |
| `dimension_schema` | `dimension_schema.path` | `configs/issues/dimension_schema.yaml` | `DimensionSchema` |
| `issue_spec` | `issue_spec.path` | `configs/issues/issue_demo.yaml` | `IssueSpec` |
| `persona_manifest` | `persona_library.path` | 由实验决定 | `PersonaManifestFile` |
| `initial_opinion` | `initial_opinion.path` | `configs/opinions/initial_distribution.yaml` | `InitialOpinionConfig` |
| `network_config` | `network.path` | `configs/networks/network_config.yaml` | `NetworkConfig` |
| `platform_config` | `platform.path` | `configs/platforms/platform_config.yaml` | `PlatformConfig` |
| `feed_config` | `feed.path` | `configs/feeds/feed_config.yaml` | `FeedConfig` |
| `opinion_config` | `opinion.path` | `configs/opinions/opinion_update.yaml` | `OpinionConfig` |
| `metric_config` | `metrics.path` | `configs/metrics/metric_config.yaml` | `MetricConfig` |
| `warning_config` | `warning.path` | `configs/warnings/warning_config.yaml` | `WarningConfig` |
| `governance[<arm_id>]` | `governance.arms[]` | `configs/governance/*.yaml` | `GovernanceConfigFile` |
| `agent_runtime`（可选） | 命令行 `--runtime-config` | `configs/agents/agent_runtime.*.yaml` | `AgentRuntimeConfig` |

## 2.4 字段表：`ExperimentConfigFile`（根配置）

> 继承 `ExperimentConfig`（M00 契约），再追加 11 个 `ConfigRef`。`extra="forbid"`：任何未声明字段直接报错。

| 字段 | 类型 | 必填/默认 | 说明 |
|---|---|---|---|
| `schema_version` | str | `"1.0"` | 契约版本，参与所有下游表溯源 |
| `experiment_id` | str | - | 实验唯一标识；进入全部 17 张表的 `experiment_id` 列 |
| `simulation_mode` | enum | - | `math` / `llm` / `hybrid`；写入 run metadata |
| `rounds` | int > 0 | - | 总轮数 T；实际产出 T+1 个状态（S₀…S_T） |
| `seed_bundle` | `SeedBundle` | - | 按用途拆分的随机种子，见下表 |
| `repeat_count` | int ≥ 1 | `1` | 重复次数；与实验设计取最大值 |
| `persona_library_ref` | str | - | Persona 库标识（人读用；实际路径来自 `persona_manifest`） |
| `description` | str \| None | `None` | 备注，不参与计算 |
| `persona_library` | `ConfigRef` | - | → `PersonaManifestFile` |
| `issue_spec` | `ConfigRef` | - | → `IssueSpec` |
| `dimension_schema` | `ConfigRef` | - | → `DimensionSchema` |
| `initial_opinion` | `ConfigRef` | - | → `InitialOpinionConfig` |
| `network` | `ConfigRef` | - | → `NetworkConfig` |
| `platform` | `ConfigRef` | - | → `PlatformConfig` |
| `feed` | `ConfigRef` | - | → `FeedConfig` |
| `opinion` | `ConfigRef` | - | → `OpinionConfig` |
| `metrics` | `ConfigRef` | - | → `MetricConfig` |
| `warning` | `ConfigRef` | - | → `WarningConfig` |
| `governance` | `GovernanceRefs` | - | → `GovernanceArmRef[]` → `GovernanceConfigFile[]` |

**`SeedBundle`**

| 字段 | 类型 | 说明 | 下游用途 |
|---|---|---|---|
| `network` | int ≥ 0 | 网络生成种子 | `create_network_snapshot` |
| `opinion_init` | int ≥ 0 | 初始意见种子 | `initialize_opinions`（也是意见更新的兜底种子） |
| `feed_sampling` | int ≥ 0 | Feed 抽样种子 | `build_feed` 的 `sample_seed` 派生 |
| `governance` | int ≥ 0 | 治理策略种子 | 目前规则策略确定性，仅登记 |
| `extra` | dict[str,int] | 其他用途 | `extra["opinion_update"]` 优先作为意见更新种子 |

**`ConfigRef` / `GovernanceArmRef` / `GovernanceRefs`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `path` | str | 相对 `project_root` 的路径（也支持绝对路径） |
| `version` | str \| None | 声明版本；缺省时取目标对象的 `schema_version` |
| `source` | str | 默认 `local_file`；写入 `InputFileRecord.source` |
| `arm_id`（仅 arm） | str | 实验组 ID，必须唯一 |
| `strategy_id`（仅 arm） | str | 必须与策略文件内的 `strategy_id` 完全一致，否则 `ConfigReferenceError` |
| `arms`（仅 refs） | list | 至少 1 项 |

## 2.5 字段表：各模块配置对象

**`DimensionSpec` / `DimensionSchema`**（`contracts/experiment.py`）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `schema_version` | str | - | 写入每条意见的 `dimension_schema_version` |
| `schema_id` | str | - | 被 `IssueSpec` / `InitialOpinionConfig` / `OpinionConfig` 引用比对 |
| `dimensions[]` | `DimensionSpec` | - | 顺序即意见向量的列顺序，**代码不硬编码维度** |
| `dimensions[].name` | str | - | 意见字典键名，必须唯一 |
| `dimensions[].label` | str \| None | `None` | 展示名 |
| `dimensions[].description` | str \| None | `None` | 维度含义说明 |
| `dimensions[].min_value` | float | `-1.0` | 逐维下界 |
| `dimensions[].max_value` | float | `1.0` | 逐维上界，必须 > `min_value` |

**`IssueSpec` / `ContextEvent`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `issue_id` | str | 议题 ID；写入每条 `OpinionState.issue_id` 与回执 |
| `dimension_schema_ref` | str | 必须等于 `DimensionSchema.schema_id` |
| `context_timeline[]` | `ContextEvent` | 议题上下文时间线 |
| `context_timeline[].round` | int ≥ 0 | 事件发生轮次 |
| `context_timeline[].event_type` | str | 事件类型（外部事实） |
| `context_timeline[].description` | str | 说明 |
| `title` / `description` | str \| None | 展示用 |

**`InitialOpinionConfig`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `dimension_schema_ref` | str | 必须一致 |
| `distribution` | str | `gaussian_mixture` / `uniform` / `constant` |
| `parameters` | dict | 分布参数；`dimensions`（若给出）必须等于 Schema 维度名列表；`clip_to_schema_range` 默认 `true` |

**`NetworkConfig`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `graph_type` | str | `random` / `barabasi_albert` / `small_world` / `sbm` |
| `parameters` | dict | 见 4.2：`directed`、`p`、`average_degree`、`m`、`k`、`p_in`、`p_out`、`community_count`、`weight` |

**`PlatformConfig`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `max_actions_per_round` | int ≥ 1 | `1` | 单 Agent 单轮动作上限（按 EXECUTED 事件计数） |
| `allowed_action_types` | list[str] | `[]` | 平台白名单；空表示不限制（`mute` 始终不支持） |

**`FeedConfig`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `candidate_pool_size` | int ≥ 1 | `100` | 候选池抽样上限 |
| `feed_size` | int ≥ 1 | `20` | 每轮每 Agent 实际送达条数；可被治理 `feed.top_k` 覆盖 |
| `ranking` | str | `chronological` | `chronological` / `engagement` |

**`OpinionConfig`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `dimension_schema_ref` | str | - | 必须一致 |
| `engine` | str | - | 模型名，映射到 `opinion/registry.py` |
| `parameters` | dict | `{}` | 模型参数；`agent_params` 为逐 Agent 参数；`seed` 为可选兜底种子 |
| `opinion_min` / `opinion_max` | float \| None | `None` | 全局范围，与逐维范围取**交集** |
| `range_policy` | str | `strict` | `strict`（越界报错）/ `project`（投影并记录） |

**`MetricConfig`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `metrics` | list[str] | - | 要计算的 `metric_id` 列表，顺序即输出顺序；未注册即报错 |
| `parameters` | dict | `{}` | `group_labels`（Agent→群体，**必须来自实验设定**）、`group_label_source`、`dimension_weights`、`composite`（综合分数固定基线） |
| `missing_value_policy` | str | `strict` | 写入每个 `MetricResult` 与 `PolarizationSnapshot` |

**`WarningConfig` / `WarningRule` / `RuleCondition` / `BaselineFeatureSpec`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `rules[]` | `WarningRule` | `[]` | 预警规则集 |
| `lookback_rounds` | int ≥ 1 | `1` | 回溯轮数（登记用） |
| `window_size` | int ≥ 2 | `5` | 滚动窗口 W，必须 > `variance_ddof` |
| `variance_ddof` | int ≥ 0 | `1` | 方差自由度口径，固定后写入输出 |
| `metric_keys` | list[str] | `[]` | 显式指定分析的扁平指标键；空则由规则推导 |
| `warning_model_version` | str | `rule_based@1.0.0` | 写入 `WarningResult` 与表 |
| `threshold_config_version` | str | `thresholds@1.0.0` | 阈值版本 |
| `baseline` | dict[str, `BaselineFeatureSpec`] | `{}` | 固定基线：`mean`、`std`（不得每轮重算） |
| `min_baseline_std` | float > 0 | `1e-9` | 小于此值视为「阈值不可用」，不补 0 |
| `rules[].rule_id` | str | - | 唯一，进入 `triggered_rules` |
| `rules[].metric` | str | - | 指标 ID 或扁平键 |
| `rules[].operator` | str \| None | `None` | `gte/gt/lte/lt/increase/decrease` |
| `rules[].threshold` | float \| None | `None` | 阈值 |
| `rules[].risk_level` | str | - | `none/low/medium/high/critical` |
| `rules[].feature` | str \| None | `None` | 判定的滚动特征名（`level/mean/variance/ac1/trend_slope/change`） |
| `rules[].min_consecutive_windows` | int ≥ 1 | `1` | 连续命中窗口数要求 |
| `rules[].all[]` | `RuleCondition` | `[]` | 多条件组合（AND） |
| `rules[].threshold_source` | str | `configured` | `configured` / 基线来源 |
| `RuleCondition.feature` | str | `level` | 原子条件特征 |
| `RuleCondition.operator` | str | `gte` | 比较算子 |
| `RuleCondition.threshold` | float | - | 阈值 |
| `RuleCondition.metric_key` | str \| None | `None` | 该条件使用的指标键（可跨指标） |

**`GovernanceConfigFile`**（每个治理臂一份）

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `strategy_id` | str | - | 必须与 `GovernanceArmRef.strategy_id` 一致 |
| `action_type` | enum | - | 治理动作类型（**不是** `ActionType`） |
| `target_scope` | `TargetScope` | - | `scope_type` = `all`/`agent_list`/`community` + `agent_ids` / `community_ids` |
| `parameters` | dict | `{}` | 策略参数（如 `exposure_mix`、`bridges_per_group_pair`） |
| `start_round` | int ≥ 0 | - | 触发起点 |
| `end_round` | int \| None | `None` | 必须 ≥ `start_round` |
| `strategy_version` | str | `1.0.0` | 写入计划与日志 |
| `policy_id` | str \| None | `None` | 插件键；缺省用 `strategy_id` |
| `duration_rounds` | int ≥ 1 | `1` | 动作持续轮数 |
| `trigger_on` | str | `warning` | `warning` / `always` / `round` |
| `intervention_surface` | str \| None | `None` | `feed` / `network` / `none` |

**`GovernanceLoopConfig` / `PolicyRef`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `effective_from` | str | `next_round` | 只接受 `next_round`；`same_round` 在配置层直接拒绝 |
| `default_policy_id` | str | - | 必须在 `policies` 中声明 |
| `fallback_policy_id` | str | `no_op` | 未触发时的对照组策略 |
| `policies[]` | `PolicyRef` | - | `policy_id`、`strategy_id`、`path`、`version`，`policy_id` 唯一 |
| `effective_offset`（属性） | int | `1` | 由 `effective_from` 计算，供执行器使用 |

## 2.6 输出字段表

**`LoadedExperiment`**（`inputs/resolver.py`）

| 字段 | 类型 | 来源配置 |
|---|---|---|
| `experiment_config` | `ExperimentConfig` | 根配置中属于 `ExperimentConfig.model_fields` 的键（引用字段被剔除） |
| `issue_spec` | `IssueSpec` | `issue_spec` 文件 |
| `dimension_schema` | `DimensionSchema` | `dimension_schema` 文件 |
| `persona_manifest` | `PersonaManifestFile` | `persona_library` 文件 |
| `initial_opinion` | `InitialOpinionConfig` | `initial_opinion` 文件 |
| `network_config` | `NetworkConfig` | `network` 文件 |
| `platform_config` | `PlatformConfig` | `platform` 文件 |
| `feed_config` | `FeedConfig` | `feed` 文件 |
| `opinion_config` | `OpinionConfig` | `opinion` 文件 |
| `metric_config` | `MetricConfig` | `metrics` 文件 |
| `warning_config` | `WarningConfig` | `warning` 文件 |
| `governance_arms[]` | `GovernanceArm` | `{arm_id, strategy_id, config}` |

**`PersonaManifestFile`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | str | 清单版本 |
| `library_path` | str | Persona JSONL 路径 |
| `library_sha256` | str \| None | 若给出，`PersonaAdapter` 会逐字节比对 |
| `agents[]` | `AgentRef` | 若为空，则由 Persona 库自动构建 |

**`InputFileRecord` / `InputManifest`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `logical_name` | str | 与 2.3 表一致，`governance[<arm_id>]` 带臂名 |
| `path` | str | 相对 `project_root`，反斜杠统一转 `/` |
| `version` | str \| None | 目标对象 `schema_version` 或 `ConfigRef.version` |
| `sha256` | str(64 hex) | 文件字节级哈希；格式严格校验 |
| `size_bytes` | int ≥ 0 | 文件大小 |
| `source` | str | 默认 `local_file` |
| `experiment_id` | str | Manifest 顶层，复制自根配置 |
| `project_root` | str | 解析根 |
| `files[]` | `InputFileRecord` | 文件记录列表（1 + 11 + 治理臂数） |
| `config_hash` | str(64 hex) | 见 2.2 口径 |
| `generated_at` | datetime \| None | 默认 `None`，保证重复解析结果一致 |

## 2.7 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **新增** | 强类型对象树 `ResolvedConfig`；每文件的 `sha256` / `size_bytes` / `version`；`config_hash` |
| **新增** | 维度一致性约束：`DimensionSchema.schema_id` == `IssueSpec.dimension_schema_ref` == `OpinionConfig.dimension_schema_ref` == `InitialOpinionConfig.dimension_schema_ref` |
| **新增** | `GovernanceArmRef.strategy_id` 与文件内 `strategy_id` 的一致性断言 |
| **不变** | 所有 `created_at` 默认 `None`；解析过程不生成时间戳、不分配运行 ID |
| **禁止** | 不产生任何意见、网络、内容或治理动作；P0 只读配置 |

---

# 3. P1：Persona / Agent 只读适配（M02）

## 3.1 职责

把上游交付的 Persona JSONL 与 Agent Runtime 接入仿真，同时**保证 Persona 在整个仿真过程中不可变**，并且**治理动作无法进入普通 Agent 的行动空间**。

## 3.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `iter_persona_records(path)` | `population/persona_adapter.py` | JSONL → 逐行 `dict`（跳过空行，校验 JSON 对象） |
| 2 | `persona_hash(record)` | 同上 | `json.dumps(record, sort_keys=True, ensure_ascii=False)` → SHA-256 |
| 3 | `_freeze(value)` | 同上 | dict → `MappingProxyType`；list → tuple（**物理只读**） |
| 4 | `PersonaAdapter.__init__(manifest, project_root, verify_hashes=True)` | 同上 | 校验 `schema_version == "odin.persona.v1"`、`agent_id` 唯一、库哈希与逐条哈希 |
| 5 | `PersonaAdapter.agent_ids()` / `agent_refs()` / `load_persona()` / `verify_unchanged()` | 同上 | 只读视图与引用副本 |
| 6 | `persona_adapter._build_refs(manifest)` | 同上 | manifest 有 `agents` 用 manifest，否则按库自动构建 |
| 7 | `build_agent_adapter(agent_refs, config, project_root, library_path, llm=None)` | `population/runtime_adapter.py` | 按 `agent_adapter` 分派 → `MockAgentAdapter` / `UpstreamAgentAdapter` |
| 8 | `MockAgentAdapter.act(agent_id, context, action_space=None)` | 同上 | 固定脚本 → `NormalizedAgentAction`（含 `prompt_hash`） |
| 9 | `UpstreamAgentAdapter.act(...)` → `normalize_agent_action(action)` | 同上 / `action_normalizer.py` | 上游 `AgentAction` → `NormalizedAgentAction`，并复核 `persona_hash` 未变 |
| 10 | `assert_no_governance_action(name)` | `action_normalizer.py` | 命中 `governance/intervention/inject_opinion/set_opinion/set_edge/set_exposure/boost/polarization` 即抛错 |
| 11 | `to_upstream_action_space(types)` | 同上 | M00 动作名 → 上游 `post/comment/repost/quote/like/follow/unfollow/mute` |
| 12 | `build_runtime_manifest(persona_adapter, agent_adapter)` | `population/runtime_manifest.py` | 汇总 Persona 库哈希、模型、动作空间与「哈希是否已验证」 |

## 3.3 字段表：`AgentRef`

| 字段 | 类型 | 说明 |
|---|---|---|
| `agent_id` | str | 全链路主键；Persona 库内唯一 |
| `persona_hash` | str(64 hex) | 记录的规范 JSON SHA-256；**仿真期间不得变化**，格式严格校验 |
| `persona_schema_version` | str | 必须等于记录里的 `schema_version`（当前 `odin.persona.v1`） |
| `schema_version` / `experiment_id` / `run_id` / `arm_id` / `round` / `created_at` | 继承自 `ODINBaseModel` | `round` 在此无意义，保持 `None` |

## 3.4 字段表：`RuntimeManifest`

| 字段 | 类型 | 说明 |
|---|---|---|
| `agent_adapter` | str | `mock` / `upstream` |
| `llm_backend` | str | 适配器上报的后端名（`mock`、`ollama`、`openai_compat`） |
| `model_id` | str | 模型标识；Mock 为 `deterministic-mock-v1` |
| `persona_library_path` | str | 绝对路径，反斜杠转 `/` |
| `persona_library_sha256` | str | 整个 JSONL 文件的字节级哈希 |
| `agents[]` | `AgentRef` | Persona 库中全部 Agent 的引用副本 |
| `allowed_action_types` | list[str] | 归一化后的 M00 动作名，**不含治理动作** |
| `persona_hash_verified` | bool | `PersonaAdapter.verify_unchanged() && AgentAdapter.verify_persona_hashes()`；为 `False` 时 `build_s0` 直接拒绝生成 S₀ |

## 3.5 字段表：`NormalizedAgentAction`

| 字段 | 类型 | 说明 | 来源 |
|---|---|---|---|
| `agent_id` | str | 行动者 | 上游 / Mock |
| `turn` | int ≥ 0 | 该 Agent 的行动轮次计数（Mock 内部自增） | 适配器 |
| `raw_action_type` | str | Runtime 原始动作名（保留，便于审计） | 上游 |
| `action_type` | enum \| None | 归一化后 M00 动作；`none` → `None` | `UPSTREAM_TO_ACTION_TYPE` 映射 |
| `content` | str | 文本内容 | Runtime |
| `target_id` | str \| None | 目标内容 / 目标 Agent | Runtime 或 `context_snapshot.target_id` |
| `model_id` | str | 模型标识 | Runtime |
| `prompt_hash` | str | 提示词 + 上下文的确定性哈希（Mock 用 `sha256(canonical_json(...))`） | 适配器 |
| `persona_hash` | str | 复核用；不匹配即抛错 | Runtime |
| `context_snapshot` | dict | 行动时刻的上下文/记忆快照；**不写回 Persona** | 适配器 |
| `created_at` | str \| None | 时间字符串（可为 `None`） | Runtime |

## 3.6 字段表：`AgentRuntimeConfig` / `LLMConfig`

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `agent_adapter` | `mock` \| `upstream` | `mock` | 决定用离线脚本还是真实 Runtime |
| `llm.backend` | `mock` \| `ollama` \| `openai_compat` | `mock` | LLM 后端 |
| `llm.model` | str \| None | `None` | 模型名 |
| `llm.base_url` | str \| None | `None` | 端点 |
| `llm.api_key_env` | str \| None | `ODIN_LLM_API_KEY` | **凭证只从环境变量读，不落盘** |
| `llm.timeout` | int ≥ 1 | `120` | 超时秒数 |
| `llm.options` | dict | `{}` | 解码参数；会传给上游 `RuntimeConfig.decoding_params` |
| `upstream_runtime_path` | str \| None | `None` | 上游 Runtime 目录（或环境变量 `ODIN_UPSTREAM_RUNTIME_PATH`） |
| `db_path` | str | `data/intermediate/odin_agents.db` | 上游记忆库位置（**不属于 Persona**） |
| `action_space` | list[str] | `["create_post","reply","like","follow"]` | 会被 `assert_no_governance_action` 逐项校验 |

## 3.7 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **新增** | 每条 Persona 的 `persona_hash`；整库 `persona_library_sha256` |
| **形态转换** | `dict` → `MappingProxyType` + `tuple`（不可变视图），调用方无法写回 |
| **新增** | `NormalizedAgentAction` 的来源元信息（`model_id` / `prompt_hash` / `context_snapshot`） |
| **新增** | 记忆写入**运行期容器**（`MockAgentAdapter._memories`、上游 SQLite），不写 Persona |
| **强制不变** | `persona_hash` 在多轮调用后必须不变；`verify_unchanged()` 与 `verify_persona_hashes()` 为唯一判据 |
| **禁止** | action_space 与动作类型不得含治理语义；任何干预类动作不得进入普通 Agent 的 action_space |

---

# 4. P2：初始状态 S₀ 生成（M03 + M04）

## 4.1 职责

用**同一套 Agent 集合**同时产生三样东西：初始意见向量、初始关注网络、初始状态引用；三者装配为可持久化的 `S0Bundle`。**初始意见与 Persona 背景文本无关**——意见只由分布配置与种子决定。

## 4.2 函数调用链（`initialization/orchestrator.py: build_s0`）

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `PersonaAdapter(...)` + `agent_refs()` | `population/persona_adapter.py` | → `AgentRef[]`（节点集合的唯一来源） |
| 2 | `build_llm_adapter(cfg)` / `DeterministicMockLLM()` | `population/llm.py` | → `LLMAdapter` |
| 3 | `build_agent_adapter(...)` | `population/runtime_adapter.py` | → `AgentAdapter` |
| 4 | `create_network_snapshot(agent_ids, network_config, seed=seeds.network, round=0)` | `network/snapshot.py` | → `NetworkSnapshot` |
| 5 | `generate_follow_graph(agent_ids, config, seed)` | `network/graph_factory.py` | 节点编号 `0..n-1` ↔ `sorted(agent_ids)`；`random`/`barabasi_albert`/`small_world`/`sbm` |
| 6 | `edges_from_graph(graph, agent_ids, weight)` | 同上 | 下标边 → Agent ID 边，剔除自环；权重必须在 `[0,1]` |
| 7 | `compute_network_stats(graph, directed)` | `network/graph_metrics.py` | → `NetworkStats` |
| 8 | `initialize_opinions(agent_ids, issue_id, schema, config, seed=seeds.opinion_init)` | `initialization/opinion_initializer.py` | → `(OpinionState[], summary)` |
| 9 | `build_initial_agent_states(experiment_id, agent_refs, opinions)` | `initialization/agent_initializer.py` | → `InitialAgentState[]`（一一配对，含重复/缺失校验） |
| 10 | `build_initial_social_state(experiment_id, opinions, network_snapshot)` | `initialization/state_initializer.py` | → `SocialState`（`state_id = s0_…`） |
| 11 | `build_runtime_manifest(...)` | `population/runtime_manifest.py` | → `RuntimeManifest`（`persona_hash_verified` 必须为真） |
| 12 | `InitializationManifest(...)` | `initialization/models.py` | → 方法/分布/种子/参数哈希登记 |
| 13 | `S0Bundle(...).save_json(path)` | `initialization/snapshot.py` | → S₀ JSON + 独立网络 JSON |

**初始意见的分布口径**（`initialize_opinions`）：

```text
gaussian_mixture:  components ~ Categorical(weights)
                   x = Normal(means[component], stds[component])   # 逐维
uniform:           x ~ U(low[d], high[d])
constant:          x = values[d]（所有 Agent 相同）
```

生成后按 `clip_to_schema_range`（默认 `true`）裁剪到逐维 `[min_value, max_value]`；为 `false` 时越界直接报错。

## 4.3 字段表：`NetworkSnapshot`（M04 主产物）

| 字段 | 类型 | 说明 |
|---|---|---|
| `snapshot_id` | str | `net_s{round}_{parameters_hash[:16]}`；被意见更新日志、指标、实验状态引用 |
| `round` | int ≥ 0 | S₀ 固定为 `0` |
| `graph_type` | str | 生成模型名 |
| `directed` | bool | 由 `parameters.directed` 决定（默认 `True`） |
| `seed` | int ≥ 0 | 本次生成使用的 `seed_bundle.network` |
| `node_ids` | list[str] | `sorted(agent_ids)`；必须与 Agent 集合完全一致 |
| `edges[]` | `NetworkEdge` | **只含 follow 边** |
| `stats` | `NetworkStats` | 基础统计 |
| `parameters_hash` | str | `sha256(graph_type, parameters, seed, node_ids)` |

**`NetworkEdge`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `source_id` | str | - | 关注者（viewer）；`A[i,j]=1` 表示 i 关注 j |
| `target_id` | str | - | 被关注者（意见来源）；不允许自环 |
| `edge_type` | enum | - | `follow` / `reply` / `mention` / `repost` / `quote` / `exposure`；**本阶段只写 `follow`** |
| `active` | bool | `True` | 仅 `active` 边参与 Feed 候选、指标与意见可接触集 |
| `weight` | float [0,1] | `1.0` | 影响力权重，同时进入邻接矩阵与指标加权 |

**`NetworkStats`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `node_count` / `edge_count` | int ≥ 0 | 节点数 / 边数 |
| `density` | float [0,1] | 图密度 |
| `avg_in_degree` / `avg_out_degree` | float ≥ 0 | 有向图分别统计入/出度；无向图二者相等 |
| `avg_clustering` | float [0,1] | 转无向后平均聚类系数（n<3 记 0） |
| `connected` | bool | 有向用弱连通；无向用连通 |
| `components` | int ≥ 0 | 连通分量数 |
| `directed` | bool | 与快照一致 |

**网络生成参数键（`NetworkConfig.parameters`）**

| 键 | 适用 `graph_type` | 默认 | 说明 |
|---|---|---|---|
| `directed` | 全部 | `True` | 无向拓扑会按「小编号→大编号」定向，避免双向重复边 |
| `p` | `random` / `small_world` | `0.1` | 连边概率 |
| `average_degree` | `random` | - | 给出时覆盖 `p = average_degree/(n-1)` |
| `m` | `barabasi_albert` | `2` | 每个新节点连边数 |
| `k` | `small_world` | `4` | 近邻数（偶数化；`k<2` 退化为随机图） |
| `community_count` | `sbm` | `2` | 群落数（均分节点） |
| `p_in` / `p_out` | `sbm` | `0.3` / `0.05` | 群内 / 群间连边概率 |
| `weight` | 全部 | `1.0` | 写入每条 `NetworkEdge.weight` |

## 4.4 字段表：`OpinionState`（M03 主产物）

| 字段 | 类型 | 说明 |
|---|---|---|
| `agent_id` | str | 与 `AgentRef.agent_id` 一一对应 |
| `issue_id` | str | 来自 `IssueSpec.issue_id` |
| `round` | int ≥ 0 | S₀ 固定 `0` |
| `dimension_schema_version` | str | 来自 `DimensionSchema.schema_version`；**不允许裸数组** |
| `values` | dict[str,float] | 维度名 → 数值；每个值必须有限（禁止 NaN / Inf） |

> **设计要点**：`values` 用**维度名做键**而非位置下标，因此跨版本读取不会错位；进入 M07 时才转成 `N×K` 矩阵，列顺序固定取 `DimensionSchema.dimension_names`。

## 4.5 字段表：`InitialAgentState` / `SocialState`

**`InitialAgentState`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `agent_id` | str | Agent 主键 |
| `persona_hash` | str | 复制自 `AgentRef`，用于运行期比对 |
| `opinion_state_id` | str | `op_{sha256(experiment_id, agent_id, 0)[:16]}` |
| `runtime_state_id` | str | `agent_{sha256(...)[:16]}` |

**`SocialState`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `state_id` | str | `s0_{sha256(experiment_id, opinion_ids, network_snapshot_id)[:16]}` |
| `round` | int ≥ 0 | `0` |
| `opinion_state_ids` | list[str] | 按 `agent_id` 排序的 `op_…` 列表 |
| `network_snapshot_id` | str | 指向 `NetworkSnapshot.snapshot_id` |
| `feed_state_id` | str \| None | S₀ 阶段为 `None`（尚无 Feed） |
| `content_ids` | list[str] | S₀ 阶段为空（尚无帖子） |

## 4.6 字段表：`InitializationManifest` / `S0Bundle`

**`InitializationManifest`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `method` | str | 固定 `sprint2/persona+opinion+network.v1` |
| `opinion_distribution` | str | 实际使用的分布名 |
| `dimension_schema_id` | str | 维度 Schema 标识 |
| `issue_id` | str | 议题标识 |
| `seeds` | dict[str,int] | `{"network": …, "opinion_init": …}` |
| `parameters` | dict | `opinion`（分布 + 参数）、`network`（图类型 + 参数）、`agent_adapter`、`llm_backend`、`model` |
| `parameters_hash` | str | `sha256(distribution, parameters, seed)`；与运行参数绑定 |
| `persona_library_sha256` | str | Persona 库字节级哈希 |
| `network_snapshot_id` | str | 与 `SocialState.network_snapshot_id` 一致 |

**`S0Bundle`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | str | `1.0` |
| `experiment_id` | str | 实验标识 |
| `state` | `SocialState` | S₀ 状态引用 |
| `opinions[]` | `OpinionState` | 全部 Agent 的初始意见 |
| `initial_agents[]` | `InitialAgentState` | Agent ↔ 意见 ↔ Runtime 状态的三方绑定 |
| `network_snapshot` | `NetworkSnapshot` | S₀ 关注图 |
| `runtime_manifest` | `RuntimeManifest` | Persona / 模型来源 |
| `initialization_manifest` | `InitializationManifest` | 初始化方法与种子 |

## 4.7 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **新增** | `OpinionState`：每个 Agent 恰好一条，`round=0`，维度键来自外部 Schema |
| **新增** | `NetworkSnapshot`：节点集合严格等于 Agent 集合；边类型只有 `follow` |
| **新增** | 三类确定性 ID：`op_`、`agent_`、`s0_`；网络 `net_s0_` |
| **新增** | `InitializationManifest.parameters_hash` 与 `persona_library_sha256` |
| **约束** | `set(network.node_ids) == set(agent_ids) == set(opinions.agent_id)`，任一不等即报错 |
| **禁止** | 初始意见不得读取 Persona 的 `identity.background` / 政治社会态度 / `values_interests` |
| **禁止** | 不生成帖子、不生成 Feed、不生成曝光（这些属于 P5/P6） |
| **可复现** | 固定 `seed_bundle.network` 与 `seed_bundle.opinion_init` ⇒ `snapshot_id`、`s0_…` 完全一致 |

## 4.8 S₀ 分流（M11）

`experiments/state_forker.py` 把 `S0Bundle` 与配置封装为 `ExperimentState`，再为每个实验组**深拷贝**一份：

| 字段 | 类型 | 说明 |
|---|---|---|
| `bundle` | `S0Bundle` | `X₀`（意见）+ `G₀`（网络）+ Agent 引用 |
| `loaded` | `LoadedExperiment` | `Θ_t` 模型/指标/预警/Feed 参数与配置 |
| `environment` | `GovernanceEnvironment` | `F₀` 治理环境变量（初始为全默认） |
| `seed_plan` | `SeedPlan` | `R_t` 五条独立随机子流 |
| `group_labels` | dict[str,str] | 实验设定的群体标签（不得事后划分） |
| `project_root` / `config_hash` / `design_hash` / `group_label_source` | str / Path | 溯源 |

`baseline_hash()` 汇总「意见 + Agent 引用 + 网络边 + 群体标签 + 种子 + 四份运行配置 + 环境指纹」，`assert_same_baseline()` 要求所有组完全一致；`verify_isolation()` 要求组间无共享可变对象。

---

# 5. P3：极化指标与风险预警（M08 + M09）

## 5.1 职责

把某一轮的意见矩阵 `X_t` 映射为**扁平指标向量** `P_t`（不是单一分数），再把 `P_0…P_t` 的时间序列映射为**风险信号** `W_t`。两者严格分离：M08 只看当前状态，M09 只看历史序列。

## 5.2 函数调用链（M08）

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `OpinionMatrix.from_opinion_states(states, dimension_names)` | `opinion/base.py` | `OpinionState[]` → `N×K` 矩阵；`agent_ids` 强制字典序 |
| 2 | `edges_from_snapshot(snapshot)` | `analysis/models.py` | `NetworkSnapshot` → `[(source, target, weight)]`（仅 `follow` 且 `active`） |
| 3 | `MetricContext.from_matrix(matrix, group_labels=…, edges=…, parameters=…, missing_value_policy=…, computed_at=…, round=…)` | `analysis/models.py` | → `MetricContext` |
| 4 | `build_default_registry(metric_config=…)` | `analysis/registry_setup.py` | 注册 9 个内置指标；配置里出现未注册 `metric_id` 即报错 |
| 5 | `build_timeseries(registry, experiment_id, run_id, model_name, model_version, metric_ids, created_at)` | `analysis/timeseries.py` | → 空 `PolarizationTimeSeries`（含公式版本与指标定义快照） |
| 6 | `compute_snapshot(registry, context, metric_ids)` | `analysis/timeseries.py` | → `PolarizationSnapshot`（扁平键值） |
| 7 | `MetricRegistry.compute(metric_ids, context)` → `Metric.compute(context)` | `analysis/metric_registry.py` | 逐个指标：输入校验 → `_compute` → 结果校验 |
| 8 | `Metric.validate_input(context)` | 同上 | 缺 `group_labels` / `edges` 时 `skip`，**不填 0** |
| 9 | `resolve_dimension_weights(n_dimensions, params)` | `analysis/models.py` | 逐维权重归一化（默认均权） |
| 10 | `PolarizationTimeSeries.append(snapshot)` | `analysis/timeseries.py` | 轮次必须严格递增；`P_0` 只能计算一次 |
| 11 | `PolarizationSnapshot.to_contract()` | 同上 | → M00 `PolarizationMetrics`（`overall_score=None`） |

## 5.3 内置指标与输出键（扁平键 = `metric_id.key`）

| `metric_id` | 类别 | 输出键 | 需要的输入 |
|---|---|---|---|
| `dimension_variance` | 离散程度 | `variance.<dim>`、`variance_weighted` | opinions, dimensions |
| `opinion_std` | 离散程度 | `std.<dim>`、`std_weighted` | opinions, dimensions |
| `group_between_variance` | 群体分离 | `between.<dim>`、`within.<dim>`、`between_ratio.<dim>`、`between_weighted`、`within_weighted` | + group_labels |
| `group_center_distance` | 群体分离 | `max_center_distance`、`mean_center_distance`、`max_abs_diff.<dim>` | + group_labels |
| `cross_group_edge_ratio` | 网络分隔 | `cross_group_edge_ratio`、`weighted_cross_group_edge_ratio`、`same_group_edge_ratio` | + group_labels, edges |
| `edge_opinion_distance` | 网络同质性 | `edge_distance.<dim>`、`edge_distance_weighted` | edges |
| `modularity` | 网络群落 | `modularity` | + group_labels, edges |
| `distribution_shape` | 分布形态 | `skew.<dim>`、`excess_kurtosis.<dim>`、`peak_count.<dim>`、`bimodality_coefficient.<dim>` | opinions, dimensions |
| `polarization_score` | 综合对照 | `score`、`z.variance_weighted`、`z.between_weighted` | + group_labels, 固定基线 |

**读表要点**

- `dimension_variance` / `opinion_std` 的 `ddof` 固定为 `0`；若配置试图改成别的值，直接 `MetricInputError`（改口径必须升版本号）。
- `polarization_score` 必须同时提供 `composite.weights`（和为 1）与 `composite.reference.{variance_weighted,between_weighted}.{mean,std}`，否则 `status="skipped"`；基线**逐轮固定**，不得按当前轮次重算。
- 缺群体标签时，所有 `required_inputs` 含 `group_labels` 的指标返回 `status="skipped"` 且 `values={}`，`PolarizationSnapshot.skipped_metrics` 记录原因。
- `modularity` 的社区集合来自**实验标签**，不是算法自动发现的社区。

## 5.4 字段表：`MetricContext` / `MetricDefinition` / `MetricResult`

**`MetricContext`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int | 本快照轮次 |
| `opinions` | `np.ndarray(N,K)` | 复制后保存，避免调用方改写 |
| `agent_ids` | list[str] | 行索引；字典序 |
| `dimension_names` | list[str] | 列索引；来自 `DimensionSchema` |
| `group_labels` | dict[str,str] \| None | Agent → 群体；缺失则该类指标 skip |
| `edges` | list[tuple] \| None | `(source, target, weight)` |
| `parameters` | dict | 指标参数（`dimension_weights`、`composite`、`group_label_source` 等） |
| `missing_value_policy` | str | 原样写入结果 |
| `computed_at` | datetime \| None | 计算时刻 |

**`MetricDefinition`（注册表元数据）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `metric_id` | str | 指标主键 |
| `name` / `description` | str | 展示与解释 |
| `version` | str(`x.y.z`) | 公式版本；同 ID 同版本不允许被其它实现覆盖 |
| `scope` | str | `population_dimension` / `population_group` / `network_*` / `distribution` / `composite` |
| `category` | str | `opinion_dispersion` / `group_separation` / `network_separation` / `network_opinion_homogeneity` / `distribution_shape` / `composite` |
| `input_schema` | list[str] | 声明的输入依赖 |
| `parameters` | dict | 默认参数（可被 `MetricContext.parameters` 覆盖） |
| `formula_ref` | str | 公式文档引用 |
| `direction` | str | `higher_more_polarized` / `higher_more_separated` / `lower_more_homogeneous` / `context_dependent` |
| `valid_range` | tuple \| None | 合法数值范围 |

**`MetricResult`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `metric_id` / `version` / `formula_ref` | str | 溯源三元组 |
| `round` | int | 轮次 |
| `values` | dict[str,float] | 分项键 → 数值（未加 `metric_id` 前缀） |
| `sample_size` | int ≥ 0 | 默认 Agent 数；网络类指标为边数 |
| `missing_value_policy` | str | 口径 |
| `parameters` | dict | 生效参数（含维度权重） |
| `computed_at` | datetime \| None | 计算时刻 |
| `details` | dict | 解释性明细（组均值、组大小、峰中心、边数等） |
| `status` | str | `valid` / `skipped` |
| `notes` | list[str] | 跳过或降级原因 |

## 5.5 字段表：`PolarizationSnapshot` / `PolarizationTimeSeries`

**`PolarizationSnapshot`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int | 轮次 |
| `values` | dict[str,float] | **扁平键** `metric_id.key` → 数值 |
| `metric_versions` | dict[str,str] | `metric_id` → 版本 |
| `formula_refs` | dict[str,str] | `metric_id` → 公式引用 |
| `skipped_metrics` | dict[str,str] | 被跳过的指标 → 原因（**不填 0**） |
| `sample_size` | int ≥ 0 | 各指标 `sample_size` 的最大值 |
| `missing_value_policy` | str | 口径 |
| `computed_at` | datetime \| None | 计算时刻 |

**`PolarizationTimeSeries`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `experiment_id` / `run_id` | str | 归属 |
| `model_name` / `model_version` | str | 产生意见的模型（用于溯源，非指标版本） |
| `snapshot_rounds` | list[int] | 已记录轮次（严格递增） |
| `snapshots[]` | `PolarizationSnapshot` | `P_0…P_T` |
| `formula_versions[]` | `FormulaVersion` | 本次运行使用的公式版本快照 |
| `metric_definitions[]` | `MetricDefinition` | 指标定义快照 |
| `created_at` | datetime \| None | 运行开始时间 |

## 5.6 函数调用链（M09）

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `FeatureExtractor.metric_keys(snapshot_values)` | `warning/feature_extractor.py` | 由 `config.metric_keys` 或规则 `metric` 解析出扁平键列表 |
| 2 | `resolve_metric_key(values, metric)` | 同上 | 精确匹配优先；否则要求该 `metric_id` 只有唯一分项，多分项必须写全键 |
| 3 | `history_from_timeseries(series, up_to_round, metric_key)` | 同上 | **遇到 `round > up_to_round` 立即 break**，物理上无法读未来 |
| 4 | `compute_rolling(history, window_size, ddof)` | `warning/rolling_statistics.py` | → `RollingStats`（不足窗口返回 `insufficient_history`） |
| 5 | `autocorrelation_lag1(window)` / `ols_slope(window)` | 同上 | AC1（分母为 0 时 `None`）；OLS 斜率 + 标准误 + 95% CI + R² |
| 6 | `FeatureExtractor.extract(history, round, metric_key)` | `warning/feature_extractor.py` | → `FeatureVector`（叠加固定基线 z 分数） |
| 7 | `FeatureExtractor.extract_round(series, up_to_round)` | 同上 | 该轮全部指标键的特征向量 |
| 8 | `RuleBasedWarningModel.evaluate(features, round, run_id)` | `warning/rule_based_warning.py` | 逐规则判定 → `WarningResult`；轮次必须严格递增 |
| 9 | `evaluate_timeseries(series, run_id, up_to_round=None)` | 同上 | 逐轮评估，返回不含未来信息的序列 |
| 10 | `WarningResult.to_contract()` | `warning/warning_schema.py` | 仅 `triggered` 时生成 M00 `WarningEvent` |
| 11 | `warning_result_id(...)` | 同上 | `warn_{sha256(run_id, round, 版本, 触发规则, status)[:16]}` |

## 5.7 字段表：`FeatureVector` 与滚动特征定义

**特征公式（`rolling_statistics.py`）**

```text
mean_t    = Σ P_r / W
Var_t     = Σ (P_r − mean_t)² / (W − ddof)
AC1_t     = Σ y_r·y_{r−1} / Σ y_r²          , y_r = P_r − mean_t
beta_t    = Σ (s−s̄)(P_s−P̄) / Σ (s−s̄)²      , s = 1…W
level_t   = P_t
change_t  = P_t − P_{t−1}
```

**`FeatureVector`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `metric_key` | str | 扁平指标键 |
| `round` | int | 当前轮 |
| `window_size` | int ≥ 2 | W |
| `ddof` | int ≥ 0 | 方差口径（固定并记录） |
| `status` | str | `valid` / `insufficient_history` |
| `valid_observations` | int ≥ 0 | 窗口内有效观测数 |
| `values` | dict[str,float] | 特征名 → 值；仅含**有限**数值 |
| `values.level` | float | 窗口末值 |
| `values.mean` | float | 窗口均值 |
| `values.variance` | float | 固定 ddof 方差 |
| `values.ac1` | float | 一阶自相关（常数序列无定义） |
| `values.trend_slope` | float | OLS 斜率 |
| `values.slope_stderr` | float | 斜率标准误 |
| `values.r_squared` | float | 拟合 R² |
| `values.change` | float | 末值 − 次末值 |
| `values.<baseline>_zscore` | float | 固定基线 z 分数（仅当配置了 `baseline`） |
| `ci95_slope` | tuple[float,float] \| None | `beta ± 1.96·stderr`；**不是显著性检验** |
| `undefined_features` | list[str] | 未定义特征（如常数序列的 `ac1`），后续条件判为「阈值不可用」 |
| `notes` | list[str] | 缺失/排除/未定义说明 |

## 5.8 字段表：`WarningResult`

| 字段 | 类型 | 说明 |
|---|---|---|
| `warning_id` | str | `warn_…` 确定性 ID |
| `run_id` | str \| None | 归属 run |
| `round` | int | 当前轮 |
| `status` | str | `ok`（有触发）/ `no_trigger` / `insufficient_history` |
| `risk_score` | float [0,1] | 由最高风险等级映射：`none 0.0 / low 0.2 / medium 0.5 / high 0.8 / critical 1.0` |
| `risk_level` | enum | `RiskLevel`；取所有触发规则中的最高级 |
| `triggered_rules` | list[str] | 实际触发的 `rule_id`（**必须非空才生成契约事件**） |
| `feature_values` | dict[str,float] | 扁平特征：`<metric_key>::<feature>` |
| `features[]` | `FeatureVector` | 完整特征向量（含未参与判定的指标） |
| `rule_evidence[]` | `RuleEvidence` | 每条规则的判定明细 |
| `reasons` | list[str] | 人读解释（逐条列出未命中原因） |
| `warning_model_version` | str | 预警模型版本 |
| `threshold_config_version` | str | 阈值配置版本 |
| `evidence_sufficiency` | float [0,1] | 窗口有效比例 × 连续命中比例 |
| `metric_ref` | str \| None | 第一个指标键，便于回溯 |

**`RuleEvidence` / `ConditionEvidence`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `rule_id` / `metric_key` / `risk_level` | str | 规则标识 |
| `triggered` | bool | 是否达到连续窗口要求 |
| `conditions[]` | `ConditionEvidence` | 原子条件明细 |
| `consecutive_windows` | int ≥ 0 | 连续命中窗口数 |
| `required_consecutive_windows` | int ≥ 1 | 配置要求 |
| `threshold_sources` | list[str] | 阈值来源去重列表 |
| `reasons` | list[str] | 未触发原因 |
| `feature_snapshot` | dict[str,float \| None] | 判定时快照的 6 个基础特征 + 基线特征 |
| `ConditionEvidence.feature/operator/threshold` | str/str/float | 原子条件 |
| `ConditionEvidence.observed` | float \| None | 实际观测值 |
| `ConditionEvidence.status` | str | `hit` / `miss` / `unavailable` / `threshold_unavailable` |
| `ConditionEvidence.note` | str | 说明 |

**M00 `WarningEvent`（契约投影）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `warning_id` / `round` | str / int | 直接复制 |
| `risk_score` | float [0,1] | 直接复制 |
| `risk_level` | enum | 直接复制 |
| `triggered_rules` | list[str]（非空） | 直接复制 |
| `metric_ref` | str \| None | 直接复制 |

## 5.9 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **形态转换** | `OpinionState[]`（字典）→ `OpinionMatrix`（`N×K` 矩阵）→ `dict[str,float]`（扁平指标） |
| **新增** | `P_t` 扁平键；`metric_versions` / `formula_refs`；`skipped_metrics` 原因 |
| **新增** | `FeatureVector` 的 8 个基础特征（+ 基线 z 分数）；`ci95_slope` |
| **新增** | `WarningResult`；仅在触发时投影为 `WarningEvent` |
| **不填 0** | 窗口不足 → `status=insufficient_history`；指标不适用 → `skipped`；特征未定义 → `undefined_features`；基线 std 过小 → `threshold_unavailable` |
| **只读约束** | M09 只能访问 `round ≤ t` 的快照；`evaluate` 拒绝非递增轮次 |
| **禁止** | 不修改意见、网络、Feed；不产生治理动作 |

---

# 6. P4：治理决策与计划（M10）

## 6.1 职责

外部控制层根据「决策时刻可见的观测」产生一个**治理计划**，并声明它在哪一轮生效。治理**不直接改意见、不直接改 Persona**，只改声明过的环境变量（`feed.*` / `network.*`）。

## 6.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `create_policy(config, policy_id)` / `build_policies(configs)` | `governance/policies.py` | 策略键 → 插件实例（未注册直接拒绝） |
| 2 | `GovernanceObservation(...)` | 同上 | 决策前观测对象（`scheduler.py` 组装） |
| 3 | `executor.decide(observation)` | `governance/executor.py` | → `(GovernancePlan, ActionExecutionRecord)` |
| 4 | `policy.trigger(observation, warning_event)` | `governance/policies.py` | `trigger_on`: `warning`→有事件即真；`always`→恒真；`round`→`round ≥ start_round` |
| 5 | `executor` 活跃动作抑制 | 同上 | `len(active_action_ids) ≥ max_active_actions` 时抑制并记录 `suppressed_reason` |
| 6 | `policy.plan(observation, warning_event=None, effective_offset=1)` | 同上 | 计算 `planned_at_step=t`、`effective_from_step=t+1`、`ended_at_step` |
| 7 | `policy.build_parameters(observation)` | 子类 | 生成 `target_*` 与 `parameters` |
| 8 | `policy.validate(plan, environment)` | 同上 | 校验生效轮次、动作类型、作用点、参数范围 |
| 9 | `ActionExecutionRecord.transition(status, round, note)` | `governance/models.py` | 追加状态迁移 `proposed→validated→scheduled`（或 `rejected`） |
| 10 | `executor.expire(t)` | `governance/executor.py` | 到期动作按 `restore` 还原环境，记 `expired` |
| 11 | `executor.apply_due(t)` | 同上 | 只应用 `effective_from_step == t` 且未应用过的计划 |
| 12 | `policy.apply(plan, environment, effective_step)` | `governance/policies.py` | → `EnvironmentPatch`（空补丁 = `no_op`） |
| 13 | `apply_patch(environment, patch)` | `governance/environment.py` | → `(before_hash, after_hash, restore)` |

**动作生命周期**（`ACTION_STATUSES`）：

```text
proposed → validated → scheduled → applied → measured → expired
                 ↘ rejected
```

## 6.3 字段表：`GovernanceObservation`（决策输入）

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int ≥ 0 | 决策轮 t |
| `run_id` | str \| None | 归属 |
| `metrics` | dict[str,float] | 当前 `P_t`（扁平键） |
| `warning` | `WarningResult` \| None | 完整预警结果 |
| `warning_event` | `WarningEvent` \| None | 仅触发时非空（`trigger` 的判据） |
| `agent_ids` | list[str] | 全体 Agent（`scope_type=all` 时使用） |
| `group_labels` | dict[str,str] | Agent → 群体（`community` 作用域与桥接策略使用） |
| `cross_group_content_ids` | list[str] | 跨群体候选内容（Feed 多样性策略的素材） |
| `active_action_ids` | list[str] | 当前生效动作（用于抑制判断） |
| `environment_hash` | str \| None | 观测时刻环境指纹 |

## 6.4 字段表：`GovernancePlan`

| 字段 | 类型 | 说明 |
|---|---|---|
| `action_id` | str | `act_{sha256(身份块)[:16]}` |
| `decision_id` | str | `dec_{sha256(身份块)[16:32]}` |
| `policy_id` / `policy_version` | str | 插件键与版本 |
| `strategy_id` / `strategy_version` | str | 策略标识与版本 |
| `action_type` | enum | `GovernanceActionType`：`no_op`/`counter_speech`/`exposure_adjustment`/`network_intervention`/`agent_selection`/`framing` |
| `intervention_surface` | str | `feed` / `network` / `none` |
| `target_scope` | `TargetScope` | `scope_type` + `agent_ids` + `community_ids` |
| `target_agent_ids` | list[str] | 展开后的目标 Agent |
| `target_group_ids` | list[str] | 目标群体 |
| `target_content_ids` | list[str] | 目标内容（Feed 注入候选） |
| `parameters` | dict | 策略参数（如 `exposure_mix`、`extra_content_ids`、`bridge_edges`、`top_k`） |
| `dose` | float [0,1] \| None | 剂量代理 |
| `planned_at_step` | int ≥ 0 | 决策轮 |
| `effective_from_step` | int ≥ 0 | 生效轮（= 决策轮 + `effective_offset`） |
| `duration_steps` | int ≥ 1 | 持续轮数（来自 `duration_rounds`） |
| `ended_at_step` | int ≥ 0 | `effective_from_step + duration_steps − 1` |
| `execution_constraints` | dict | 固定写入 `no_persona_write` / `no_opinion_write` / `max_active_actions` |
| `trigger_warning_id` | str \| None | 触发来源预警 ID |
| `trigger_rules` | list[str] | 触发规则 ID |

**身份块**（决定 `action_id`/`decision_id`）：`run_id`、`policy_id`、`policy_version`、`planned_at_step`、`effective_from_step`、`warning_id`、`environment_hash`。

## 6.5 字段表：`ActionExecutionRecord` / `StatusTransition`

| 字段 | 类型 | 说明 |
|---|---|---|
| `action_id` / `decision_id` / `run_id` | str | 主键与归属 |
| `policy_id` / `policy_version` / `strategy_id` | str | 策略溯源 |
| `status` | str | 生命周期状态之一 |
| `planned_at_step` / `effective_from_step` / `duration_steps` / `ended_at_step` | int | 时序 |
| `applied_at_step` / `expired_at_step` | int \| None | 实际生效 / 结束轮次 |
| `before_environment_hash` / `after_environment_hash` | str \| None | **仅环境变量**哈希（不含轮次与调度状态） |
| `changed_fields` | list[str] | 实际改变的字段（`feed.intervention_enabled` 等）；`no_op` 为 `[]` |
| `parameters` | dict | 计划参数副本 |
| `result_summary` | dict | `validation`、`triggered`、`selected_policy_id`、`suppressed_reason`、`restore`、`report`、`patch_notes`、`feedback_history` |
| `feedback` | dict[str,float \| None] | 最近一次反馈分项 |
| `warning_id` | str \| None | 触发源 |
| `plan` | `GovernancePlan` \| None | 原始计划 |
| `status_history[]` | `StatusTransition` | append-only 迁移：`round` / `status` / `note` |
| `notes` | list[str] | 附加说明（幂等跳过、校验错误等） |

## 6.6 字段表：`GovernanceEnvironment` / `EnvironmentPatch`

**`FeedEnvironment`**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `intervention_enabled` | bool | `False` | 是否启用治理候选注入 |
| `intervention_id` | str \| None | `None` | 生效动作 ID；写入每条干预曝光的 `intervention_id` |
| `exposure_mix` | float [0,1] | `0.0` | 跨群曝光混合强度 |
| `extra_content_ids` | list[str] | `[]` | 强制加入候选的内容 |
| `top_k` | int ≥ 1 \| None | `None` | 覆盖 `feed_size` |

**`NetworkEnvironment`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `bridge_edges[]` | `NetworkEdge` | 治理新增的跨群 follow 边（**与基线网络分开存储**） |

**`GovernanceEnvironment`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int ≥ 0 | 当前轮（**不参与** `environment_hash`） |
| `feed` | `FeedEnvironment` | Feed 侧变量 |
| `network` | `NetworkEnvironment` | 网络侧变量 |
| `active_action_ids` | list[str] | 当前生效动作（**不参与** hash） |

`fingerprint()` 只取 `feed` + `network`；`environment_hash()` 对其做 `sha256(canonical_json(...))`。

**`EnvironmentPatch`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `action_id` | str | 归属 |
| `changed_fields` | list[str] | 声明改变的字段路径 |
| `feed` / `network` | dict | 待赋值字段（`feed` 侧字段名 + `network.bridge_edges`） |
| `notes` | list[str] | 说明 |
| `is_empty`（属性） | bool | 空补丁即 `no_op` |

## 6.7 两种可执行策略的参数与作用点

| 策略 | `action_type` | `intervention_surface` | 关键参数 | 实际改变的字段 |
|---|---|---|---|---|
| `no_op` | `no_op` | `none` | 无（携带参数即 `rejected`） | 无，`changed_fields=[]` |
| `exposure_diversification` | `exposure_adjustment` | `feed` | `exposure_mix`、`max_extra_contents`、`top_k` | `feed.intervention_enabled/intervention_id/exposure_mix/extra_content_ids[/top_k]` |
| `bridge_contact` | `network_intervention` | `network` | `bridges_per_group_pair`、`edge_weight` | `network.bridge_edges` |

**`exposure_diversification` 的量化口径**：`quota = min(max_extra_contents, max(1, ceil(len(cross_group_candidates) * exposure_mix)))`，取排序后的前 `quota` 条作为 `extra_content_ids`。这是工程近似，**不声称还原平台推荐分布**。

**`bridge_contact` 的量化口径**：对群体两两配对，按 `bridges_per_group_pair` 交替方向取成员，生成 `follow` 边；已存在的 `(source, target)` 不重复添加。

## 6.8 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **新增** | `GovernancePlan`：决策轮与生效轮分离（`planned_at_step` vs `effective_from_step`） |
| **新增** | `ActionExecutionRecord` 的 append-only 状态历史与环境前后哈希 |
| **状态变化** | `GovernanceEnvironment`：`apply_due` 后 `feed.*` / `network.bridge_edges` 被改写；`expire` 后按 `restore` 还原 |
| **对照组** | `no_op` 同样走完 `proposed→validated→scheduled→applied→measured`，只是 `changed_fields=[]`、环境哈希不变 |
| **禁止** | 不写 `OpinionState`、不写 `PersonaRecord`、不使用 `ActionType`（普通社交动作枚举） |

---

# 7. P5：Feed 与信息曝光（M06）

## 7.1 职责

决定每个 Agent 本轮**可能看到**什么（候选）、**按什么顺序**看到（排序）、**实际送达**了什么（曝光）。关注关系 ≠ 曝光关系。

## 7.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `build_round_feeds(viewer_ids, **kwargs)` | `feed/feed_builder.py` | 对 `sorted(set(viewer_ids))` 逐个调用 `build_feed` |
| 2 | `build_feed(viewer_id, contents, follow_edges, config, seed, round, extra_content_ids, intervention_enabled, intervention_id, like_counts)` | 同上 | → `FeedView` |
| 3 | `generate_candidates(viewer_id, contents, follow_edges, extra_content_ids, extra_source_type, intervention_enabled, intervention_id, like_counts)` | `feed/candidate_generator.py` | → `FeedCandidate[]` |
| 4 | 抽样种子派生 | `feed/feed_builder.py` | `sample_seed = int(sha256(canonical_json([seed, round, viewer_id]))[:16], 16)` |
| 5 | `sample_candidates(candidates, pool_size, seed)` | `feed/ranking.py` | 超出池大小时 `random.Random(seed).sample`；否则按 `(content_id, sequence)` 稳定排序 |
| 6 | `rank_candidates(candidates, policy)` | 同上 | `chronological`：`(sequence, content_id)`；`engagement`：`(-like_count, sequence, content_id)` |
| 7 | 截断 | `feed/feed_builder.py` | 取前 `config.feed_size` 条（可被 `env.feed.top_k` 覆盖） |
| 8 | `collect_exposures(feeds, experiment_id, run_id, arm_id, shown_at)` | `feed/exposure_log.py` | 按 `viewer_id` 排序汇总 |
| 9 | `create_exposures(feed, ...)` | `feed/exposure_executor.py` | Feed 每条内容 → 且仅 → 一条 `ExposureRecord` |
| 10 | `verify_feed_exposure_alignment(feeds, records, round)` | `feed/exposure_log.py` | → `AlignmentReport`（遗漏 / 多余 / 顺序 / 来源 / 排序版本 / 干预引用） |
| 11 | `cross_group_exposure_rate(records, group_labels)` | `governance/feedback.py` | → `(rate, unlabeled_count)` |

## 7.3 字段表：`FeedCandidate` / `FeedView`

**`FeedCandidate`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `content_id` | str | 内容主键 |
| `author_id` | str | 作者（用于判定跨群） |
| `source_type` | enum | `follow_feed`（来自关注）/ `recommendation` / `trending` / `search` / `intervention`（治理注入） |
| `sequence` | int ≥ 0 | 平台生成序号；时间排序的确定性依据（**不用时钟**） |
| `like_count` | int ≥ 0 | 点赞数；`engagement` 排序使用 |
| `intervention_id` | str \| None | 仅治理注入候选非空 |

**`FeedView`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `viewer_id` | str | 观看者 |
| `round` | int ≥ 0 | 轮次 |
| `ranking_policy` | str | `chronological` / `engagement` |
| `ranking_policy_version` | str | 当前 `feed-ranking-v1`；写入曝光记录，便于口径追溯 |
| `items[]` | `FeedCandidate` | 已排序、已截断的送达列表（顺序即 `rank_in_feed`） |

## 7.4 字段表：`ExposureRecord`（= `ExposureEvent` + 溯源字段）

| 字段 | 类型 | 说明 |
|---|---|---|
| `exposure_id` | str | `exposure_{sha256(experiment, run, arm, round, viewer, content, rank)[:16]}` |
| `viewer_id` | str | 观看者 |
| `content_id` | str | 内容 |
| `author_id` | str | 作者（`ExposureEvent` 本身没有，此处补全以便跨群统计） |
| `source_type` | enum | 候选来源 |
| `round` | int ≥ 0 | 轮次 |
| `rank_in_feed` | int ≥ 1 | 在 Feed 中的位次（从 1 开始） |
| `shown_at` | datetime \| None | 送达时间（默认可为空） |
| `was_opened` | bool \| None | **默认 `None`**：只模拟送达，不推断阅读 |
| `was_interacted` | bool | 默认 `False`；本链路未回填交互 |
| `ranking_policy_version` | str | 排序口径版本 |
| `intervention_id` | str \| None | 治理动作引用 |
| `experiment_id` / `run_id` / `arm_id` | str | 溯源三元组 |

## 7.5 字段表：`FeedRoundSummary`（闭环驱动的每轮汇总）

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int | 轮次 |
| `environment_hash` | str | 构建该轮 Feed 时的环境指纹 |
| `feed_count` | int | 生成的 Feed 数（= 观看者数） |
| `exposure_count` | int | 曝光条数 |
| `unique_viewers` | int | 有曝光的观看者数 |
| `intervention_exposure_count` | int | 带 `intervention_id` 的曝光数（治理作用点的直接证据） |
| `cross_group_exposure_rate` | float \| None | 跨群曝光率；分母为 0 时 `None` |
| `unlabeled_exposure_count` | int | 无法判定群体的曝光数 |
| `bridge_edge_count` | int | 生效的桥接边数 |
| `active_action_ids` / `applied_action_ids` | list[str] | 环境侧证据 |

## 7.6 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **新增** | 候选集、排序结果、`rank_in_feed` |
| **新增** | `ExposureRecord`：Feed 与曝光**逐条一一对应**，`verify_feed_exposure_alignment` 为强制校验（`scheduler.py` 中不一致直接抛错） |
| **治理作用点** | `extra_content_ids` 改变候选集合；`intervention_id` 传到每条干预曝光；`follow_edges` 加入桥接边后改变候选来源 |
| **不推断** | `was_opened` 保持 `None`；送达 ≠ 阅读 ≠ 理解 |
| **可复现** | 同一 `(seed, round, viewer_id)` ⇒ 同一抽样与排序 |
| **禁止** | 曝光不得写成 `follow` 边；未送达的内容不得记为已曝光 |

---

# 8. P6：普通社交行动执行（M02 Mock → M05）

## 8.1 职责

Agent 只决定「做什么」；平台负责校验「能不能做」并执行「做完之后平台状态怎么变」。**Agent 的原始动作**与**平台执行结果**是两个独立对象，分别落盘。

## 8.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `MockAgentAdapter.act(agent_id, context)` | `population/runtime_adapter.py` | `context = {"round": t, "feed": [content_id...]}` → `NormalizedAgentAction` |
| 2 | `NormalizedAgentAction.to_platform_action()` | `population/action_normalizer.py` | → `PlatformAction`（`action_type=None` 时抛错） |
| 3 | `PlatformActionExecutor.execute(action, round, issue_id)` | `platform/action_executor.py` | → `ActionExecution{action, event, content}` |
| 4 | `validate_action(action, config, state, event_store, round, known_agent_ids, follow_edges)` | `platform/action_validator.py` | → `ValidationResult{valid, reason}` |
| 5 | `current_follow_targets(actor_id, follow_edges, event_store)` | 同上 | 由**基线关注边 + 已执行 follow 事件**推导当前关注集合 |
| 6 | `stable_id(prefix, experiment_id, run_id, arm_id, round, actor, action_type, target, content, nonce)` | `platform/ids.py` | → `act_…` / `evt_…`（`nonce = len(event_store.events)`） |
| 7 | `PlatformState.add_content(content)` | `platform/platform_state.py` | 分配 `sequence`（单调递增）后**副本**入库 |
| 8 | `PlatformState.add_like(like)` | 同上 | 追加 `LikeEvent` 副本 |
| 9 | `PlatformEventStore.append(action, event)` | `platform/event_store.py` | 原始动作按 `source_action_id` 存入 `actions`，事件追加到 `events` |

## 8.3 字段表：`PlatformAction`（Agent 原始动作）

| 字段 | 类型 | 说明 |
|---|---|---|
| `actor_id` | str | 行动者 |
| `action_type` | enum | `create_post` / `reply` / `repost` / `quote_post` / `like` / `follow` / `unfollow` / `mute` |
| `target_id` | str \| None | 目标内容或目标 Agent；`create_post` 可空 |
| `content` | str \| None | 文本；`create_post` 必填非空 |
| `content_id` | str \| None | 预留字段 |
| `schema_version` / `experiment_id` / `run_id` / `arm_id` / `round` / `created_at` | 继承 | 溯源 |

**动作校验规则**（`validate_action`）

| 规则 | 判定 |
|---|---|
| 行动者存在 | `actor_id ∈ known_agent_ids` |
| 平台白名单 | `allowed_action_types` 非空时动作必须在其中 |
| 不支持动作 | `mute` 一律 `rejected` |
| 每轮动作上限 | 该 Agent 该轮 **EXECUTED** 事件数 ≥ `max_actions_per_round` 即拒绝 |
| 目标存在 | `reply/repost/quote_post/like` 的 `target_id` 必须是 `PlatformState` 中已有内容 |
| 重复动作 | `repost` / `like` 同一 `(actor, type, target)` 已执行过即拒绝 |
| 关注自环 | `follow/unfollow` 不允许 `target == actor` |
| 关注目标存在 | `target ∈ known_agent_ids` |
| 重复关注 / 未关注取关 | 由 `current_follow_targets` 判定 |

## 8.4 字段表：`PlatformEvent`（平台执行结果）

| 字段 | 类型 | 说明 |
|---|---|---|
| `event_id` | str | `evt_…` |
| `source_action_id` | str | 引用原始动作（`act_…`） |
| `actor_id` | str | 行动者 |
| `action_type` | enum | 动作类型 |
| `status` | enum | `executed` / `rejected` |
| `target_id` | str \| None | 目标 |
| `content_id` | str \| None | 被操作内容（`follow/unfollow` 时为 `None`） |
| `created_content_id` | str \| None | 本次新建内容 ID（如有） |
| `follow_event` | `NetworkEvent` \| None | `follow/unfollow` 专用回执 |
| `reason` | str \| None | 拒绝原因 |
| `round` 等继承字段 | - | 溯源 |

> **拒绝也要落盘**：非法动作生成 `status=rejected` 的事件并写入 `platform_actions` 表，保证「尝试过什么」可审计。

## 8.5 字段表：内容对象

**`ContentRecord`（基类）**

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `content_id` | str | - | `post_…` / `cmt_…` / `rp_…` / `qt_…` |
| `author_id` | str | - | 作者 |
| `content_type` | enum | - | `post` / `comment` / `repost` / `quote` |
| `text` | str | - | 文本（非空） |
| `parent_id` | str \| None | `None` | 父内容 |
| `issue_id` | str \| None | `None` | 议题 |
| `sequence` | int ≥ 0 | `0` | 平台生成序号，由 `PlatformState.add_content` 赋值 |
| `round` 等继承字段 | - | - | 溯源 |

**子类型差异**

| 类型 | 额外字段 | 约束 |
|---|---|---|
| `Post` | 无 | `content_type` 固定 `post` |
| `Comment` | 无 | `parent_id` 必填 |
| `Repost` | `original_content_id` | 必填；`text` 复制父内容 |
| `QuotePost` | `original_content_id` | 必填；`text` 为引用语 |

**`LikeEvent`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `event_id` | str | `like_…` |
| `actor_id` | str | 点赞者 |
| `content_id` | str | 被点赞内容 |

## 8.6 字段表：`NetworkEvent`（关注变更回执）

| 字段 | 类型 | 说明 |
|---|---|---|
| `event_type` | str | `add` / `remove` |
| `edge_type` | enum | 只处理 `follow`；其它类型在 `apply_network_events` 中被忽略 |
| `source_id` / `target_id` | str | 关注者 / 被关注者；不允许自环 |

> **关键约束**：`follow/unfollow` 只生成 `NetworkEvent` 回执，**不直接改写** `NetworkSnapshot.edges`。当前关注集合由 `current_follow_targets` 在需要时动态推导；如需持久化，由 `apply_network_events(edges, events)` 显式生成新边表。

## 8.7 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **新增** | `PlatformEvent`（执行结果）与 `PlatformAction`（原始动作）分离记录 |
| **新增** | 内容对象：`Post` / `Comment` / `Repost` / `QuotePost`，均带 `sequence` |
| **新增** | `LikeEvent` 与 `NetworkEvent` |
| **平台状态变化** | `PlatformState.sequence` 自增；`contents` / `likes` 追加 |
| **网络不变量** | 关注边不因 `reply`/`exposure` 改变；`follow` 只作为事件记录 |
| **禁止** | 治理动作不进入本执行器；`PlatformAction` 与 `InterventionPlan` 是两套对象 |

---

# 9. P7：意见演化（M07）

## 9.1 职责

根据**实际可接触的网络/信息**、本轮**曝光与互动引用**、议题上下文与模型参数，计算 `X_{t+1}`。数学后端与 LLM 后端共用同一输出结构 `OpinionUpdate`，可整体替换。

## 9.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `create_model(opinion_config)` | `opinion/registry.py` | `engine` 必须是 `math`；`parameters.model` 经 `MODEL_ALIASES` 归一 → `DeGrootModel` / `MultiHKModel` |
| 2 | `bounds_from_config(config, schema)` | 同上 | → `OpinionBounds`（逐维范围 ∩ 全局范围） |
| 3 | `MathematicalOpinionEngine(model, schema, bounds, agent_ids, issue_id, network)` | `opinion/mathematical_engine.py` | 统一引擎壳 |
| 4 | `engine.initialize(agents, issue_spec, init_config)` | 同上 | 只做登记与一致性校验，**不生成/不改写意见** |
| 5 | `engine.update(X_t, exposures, interactions, issue_context, rng)` | 同上 | → `OpinionUpdate` |
| 6 | `OpinionUpdateModel.update(opinions, network, exposure, agent_params, issue_params, rng, step_context)` | `opinion/base.py` | 输入校验 → `_compute` → 输出校验 → 诊断 |
| 7 | `resolve_adjacency(network, agent_ids)` | `opinion/network.py` | `NetworkSnapshot`/边列表/矩阵/networkx → `N×N` 可接触权重矩阵 |
| 8 | `DeGrootModel._compute(...)` | `opinion/degroot.py` | `W` 行随机化后 `X_{t+1} = W X_t` |
| 9 | `MultiHKModel._compute(...)` | `opinion/bounded_confidence.py` | 加权欧氏距离 + 有界信任邻域 + 松弛更新 |
| 10 | `OpinionValidator.validate(values, policy, model_name, model_version, reason)` | `opinion/validators.py` | → `(矩阵, ValidationResult)`；`project` 策略下逐元素记录投影 |
| 11 | `hash_matrix(values)` / `hash_payload(payload)` | `opinion/base.py` | 输入/输出状态哈希（四舍五入 12 位） |
| 12 | `build_update_log_from_update(update, network_snapshot_id)` | `opinion/update_log.py` | → `OpinionUpdateLog`（append-only，轮次严格递增） |

## 9.3 两个模型的口径对比

| 项 | `DeGrootModel` | `MultiHKModel` |
|---|---|---|
| 公式 | `X_{t+1} = W X_t` | `d_ij=√(Σω_k(x_ik−x_jk)²)`；`N_i={j: A_ij>0 且 d_ij≤ε_i}∪{i}`；`x_i'=x_i+μ(mean_{j∈N_i}x_j−x_i)` |
| 关键参数 | `self_weight` | `convergence_rate`(μ∈[0,1])、`confidence_threshold`(ε)、`dimension_weights`(ω)、`include_self` |
| 随机性 | 确定性 | 确定性（`rng` 仅登记，备将来扩展） |
| 权重矩阵 | 行随机 `W`，空行退化为单位行 | 信任集合内的均匀权重 |
| 特有诊断 | `row_stochastic_max_error` | `network_restricted_count`、`confidence_rejected_count`、`mean_trust_set_size` |
| 是否使用曝光 | 否（仅网络可接触集合） | 否 |

> **可接触集合语义**：`follow` 边 `A[i,j]>0` 表示 i 本轮可接触 j 的意见。`_active_edges()` 把**基线网络 + 当前生效的桥接边**合并后传给 M07，因此桥接治理会真实进入意见更新。

## 9.4 字段表：`OpinionBounds`

| 字段 | 类型 | 说明 |
|---|---|---|
| `dimension_names` | tuple[str,...] | 列顺序，必须与 `DimensionSchema.dimension_names` 完全一致 |
| `lower` / `upper` | `np.ndarray(K)` | 逐维有效上下界（Schema 范围 ∩ 全局范围） |
| `opinion_min` / `opinion_max` | float \| None | 配置的全局范围（原值保留，便于溯源） |
| `policy` | str | `strict` / `project` |

## 9.5 字段表：`OpinionMatrix`

| 字段 | 类型 | 说明 |
|---|---|---|
| `agent_ids` | list[str] | **必须字典序**；行索引全程不变 |
| `dimension_names` | list[str] | 列索引，来自外部 Schema |
| `values` | `np.ndarray(N,K)` | 意见矩阵（`float64` 副本） |
| `round` | int ≥ 0 | 该矩阵对应轮次 |
| `issue_id` | str | 议题 |
| `dimension_schema_version` | str | 维度 Schema 版本 |

转换方法：`from_opinion_states()`（字典 → 矩阵，要求同批 `round`/`issue_id`/版本一致）、`to_opinion_states()`（矩阵 → 字典）、`to_dict()`（含完整 `values` 的嵌套列表，用于快照）。

## 9.6 字段表：`OpinionUpdate`（统一输出）

| 字段 | 类型 | 说明 |
|---|---|---|
| `from_round` | int | 输入轮次 t |
| `round` | int | 输出轮次 t+1 |
| `model_name` / `model_version` | str | 模型溯源 |
| `parameters_hash` | str | 模型名 + 版本 + 配置哈希 |
| `seed` | int \| None | 本轮使用的种子 |
| `state` | `OpinionMatrix` \| None | `X_{t+1}`；失败时为 `None` |
| `deltas` | `np.ndarray` \| None | `X_{t+1} − X_t`（逐元素） |
| `input_hash` / `output_hash` | str | 更新前后矩阵哈希 |
| `exposure_refs` | list[str] | 引用到的 `exposure_id`（去重排序） |
| `interaction_refs` | list[str] | 引用到的互动事件 ID（`event_id`/`action_id` 等） |
| `diagnostics` | dict[str,float] | 见 9.7 |
| `projections` | list[dict] | 越界投影明细 |
| `status` | str | `ok` / `failed` |
| `errors` | list[str] | 失败原因（**不静默补造数值**） |

## 9.7 `diagnostics` 字段一览

| 键 | 产生者 | 含义 |
|---|---|---|
| `max_abs_delta` | 基类 | 本轮最大绝对变化量 |
| `mean_abs_delta` | 基类 | 平均绝对变化量 |
| `invalid_value_count` | 基类 | 输入 + 输出中的 NaN/Inf 计数（应为 0） |
| `projected_count` | 基类 | 越界被投影的元素数 |
| `interaction_count` | 模型 | 有效非自环影响对数 |
| `row_stochastic_max_error` | DeGroot | 行和与 1 的最大偏差（应≈0） |
| `network_restricted_count` | HK | 因网络不可达而未被采纳的候选数 |
| `confidence_rejected_count` | HK | 因超出信任阈值而未被采纳的候选数 |
| `convergence_rate` | HK | 实际使用的 μ |
| `mean_trust_set_size` | HK | 平均信任集合大小 |

## 9.8 字段表：投影记录与 `OpinionUpdateLog`

**`projections[]`（`project` 策略下）**

| 字段 | 类型 | 说明 |
|---|---|---|
| `agent_id` | str | 越界元素所属 Agent |
| `dimension` | str | 越界维度 |
| `before` / `after` | float | 投影前后值 |
| `model_name` / `model_version` | str | 产生该值的模型 |
| `reason` | str | 投影原因（基类固定为「模型输出越界后的边界投影」） |

**`OpinionUpdateLog`**

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int | 必须严格递增 |
| `model_name` / `model_version` / `parameters_hash` | str | 溯源 |
| `seed` | int \| None | 本轮种子 |
| `input_hash` / `output_hash` | str | 更新前后哈希（失败时 `output_hash="unavailable"`） |
| `network_snapshot_id` | str \| None | 使用的基线网络 |
| `exposure_refs` / `interaction_refs` | list[str] | 引用 ID |
| `diagnostics` / `projections` | dict / list | 同上 |
| `status` / `errors` | str / list[str] | 执行状态 |

## 9.9 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **形态转换** | `OpinionState[]` ⇄ `OpinionMatrix`；`round` 从 t 变为 t+1 |
| **新增** | `input_hash` / `output_hash` / `deltas` / `diagnostics` / `projections` |
| **新增** | 曝光与互动引用（ID 级，不含内容立场） |
| **约束** | 输出必须与输入同形状；所有值必须落在 `[lower, upper]`（`strict` 越界即失败） |
| **不消费 Feed** | 当前数学引擎只用网络可接触集合；`exposure_refs` 仅作溯源登记 |
| **禁止** | 不写回 Persona；不改变 `agent_ids` 顺序；失败时不补造数值 |

---

# 10. P8：治理反馈分项（M10）

## 10.1 职责

在动作**实际生效**的那一轮，计算「动作前后」的可观测差异，按分项输出**不合成唯一奖励**。

## 10.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `FeedbackObservation(...)` | `governance/feedback.py` | 一轮可观测原始量 |
| 2 | `cross_group_exposure_rate(records, group_labels)` | 同上 | → `(rate, unlabeled)`；分母 0 → `None` |
| 3 | `compute_feedback(before, after, action_id, metric_key="polarization_score.score")` | 同上 | → `FeedbackRecord` |
| 4 | `executor.measure(round, feedback, action_ids)` | `governance/executor.py` | 写入 `record.feedback` 与 `result_summary.feedback_history`，状态 → `measured` |

## 10.3 字段表：`FeedbackObservation`

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int | 轮次 |
| `metrics` | dict[str,float] | 该轮 `P_t` 扁平指标 |
| `cross_group_exposure_rate` | float \| None | 跨群曝光率 |
| `exposure_count` | int | 曝光条数（参与度代理） |
| `unique_viewers` | int | 有曝光的观看者数 |
| `agent_count` | int | 总 Agent 数（覆盖率分母） |
| `intervention_exposure_count` | int | 干预曝光数 |
| `bridge_edge_count` | int | 桥接边数 |
| `changed_fields_count` | int | 本轮生效动作改变的字段总数（成本代理） |

## 10.4 字段表：`FeedbackRecord.components`

| 键 | 类型 | 计算口径 |
|---|---|---|
| `polarization_change` | float \| None | `after.metrics[primary] − before.metrics[primary]` |
| `opinion_diversity_change` | float \| None | `opinion_std.std_weighted` 前后差 |
| `engagement_change` | float | `after.exposure_count − before.exposure_count` |
| `intervention_exposure_count` | float | `after.intervention_exposure_count` |
| `bridge_edge_count` | float | `after.bridge_edge_count` |
| `execution_cost` | float | `after.changed_fields_count`（以改变字段数作代理） |
| `backlash_proxy` | None | **无对应仿真机制，恒为 `None`，不伪造数值** |
| `dimension_change.<dim>` | float | `dimension_variance.variance.<dim>` 前后差 |
| `cross_group_exposure_change` | float \| None | 前后跨群曝光率差；任一为 `None` 则 `None` |
| `coverage` | float \| None | `unique_viewers / agent_count` |

**`FeedbackRecord` 顶层字段**：`round`、`action_id`、`components`、`notes`。

## 10.5 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **新增** | `FeedbackRecord`（单轮分项）；写入 `intervention_log.feedback_history` |
| **状态推进** | `applied → measured` |
| **不合成** | 不产生 `reward`；跨窗口聚合与 `feedback_valid` 由 P10 完成 |
| **不伪造** | 缺分项写 `None`；`backlash_proxy` 恒 `None` |
| **归因约束** | 反馈只记录「前后观测差」，`P_t` 变化不得单独归因于治理（`notes` 中强制标注） |

---

# 11. P9：状态、事件与结果落盘（M12）

## 11.1 职责

把所有内存对象转成 **17 张 schema 稳定、可追加、可反查** 的表，并保证任一条记录都能通过 `(run_id, step)` 或业务主键回溯。

## 11.2 函数调用链（`storage/run_store.py`）

| 顺序 | 函数 | 输入 → 输出 |
|---|---|---|
| 1 | `common_fields(experiment_id, design_id, run_id, arm_id, seed, repeat_index, step)` | → 9 个公共溯源字段 |
| 2 | `normalize_row(table, row)` | 校验字段白名单、补齐缺失列为 `None`；**未知字段视为 schema 漂移并抛错** |
| 3 | `RunStore.append(table, rows)` | 追加写入 JSONL；主键重复直接拒绝（不覆盖历史） |
| 4 | `RunStore.write_snapshot(run_id, round, payload)` | → `snapshots/<run_id>/state_XXXX.json` 的相对引用 |
| 5 | `RunStore.load_trace(run_id=None)` | 全部 JSONL → `RunTrace`（M13 的唯一输入） |
| 6 | `RunStore.export_parquet(tables=None)` | 13 张表 → Parquet（嵌套结构序列化为 JSON 字符串） |
| 7 | `RunStore.dataset_manifest()` / `write_summary(payload)` | → 数据集清单与 `experiment_summary.json` |
| 8 | `column_kind(name)` | 列名 → 逻辑类型（`Int64` / `float64` / `boolean` / `string`） |

## 11.3 公共列（所有表一致，`COMMON_COLUMNS`）

| 列 名 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | `1.0` |
| `experiment_id` | string | 实验标识 |
| `design_id` | string | 实验设计标识（M11） |
| `run_id` | string | 一次 arm×repeat 运行的唯一 ID |
| `arm_id` | string | 实验组 ID |
| `group_id` | string | 与 `arm_id` 同值，便于下游按「组」筛选 |
| `seed` | Int64 | 该 repeat 的 master seed |
| `repeat_index` | Int64 | 重复序号 |
| `step` | Int64 | 仿真轮次（等价于 `round`） |

## 11.4 17 张表：主键、写入时机与专有列

| 表名 | 主键 | 写入时机 | 专有列（除公共列） |
|---|---|---|---|
| `experiment_manifest` | `run_id` | run 结束时（每 run 一行） | 见 11.5 |
| `agent_static_ref` | 无（天然唯一） | run 开始（每 Agent 一行） | `agent_id`、`persona_hash`、`persona_schema_version`、`group_label`、`source` |
| `step_state` | `(run_id, step)` | 每轮一次（含终态） | 见 11.6 |
| `agent_state` | 无（按轮次快照） | 每轮（每 Agent 一行） | `agent_id`、`group_label`、`opinion_vector`、`opinion_hash`、`network_degree_in/out`、`exposure_count`、`state_id` |
| `network_edges` | 无（按轮次快照） | 每轮（每条边一行） | `network_version`、`source_id`、`target_id`、`edge_type`、`weight`、`active`、`is_bridge`、`state_id` |
| `platform_posts` | 无（内容 ID 唯一） | 新建内容时 | `content_id`、`author_id`、`content_type`、`text`、`sequence`、`issue_id`、`parent_id` |
| `platform_actions` | 无（`event_id` 唯一） | 每次动作执行（含 rejected） | `event_id`、`source_action_id`、`actor_id`、`action_type`、`status`、`target_id`、`content_id`、`created_content_id`、`reason` |
| `exposure_log` | 无（`exposure_id` 唯一） | 每轮 Feed 之后 | 见 11.7 |
| `opinion_trajectory` | `(run_id, step)` | 每轮意见更新后 | 见 11.8 |
| `social_state` | 无（每轮一行） | 每轮 | `state_id`、`environment_hash`、`feed_count`、`exposure_count`、`unique_viewers`、`intervention_exposure_count`、`cross_group_exposure_rate`、`unlabeled_exposure_count`、`bridge_edge_count`、`active_action_ids`、`applied_action_ids`、`snapshot_ref` |
| `polarization_metrics` | 无（长表） | 每轮每指标键一行 | `metric_id`、`key`、`value`、`version`、`formula_ref`、`state_id` |
| `warning_log` | `(run_id, step)` | 每轮 | `warning_id`、`status`、`risk_score`、`risk_level`、`triggered_rules`、`feature_values`、`reasons`、`warning_model_version`、`threshold_config_version`、`evidence_sufficiency`、`state_id` |
| `governance_decisions` | `(run_id, step)` | 每轮决策一次 | 见 11.9 |
| `intervention_log` | `(run_id, action_id)` | run 结束时回填执行结果 | 见 11.10 |
| `feedback` | `feedback_id` | 动作生效轮 | `action_id`、`feedback_id`、`feedback_window_start/end`、`components`、`feedback_valid`、`notes` |
| `governance_transitions` | `transition_id` | M13 导出时 | 见第 12 章 |
| `event_log` | `event_id` | 全流程 | `event_id`、`event_type`、`payload`、`action_id`、`state_id`、`ref_id` |

## 11.5 `experiment_manifest` 专有列

| 列 | 类型 | 说明 |
|---|---|---|
| `config_hash` / `design_hash` | string | 组合配置哈希与设计文件哈希 |
| `root_config_path` | string | 根配置绝对路径 |
| `config_snapshot` | string(JSON) | 输入 manifest、设计、治理闭环配置、策略配置、种子计划 |
| `persona_library_sha256` | string | Persona 库哈希 |
| `dimension_schema_id` / `issue_id` | string | 维度 Schema 与议题 |
| `network_seed` / `opinion_init_seed` / `feed_sampling_seed` / `governance_seed` / `opinion_update_seed` | Int64 | 五条独立随机子流 |
| `seed_derivation` | string | 派生规则文本 |
| `model_name` / `model_version` | string | 意见模型 |
| `metric_versions` | string(JSON) | 指标 → 版本 |
| `warning_model_version` / `threshold_config_version` | string | 预警与阈值版本 |
| `policy_versions` | string(JSON) | `policy_id → strategy@version` |
| `python_version` / `dependency_versions` | string / JSON | 运行环境 |
| `code_commit` | string \| null | git HEAD；非 git 环境为 `None`（不伪造） |
| `started_at` / `ended_at` | string | 起止时间 |
| `failures` | JSON | 失败记录 |
| `group_label_source` | string | 群体标签来源 |
| `random_stream_rule` | string | 随机流规则文本 |
| `run_count` / `rounds` | Int64 | 运行批次数与总轮数 |

## 11.6 `step_state` 专有列（每轮主记录）

| 列 | 类型 | 说明 |
|---|---|---|
| `state_id` | string | `state_{sha256(run_id, step, state_hash)[:16]}` |
| `state_hash` | string | 意见哈希 + 网络版本 + 环境哈希 + 种子 的组合哈希 |
| `snapshot_ref` | string | 指向 `snapshots/<run_id>/state_XXXX.json` |
| `opinion_hash` | string | 该轮意见矩阵哈希 |
| `network_version` | string | `net_{sha256(snapshot_id, edges)[:16]}` |
| `feed_version` | string | `feed_{sha256(env.feed)[:16]}` |
| `model_name` / `model_version` | string | 意见模型 |
| `metric_versions` / `formula_refs` | JSON | 指标与公式版本 |
| `warning_state` / `warning_score` / `warning_level` / `warning_id` | string / float / string / string | 预警快照 |
| `action_id` / `decision_id` | string \| null | 本轮决策（终态行为 `null`） |
| `effective_from_step` | Int64 \| null | 计划生效轮 |
| `environment_hash` | string | 环境指纹 |
| `active_action_ids` | JSON | 生效动作列表 |
| `observation` / `observation_id` | JSON / string | 决策前观测（M13 直接使用） |
| `opinion_summary` / `network_summary` / `exposure_summary` | JSON | 三块汇总 |
| `is_terminal` | boolean | 是否为最后一轮 |

## 11.7 `exposure_log` 专有列

| 列 | 类型 | 说明 |
|---|---|---|
| `exposure_id` | string | 曝光主键 |
| `viewer_id` / `content_id` / `author_id` | string | 观看者 / 内容 / 作者 |
| `source_type` | string | 候选来源 |
| `rank_in_feed` | Int64 | 位次 |
| `intervention_id` | string \| null | 治理引用 |
| `ranking_policy_version` | string | 排序口径版本 |
| `was_opened` | boolean \| null | 默认为空 |
| `was_interacted` | boolean | 默认 `false` |
| `cross_group` | boolean | 观看者与作者群体是否不同（由标签推导） |
| `feed_environment_hash` | string | 构建该轮 Feed 时的环境指纹 |

## 11.8 `opinion_trajectory` 专有列

| 列 | 类型 | 说明 |
|---|---|---|
| `state_id` | string | 该轮状态 |
| `input_hash` / `output_hash` | string | 更新前后哈希 |
| `model_name` / `model_version` / `parameters_hash` | string | 模型溯源 |
| `exposure_refs` / `interaction_refs` | JSON | 引用 ID 列表 |
| `diagnostics` | JSON | 见 9.7 |
| `projections` | JSON | 投影明细 |
| `status` / `errors` | string / JSON | 执行状态 |

## 11.9 `governance_decisions` 专有列

| 列 | 类型 | 说明 |
|---|---|---|
| `decision_id` / `action_id` | string | 主键对 |
| `policy_id` / `policy_version` / `strategy_id` / `strategy_version` | string | 策略溯源 |
| `action_type` / `action_source` / `execution_status` | string | 动作类型、来源（默认 `rule_policy`）、执行状态 |
| `planned_at_step` / `effective_from_step` / `duration_steps` / `ended_at_step` | Int64 | 时序 |
| `parameters` | JSON | 策略参数 |
| `target_agent_ids` / `target_group_ids` / `target_content_ids` | JSON | 作用域 |
| `observation` / `observation_id` | JSON / string | **决策时可见的观测**（不含未来信息） |
| `state_id` / `next_state_id` / `next_observation_id` / `next_round` | string / Int64 | 下一状态引用 |
| `warning_id` / `trigger_rules` / `triggered` | string / JSON / boolean | 触发信息 |
| `is_no_op` | boolean | 是否为对照空操作 |
| `changed_fields` / `before_environment_hash` / `after_environment_hash` / `applied_at_step` | JSON / string / Int64 | run 结束时回填 |
| `suppressed_reason` | string \| null | 活跃动作抑制原因 |

## 11.10 `intervention_log` 专有列

| 列 | 类型 | 说明 |
|---|---|---|
| `action_id` / `decision_id` | string | 主键对 |
| `policy_id` / `status` | string | 策略与最终状态 |
| `planned_at_step` / `effective_from_step` / `duration_steps` / `ended_at_step` | Int64 | 计划时序 |
| `applied_at_step` / `expired_at_step` | Int64 \| null | 实际生效 / 结束 |
| `changed_fields` | JSON | 实际改变的环境字段 |
| `before_environment_hash` / `after_environment_hash` | string \| null | 环境前后指纹 |
| `status_history` | JSON | append-only 状态迁移 |
| `result_summary` | JSON | 校验、报告、还原值、反馈历史 |
| `notes` | JSON | 附加说明 |

## 11.11 落盘产物清单

```text
<output_dir>/
├── experiment_manifest.jsonl      # 每 run 一行
├── agent_static_ref.jsonl
├── step_state.jsonl               # 每轮一行（含终态）
├── agent_state.jsonl
├── network_edges.jsonl
├── platform_posts.jsonl
├── platform_actions.jsonl
├── exposure_log.jsonl
├── opinion_trajectory.jsonl
├── social_state.jsonl
├── polarization_metrics.jsonl     # 长表：每指标键一行
├── warning_log.jsonl
├── governance_decisions.jsonl
├── intervention_log.jsonl
├── feedback.jsonl
├── governance_transitions.jsonl   # M13 写入
├── event_log.jsonl                # 全流程事件
├── transitions.jsonl              # M13 别名（离线 RL 用）
├── *.parquet                      # 13 张表（PARQUET_TABLES）
├── transitions.parquet            # M13 别名
├── experiment_summary.json        # 实验摘要
└── snapshots/
    └── <run_id>/
        └── state_0000.json … state_00TT.json   # 每轮完整状态
```

## 11.12 `event_log` 的事件类型

| `event_type` | 触发点 | `payload` 关键内容 | `ref_id` |
|---|---|---|---|
| `round_start` | 每轮开始 | `applied_action_ids`、`expired_action_ids`、`environment_hash`、`network_version` | - |
| `warning_evaluated` | 预警完成 | `warning_id`、`status`、`triggered_rules`、`risk_level` | `warning_id` |
| `feed_built` | Feed 完成 | `feed_count`、`exposure_count`、`intervention_exposure_count` | - |
| `governance_decision` | 决策完成 | `decision_id`、`action_id`、`policy_id`、`triggered`、`effective_from_step` | `decision_id` |
| `governance_action_applied` | 动作生效 | `changed_fields`、`before/after_environment_hash` | - |
| `platform_action_executed` | 动作执行 | `event_id`、`status` | `event_id` |
| `opinion_updated` | 意见更新 | `input_hash`、`output_hash`、引用计数 | - |
| `feedback_measured` | 反馈写入 | `components` | - |
| `run_completed` | 终态 | `final_state_hash`、`rounds` | - |

## 11.13 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **形态转换** | 内存 Pydantic/dataclass 对象 → JSONL 行（嵌套结构保留原生 dict/list） |
| **新增** | 9 个公共溯源列；`state_id` / `state_hash` / `network_version` / `feed_version` |
| **新增** | 每轮完整状态快照文件（含意见矩阵、网络边、环境、群体标签、种子计划） |
| **追加式** | 主键重复即抛错；历史不可无痕覆盖 |
| **强约束** | `normalize_row` 拒绝未声明字段（schema 漂移即失败） |
| **Parquet 口径** | 嵌套结构统一序列化为 JSON 字符串；同一列在所有 run 中类型恒定 |

---

# 12. P10：治理训练样本构建（M13）

## 12.1 职责

把落盘轨迹转成 `(O_t, A_t, O_{t+1}, F_t)` 四元组。**输入只来自 M12 的 JSONL**，不读运行期内存对象，保证文件级可复现。

## 12.2 函数调用链

| 顺序 | 函数 | 位置 | 输入 → 输出 |
|---|---|---|---|
| 1 | `store.load_trace()` | `storage/run_store.py` | JSONL → `RunTrace` |
| 2 | `TransitionBuilder(trace, primary_metric, feedback_window_steps, reward_weights, rule_version)` | `dataset/transitions.py` | 构造器 |
| 3 | `TransitionBuilder.build(**filters)` | 同上 | 逐 run 逐 decision → `Transition[]` |
| 4 | `TransitionBuilder._build_one(decision, run_id, steps, social, max_step, feedback_rows)` | 同上 | 单条样本；条件不满足返回 `None` |
| 5 | `TransitionBuilder._reward(components)` | 同上 | 权重未预注册 → `None`（只导出分项） |
| 6 | `filter_transitions(transitions, policy_id, arm_id, experiment_id, seed, step)` | 同上 | 按策略/组/实验/种子/轮次筛选 |
| 7 | `build_dataset(store, primary_metric, feedback_window_steps, reward_weights, rule_version, filters, export=True)` | `dataset/export.py` | → `(Transition[], info)` |
| 8 | `export_transitions(store, transitions, ...)` | 同上 | 写入 `governance_transitions` + Parquet + 别名文件 |
| 9 | `write_jsonl(transitions, path)` / `read_jsonl(path)` | 同上 | 一行一条，可独立 `json.loads` |
| 10 | `validate_transitions(transitions)` | 同上 | → 校验报告（见 12.6） |
| 11 | `Transition.to_contract()` | `dataset/transitions.py` | → M00 `GovernanceTransition`（`feedback` 不得全 `None`） |

## 12.3 样本构造规则

| 规则 | 实现 |
|---|---|
| 只有实际执行的动作才成样本 | `execution.applied_at_step is None` → 跳过 |
| `O_t` 与 `O_{t+1}` 必须都存在 | `steps[t]` 与 `steps[t+1]` 缺一即跳过 |
| `O_t` 不得含未来字段 | 直接取 `governance_decisions.observation`（`validate_transitions` 检查 `next_*` 泄漏） |
| `O_{t+1}` 追加三字段 | `next_round`、`next_observation_id`、`next_state_id` |
| 反馈窗口 | `window_start = effective_from_step`；`window_end = max(effective, effective + max(duration−1, feedback_window_steps))` |
| `feedback_valid` | `steps[window_end]` 存在 且 观察非空 且 `window_end ≥ window_start` 且 `window_end ≤ max_step` |
| 反馈无效 | 各分项写 `null`、`feedback_valid=false`（**不写 0**） |
| `done` | `next_round == max_step` |
| `no_op` 也成样本 | `is_no_op=true`，与治理样本同构，便于统一建模 |

## 12.4 字段表：`Transition`

| 字段 | 类型 | 说明 | 来源 |
|---|---|---|---|
| `schema_version` | str | `1.0` | `governance_decisions.schema_version` |
| `experiment_id` / `design_id` / `run_id` / `arm_id` / `group_id` | str | 溯源 | 公共列 |
| `seed` / `repeat_index` / `step` | int | 种子、重复序号、决策轮 | 公共列 |
| `transition_id` | str | `tr_{sha256(run_id, step, action_id, next_round)[:16]}` | 计算 |
| `decision_id` / `action_id` | str | 主键对 | `governance_decisions` |
| `policy_id` / `strategy_id` / `action_type` | str | 策略与动作类型 | 同上 |
| `is_no_op` | bool | 是否空操作 | 同上 |
| `observation` | dict | `O_t`（原样复制） | `governance_decisions.observation` |
| `action` | dict | `A_t`（见 12.5） | 重组 |
| `next_observation` | dict | `O_{t+1}`（见 12.5） | `step_state[t+1].observation` |
| `reward_components` | dict | 奖励分项（见 12.5） | 计算 |
| `reward` | float \| None | 仅当 `reward_weights` 预注册时计算，否则 `None` | `_reward` |
| `done` | bool | 是否终态 | 计算 |
| `action_effective_step` | int | 计划生效轮 | `governance_decisions.effective_from_step` |
| `action_applied_at_step` | int \| None | 实际生效轮 | `intervention_log.applied_at_step` |
| `feedback_window_start` / `feedback_window_end` | int | 反馈窗口 | 计算 |
| `feedback_valid` | bool | 反馈是否可得 | 计算 |
| `feedback` | dict | `F_t`（非空，见 12.5） | 计算 |
| `full_state_ref` / `next_full_state_ref` | str \| None | 完整状态快照引用 | `step_state.snapshot_ref` |
| `metric_version` | str \| None | 指标版本（JSON 字符串） | `step_state.metric_versions` |
| `model_version` | str \| None | 意见模型版本 | `step_state.model_version` |
| `rule_version` | str | 预警规则版本 | 配置 |
| `data_version` | str | `odin_sprint6_dataset@1.0.0` | 常量 |
| `source` | str | `odin_simulation` | 常量 |
| `observation_id` / `next_observation_id` / `state_id` / `next_state_id` | str \| None | 四元引用 | `step_state` |

## 12.5 `observation` / `action` / `next_observation` / `feedback` 子字段

**`observation`（= `O_t`，来自 `step_state.observation`）**

| 子字段 | 类型 | 说明 |
|---|---|---|
| `observation_id` | str | `obs_{sha256(run_id, round, 'observation')[:16]}` |
| `state_id` | str | 对应状态 |
| `round` | int | 轮次 |
| `issue_context_version` | str | `schema_id@schema_version` |
| `population_summary` | dict | `agent_count`、`group_sizes` |
| `network_summary` | dict | `edge_count`、`bridge_edge_count`、`network_version` |
| `exposure_summary` | dict | 上一轮 Feed/曝光汇总（决策时点可见） |
| `opinion_summary` | dict | `dimension_means`、`dimension_stds`、`opinion_hash` |
| `polarization_metrics` | dict | `P_t` 扁平指标（全部键值） |
| `warning_features` | dict | `W_t` 特征 |
| `warning_score` / `warning_level` / `warning_status` / `warning_id` | float / str / str / str | 预警摘要 |
| `previous_interventions` | list[str] | 已生效动作 ID |
| `available_strategy_ids` | list[str] | 可选策略 |
| `action_mask` | dict[str,int] | 动作可用性掩码 |
| `environment_hash` | str | 环境指纹 |
| `active_action_ids` | list[str] | 当前生效动作 |

**`action`（= `A_t`）**

| 子字段 | 类型 | 说明 |
|---|---|---|
| `action_id` / `decision_id` | str | 主键对 |
| `strategy_id` / `strategy_version` / `policy_id` | str | 策略溯源 |
| `action_type` | str | 治理动作类型 |
| `action_source` | str | `rule_policy` / 专家 / 人类标注 / 策略 Agent |
| `execution_status` | str | 最终状态（`applied` 等） |
| `target_agent_ids` / `target_group_ids` / `target_content_ids` | list[str] | 作用域 |
| `parameters` | dict | 策略参数 |
| `start_round` / `duration_rounds` | int | 生效轮与持续轮数 |
| `changed_fields` | list[str] | 实际改变的环境字段 |
| `is_no_op` | bool | 是否空操作 |

**`next_observation`（= `O_{t+1}`）**

| 子字段 | 类型 | 说明 |
|---|---|---|
| 全部 `observation` 子字段 | - | 来自 `step_state[t+1].observation` |
| `next_round` | int | `step + 1` |
| `next_observation_id` / `next_state_id` | str | 下一观测与状态引用 |

**`feedback`（= `F_t`）**

| 子字段 | 类型 | 说明 |
|---|---|---|
| `feedback_id` | str | `fb_{sha256(run_id, action_id, window_start, window_end)[:16]}` |
| `feedback_window_start` / `feedback_window_end` | int | 窗口 |
| `feedback_valid` | bool | 是否可得 |
| `polarization_delta` | float \| None | 主指标的窗口前后差 |
| `opinion_diversity_delta` | float \| None | `opinion_std.std_weighted` 差 |
| `between_group_gap_delta` | float \| None | `group_between_variance.between_weighted` 差 |
| `cross_group_exposure_delta` | float \| None | 跨群曝光率差 |
| `participation_delta` | float \| None | 曝光条数差（参与度代理） |
| `backlash_proxy_delta` | None | 无对应机制，恒 `None` |
| `execution_cost` | float | `len(changed_fields)` |
| `runtime_components` | dict | 运行期 `feedback` 表的最新分项（若有） |

**`reward_components`**

| 子字段 | 说明 |
|---|---|
| `polarization_cost` | `O_{t+1}` 的 `primary_metric` 值 |
| `interaction_cost` | `feedback.participation_delta` |
| `intervention_cost` | `len(changed_fields)` |
| `backlash_cost` | `None` |
| `window.<key>` | `feedback` 中各分项的镜像 |

`reward = −Σ(weight × component)`；任一权重对应分量为 `None` 或权重非有限 ⇒ `reward=None`。

## 12.6 `validate_transitions` 的检查项

| 检查 | 判据 |
|---|---|
| 生效轮次 | `action_effective_step == step + 1` |
| 下一观测轮次 | `next_observation.next_round == step + 1` |
| 观测不同源 | `observation_id != next_observation_id` |
| 未来信息泄漏 | `observation` 中不得出现 `next_*` 键 |
| 反馈非全空 | `feedback` 至少一个非 `None` 值 |
| 窗口合法 | `feedback_window_end >= feedback_window_start` |
| 契约兼容 | `Transition.to_contract()` 不抛错 |

返回报告含：`ok`、`count`、`no_op_count`、`treatment_count`、`done_count`、`feedback_valid_count`、`errors`。

## 12.7 本阶段数据变化（Δ）

| 变化 | 说明 |
|---|---|
| **形态转换** | 4 张表（`governance_decisions` / `step_state` / `social_state` / `intervention_log` / `feedback`）→ 1 张宽表 `governance_transitions` |
| **新增** | `transition_id`、`reward_components`、`reward`、`done`、`feedback_window_*`、`feedback_valid` |
| **新增** | `next_round` / `next_observation_id` / `next_state_id` 三个显式桥接键 |
| **过滤** | 未生效动作、缺前后状态的决策被剔除 |
| **不伪造** | 窗口未满足 → `feedback_valid=false` + 分项 `null`；`reward_weights` 未配置 → `reward=None` |
| **对照组纳入** | `no_op` 样本 `is_no_op=true`，不得当作「治理成功」 |

---

# 13. 关键字段血缘矩阵

> 「产生」= 首次出现的阶段；「消费」= 后续读取该字段的阶段。跨表关联必须走这些键。

| 字段 | 产生 | 消费 | 关联方式 |
|---|---|---|---|
| `experiment_id` | P0 | P1–P10 全部表 | 公共列 |
| `config_hash` | P0 | P9 `experiment_manifest`、P10 | 复现校验 |
| `agent_id` | P1 | P2–P10 | 行索引主键 |
| `persona_hash` | P1 | P2 `InitialAgentState`、P9 `agent_static_ref` | 不变性校验 |
| `round` / `step` | P2（S₀=0） | P3–P10 | 时序主键 |
| `dimension_schema_version` | P0 → P2 | P3 指标键、P7 校验 | 维度口径 |
| `opinion_state_id` (`op_`) | P2 | P2 `SocialState` | S₀ 装配 |
| `state_id` (`s0_`) | P2 | P9 `step_state` | 状态引用 |
| `snapshot_id` (`net_s…`) | P2 | P3 指标边、P7 日志、P9 `network_version` | 网络版本 |
| `network_version` | 每轮（P2/P4 边集） | P3 指标、P7 邻接、P9 `step_state` | `net_{hash}` |
| `P_t` 扁平键 | P3 | P4 决策、P8 反馈、P10 `observation.polarization_metrics` | `metric_id.key` |
| `warning_id` (`warn_`) | P3 | P4 `trigger_warning_id`、P9 `warning_log`、P10 | 触发链 |
| `triggered_rules` | P3 | P4 `trigger_rules`、P10 | 规则归因 |
| `decision_id` / `action_id` | P4 | P4 环境补丁、P8 反馈、P9 两表、P10 | 治理主键 |
| `effective_from_step` | P4 | P5 环境生效、P8 窗口起点、P10 | 时序契约 |
| `environment_hash` | P4 | P5 Feed 版本、P8 成本、P9/hash 校验、P10 | 环境指纹 |
| `intervention_id` | P4 | P5 `ExposureRecord.intervention_id` | 作用点证据 |
| `exposure_id` | P5 | P7 `exposure_refs`、P9 `exposure_log` | 曝光溯源 |
| `content_id` | P6 | P5 候选、P7 引用、P9 `platform_posts` | 内容主键 |
| `event_id`（平台） | P6 | P7 `interaction_refs`、P9 `platform_actions` | 互动溯源 |
| `input_hash` / `output_hash` | P7 | P9 `opinion_trajectory`、P10 | 意见状态哈希 |
| `feedback_id` (`fb_`) | P8 | P9 `feedback`、P10 `feedback.feedback_id` | 反馈主键 |
| `transition_id` (`tr_`) | P10 | 训练集主键 | 样本主键 |
| `snapshot_ref` | P9 | P10 `full_state_ref` | 完整状态回溯 |

**三条不可绕过的关联路径**

```text
① 治理 → 曝光：action_id → (env.feed.intervention_id) → exposure.intervention_id
② 曝光 → 意见：exposure_id → opinion_trajectory.exposure_refs[] → input_hash/output_hash
③ 状态 → 样本：(run_id, step) → governance_decisions.observation + step_state[t+1].observation
```

---

# 14. 各阶段数据变化汇总（Δ 总表）

| 阶段 | 输入 → 输出 | 新增 | 修改/转换 | 保持不变 | 明确禁止 |
|---|---|---|---|---|---|
| P0 配置 | YAML/JSON → `ResolvedConfig` | 强类型对象、`sha256`、`config_hash` | 文本 → 类型化字段 | 配置语义 | 不产生任何运行状态 |
| P1 Persona | JSONL → `AgentRef` + `NormalizedAgentAction` | `persona_hash`、`RuntimeManifest`、来源元信息 | dict → 不可变视图 | Persona 原文 | 不写回 Persona、不传治理动作 |
| P2 S₀ | Agent 集合 → `S0Bundle` | 意见向量、关注图、状态引用、初始化 manifest | 意见以维度名为键 | Agent 集合 | 不从 Persona 推断意见、不生成内容/曝光 |
| P3 指标预警 | `X_t` + 历史 → `P_t`、`W_t` | 扁平指标、滚动特征、预警事件 | 字典 ⇄ 矩阵 | 意见值 | 不读未来、不填 0、不改状态 |
| P4 治理 | `O_t`、`W_t` → `GovernancePlan` | 计划、动作记录、环境补丁 | 决策轮 ≠ 生效轮 | 意见、网络基线 | 不写 Persona/意见、不用社交动作枚举 |
| P5 Feed | 内容 + 网络 + 环境 → `ExposureRecord` | 候选、排序、曝光 | 关注关系 → 候选来源 | 内容本体 | 不把曝光写成关注边、不推断阅读 |
| P6 平台 | `PlatformAction` → `PlatformEvent` + 内容 | 帖子/评论/转发/引用/点赞、关注事件 | 动作 ↔ 执行结果分离 | 基线关注图 | 不改写持久网络、治理不进此层 |
| P7 意见 | `X_t` + 网络 + 引用 → `X_{t+1}` | 更新日志、诊断、投影 | 轮次 t → t+1 | `agent_ids` 顺序 | 不写 Persona、失败不补数 |
| P8 反馈 | 前后观测 → `FeedbackRecord` | 分项差分、覆盖率 | 观测差 → 分项 | - | 不合成 reward、`backlash_proxy` 恒 `None` |
| P9 落盘 | 内存对象 → 17 表 + 快照 | 公共列、状态哈希、事件日志 | 嵌套结构 → JSON 字符串 | 语义与主键 | 不覆盖历史、不允许字段漂移 |
| P10 样本 | 落盘表 → `Transition` | 四元组、桥梁键、`reward_components` | 从 5 表窄化到 1 宽表 | `O_t` 原样 | 不读内存、不伪造反馈 |

---

# 15. 不变式与校验点

## 15.1 硬不变式（违反即报错，不是告警）

| 编号 | 不变式 | 校验位置 |
|---|---|---|
| I-01 | `set(network.node_ids) == set(agent_ids) == set(opinions.agent_id)` | `build_s0` / `build_initial_agent_states` |
| I-02 | 每个 Agent 恰有一条初始意见 | `build_initial_agent_states`（数量、重复、集合三重校验） |
| I-03 | `persona_hash` 在运行期不变 | `AgentAdapter.verify_persona_hashes`、`UpstreamAgentAdapter.act` |
| I-04 | 四份配置的 `dimension_schema_ref` 与 `DimensionSchema.schema_id` 一致 | `validate_dimension_consistency`、`initialize_opinions`、`bounds_from_config`、`engine.initialize` |
| I-05 | 意见矩阵形状恒为 `(N, K)` 且 `agent_ids` 字典序 | `OpinionMatrix.__post_init__`、`OpinionValidator` |
| I-06 | 所有意见值有限且落在 `[lower, upper]` | `OpinionValidator.validate`（`strict` 失败 / `project` 记录） |
| I-07 | `P_t` 轮次严格递增，`P_0` 只算一次 | `PolarizationTimeSeries.append` |
| I-08 | 预警只能读 `round ≤ t` | `history_from_timeseries`（超界即 break）、`RuleBasedWarningModel.evaluate`（轮次递增） |
| I-09 | Feed 与曝光逐条一一对应（含顺序、来源、版本、干预引用） | `verify_feed_exposure_alignment`（`scheduler.py` 强制断言） |
| I-10 | 治理动作 `effective_from_step ≥ planned_at_step`，且只在声明轮生效 | `policy.validate`、`policy.apply`、`executor.apply_due` |
| I-11 | 同一 `action_id` 不重复生效 | `executor.apply_due` 幂等保护 |
| I-12 | 所有实验组 `baseline_hash()` 完全一致且无共享可变对象 | `assert_same_baseline`、`verify_isolation` |
| I-13 | 落盘表主键唯一，重复即拒绝 | `RunStore.append` |
| I-14 | 落盘字段必须在 `TABLE_COLUMNS` 白名单内 | `normalize_row` |
| I-15 | `Transition` 只来自已生效动作，且 `feedback` 非全 `None` | `_build_one`、`validate_transitions`、`GovernanceTransition` |

## 15.2 软约束（必须显式标注，不得静默处理）

| 编号 | 约束 | 处理方式 |
|---|---|---|
| S-01 | 群体标签必须来自实验设定，不得按当前意见事后划组 | 缺标签 → 群体类指标 `skipped`；`run_experiment` 缺标签直接抛错 |
| S-02 | 送达 ≠ 阅读 | `was_opened` 默认 `None` |
| S-03 | 方差 ≠ 极化 | `MetricDefinition.description` 与 `details.interpretation` 中强制说明 |
| S-04 | 综合分数只是对照 | 需固定基线；缺失即 `skipped`；`overall_score` 不设置 |
| S-05 | 临界减速特征需在自身场景验证 | 预警只输出「风险信号」，`reasons` 记录依据 |
| S-06 | 反馈不合成唯一奖励 | `reward=None` 除非 `reward_weights` 预注册 |
| S-07 | 治理效果不得单独归因 | `compute_feedback` 的 `notes` 强制标注 |
| S-08 | 非 git 环境不伪造 commit | `resolve_code_commit` 返回 `None` |
| S-09 | 缺失反馈不伪造为 0 | `None` + `feedback_valid=false` |

---

# 16. 端到端样例追踪（T=2）

> 以 `exp_demo` 类配置为例，逐步展示每阶段「谁生成了哪些字段」。

## 16.1 初始化

| 步骤 | 调用 | 产出关键值 |
|---|---|---|
| 1 | `load_experiment(...)` | `LoadedExperiment`；`config_hash = "3f9a…"`（示例）；`InputManifest.files` 13 条 |
| 2 | `PersonaAdapter(...)` | `agent_ids = [a01…a20]`；每人 `persona_hash`；`persona_library_sha256` |
| 3 | `create_network_snapshot(..., seed=101)` | `snapshot_id = "net_s0_8c1e…"`；`node_ids` 20；`edges` 46 条（全 `follow`）；`stats.density=0.121` |
| 4 | `initialize_opinions(..., seed=202)` | 20 条 `OpinionState(round=0, values={"stance":…,"trust":…})` |
| 5 | `build_initial_agent_states` | 20 条 `InitialAgentState(opinion_state_id="op_…")` |
| 6 | `build_initial_social_state` | `SocialState(state_id="s0_…", round=0)` |
| 7 | `build_runtime_manifest` | `persona_hash_verified=True` |
| 8 | `build_arms` | 3 组 `ExperimentState`（control / exposure_diversification / bridge_contact），`baseline_hash` 完全一致 |

## 16.2 第 0 轮（t=0）

| 顺序 | 动作 | 数据变化 |
|---|---|---|
| ① | `executor.expire(0)` / `apply_due(0)` | 无动作可应用；`active_action_ids=[]` |
| ② | `edges_t = base_edges`（46 条） | `network_version = "net_a1b2…"` |
| ③ | `compute_snapshot(...)` | `P_0`：`dimension_variance.variance_weighted=0.184`、`polarization_score.score=None`（未配置基线→skipped） |
| ④ | `warning_model.evaluate(round=0)` | `status="insufficient_history"`（W=5，仅 1 个观测）；`risk_level=none`；`triggered_rules=[]` |
| ⑤ | 落盘 | `step_state(step=0, is_terminal=false)`；`polarization_metrics` 每键一行；`agent_state` 20 行 |
| ⑥ | `executor.decide(...)` | 预警未触发 → 选中 `fallback_policy=no_op`；`GovernancePlan(effective_from_step=1, parameters={})`；状态 `proposed→validated→scheduled` |
| ⑦ | `build_round_feeds(...)` | 20 个 `FeedView`，各 `feed_size=20`（不足则全给）；`exposures` 共 340 条；`cross_group_exposure_rate=0.09` |
| ⑧ | `MockAgentAdapter.act(a01, feed)` → `execute` | `PlatformAction(create_post)` → `PlatformEvent(status=executed)` → `Post(post_xxx, sequence=20)` |
| ⑨ | `engine.update(X_0, edges_t, exposures, interactions)` | `X_1`；`diagnostics={"max_abs_delta":0.031, "interaction_count":46, …}`；`exposure_refs` 340 个 ID |
| ⑩ | `compute_feedback(...)` | 无生效动作（`applied=[]`）⇒ 本轮不写 `feedback` 行 |
| ⑪ | `step_state(step=0)` 回写 `action_id` / `effective_from_step=1` | 观测与决策同轮留痕 |

## 16.3 第 1 轮（t=1）

| 顺序 | 动作 | 数据变化 |
|---|---|---|
| ① | `expire(1)` | 无到期动作 |
| ② | `apply_due(1)` | `no_op` 计划生效：`changed_fields=[]`、`before_env_hash == after_env_hash`；状态 `applied` |
| ③ | `P_1` 计算 | 指标全部可用；`W_1` 仍 `insufficient_history`（2/5） |
| ④ | 决策 | 再次 `no_op`，`effective_from_step=2` |
| ⑤ | Feed / 曝光 | 环境未变 ⇒ 同参数重新抽样（`seed` 与轮次派生，结果可复现但不同轮不同） |
| ⑥ | 平台 / 意见 | 新 `Post`；`X_2` 生成 |
| ⑦ | 反馈 | `applied=[no_op.action_id]` ⇒ 写 `feedback` 行，`components` 全为差分（`polarization_change≈0`、`execution_cost=0`、`backlash_proxy=None`） |

**对照：若换成 `exposure_diversification` 且在第 1 轮触发**

| 项 | 值 |
|---|---|
| `GovernancePlan.action_type` | `exposure_adjustment` |
| `intervention_surface` | `feed` |
| `parameters` | `{"exposure_mix":0.3, "extra_content_ids":[c07,c12], "cross_group_candidate_count":8}` |
| `apply_due(2)` 后 `feed.intervention_enabled` | `False → True` |
| `environment_hash` | `before ≠ after`（`changed_fields=["feed.intervention_enabled","feed.intervention_id","feed.exposure_mix","feed.extra_content_ids"]`） |
| 第 2 轮曝光 | 出现 `source_type="intervention"` 且 `intervention_id != None` 的记录 |
| `P_2` 变化归因 | **不得归因于治理**——数学引擎不消费 Feed，只有桥接边会进入可接触集 |

## 16.4 收尾（T=2）

| 步骤 | 产出 |
|---|---|
| `intervention_log` | 每 `action_id` 一行，含 `status_history`、`changed_fields`、环境前后哈希 |
| `governance_decisions` | 回填 `applied_at_step`、`execution_status` |
| `experiment_manifest` | 每 run 一行，含 5 个种子、模型/指标/预警/策略版本、`code_commit` |
| `build_dataset` | t=0 与 t=1 的 `no_op` 均已 `applied_at_step ≠ None`，且 `step[t]`、`step[t+1]` 都存在 ⇒ 生成 2 条 `Transition(is_no_op=true)`；t=2 为终态不再决策 |
| `validate_transitions` | `ok=true`（2 条样本、`action_effective_step == step+1`、`observation` 无 `next_*`、反馈非全空） |
| `feedback_valid` | t=0 样本窗口 `[1,1]`、t=1 样本窗口 `[2,2]`，均 `≤ max_step=2` ⇒ 两者均为 `true` |
| `export_parquet` | 13 张表 + `transitions.parquet` |

---

# 17. 附录

## 17.1 源文件 → 阶段索引

| 文件 | 阶段 | 核心对象 |
|---|---|---|
| `contracts/base.py` | 全局 | `ODINBaseModel`（6 个公共字段、`extra=forbid`） |
| `contracts/enums.py` | 全局 | 6 个枚举（模式/边/动作/内容/来源/风险/治理动作） |
| `contracts/experiment.py` | P0 | `SeedBundle`、`DimensionSpec/Schema`、`IssueSpec`、`ExperimentConfig` |
| `contracts/opinion.py` | P2/P7 | `OpinionState` |
| `contracts/population.py` | P1 | `AgentRef` |
| `contracts/network.py` | P2 | `NetworkEdge` |
| `contracts/platform.py` | P6 | `PlatformAction`、`ContentItem` |
| `contracts/feed.py` | P5 | `ExposureEvent` |
| `contracts/analysis.py` | P3 | `PolarizationMetrics`、`WarningEvent` |
| `contracts/governance.py` | P4/P10 | `TargetScope`、`InterventionPlan`、`GovernanceTransition` |
| `contracts/state.py` | P2 | `SocialState` |
| `inputs/loader.py` / `validator.py` / `manifest.py` / `resolver.py` / `config_models.py` | P0 | 配置装配 |
| `population/persona_adapter.py` / `runtime_adapter.py` / `action_normalizer.py` / `runtime_manifest.py` / `config.py` / `llm.py` | P1、P6 | Persona 与 Agent 适配 |
| `network/graph_factory.py` / `snapshot.py` / `graph_metrics.py` / `network_events.py` | P2 | 关注图 |
| `initialization/opinion_initializer.py` / `agent_initializer.py` / `state_initializer.py` / `snapshot.py` / `models.py` / `orchestrator.py` | P2 | S₀ |
| `analysis/models.py` / `metric_registry.py` / `polarization_metrics.py` / `network_metrics.py` / `distribution_diagnostics.py` / `registry_setup.py` / `timeseries.py` / `formula_versions.py` / `metric_validator.py` | P3 | `P_t` |
| `warning/rolling_statistics.py` / `feature_extractor.py` / `warning_schema.py` / `rule_based_warning.py` / `warning_evaluator.py` | P3 | `W_t` |
| `governance/environment.py` / `models.py` / `policies.py` / `executor.py` / `feedback.py` / `config.py` | P4、P8 | 治理计划与环境 |
| `feed/candidate_generator.py` / `ranking.py` / `feed_builder.py` / `exposure_executor.py` / `exposure_log.py` | P5 | Feed 与曝光 |
| `platform/content_models.py` / `action_models.py` / `action_validator.py` / `action_executor.py` / `platform_state.py` / `event_store.py` / `ids.py` | P6 | 平台执行 |
| `opinion/base.py` / `degroot.py` / `bounded_confidence.py` / `mathematical_engine.py` / `network.py` / `registry.py` / `validators.py` / `update_log.py` | P7 | 意见演化 |
| `storage/schema.py` / `run_store.py` / `trace.py` / `validation.py` | P9 | 落盘 |
| `dataset/transitions.py` / `export.py` | P10 | 训练样本 |
| `experiments/seed_manager.py` / `state_forker.py` / `arm_factory.py` / `scheduler.py` / `experiment_runner.py` / `arm_comparator.py` / `config.py` | P2→P10 | 轮次调度与分组 |
| `simulation.py` | P3/P7 | 最小多轮驱动（不接 Feed） |
| `governance/loop.py` | P4/P5/P8 | 预警—治理闭环驱动（不接意见） |

## 17.2 术语对照

| 术语 | 代码标识 | 含义 |
|---|---|---|
| S₀ | `S0Bundle` / `state_id="s0_…"` | 初始社会状态快照 |
| `X_t` | `OpinionMatrix.values` | 第 t 轮 `N×K` 意见矩阵 |
| `G_t` | `NetworkSnapshot` / `edges_t` | 第 t 轮可接触关注图 |
| `F_t` | `GovernanceEnvironment` | 第 t 轮治理环境变量 |
| `P_t` | `PolarizationSnapshot` | 第 t 轮扁平指标向量 |
| `W_t` | `WarningResult` | 第 t 轮风险预警 |
| `O_t` | `observation` | 决策前观测 |
| `A_t` | `GovernancePlan` | 治理动作计划 |
| `O_{t+1}` | `next_observation` | 动作生效后的下一状态观测 |
| `F_t`（反馈） | `FeedbackRecord` | 反馈窗口内测得的分项效果（与上文环境变量同名不同义，注意上下文） |
| `Θ_t` | `LoadedExperiment` | 模型/指标/预警/Feed 参数 |
| `R_t` | `SeedPlan` | 五条独立随机子流 |

> **命名提醒**：`F_t` 在 Sprint 6 文档中既表示「治理环境变量」，也表示「反馈分项」。代码里分别对应 `GovernanceEnvironment` 与 `FeedbackRecord`，阅读时以对象名为准。

## 17.3 一句话总结

**配置文件 → 强类型配置（带 `config_hash`）→ 只读 Persona（`persona_hash` 恒定）→ S₀（意见+网络+状态引用）→ 每轮：`P_t`（只读历史）→ `W_t` → `A_t`（下一轮生效）→ Feed/曝光（逐条对齐）→ 平台动作/内容 → `X_{t+1}`（引用级溯源）→ 反馈分项 → 17 张 append-only 表 → `(O_t, A_t, O_{t+1}, F_t)` 训练样本。**

全链路不变量只有一条主线：**Persona 只读、意见与治理分离、曝光与关注分离、度量与预警分离、缺失不补 0、历史不覆盖。**
