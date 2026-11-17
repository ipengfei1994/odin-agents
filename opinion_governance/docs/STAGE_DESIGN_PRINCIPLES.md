# ODIN 各阶段执行设计原理

本文档说明 `opinion_governance/` 工程从数据底座到治理训练数据集的**分阶段执行设计原理**：
每个阶段解决的问题、为什么这样切分、关键接口约束、执行顺序、产物落盘位置与验收方式。

- 上游规格：`设计/ODIN_分模块开发实施文档_v1.0.md`（M00–M13）、`设计/sptin4--.md`（§4–§13）
- 议题与 Persona 数据交接：`docs/ISSUE_DATA_HANDOFF.md`、`设计/PERSONA_SCHEMA.md`
- `设计/` 目录只读，本工程不修改上游 Persona / Agent Runtime 交付

---

## 0. 全局设计原则

七个原则贯穿所有阶段，后续各节的设计选择都是它们的推论。

| # | 原则 | 具体落地 | 违反后果 |
|---|---|---|---|
| P1 | **契约先行，单一来源** | 所有跨模块对象只在 `src/odin_social/contracts/` 定义，`extra="forbid"`；其他模块不得自定义同名字段 | 字段漂移、跨阶段对不上号 |
| P2 | **上游只读引用** | Persona 只存 `agent_id + persona_hash`，运行期只读校验；意见 / 记忆 / 动作都不写回 Persona | 人格被仿真污染，实验不可复现 |
| P3 | **可复现优先于方便** | 输入 manifest 记录每个文件的路径 / 版本 / SHA-256 → 确定性 `config_hash`；随机数按子流拆分 | 同一配置跑出不同结果 |
| P4 | **三层分离：动作 / 意见 / 治理** | Agent 只产生普通社交动作（`create_post` 等）；意见只由 M07 模型算；治理只改 `F_t` 环境变量，不直接改意见 | 把干预效果冒充成自发演化 |
| P5 | **缺失值不伪造** | 窗口不足 → `insufficient_history`；未定义统计量 → `None` + `undefined_features`；无机制支撑的奖励分量 → `null` | 用 0 冒充实测值，结论不可信 |
| P6 | **追加式记录 + 文件级衔接** | M12 的 JSONL 是事实来源，Parquet 由 JSONL 重新导出；M13 只读 M12 文件，不读运行期内存 | 训练数据无法回溯、无法复算 |
| P7 | **时间口径唯一** | 「第 t 轮决策 → 第 t+1 轮生效」全局唯一；`O_t` 不得包含 `next_*` 或未来轮次信息 | 数据泄漏、因果倒置 |

---

## 1. 阶段总览

| 阶段 | 模块 | 工程入口 | 关键产物 | 对应 Sprint |
|---|---|---|---|---|
| S0 数据底座 | 议题发现 / Persona 流水线（上游） | `tools/issue_discovery/*`、`odin_persona.pipeline` | `data/issue_content/**`、`data/raw/personas.*.jsonl`、`persona_manifest*.json` | 前置 |
| S1 契约与输入 | M00、M01 | `odin_social.cli`（加载任意命令前置） | `LoadedExperiment`、`InputManifest`、`config_hash` | Sprint 1 |
| S2 人口与初始状态 | M02、M03、M04 | `build-s0` | `S0Bundle`（X₀ / G₀ / 引用 / 哈希） | Sprint 2 |
| S3 平台与 Feed | M05、M06 | 被调度器调用 | `PlatformEvent`、`Post`、`ExposureRecord` | Sprint 3 |
| S4 意见演化与测量 | M07、M08 | `run-simulation` | `X_{t+1}`、`P₀/…/P_T` 时间序列 | Sprint 4 |
| S5 预警与治理 | M09、M10 | `run-governance` | `WarningEvent`、`InterventionPlan`、环境变更日志 | Sprint 5 |
| S6 实验与数据集 | M11、M12、M13 | `run-experiment` | 多组多 seed 运行、全链路 JSONL/Parquet、`(s,a,r,s',done)` | Sprint 6 |
| S7 全员 LLM 行动（扩展） | M02 + M11 + M12 | `run-experiment` + `agent_act_mode: all` | 每轮全员 LLM 动作与帖子文本 | Sprint 6 之后 |

阶段依赖：

```
S0 数据底座
   └─► S1 契约/输入 ─► S2 人口与 S0 ─► S3 平台/Feed ─► S4 意见/指标
                                                        │
                                                        ▼
                                            S5 预警 ─► 治理决策 ─► 回到 S3 的 Feed
                                                        │
                                                        ▼
                                            S6 状态复制 / 全链路记录 / 转移数据集
                                                        │
                                                        ▼
                                            S7 全员 LLM 行动（可选口径）
```

---

## 2. S0 数据底座：议题与 Persona

### 2.1 目标

在进入仿真前，先把两类外部输入变成**可溯源、可哈希、可校验**的实验输入；仿真阶段只消费它们的引用。

### 2.2 议题阶段（三维态度）

执行链：`01b_map_xstance_questions.py` → `02_build_issues.py` → `03_deliver.py` → `04_build_issue_spec.py`。

设计原理：

1. **抽样与去重口径统一**：立场计数以去重后的 `(text, stance)` 标注对为单位，保证
   `evidence_count == favor + against + neutral + unknown`，比例与熵不混用未去重计数。
2. **双 ID 保留**：`issue_key` 为内容稳定 ID（去重 / 合并后不变），`issue_id` 仅作兼容 ID，
   避免上游重跑导致 ID 漂移。
3. **不做没有来源的推断**：`context_timeline` 无可靠时间字段时保持空数组并标记
   `undated_no_source_field`；B3 缺失就保持 `NA`，不补分。
4. **维度是实验构念**：`belief_stance / affective_stance / behavioral_stance` 三维同用 `[-1,1]`，
   标注 `evidence_status=assumed_experimental_construct`，不由 favor/against 标签反推。

### 2.3 Persona 阶段

执行链：`data/raw/*.source.json` → `odin_persona.pipeline --source real` → `personas.*.jsonl`。

设计原理：

1. **单源 + 分层抽样**：按年龄段分桶轮转抽样，避免年龄塌缩；抽样种子写入报告。
2. **零生成字段**：`--enricher null`，缺失字段保持 `null` 并记录 `origin=unavailable`，
   不生成"看起来合理"的背景。
3. **确定性 agent_id**：`odin-` + `sha256(dataset::version::record_id)[:16]`，
   同一源记录永远得到同一 ID，可重建。
4. **登记制 manifest**：`persona_manifest*.json` 记录 `library_sha256` + 每条 `persona_hash`，
   运行期用 `PersonaAdapter.verify_manifest()` 双向校验（库哈希 + 每条人格哈希）。

---

## 3. S1 契约与输入（M00 + M01）

### 3.1 目标

把"实验怎么配"变成一个**不可歧义、可哈希**的对象，供后续所有阶段只读使用。

### 3.2 执行流程

```
根配置 YAML
  ├─ 解析各子配置（议题 / 维度 / 初始分布 / 网络 / 平台 / Feed / 意见 / 指标 / 预警 / 治理）
  ├─ 逐文件计算 SHA-256 并登记版本与来源  → InputManifest
  ├─ 生成确定性 config_hash（canonical JSON）
  └─ 返回 LoadedExperiment + InputManifest
```

### 3.3 设计原理

1. **强校验、弱默认**：核心字段必填，非法枚举 / 缺字段直接失败，不做"猜意图"式兜底。
2. **哈希覆盖一切输入**：路径 + 版本 + 内容哈希三者都进 manifest，
   保证"同一 `config_hash` ⇒ 同一实验输入"。
3. **canonical JSON**：键排序 + 固定分隔符 + 不改写浮点，保证跨机器哈希一致。
4. **配置与代码解耦**：实验参数全部在 YAML，代码只消费结构体（`LoadedExperiment`），
   新增实验不改代码。

---

## 4. S2 人口与初始状态（M02 + M03 + M04 → S0）

### 4.1 目标

生成一份**可保存、可复制、可校验**的基线状态 `S₀ = (X₀, G₀, Agent 引用, Θ₀)`。

### 4.2 三块装配

| 子阶段 | 做什么 | 设计要点 |
|---|---|---|
| M02 Persona/Agent 适配 | 加载 Persona 库，产出只读引用与哈希；提供 Mock / 上游 Runtime 两种适配器 | Persona 只读；动作列表不得含治理/注入语义；LLM 后端可替换（Ollama / OpenAI 兼容） |
| M03 初始意见 | 按预设（单峰、双峰、多峰、多维相关等）生成 `X₀` | 生成后立即用范围 / 维度校验，越界不裁剪而是报错；预设之间不可混用 |
| M04 网络 | 生成关注图 `G₀`，产出 `NetworkSnapshot`、统计与网络事件 | 关注关系与曝光严格分开；跨群桥接边单独登记，不与普通边混算 |

`S0Bundle` 内容：`state`、`opinions`、`initial_agents`、`network_snapshot`、
`runtime_manifest`（LLM 后端 / 模型 / 库哈希 / 人格校验位）、`initialization_manifest`（各阶段哈希）。

### 4.3 设计原理

1. **S₀ 必须可哈希**：任一组件的哈希变化都会改变 `initial_state_hash`，
   实验组之间才能证明"从同一基线复制"。
2. **Persona 哈希不变性**：`runtime_manifest.persona_hash_verified` 落盘，
   运行期任何写回都会在下一次校验时暴露。
3. **网络与曝光解耦**：`follow` 边只决定候选来源，是否送达由 M06 的曝光记录决定，
   因此"接触不到"与"不愿接受影响"可以分开归因。
4. **Mock 与真实后端同形**：两种适配器返回同一 `NormalizedAgentAction`，
   上层链路无需分支，离线测试与真实模型跑同一套代码。

---

## 5. S3 平台与 Feed（M05 + M06）

### 5.1 目标

把 Agent 的决定变成**平台状态变更 + 可核对的曝光记录**，并明确"谁能看到什么"。

### 5.2 M05 平台执行

设计原理：

1. **决定与执行分离**：Agent 只表达意图（`PlatformAction`），校验与状态变更由
   `PlatformActionExecutor` 完成；治理动作永远不进入这个执行器。
2. **校验先于执行**：白名单动作类型、每轮每 Agent 动作数上限、内容存在性、
   重复 `like/repost`、`follow` 自身或不存在目标，全部在执行前拒绝并记录原因。
3. **关系动作只发回执**：`follow/unfollow` 产生 `NetworkEvent`，
   不直接改写 M04 的持久关注图，避免平台层与网络层互相覆盖。
4. **事件不可变**：一次动作 = 一条 `PlatformEvent`（含状态、原因、生成的内容 ID），
   失败动作也留痕，不静默丢弃。

### 5.3 M06 Feed 与曝光

设计原理：

1. **候选来源受控**：Following Feed 只从当前关注对象产生候选；
   Controlled Feed 才能追加实验指定内容（干预内容），并打上 `intervention_id`。
2. **抽样与排序分离**：先按种子哈希抽样到 `candidate_pool_size`，
   再按 `ranking` 排序截断到 `feed_size`；两步都可单独复算。
3. **曝光逐条对齐**：`feeds` 与 `ExposureRecord` 必须一一对应
   （`verify_feed_exposure_alignment` 校验），不允许"排序了但没记曝光"。
4. **广播与定向分开**：`extra_content_ids` 是全体广播（曝光多样性），
   `extra_content_ids_by_viewer` + `FeedEnvironment.target_agent_ids` 是定向注入
   （counter_speech）；未被定向的 viewer 候选集只来自关注关系，避免把定向干预做成隐性全局干预。
4. **曝光是分析的单位**：跨群曝光率、群内/群间曝光结构都以曝光记录为口径，
   不是以边或帖子数为口径。

---

## 6. S4 意见演化与极化测量（M07 + M08）

### 6.1 目标

在固定时序下计算 `X_t → X_{t+1}`，并把"分散度 / 群体分离 / 结构形态"量化成带版本的指标。

### 6.2 M07 意见引擎

统一接口 `update(current_state, exposures, interactions, issue_context, rng)`，两种后端：

- **DeGroot**：邻居均值加权更新。
- **多维有界信任 HK**（当前默认）：

$$d_{ij}=\sqrt{\sum_k \omega_k (x_{ik}-x_{jk})^2},\quad
N_i=\{j \mid A_{ij}>0,\ d_{ij}\le \varepsilon_i\}\cup\{i\},\quad
x_i' = x_i + \mu\left(\overline{x}_{N_i}-x_i\right)$$

设计原理：

1. **接触约束与相似性约束分开记录**：`A_ij>0` 是"能不能接触"，`d_ij≤ε` 是"愿不愿接受"，
   两件事分别可诊断，避免把结构隔离误判成观点拒斥。
2. **`μ` 显式声明**：`μ=1` 是经典一步平均，`0<μ<1` 是松弛更新，参数进 `parameters_hash`。
3. **更新前后都校验**：`OpinionValidator` 在 M07 入口与出口各校验一次范围与维度，
   越界直接失败，不裁剪成合法值。
4. **更新日志可复算**：`input_hash`、`output_hash`、模型版本、参数哈希、种子一并落盘。

### 6.3 M08 指标

指标组（版本化注册）：`dimension_variance`、`opinion_std`、`group_between_variance`、
`group_center_distance`、`cross_group_edge_ratio`、`edge_opinion_distance`、
`modularity`、`distribution_shape`、`polarization_score`。

设计原理：

1. **注册表 + 公式版本**：同一 `metric_id` 可存多版本，已注册版本不允许被不同实现覆盖，
   历史结论可复算。
2. **方差 ≠ 极化**：方差只表示离散程度；群体分离、网络分隔、分布形态各自独立输出，
   不用单一数字吞掉机制差异。
3. **群体标签来自实验设定**：`group_labels` 在实验开始前确定（例如按预注册奇偶位），
   **不得按当前意见事后划组**，否则所有群间指标都是循环论证。
4. **综合分数谨慎使用**：`polarization_score` 有固定权重与参考分布，必须与分项一起报告。

### 6.4 仿真驱动（Sprint 4 口径）

`run-simulation` 只装配 M07 + M08：

```
t=0：X₀ → 校验 → P₀
第 t 轮：Xt（+可选 Feed_t）→ Xt+1 → 校验 → P(t+1)
```

此阶段**没有治理动作**，因此不存在"本轮生效 / 下轮生效"混淆；治理闭环在 S5 引入。

---

## 7. S5 预警与治理闭环（M09 + M10）

### 7.1 目标

把 `P_t` 时间序列变成**风险信号**，再由策略产生**只作用于环境变量**的动作，形成
`O_t → A_t → F_{t+1} → 新 Feed → X_{t+1}` 的闭环。

### 7.2 M09 预警

滚动统计（固定口径）：

$$\text{Var}_t=\frac{\sum_r (P_r-\bar P_t)^2}{W-\text{ddof}},\quad
\text{AC1}_t=\frac{\sum_r y_r y_{r-1}}{\sum_r y_r^2},\quad
\beta_t=\frac{\sum_s (s-\bar s)(P_s-\bar P_s)}{\sum_s (s-\bar s)^2}$$

设计原理：

1. **窗口不足不补 0**：返回 `insufficient_history` 状态；常数序列 AC1 分母为 0 时返回 `None`
   并进 `undefined_features`，"未定义"与"等于 0"必须区分。
2. **阈值全部来自配置**：规则、阈值、最小连续窗口数、基线 z 分数都在 `WarningConfig`，
   并记录 `threshold_config_version` 与 `threshold_source`。
3. **规则命中 ≠ 预测**：预警输出的是"极化相关风险信号 / 临界减速候选信号"，
   证据与理由随结果落盘，不宣称因果或未来必然性。

### 7.3 M10 治理

已注册策略（`configs/governance/loop_config.yaml` 全部登记）：

| policy_id | 作用点 | 直接改变 | 不改变 |
|---|---|---|---|
| `no_op` | 无 | 不改变任何环境变量 | 意见、网络、Feed |
| `exposure_diversification` | `feed.*` | 全体候选池 / 曝光混合强度（`exposure_mix`、`top_k`、`extra_content_ids`） | 意见值、网络边、Persona |
| `bridge_contact` | `network.*` | 跨群体 `follow` 桥接边 | Feed 参数、意见值、Persona |
| `counter_speech` | `feed.*`（定向） | 只有 `target_scope` 命中的 Agent 的候选集（注入对方群体内容 + `target_agent_ids`） | 全体曝光分布、意见值、网络边、Persona |

**单次实验只执行一种策略**：设计文件可以登记全部策略（统一版本管理），但一次运行只允许
control + 1 个 treatment。`ExperimentDesign.select_arms(policy_id)` 负责裁剪，`run-experiment`
通过 `--policy-id` 指定；未指定且登记了多个治理组时直接报错，禁止把不同作用点的策略混在
同一次对照里（历史链路验收设计 `sprint6_design.yaml` 用 `allow_multi_treatment: true` 显式豁免）。

生命周期：

```
O_t → 决策 planned_at_step=t → scheduled
     → 第 t+1 轮 applied（写 before/after environment_hash）
     → 持续 duration_steps 轮 → expired（按应用前值还原）
```

设计原理：

1. **只改环境变量**：治理动作只 patch `feed.*` / `network.bridge_edges` 等 `F_t` 字段，
   不直接改意见矩阵，保证"意见变化归因于环境 + 模型"。
2. **生效轮次唯一**：`effective_from = next_round`，全工程一套口径，杜绝同轮生效的偷跑。
3. **幂等与可回滚**：同一动作重复应用不叠加；`expire` 用应用前快照还原并记录 `expired_at_step`。
4. **反馈分项不合成单分**：`feedback` 逐项导出（方差变化、跨群曝光、桥接边变化等），
   没有机制支撑的反弹代理指标保持 `None`，不合成一个"好看"的奖励数。
5. **`no_op` 是合法动作**：对照组同样产生决策与转移记录，显式标记 `is_no_op`，
   避免把"没干预"当成缺失数据。

---

## 8. S6 实验对照与训练数据集（M11 + M12 + M13）

### 8.1 目标

在同一基线上跑**多组 × 多 seed** 的对照，并把全过程落成可复算的转移数据集。

### 8.2 M11 状态复制与种子

设计原理：

1. **深拷贝而非共享**：`clone_state` 复制 bundle / loaded / environment / seed_plan，
   `assert_same_baseline` + `verify_isolation` 保证组间没有共享可变对象。
2. **CRN（共同随机数）**：同一 repeat 内所有组共享同一 `SeedPlan`，
   网络、意见初始化、Feed 抽样、治理、意见更新各用独立子流；
   组间共享外生随机输入，差异只能来自治理策略。
3. **跨 repeat 换 seed**：用于估计均值、样本标准差与标准误，而不是重复同一实现。
4. **确定性 run_id**：由 experiment / design / arm / repeat / seed 的哈希派生，可复现、
   可定位；同一配置重复执行得到同一 `run_id`（存储层另有执行实例隔离，见 S7）。
5. **单次单策略**：`select_arms(policy_id)` 在 `build_arms` 之前裁剪设计，manifest 同时记录
   `selected_policy_id` 与 `design_registered_arms`，保证"跑了哪一条策略"可追溯；
   设计文件哈希（`design_hash`）仍覆盖全部已登记策略。

### 8.3 统一轮次调度（`scheduler.py`）

每轮 `t = 0 … T` 的顺序固定：

| 步骤 | 内容 | 关键约束 |
|---|---|---|
| 1 | `env.round = t`；`expire` / `apply_due` | 生效动作在本轮开头应用，写 before/after hash |
| 2 | 计算 `edges_t`、`network_version`、`feed_version` | 版本号由内容哈希派生 |
| 3 | 计算 `P_t`（M08）→ 追加时间序列；抽取窗口特征 → `warning_t`（M09） | 指标 / 预警都用 `≤ t` 的数据 |
| 4 | 计算 `state_hash`、`state_id`，写完整快照 | 快照落 `snapshots/`，主表只存引用 |
| 5 | 组装 `O_t` | **不得包含** `next_*` 或未来轮次信息 |
| 6 | 治理决策 `A_t`（M10） | `effective_from_step = t+1` |
| 7 | 构建本轮 Feed → 曝光记录（M06） | Feed 与曝光逐条对齐 |
| 8 | Agent 行动（M02）→ 平台执行（M05） | 只产生普通社交动作 |
| 9 | 更新意见 `X_{t+1}`（M07） | 使用本轮曝光 + 已执行动作 |
| 10 | 写 `social_state` / `feedback` / `step_state` | 反馈只记动作前后观测差，不单独归因 |

### 8.4 M12 全链路记录

设计原理：

1. **JSONL 是事实来源**：所有表按 `run_id + step` 追加写入；重复主键直接拒绝，不覆盖历史。
2. **schema 白名单**：每张表列固定，出现未声明字段即视为 schema 漂移并失败。
3. **大对象存引用**：完整 `X_t`、网络、环境快照写 `snapshots/`，主表只存 hash + ref。
4. **Parquet 是派生副本**：由 JSONL 重新导出，列与类型固定，可随时重建。
5. **实验清单完整**：`experiment_manifest` 记录配置快照、种子派生、policy / metric / warning 版本、
   依赖版本与代码 commit。

### 8.5 M13 Transition Builder

输出 `(s_t, a_t, r_t, s_{t+1}, done)`，并额外给出 `reward_components`。

设计原理：

1. **只读文件**：输入只来自 M12 的 JSONL（`RunTrace`），保证"M12 → M13"是文件级可复现衔接。
2. **无未来泄漏**：`observation` 是决策时刻可见观测；`next_observation` 取动作生效并完成
   下一步演化后的第 `t+1` 轮记录。
3. **全状态不塞进观测**：`full_state` 只出现在 `full_state_ref`。
4. **未执行动作不伪造转移**：只有 `applied_at_step` 非空才形成完整转移；
   `no_op` 同样生成样本但标记 `is_no_op`。
5. **反馈窗口未满足写 `null`**：`feedback_valid=false`，不用 0 代替未知。

---

## 9. S7 全员 LLM 行动（本工程扩展口径）

### 9.1 目标

在 S6 调度的同一骨架上，把"每轮一个 Agent 行动"升级为**每轮全员 Agent 都经真实 LLM 产生动作**，
同时保持意见 / 治理 / 记录的原有边界。

### 9.2 执行设计

| 设计点 | 做法 | 理由 |
|---|---|---|
| 行动口径 | `agent_act_mode: all`（配置项），默认仍为 `single` | 不破坏 Sprint 6 既有结论口径 |
| 适配器 | `runtime_config.agent_adapter: upstream` → `build_agent_adapter` + 本工程 LLM 适配器 | 复用上游 AgentRuntime，不改上游代码 |
| 上下文 | 议题标题 / 描述 + 本轮真实 Feed 文本 | 让"看到什么"决定"说什么"；不注入意见向量，避免模型反推 |
| 输出约束 | ≤40 words、`num_predict=120`、提示"仅输出帖子正文" | 本机串行推理，长度直接决定耗时；同时避免 JSON 包裹 |
| 文本清洗 | `_clean_action_text` 拆掉偶发 JSON / 代码块包裹 | 上游解析器只认 `type/content`，包裹会污染帖子 |
| 失败处理 | 单动作 3 次重试 + 指数退避；仍失败则整轮失败 | 长跑不允许静默丢样本 |
| 并发 | 按 agent 稳定分片，每分片独立 Runtime 记忆库 + 独立线程 | SQLite 单连接不可并发复用；分片内串行保证同一 agent 记忆连续 |
| 记忆隔离 | 记忆库路径 = `run_id + 启动时间戳 + 分片号` | `run_id` 确定性会重复，必须用执行实例区分，否则上次运行记忆污染本次 |
| 帖子回流 | 新帖子进入平台内容池，下一轮 Feed 可见 | 形成"说什么 → 别人看到 → 再说什么"的闭环 |
| 空流起点 | 真实 LLM 口径下不注入演示占位内容 | 避免占位文本进入提示词 |

### 9.3 已知边界（重要）

1. **LLM 只产生动作，不产生意见**：M07 仍是数学引擎，`bounded_confidence` 只用网络边，
   `exposure` 仅进日志与反馈分项。因此 feed 干预会改变"说什么"，但**不会改变意见矩阵**；
   若要让曝光驱动意见，需要把曝光权重接入 M07（改模型 + 重跑）。
2. **动作空间受上游解析限制**：上游只回传 `type/content`，不带 `target_id`，
   所以 `reply / like / follow` 会因缺少目标被平台拒绝，本口径只开放 `create_post`。
3. **单 seed 只表达"一条轨迹"**：要给出区间与标准误，需要多 repeat。

### 9.4 已验证运行

- 配置：200 Agent / 10 轮 / 2 组 / seed 9001 / `qwen3-4b-instruct-2507`
- 结果：4000 次模型调用全 executed、每 arm-轮 200 帖且 200 个不同作者、
  18,319 条曝光、`validation_ok=true`
- 数据：`data/output/exp_200_llm/`（JSONL + Parquet）

---

## 10. 轮次时序与数据流（跨阶段）

```
        ┌──────────────────────── 每轮 t ────────────────────────┐
F_t ──► │ M06 候选 → 抽样 → 排序 → Feed_t + 曝光记录             │
        │        │                                              │
        │        ▼                                              │
        │ M02 Agent 读 Feed_t → 动作 ──► M05 校验/执行 ──► 新内容 │
        │        │                                              │
        │        ▼                                              │
        │ M07 更新 X_{t+1}（曝光 + 已执行动作）                  │
        └────────┬──────────────────────────────────────────────┘
                 ▼
        M08 P_{t+1} ──► M09 特征/预警 ──► M10 决策 A_t（t+1 生效）
                 │                                    │
                 └────────► M12 追加记录 ◄────────────┘
                                   │
                                   ▼
                          M13 转移样本 (s,a,r,s',done)
```

关键不变量：

- `P_t` 由 `X_t` 计算，`X_{t+1}` 由本轮曝光与动作计算，**任何指标都不读取未来轮**。
- 治理动作先改 `F`，再由 M06 体现到 Feed，最后才可能影响 `X`；不允许直接改 `X`。
- 每个 run 的可追溯链：`config_hash → seed_plan → state_hash → snapshot_ref → transition_id`。

---

## 11. 失败模式与拒绝设计

工程选择"显式失败"而不是"猜测修补"，下表是主要拒绝点：

| 场景 | 处理 | 位置 |
|---|---|---|
| Persona 库哈希 / 人格哈希不符 | 抛错，拒绝运行 | `PersonaAdapter.verify_manifest` |
| 群体标签未覆盖全部 Agent | 抛错，禁止事后划组 | `experiment_runner.run_experiment` |
| 意见越界 / 维度不符 | 校验失败，不裁剪 | `OpinionValidator` |
| 动作类型不在白名单 / 超每轮上限 / 重复动作 | 拒绝并记录 `reason` | `validate_action` |
| Feed 与曝光未逐条对齐 | 抛错终止该轮 | `verify_feed_exposure_alignment` |
| 预警窗口不足 | `insufficient_history`，不补 0 | `rolling_statistics` |
| 反馈窗口未满足 | `null` + `feedback_valid=false` | `dataset.transitions` |
| 数据表出现未声明字段 | schema 漂移失败 | `storage.schema.normalize_row` |
| 重复主键写入 | 拒绝覆盖 | `RunStore.append` |
| 动作生成连续失败 | 重试后抛错，整轮失败 | `scheduler._call_agent_action` |
| 设计登记多个治理组但未指定策略 | 抛错，拒绝混跑 | `ExperimentDesign.select_arms` |
| counter_speech 无目标 / 无对方群体候选 | 计划被拒并记录原因，不伪造注入 | `CounterSpeechPolicy.validate` |

---

## 12. 验收矩阵

| 阶段 | 主要测试 |
|---|---|
| S0 数据 | `tests/unit/test_issue_data_bundle.py`、`tests/unit/test_initial_distribution_presets.py` |
| S1 契约/输入 | `tests/unit/test_contracts.py`、`test_loader.py`、`test_manifest.py`、`test_resolver.py` |
| S2 人口与 S0 | `tests/unit/test_sprint2_modules.py`、`test_population_llm.py` |
| S3 平台/Feed | `tests/unit/test_sprint3_platform_feed.py` |
| S4 意见/指标 | `tests/unit/test_sprint4_opinion_metrics.py`、`tests/integration/test_sprint4_simulation.py` |
| S5 预警/治理 | `tests/unit/test_sprint5_warning.py`、`test_sprint5_governance.py`、`tests/integration/test_sprint5_loop.py` |
| S6 实验/存储/转移 | `tests/unit/test_sprint6_state_and_seed.py`、`test_sprint6_storage.py`、`test_sprint6_transitions.py`、`tests/integration/test_sprint6_pipeline.py` |
| S7 全员 LLM | `tests/integration/test_issue_experiments_smoke.py` + 回归冒烟 `configs/experiments/design_all_agents_mock_smoke.yaml` |

---

## 13. 复现命令

```bash
# 全量测试
.venv/Scripts/python.exe -m pytest -q

# S2：只装配 S0 并保存
.venv/Scripts/python.exe -m odin_social.cli build-s0 \
  --config configs/experiments/exp_demo.yaml --project-root . --output data/output/s0.json

# S4：无治理的多轮意见演化
.venv/Scripts/python.exe -m odin_social.cli run-simulation \
  --config configs/experiments/exp_demo.yaml --project-root . --rounds 30 --seed 424242

# S5：预警 + 治理闭环
.venv/Scripts/python.exe -m odin_social.cli run-governance \
  --config configs/experiments/exp_demo.yaml --project-root . --rounds 12 --seed 7001 \
  --policy-id exposure_diversification

# S6：多组多 seed 对照 + 训练数据集
.venv/Scripts/python.exe -m odin_social.cli run-experiment \
  --config configs/experiments/exp_sprint6.yaml --project-root . \
  --design configs/experiments/sprint6_design.yaml --rounds 10 --seeds 7001 7002

# S7：200 Agent 全员 LLM 行动（设计登记 4 组，按策略逐个跑）
ODIN_LLM_WORKERS=6 .venv/Scripts/python.exe -m odin_social.cli run-experiment \
  --config configs/experiments/exp_200_llm.yaml --project-root . \
  --design configs/experiments/design_200_llm.yaml \
  --policy-id exposure_diversification     # 依次替换为 bridge_contact / counter_speech
```

---

## 14. 结论边界声明

- 本工程输出的是**仿真实验数据**，不是现实平台观测；任何 `P_t` 曲线都不应被表述为真实舆情走势。
- 综合极化分数是"便于比较的摘要"，机制解释必须回到分项指标与曝光 / 网络结构。
- 有界信任、规则预警、治理策略都是**显式建模假设**，参数进 `parameters_hash`，
  替换假设需要换版本号而不是悄悄调参。
- `no_op` 组同样产生完整记录与转移样本，用于对照，不代表"无数据"。
