# ODIN 分模块开发实施文档
## 社会网络意见演化、极化预警与多策略治理仿真平台

- **文档版本**：v1.0
- **日期**：2026-11-15
- **用途**：供工程开发按模块分步实施、独立测试，并在最后阶段逐项集成
- **项目边界**：本项目是 `agent_population/` 的下游仿真工程，不修改 Persona Library 和 Agent Runtime 的既有交付内容

---

# 0. 开发目标与执行原则

本文件将完整仿真流程拆成可独立开发的模块。开发者不必一次性实现所有模块；每个模块先完成自身功能和单元测试，再通过统一的数据契约与其他模块衔接。

## 0.1 总体目标

构建一套可配置、可复现、可替换的意见动力学仿真平台，支持：

1. 读取已完成的 Persona 人物库和议题输入；
2. 独立生成 Agent 初始意见与社会网络；
3. 模拟 Twitter/微博式社媒内容、互动、信息流和曝光；
4. 使用数学引擎或 LLM 引擎更新意见；
5. 每轮计算极化指标，并根据历史指标产生风险预警；
6. 对照组与多种治理策略组从相同初始状态独立运行；
7. 保存每轮状态、曝光、行动、指标、预警、治理决策及反馈；
8. 导出治理型 Agent 训练数据。

## 0.2 必须遵守的边界

- Persona 是不可变的人物档案。仿真意见、关注关系、互动记录、曝光记录和治理动作不得写回 Persona。
- Persona 的 `identity.background`、背景文本中出现的政治/社会态度，以及当前不可用的 `values_interests` 字段，不得被仿真底座暗中用于推导意见初值、网络连边或曝光偏好。
- 意见维度和量表由外部议题 Schema 提供。通用仿真代码不得硬编码具体议题维度。
- 关注关系、实际互动关系、信息曝光关系分别记录，不合并为一张含义不清的网络。
- 极化测量与风险预警分离：前者计算当前状态，后者分析指标时间序列。
- 普通社交 Agent 的社交行动与治理控制器的治理动作分离。
- 每一个治理组都从相同的初始状态快照复制出来，独立运行。
- 每条治理训练样本必须具备决策前观测、治理动作、动作生效后的状态和反馈；不得伪造缺失反馈。

## 0.3 开发规则

**先定接口，再写实现；先用 Mock 跑通，再接真实组件；每完成一个模块就做一次衔接测试。**

每个模块按统一模板交付：

1. 模块代码；
2. 输入/输出 Schema；
3. 配置示例；
4. 单元测试；
5. 模块 README（职责、运行方式、已知限制）；
6. 至少一个可重复的测试样例。

---

# 1. 总体模块地图

本实施文档拆分为 **14 个模块**。其中 M00 是所有模块共用的接口与数据契约，其余模块负责具体功能。

| 编号 | 模块 | 核心职责 | 独立交付 |
|---|---|---|---|
| M00 | 公共接口与数据契约 | 定义统一对象、ID、版本、异常和模块接口 | `contracts/` |
| M01 | 输入与配置管理 | 读取议题、Persona 引用、实验配置和各模块配置 | `inputs/` |
| M02 | Persona / Agent Runtime 适配 | 只读加载人物，适配既有 AgentRuntime | `population/` |
| M03 | 初始状态生成 | 生成初始意见、初始帖子/状态快照 | `initialization/` |
| M04 | 社会网络生成与管理 | 生成关注图、维护网络快照和网络事件 | `network/` |
| M05 | 社媒内容与行动执行 | 管理帖子、评论、转发和社交行动 | `platform/` |
| M06 | Feed 与信息曝光 | 生成候选信息流、排序、抽样和曝光记录 | `feed/` |
| M07 | 意见演化引擎 | 数学意见更新与 LLM 意见更新统一接口 | `opinion/` |
| M08 | 极化指标分析 | 初始及逐轮计算极化和网络相关指标 | `analysis/` |
| M09 | 极化风险预警 | 从指标时间序列提取信号、生成风险事件 | `warning/` |
| M10 | 治理策略与执行 | 管理多种策略、触发、计划、执行和反馈窗口 | `governance/` |
| M11 | 实验调度与分组 | 创建对照组/治理组，复制状态，管理运行轮次 | `experiments/` |
| M12 | 状态与事件记录 | 保存状态快照、行动、曝光、指标和治理日志 | `storage/` |
| M13 | 治理训练数据导出 | 构建 `Observation-Action-NextObservation-Feedback` 数据 | `dataset/` |

## 1.1 模块依赖关系

```text
                     ┌──────────────────────┐
                     │ M00 公共接口/数据契约 │
                     └──────────┬───────────┘
                                │
             ┌──────────────────┼──────────────────┐
             ▼                  ▼                  ▼
      M01 输入配置        M02 Persona适配       M04 社会网络
             │                  │                  │
             └────────────┬─────┴──────────────┬───┘
                          ▼                    │
                    M03 初始状态               │
                          │                    │
                          ▼                    │
                    M05 社媒行动 ◄──────────────┘
                          │
                          ▼
                    M06 Feed/曝光
                          │
                          ▼
                    M07 意见演化
                          │
                          ▼
                    M08 极化分析
                          │
                          ▼
                    M09 风险预警
                          │
                          ▼
                    M10 治理策略
                          │
                          ▼
                    M11 实验调度
                          │
              ┌───────────┴───────────┐
              ▼                       ▼
        M12 状态记录             M13 训练数据导出
```

说明：

- 这是逻辑依赖图，不代表所有代码必须严格按图从上到下开发。
- M00 必须最先冻结最小数据契约。
- M04 社会网络、M02 Persona 适配和 M01 输入管理可以并行开发。
- M05/M06 可以先用 Mock Agent 和测试帖子独立测试。
- M08 指标模块可以先用人工构造的意见矩阵独立测试。
- M09 可以先用人工构造的指标时间序列测试。
- M10 可先用模拟状态和模拟预警测试。
- M11 最后把实际模块装配起来。

## 1.2 项目目录结构

```text
opinion_governance/
├── configs/
│   ├── experiments/
│   ├── issues/
│   ├── networks/
│   ├── platforms/
│   ├── feeds/
│   ├── opinions/
│   ├── metrics/
│   ├── warnings/
│   └── governance/
├── data/
│   ├── raw/
│   ├── issue_content/
│   ├── intermediate/
│   └── output/
├── src/
│   └── odin_social/
│       ├── contracts/          # M00
│       ├── inputs/             # M01
│       ├── population/         # M02
│       ├── initialization/     # M03
│       ├── network/             # M04
│       ├── platform/            # M05
│       ├── feed/                # M06
│       ├── opinion/             # M07
│       ├── analysis/            # M08
│       ├── warning/             # M09
│       ├── governance/          # M10
│       ├── experiments/         # M11
│       ├── storage/             # M12
│       └── dataset/             # M13
├── scripts/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── end_to_end/
├── docs/
├── notebooks/
├── results/
├── pyproject.toml
├── README.md
├── .env.example
└── .gitignore
```

建议将上述项目放在下游协作目录（例如仓库预留的 `partner/`）中，不要直接改动已交付的 `agent_population/`。

---

# 2. M00：公共接口与数据契约

**开发优先级：最高，所有模块的前置依赖。**

## 2.1 职责

统一模块之间传递的数据格式，避免每个模块自行定义一套字段，导致后期无法连接。

M00 先定义 Schema 和接口，不实现复杂业务逻辑。

## 2.2 必须定义的核心对象

| 对象 | 用途 | 关键字段 |
|---|---|---|
| `ExperimentConfig` | 一次实验总配置 | `experiment_id`、`simulation_mode`、`rounds`、`seed_bundle` |
| `IssueSpec` | 议题定义 | `issue_id`、`dimension_schema_ref`、`context_timeline` |
| `AgentRef` | Persona/Agent 引用 | `agent_id`、`persona_hash`、`persona_schema_version` |
| `OpinionState` | Agent 当前意见 | `agent_id`、`issue_id`、`round`、`dimension_schema_version`、`values` |
| `NetworkEdge` | 网络边 | `source_id`、`target_id`、`edge_type`、`active` |
| `PlatformAction` | 社媒行动 | `actor_id`、`action_type`、`target_id`、`content` |
| `ContentItem` | 帖子或评论 | `content_id`、`author_id`、`content_type`、`text` |
| `ExposureEvent` | 信息曝光事件 | `viewer_id`、`content_id`、`source_type`、`round` |
| `SocialState` | 某轮社会状态快照 | `state_id`、`round`、各状态快照引用 |
| `PolarizationMetrics` | 极化分析结果 | `metric_id`、`round`、`dimension_values` |
| `WarningEvent` | 风险预警结果 | `risk_score`、`risk_level`、`triggered_rules` |
| `InterventionPlan` | 治理动作计划 | `strategy_id`、`target_scope`、`parameters`、`start_round` |
| `GovernanceTransition` | 治理训练样本 | `observation`、`action`、`next_observation`、`feedback` |

## 2.3 通用字段规范

建议各数据对象统一包含：

```text
schema_version
experiment_id
run_id
arm_id
round
created_at
```

并根据对象类型补充唯一 ID，例如 `state_id`、`content_id`、`exposure_id`、`decision_id`。

意见向量必须包含议题维度 Schema 版本；不能只保存一个不带维度说明的数字数组。

## 2.4 M00 验收标准

- [ ] 所有核心对象均有 Pydantic 模型或等价 Schema。
- [ ] 未知字段可按要求拒绝或显式处理。
- [ ] 所有 ID 的唯一性规则清楚。
- [ ] 轮次和时间字段定义一致。
- [ ] 空值、缺失值和默认值规则明确。
- [ ] `OpinionState` 不写入 PersonaRecord。
- [ ] `GovernanceAction` 不作为普通社交 Agent 的人物属性。
- [ ] 为每个对象提供至少一份合法 JSON 样例和一份非法样例。

**独立测试**：对核心对象进行序列化、反序列化、字段校验和版本兼容测试。

---

# 3. M01：输入与配置管理

## 3.1 职责

统一加载所有实验输入，检查文件存在性、字段完整性、版本匹配和来源信息。

## 3.2 输入

- Persona Library 路径；
- 议题定义文件；
- 意见维度 Schema；
- 初始意见分布配置；
- 社会网络配置；
- 社媒平台与 Feed 配置；
- 意见更新模型配置；
- 极化指标配置；
- 风险预警配置；
- 治理策略配置；
- 实验组、轮数、重复次数和随机种子。

## 3.3 输出

```text
LoadedExperiment
├── experiment_config
├── issue_spec
├── dimension_schema
├── persona_manifest
├── network_config
├── platform_config
├── feed_config
├── opinion_config
├── metric_config
├── warning_config
└── governance_arms
```

## 3.4 建议文件

```text
inputs/
├── loader.py
├── validator.py
├── manifest.py
└── config_resolver.py
```

## 3.5 开发要求

- 支持 YAML/JSON 配置。
- 不将议题维度写死在代码中。
- 校验配置之间的引用关系。
- 记录每个输入文件的路径、版本、哈希和来源。
- 对每次实验生成配置快照和 `config_hash`。
- 将随机种子按用途拆分，例如网络、意见初始化、Feed 抽样、治理策略。

## 3.6 独立验收

- [ ] 能读取一套完整测试配置。
- [ ] 缺少必要字段时给出明确错误。
- [ ] 议题维度 Schema 与意见配置不匹配时拒绝运行。
- [ ] 能生成输入 manifest 和配置哈希。
- [ ] 同一配置重复加载，解析结果一致。

---

# 4. M02：Persona / Agent Runtime 适配

## 4.1 职责

将已交付的 Persona Library 和 `AgentRuntime` 接入下游仿真环境。

本模块是适配器，不重新实现人物生成 Pipeline，也不修改上游仓库代码。

## 4.2 已知上游接口

现有对接说明提供：

```python
agent_ids()
load_persona(agent_id)
act(agent_id, context, action_space=None)
observe_interaction(agent_id, other_agent_id, content)
get_actions(agent_id)
```

`load_persona()` 返回只读 Persona。`act()` 返回带行动内容、模型/提示词信息和上下文快照的 `AgentAction`。

## 4.3 输入

- Persona Library；
- `RuntimeConfig`；
- 当前 Agent ID；
- 本轮 Feed 和议题上下文；
- 允许的普通社交行动描述。

## 4.4 输出

- Agent ID 列表；
- 只读 Persona 引用；
- `AgentAction`；
- 行动日志；
- Persona 哈希与模型调用元信息。

## 4.5 建议文件

```text
population/
├── persona_adapter.py
├── runtime_adapter.py
├── action_normalizer.py
└── runtime_manifest.py
```

## 4.6 开发要求

- 检查 Persona Schema 版本。
- 每次实验记录 Persona Library 哈希及 Agent 的 Persona 哈希。
- 仿真期间 Persona 哈希不得变化。
- Agent 记忆和交互历史放在 Runtime/运行状态层，不回写 Persona。
- 通过适配器将 Feed 和议题上下文传给 `act()`。
- 解析 `AgentAction` 时保留 `model_id`、`prompt_hash`、`context_snapshot` 等来源信息。
- 治理策略、极化干预和网络干预不传入普通社交 Agent 的 `action_space`。

## 4.7 Mock 方案

在真实 LLM 尚未接入时，提供 `MockAgentAdapter`，按固定脚本返回：

```json
{
  "action_type": "create_post",
  "content": "测试帖子内容"
}
```

该样例只用于测试下游行动处理，不意味着上游 Runtime 已支持这一具体动作类型；实际类型须以运行时契约和适配器校验为准。

## 4.8 独立验收

- [ ] 能读取 Agent ID 和只读 Persona。
- [ ] 能成功调用 Mock Runtime。
- [ ] 能解析 `AgentAction`。
- [ ] Persona 哈希在多轮调用后不变。
- [ ] Agent 记忆与行动日志不写入 Persona Library。
- [ ] 不会把治理动作传给普通 Agent Runtime。

---

# 5. M03：初始状态生成

## 5.1 职责

建立仿真起点，包括 Agent 集合、初始意见、必要的初始运行状态，并生成初始社会状态快照 \(S_0\)。

## 5.2 输入

- `AgentRef` 列表；
- `IssueSpec`；
- 意见维度 Schema；
- 初始意见分布配置；
- 网络配置引用；
- 初始化随机种子。

## 5.3 输出

- `OpinionState` 集合；
- `InitialAgentState`；
- 初始状态快照 `S0`；
- 初始化 manifest。

## 5.4 建议文件

```text
initialization/
├── agent_initializer.py
├── opinion_initializer.py
├── state_initializer.py
└── snapshot.py
```

## 5.5 开发要求

- 初始意见独立于 Persona 产生。
- 支持由实验配置指定的单峰、双峰、多峰或其他分布。
- 每个意见维度的范围与含义来自议题 Schema。
- 记录初始化方法、参数、种子和版本。
- 为每个 Agent 生成初始状态。
- 生成后立即调用 M08 计算初始极化指标 \(P_0\)。

示例（仅为一种可配置初始化形式）：

\[
x_{i,d}(0)\sim \sum_{k=1}^{K}
\pi_k\mathcal{N}(\mu_{k,d},\sigma_{k,d}^{2})
\]

具体分布、参数及裁剪规则由实验配置决定。

## 5.6 独立验收

- [ ] 能按维度 Schema 生成合法意见向量。
- [ ] 意见不从 Persona 背景文本中推断。
- [ ] 固定初始化种子可复现。
- [ ] 每个 Agent 恰有对应的初始意见记录。
- [ ] 能生成唯一 `state_id` 和初始快照。
- [ ] 初始状态能够传入极化指标模块。

---

# 6. M04：社会网络生成与管理

## 6.1 职责

建立和维护 Agent 之间的网络关系，提供网络查询和按轮次保存网络快照的能力。

## 6.2 必须分开的关系

| 网络/关系 | 含义 | 示例 |
|---|---|---|
| `follow` | 关注关系 | A 关注 B |
| `reply` | 回复关系 | A 回复 B 的帖子 |
| `mention` | 提及关系 | A 在帖子中提及 B |
| `repost` | 转发关系 | A 转发 B 的帖子 |
| `quote` | 引用关系 | A 引用 B 的帖子 |
| `exposure` | 信息曝光关系 | A 在某轮看到了 B 的帖子 |

`follow` 是相对稳定的社会关系；回复/转发是行为事件；曝光是实际发生的信息送达。三者不能当作同一类型的边。

## 6.3 输入

- Agent ID 列表；
- 网络生成配置；
- 可选群落/分组配置；
- 网络随机种子；
- 动态关系事件（如 follow/unfollow）。

## 6.4 输出

- `FollowGraph`；
- 按类型记录的网络边；
- 网络统计摘要；
- 每轮 `NetworkSnapshot`。

## 6.5 建议文件

```text
network/
├── graph_factory.py
├── graph_store.py
├── graph_metrics.py
├── network_events.py
└── snapshot.py
```

## 6.6 开发要求

第一版支持可控网络模型即可，例如：

- 随机图；
- 小世界网络；
- 优先连接网络；
- 随机块模型/显式社群网络。

至少支持：

- 节点数量；
- 有向/无向；
- 平均度或连接概率；
- 群落内外连接参数（仅在显式研究群落时）；
- 是否允许动态关注/取关；
- 随机种子。

不要求第一版模拟真实平台的完整关注推荐算法。

## 6.7 独立验收

- [ ] 图中节点与 Agent ID 完全对应。
- [ ] `follow` 边方向定义一致（例如 \(A_{ij}=1\) 表示 i 关注 j）。
- [ ] 可计算节点度、密度、聚类系数和连通性等基础统计。
- [ ] 网络快照可保存和加载。
- [ ] 固定种子可生成一致网络。
- [ ] 互动事件和曝光事件不会被错误写成永久关注边。

---

# 7. M05：社媒内容与行动执行

## 7.1 职责

实现 Twitter/微博式平台的内容对象与行动执行。Agent 决定“做什么”，平台负责验证和执行“这个动作如何改变平台状态”。

## 7.2 第一版平台对象

- `Post`：主帖；
- `Comment` / `Reply`：评论、回复；
- `Repost`：转发；
- `QuotePost`：引用转发；
- `LikeEvent`：点赞事件；
- `PlatformAction`：Agent 发出的平台动作；
- `PlatformEvent`：平台实际执行结果。

## 7.3 第一版社交行动候选

| 动作 | 含义 | 参数 |
|---|---|---|
| `create_post` | 发布帖子 | `text`、`issue_id` |
| `create_comment` | 评论/回复 | `parent_content_id`、`text` |
| `repost` | 转发 | `content_id` |
| `quote_post` | 引用转发 | `content_id`、`text` |
| `like_post` | 点赞 | `content_id` |
| `follow` | 关注 | `target_agent_id` |
| `unfollow` | 取消关注 | `target_agent_id` |
| `do_nothing` | 不行动 | 无 |

候选动作需要经过 Runtime Adapter 的能力检查和平台 Schema 校验；不要假定上游 Runtime 已天然支持全部动作。

## 7.4 输入

- Agent 行动；
- 当前帖子/评论状态；
- 网络关系；
- 平台规则；
- 当前轮次。

## 7.5 输出

- 新帖子和评论；
- 平台行动事件；
- 更新后的关注关系事件；
- 行动执行状态；
- 可供意见更新使用的交互记录。

## 7.6 建议文件

```text
platform/
├── content_models.py
├── action_models.py
├── action_validator.py
├── action_executor.py
├── event_store.py
└── platform_state.py
```

## 7.7 独立验收

- [ ] 能创建、读取帖子和评论。
- [ ] 回复能关联父帖子。
- [ ] 转发/引用能关联原始内容。
- [ ] 点赞、关注等行为能正确记录。
- [ ] 非法目标、重复动作和不存在内容有明确处理。
- [ ] 每个动作有唯一事件 ID 和发生轮次。
- [ ] 平台执行结果与 Agent 原始动作分开记录。

---

# 8. M06：Feed 与信息曝光

## 8.1 职责

模拟 Agent 的信息流：决定每个 Agent 本轮可能看到哪些内容、内容如何排序，以及哪些内容实际被送达。

**关注对象不等于实际曝光对象。**Feed/Exposure 是独立模块。

## 8.2 输入

- `FollowGraph`；
- 当前有效帖子和评论；
- 当前轮次；
- 平台推荐配置；
- 已生效的治理干预计划（如有）。

## 8.3 输出

- Feed 候选列表；
- 排序结果；
- `ExposureEvent` 列表；
- 曝光统计摘要。

## 8.4 建议文件

```text
feed/
├── candidate_generator.py
├── ranking.py
├── feed_builder.py
├── exposure_executor.py
└── exposure_log.py
```

## 8.5 第一版 Feed 模式

1. **Following Feed**：只从关注对象内容中产生候选，按时间排序。
2. **Controlled Feed**：从关注内容及实验指定的候选来源产生内容，再按可配置规则排序。

第一版推荐规则应可解释、可配置、可复现。可使用时效性、互动热度、议题匹配等作为候选排序信号，但不能声称这是对真实 Twitter/微博推荐算法的还原。

## 8.6 曝光记录必需字段

```text
exposure_id
experiment_id, run_id, arm_id, round
viewer_agent_id
content_id, author_agent_id
source_type
rank_in_feed
shown_at
was_opened
was_interacted
ranking_policy_version
intervention_id
```

若模型只模拟“内容被送达”，可将 `was_opened` 留空；不要把送达自动解释为阅读或理解。

## 8.7 独立验收

- [ ] 能根据关注关系生成候选内容。
- [ ] 同一输入与固定种子可复现排序/抽样。
- [ ] 每个 Agent 的 Feed 有明确顺序。
- [ ] 曝光日志能追溯到内容、作者、观看者和来源。
- [ ] 治理干预对 Feed 的影响能够单独开关。
- [ ] 未曝光的帖子不会被误记为已曝光。

---

# 9. M07：意见演化引擎

## 9.1 职责

根据 Agent 实际接触的信息、交互事件、议题上下文和实验配置，计算新的意见状态。

意见更新采用统一接口，底层实现可替换。

## 9.2 统一接口

```python
class OpinionEngine:
    def initialize(self, agents, issue_spec, init_config, rng):
        ...

    def update(
        self,
        current_state,
        exposures,
        interactions,
        issue_context,
        rng,
    ):
        ...
```

## 9.3 两个后端

### A. 数学意见引擎

可按实验配置实现 DeGroot、Friedkin–Johnsen、Hegselmann–Krause，以及明确登记的多维扩展。不同模型使用独立配置，不要在代码中混成一条不透明公式。

DeGroot 示例：

\[
x_i(t+1)=\sum_jw_{ij}(t)x_j(t)
\]

Friedkin–Johnsen 示例：

\[
x_i(t+1)=\lambda_i\sum_jw_{ij}(t)x_j(t)
+(1-\lambda_i)x_i(0)
\]

有界信任邻域示例：

\[
N_i(t)=\{j\in E_i(t):
d(\mathbf{x}_i(t),\mathbf{x}_j(t))\leq\epsilon_i\}
\]

这里 \(E_i(t)\) 必须与实际允许接触的信息/对象集合一致。多维距离、维度权重、吸引—排斥项、边界处理等属于具体模型规格，必须在配置中明确。

### B. LLM 意见引擎

推荐流程：

1. 将议题上下文、实际 Feed 和相关交互传给 Agent Runtime；
2. 获取 `AgentAction` 和自然语言内容；
3. 使用独立 `OpinionExtractor` 抽取结构化意见；
4. 校验维度、取值范围和置信度；
5. 输出新的 `OpinionState`；
6. 保存文本、抽取器版本、模型、提示词哈希和原始上下文引用。

LLM 不能直接任意改写仿真数据库状态。

## 9.4 输入与输出

输入：

- 当前意见状态；
- 本轮曝光事件；
- 本轮互动事件；
- 议题上下文；
- 模型配置和随机种子。

输出：

- `OpinionUpdate`；
- 新意见向量；
- 更新前后差值；
- 使用的曝光/互动引用；
- 更新规则/模型版本；
- 失败或低置信状态。

## 9.5 建议文件

```text
opinion/
├── base.py
├── initializer.py
├── mathematical_engine.py
├── llm_engine.py
├── extractor.py
├── validators.py
└── update_log.py
```

## 9.6 独立验收

- [ ] 数学引擎能运行至少一个基础更新规则。
- [ ] 数学引擎固定种子结果可复现。
- [ ] 更新结果符合维度取值范围。
- [ ] 意见变化可追溯到输入曝光和互动。
- [ ] LLM 抽取结果必须经过 Schema 校验。
- [ ] 抽取失败时有明确状态，不静默补造数值。
- [ ] 数学引擎与 LLM 引擎输出相同的统一数据结构。

---

# 10. M08：极化指标分析

## 10.1 职责

将某一轮社会状态映射为可比较的指标结果。初始状态计算 \(P_0\)，每轮新状态计算 \(P_t\)。

## 10.2 输入

- 当前意见矩阵；
- 意见维度 Schema；
- 可选群体标签（必须是实验明确提供的变量）；
- 关注图/互动图；
- 指标配置。

## 10.3 输出

- 分维度极化指标；
- 网络同质性/群体分隔指标；
- 指标元信息及版本；
- `PolarizationMetrics` 快照。

## 10.4 第一版指标组

| 指标类别 | 可选指标 | 注意事项 |
|---|---|---|
| 意见离散程度 | 方差、标准差 | 不能单独等同于极化 |
| 群体极化 | Esteban–Ray 指数 | 需明示群体/分箱定义 |
| 群体分离 | 群体中心距离、组间方差占比 | 需有明确群体定义 |
| 分布形态 | 双峰/多峰诊断 | 报告拟合和稳定性 |
| 网络意见同质性 | 关注边/转发边/回复边上的意见差异 | 分网络类型计算 |
| 网络群落结构 | 模块度、跨群边比例 | 属于网络分隔指标 |
| 信息环境 | 跨群曝光比例、重复曝光率 | 从实际曝光日志计算 |

Esteban–Ray 指数示例：

\[
P_\alpha=K\sum_g\sum_h
p_g^{1+\alpha}p_h|\mu_g-\mu_h|
\]

连续意见如果要使用该指标，需要说明如何分箱/分群，不能隐去分组假设。

网络边上的意见差异示例：

\[
D_d^{edge}(t)=\frac{1}{|E_t|}
\sum_{(i,j)\in E_t}|x_{i,d}(t)-x_{j,d}(t)|
\]

关注图、转发图、回复图应分别计算。

## 10.5 建议文件

```text
analysis/
├── metric_registry.py
├── polarization_metrics.py
├── network_metrics.py
├── distribution_diagnostics.py
└── metric_validator.py
```

## 10.6 独立验收

- [ ] 输入一个意见矩阵即可计算指标。
- [ ] 初始化后能计算 \(P_0\)。
- [ ] 每轮形成新状态后能计算 \(P_t\)。
- [ ] 多维指标逐维输出。
- [ ] 指标保存公式、参数、版本和分组规则。
- [ ] 极化、离散、网络分隔等概念在输出中不混用。
- [ ] 人工构造的单峰/双峰/多峰样例能得到符合预期的诊断结果。

---

# 11. M09：极化风险预警

## 11.1 职责

根据极化指标的时间序列判断风险状态。预警不是极化指标本身。

## 11.2 输入

- 当前指标；
- 历史指标；
- 滑动窗口配置；
- 预警规则/模型配置。

## 11.3 输出

```text
warning_id
round
risk_score
risk_level
triggered_rules
feature_values
warning_model_version
threshold_config_version
```

## 11.4 第一版功能

先实现可解释规则特征：

- 极化指标阈值；
- 滑动窗口趋势；
- 滑动方差；
- 滞后一阶自相关（AC1）。

这些可借鉴复杂系统临界转变早期预警方法，但需要在本项目自己的仿真转变场景中验证，不能预设社会意见系统必然满足临界减速特征。

## 11.5 建议文件

```text
warning/
├── feature_extractor.py
├── rolling_statistics.py
├── rule_based_warning.py
├── warning_schema.py
└── warning_evaluator.py
```

## 11.6 独立验收

- [ ] 输入指标历史能输出预警结果。
- [ ] 数据窗口不足时有明确的 `insufficient_history` 状态。
- [ ] 预警只能读取当前和历史数据。
- [ ] 规则阈值全部来自配置。
- [ ] 在人工构造的上升、稳定和波动序列上测试。
- [ ] 在独立仿真种子上评估误报、漏报和提前量。

---

# 12. M10：多策略治理与执行

## 12.1 职责

在外部控制层实现治理策略的触发、决策、计划和执行。治理策略不属于普通 Agent 的社媒行动。

## 12.2 统一接口

```python
class GovernanceStrategy:
    def trigger(self, observation, warning_event, config) -> bool:
        ...

    def plan(self, observation, warning_event, rng):
        ...

    def apply(self, environment, intervention_plan):
        ...
```

## 12.3 策略插件候选

策略可根据研究方案逐项加入，不要求第一版全部实现。

| 策略插件 | 作用点 | 可配置参数 |
|---|---|---|
| `no_op` | 不执行治理，作为对照 | 无 |
| `exposure_diversification` | 信息流内容组成与曝光比例 | 比例、Top-K、目标范围、持续轮次 |
| `bridge_contact` | 跨群体接触/桥接互动 | 目标群体、接触频率、持续轮次 |
| `prebunking` | 预先提供识别误导信息的内容 | 目标内容、展示剂量、覆盖对象 |
| `contextual_correction` | 对特定事实主张提供核验信息 | 主张 ID、证据来源、展示方式 |
| `deliberation_prompt` | 在讨论流程中提供审议提示 | 提示模板、展示时机、对象范围 |

这张表是插件候选清单，不表示所有方法对所有议题都已被验证有效。策略效果与副作用必须通过对照实验评估。

## 12.4 统一输出 `InterventionPlan`

```text
intervention_id
decision_id
strategy_id
strategy_version
target_scope
target_agent_ids
target_group_ids
target_content_ids
intervention_surface
parameters
dose
start_round
duration_rounds
execution_constraints
```

## 12.5 决策时序

每次治理决策都应以决策时刻可获得的状态为输入：

\[
O_t \rightarrow A_t \rightarrow O_{t+1}
\]

- \(O_t\)：治理决策前观测；
- \(A_t\)：策略动作；
- \(O_{t+1}\)：动作实际生效后得到的下一状态。

动作在其指定的 `start_round` 生效；不能回写已经完成的状态。

## 12.6 反馈指标

反馈至少保留分项：

- 极化指标变化；
- 各意见维度变化；
- 意见多样性变化；
- 跨群曝光变化；
- 参与度变化；
- 反弹代理指标变化；
- 执行成本和覆盖率。

第一版不急着把所有指标合成为单一奖励分数。

## 12.7 独立验收

- [ ] 至少实现 `no_op` 和两种可执行治理策略。
- [ ] 每种策略有独立配置和版本。
- [ ] 策略能输出计划并记录真实执行结果。
- [ ] 执行作用点明确（Feed、曝光、网络或内容）。
- [ ] 治理动作不会进入 Persona 或普通 Agent action space。
- [ ] 能记录动作开始轮次和持续轮数。
- [ ] 能计算治理结果所需的反馈分项。

---

# 13. M11：实验调度与实验组管理

## 13.1 职责

统一管理实验启动、初始状态复制、对照组和多种治理组、重复实验、轮次推进和实验结束。

## 13.2 输入

- `ExperimentConfig`；
- 初始社会状态 \(S_0\)；
- 各治理组策略配置；
- 随机种子组合；
- 仿真轮数。

## 13.3 输出

- 各组 `run_id`；
- 各组初始状态副本；
- 每轮运行结果；
- 组间比较结果；
- 实验结束状态。

## 13.4 实验组建议

| 组别 | 运行方式 |
|---|---|
| Control | 不治理，平台自然运行 |
| Treatment A | 执行治理策略 A |
| Treatment B | 执行治理策略 B |
| Treatment C | 执行治理策略 C |
| Treatment AB | 可选，后续检验组合策略交互效应 |

## 13.5 公平比较要求

- 所有组从同一个 \(S_0\) 快照复制；
- Agent 集合、网络、初始意见和初始内容一致；
- 每组运行状态相互隔离；
- 每个实验重复都使用有记录的种子；
- 可为各随机过程分配独立随机数流；
- 对 LLM 模型、提示词和生成参数单独记录；
- 对照组应保留 `NO_OP` 决策记录，方便与治理组统一构建轨迹。

## 13.6 建议文件

```text
experiments/
├── experiment_runner.py
├── arm_factory.py
├── state_forker.py
├── seed_manager.py
├── scheduler.py
└── arm_comparator.py
```

## 13.7 独立验收

- [ ] 一个 \(S_0\) 可以创建多个独立实验组。
- [ ] 所有组初始状态哈希一致。
- [ ] 任一组修改状态不影响其他组。
- [ ] 对照组始终不执行治理。
- [ ] 可指定多个随机种子批量重复。
- [ ] 实验中断后能识别已完成轮次和运行状态。
- [ ] 能汇总不同实验组的极化曲线和治理反馈。

---

# 14. M12：状态、事件和结果记录

## 14.1 职责

为所有模块提供统一持久化方式，使实验能被检查、比较和重建。

## 14.2 存储分层

| 数据类型 | 建议存储 |
|---|---|
| 静态输入和配置 | YAML / JSON |
| Persona 原始库 | 沿用上游 JSONL，只读 |
| 运行时记忆和行动日志 | SQLite 或上游 Runtime 存储 |
| 实验事件与运行状态 | SQLite（运行期） |
| 大规模轨迹和分析结果 | Parquet |
| 便于查看的摘要 | CSV / JSON |

## 14.3 建议输出数据集

| 文件/表 | 内容 |
|---|---|
| `experiment_manifest` | 实验配置、代码版本、种子和模型版本 |
| `agent_static_ref` | Agent ID 与 Persona 哈希/来源引用 |
| `agent_state` | 每轮 Agent 动态状态 |
| `network_edges` | 关注关系和网络变化 |
| `platform_posts` | 帖子、评论、转发、引用 |
| `platform_actions` | Agent 平台动作 |
| `exposure_log` | 实际曝光 |
| `opinion_trajectory` | 意见向量及变化 |
| `social_state` | 每轮社会状态摘要 |
| `polarization_metrics` | \(P_0\) 到 \(P_T\) |
| `warning_log` | 预警结果 |
| `governance_decisions` | 治理决策 |
| `intervention_log` | 治理执行记录 |
| `feedback` | 治理反馈 |
| `governance_transitions` | 治理训练样本 |

## 14.4 必须保存的复现信息

- 实验配置快照；
- Persona Library 版本和哈希；
- 议题及意见维度 Schema 版本；
- 网络/意见/Feed/治理随机种子；
- 数学模型及参数版本；
- 指标公式版本；
- 预警阈值/模型版本；
- LLM 模型、提示词 ID/哈希和生成参数；
- Git commit；
- Python 和依赖版本；
- 运行开始/结束时间及失败信息。

## 14.5 独立验收

- [ ] 每个事件有唯一 ID。
- [ ] 每轮状态有 `state_id`。
- [ ] 各表通过 ID 和实验/轮次字段能关联。
- [ ] 能按某一 run 重建状态时间线。
- [ ] 历史状态采用追加式记录，不无痕覆盖。
- [ ] 导出 CSV/Parquet 后仍保留 Schema 版本和必要溯源字段。

---

# 15. M13：治理型 Agent 训练数据导出

## 15.1 职责

把仿真结果转换为治理策略学习所需的数据集。该模块只负责构建训练样本，不负责训练算法本身。

## 15.2 核心结构

\[
D_t=(O_t,A_t,O_{t+1},F_t)
\]

其中：

- \(O_t\)：治理决策前观测；
- \(A_t\)：治理策略及参数；
- \(O_{t+1}\)：动作生效后的下一状态；
- \(F_t\)：在指定反馈窗口内测得的效果；
- \(R_t\)：可选奖励，只有明确训练需求后再计算。

## 15.3 Observation 字段

```text
observation_id
state_id
round
issue_context_version
population_summary
network_summary
exposure_summary
opinion_summary
polarization_metrics
warning_features
warning_score
warning_level
previous_interventions
available_strategy_ids
action_mask
```

建议先提供必要的结构化汇总和状态快照引用，不默认把所有 Persona 背景、用户名、完整记忆交给治理 Agent。

## 15.4 Action 字段

```text
action_id
strategy_id
strategy_version
target_scope
target_agent_ids
target_group_ids
target_content_ids
parameters
start_round
duration_rounds
action_source
execution_status
```

`action_source` 用来标识动作来自规则策略、专家、人类标注或策略 Agent。

## 15.5 Next Observation 字段

```text
next_observation_id
next_state_id
next_round
next_polarization_metrics
next_network_summary
next_exposure_summary
next_opinion_summary
next_warning_features
```

必须是动作实际生效后的状态。

## 15.6 Feedback 字段

```text
feedback_id
feedback_window_start
feedback_window_end
polarization_delta
dimension_polarization_delta
opinion_diversity_delta
between_group_gap_delta
cross_group_exposure_delta
participation_delta
backlash_proxy_delta
execution_cost
feedback_valid
```

反馈窗口可能晚于动作执行轮次，因此需要等窗口满足后再标记 `feedback_valid=true`。

## 15.7 训练样本来源

| 来源 | 可获得信息 | 局限 |
|---|---|---|
| 无治理自然演化 | 状态和自然演化轨迹 | 不产生治理动作标签 |
| 规则治理策略 | 状态、动作、后续状态和反馈 | 学到规则策略自身的决策偏好 |
| 专家/人工标注 | 决策偏好或动作排序 | 需要标注规范与一致性检查 |
| 候选策略批量仿真 | 不同动作的后果比较 | 需要充分的状态/动作覆盖 |

只有实际执行过的动作及其后果才能形成完整的治理转移记录。不要把“系统没有采取动作”误标成某种治理策略成功。

## 15.8 独立验收

- [ ] 能从状态记录和治理日志构造转移样本。
- [ ] 每个样本能关联 `observation`、`action`、`next_observation`。
- [ ] 反馈窗口和动作生效时间正确。
- [ ] 缺失反馈使用 null/invalid 标识，不伪造为 0。
- [ ] 可导出 JSONL 和 Parquet。
- [ ] 能按策略、实验组、议题和随机种子筛选。
- [ ] 训练集包含规则版本、数据版本和来源信息。

---

# 16. 统一仿真轮次：最终模块如何连接

为了避免每个模块各自理解一套时间顺序，统一采用以下轮次定义。

## 16.1 初始化阶段

```text
M01 加载实验配置
  ↓
M02 加载 Persona / 初始化 Runtime
  ↓
M04 生成初始关注网络
  ↓
M03 生成初始意见与 Agent 状态
  ↓
形成 S0
  ↓
M08 计算 P0
  ↓
M12 保存初始状态、网络、意见和 P0
  ↓
M11 创建 Control 与各 Treatment 的独立副本
```

## 16.2 每轮执行阶段

在第 \(t\) 轮开始时，系统已经持有当前状态 \(S_t\)。

```text
读取当前状态 S_t
  ↓
M08 计算/读取当前极化指标 P_t
  ↓
M09 根据 P_0...P_t 计算预警 W_t
  ↓
M10 治理控制器根据 O_t / W_t 决定 A_t
  ↓
M06 根据当前平台状态和 A_t 生成本轮 Feed 与曝光
  ↓
M02 Agent Runtime 根据实际 Feed 产生行动
  ↓
M05 执行发帖/回复/转发/点赞/关注等平台动作
  ↓
M07 根据曝光、互动和议题上下文更新意见
  ↓
形成下一状态 S_(t+1)
  ↓
M08 计算 P_(t+1)
  ↓
M12 保存状态、指标、预警、决策和行动
  ↓
M13 在反馈窗口满足后构造转移样本
  ↓
进入下一轮
```

说明：

- \(A_t\) 是依据 \(S_t\) 做出的决策，按计划在第 \(t\) 轮的 Feed/曝光或其他指定作用点生效。
- 若某策略是延迟执行，则 `start_round` 必须明确；不能把动作决策时刻和动作执行时刻混为一谈。
- 如果治理模块没有触发策略，记录 `NO_OP`。
- 对照组也运行同样的 Feed、社媒互动、意见演化、指标和预警模块，只是治理动作固定为 `NO_OP`。
- \(P_{t+1}\) 是状态更新后的测量；它可以成为下一轮决策观测的一部分。

---

# 17. 模块衔接测试计划

不需要等完整平台开发完才做集成测试。按下面的顺序逐项验收。

| 测试编号 | 对接模块 | 测试输入 | 通过标准 |
|---|---|---|---|
| IT-01 | M01 → M02 | Persona 路径、实验配置 | Persona ID 正确加载，版本和哈希登记 |
| IT-02 | M02 → M03 | AgentRef、意见初始化配置 | 每个 Agent 得到独立初始状态，Persona 不变 |
| IT-03 | M03 → M04 | Agent ID、网络配置 | 网络节点集合与 Agent ID 一致 |
| IT-04 | M04 → M06 | 关注图、测试帖子 | Feed 候选符合网络规则 |
| IT-05 | M06 → M02 | Agent Feed | Agent context 中只包含本轮实际送达内容 |
| IT-06 | M02 → M05 | AgentAction | 动作经过校验并转成平台事件 |
| IT-07 | M05/M06 → M07 | 交互和曝光事件 | 意见更新引用有效的曝光/互动 ID |
| IT-08 | M03/M07 → M08 | 初始/逐轮意见状态 | 能正确生成 \(P_0\) 至 \(P_T\) |
| IT-09 | M08 → M09 | 指标时间序列 | 预警特征只使用当前与历史值 |
| IT-10 | M09 → M10 | WarningEvent | 按配置触发治理策略或 NO_OP |
| IT-11 | M10 → M06/M04 | InterventionPlan | 干预作用点、参数和生效轮次正确 |
| IT-12 | M11 → 全流程 | \(S_0\)、实验组配置 | 各组独立运行，初始状态哈希一致 |
| IT-13 | 全流程 → M12 | 所有事件和快照 | 能按 run/arm/round 关联和重建 |
| IT-14 | M12 → M13 | 状态、动作和反馈记录 | 可生成完整合法的转移样本 |

## 17.1 三类测试要分开

1. **单元测试（unit）**：验证模块内部计算是否正确，例如网络生成、指标公式、预警窗口。
2. **集成测试（integration）**：验证相邻模块数据能否衔接，例如 Feed 到 Agent、曝光到意见更新。
3. **端到端测试（end-to-end）**：验证一套小规模实验是否能从输入运行到训练数据导出。

## 17.2 最小端到端测试

先用 Mock 组件运行一个小型测试，不作为正式实验结果：

- 少量 Agent；
- 一个测试议题；
- 一个固定意见维度 Schema（仅用于工程测试）；
- 一个小网络；
- 几条测试帖子；
- 3–5 轮仿真；
- 一个对照组；
- 两个 Mock 治理组；
- 数学意见更新；
- 极化指标和预警规则；
- JSONL/Parquet 导出。

测试目标不是证明研究假设，而是验证数据流、状态顺序、ID 关联、实验分组和训练转移记录没有错误。

---

# 18. 推荐开发里程碑

| 里程碑 | 包含模块 | 阶段交付 | 是否需要真实 LLM |
|---|---|---|---|
| P0 工程底座 | M00、M01、M12 基础 | Schema、配置加载、日志与存储骨架 | 否 |
| P1 初始社会系统 | M02、M03、M04 | Agent 群体、初始意见、社会网络和 S0 | 否，可 Mock |
| P2 社媒环境 | M05、M06 | 帖子、行动、Feed、曝光记录 | 否，可 Mock |
| P3 意见演化 | M07 数学后端 | 多轮数学意见更新 | 否 |
| P4 极化测量 | M08 | P0 和逐轮指标 | 否 |
| P5 风险预警 | M09 | 风险特征和预警事件 | 否 |
| P6 治理策略 | M10 | 多策略插件和执行记录 | 否，可规则策略 |
| P7 实验调度 | M11 | 对照与治理组的批量公平比较 | 否 |
| P8 训练数据闭环 | M12 完善、M13 | 治理转移训练集 | 否 |
| P9 LLM 接入 | M02/M07 扩展 | 真实 Agent 交互、意见抽取与记录 | 是 |

---

# 19. 第一批开发任务清单

以下任务可以直接拆成 Issue/Ticket，建议按顺序完成。

## Sprint 1：公共结构与输入底座

- [x] 建立 `partner/opinion_governance/` 项目目录。
- [x] 建立 `pyproject.toml`、README、`.gitignore`。
- [x] 实现 M00 核心 Pydantic Schema。
- [x] 实现 M01 YAML/JSON 加载器。
- [x] 实现输入版本和哈希 manifest。
- [x] 为每个核心 Schema 编写合法/非法样例测试。

**Sprint 1 完成标志**：程序能加载一套实验配置，并通过统一 Schema 返回结构化对象；不启动仿真也能完成测试。

## Sprint 2：Agent、初始意见与网络

- [x] 实现 M02 Persona Adapter。
- [x] 实现 Mock Agent Adapter。
- [x] 实现 M03 初始意见生成器。
- [x] 实现 M03 初始状态快照。
- [x] 实现 M04 网络生成器。
- [x] 实现 Network Snapshot 和基础统计。
- [x] 验证 Persona 哈希在初始化后不变。

**Sprint 2 完成标志**：能生成有 Agent、初始意见和网络的 \(S_0\)，并可保存/加载。

## Sprint 3：平台和 Feed

- [x] 实现 M05 内容数据结构。
- [x] 实现 M05 基础社媒动作执行器。
- [x] 实现 M05 平台事件日志。
- [x] 实现 M06 关注流候选生成。
- [x] 实现 M06 时间排序。
- [x] 实现 M06 曝光记录。
- [x] 验证曝光与 Feed 内容逐条对应。

**Sprint 3 完成标志**：Mock Agent 能看到帖子并发出社交动作，平台能执行并记录事件。

## Sprint 4：意见演化和极化测量

- [x] 实现 M07 数学引擎统一接口。
- [x] 实现至少一个数学更新模型。
- [x] 实现意见向量范围校验。
- [x] 实现 M08 指标注册表。
- [x] 实现 \(P_0\) 和逐轮 \(P_t\) 输出。
- [x] 实现指标公式版本记录。

**Sprint 4 完成标志**：可运行多轮意见演化，并生成可解释的极化时间序列。

## Sprint 5：预警和治理

- [x] 实现 M09 滑动趋势特征。
- [x] 实现 M09 滑动方差和 AC1。
- [x] 实现预警规则与阈值配置。
- [x] 实现 M10 `no_op`。
- [x] 实现至少两种治理策略插件。
- [x] 实现治理计划和执行结果日志。
- [x] 验证动作生效轮次。

**Sprint 5 完成标志**：治理策略可根据观测执行，并影响后续 Feed/曝光或其他明确环境变量。

## Sprint 6：实验对照与训练数据

- [x] 实现 M11 状态复制与实验组工厂。
- [x] 实现对照组与多策略组运行。
- [x] 实现多随机种子重复。
- [x] 完善 M12 全链路状态记录。
- [x] 实现 M13 Transition Builder。
- [x] 导出治理训练 JSONL/Parquet。
- [x] 执行最小端到端测试。

**Sprint 6 完成标志**：一套小型仿真实验能从输入运行到完整的治理转移数据集。

---

# 20. 论文和已有系统依据

本节是模块设计的参考依据。引用论文支持的是相应理论或方法，不代表本项目的具体参数、策略效果或 LLM 行为已经得到验证。

## 20.1 网络和社媒仿真

1. McPherson, M., Smith-Lovin, L., & Cook, J. M. (2001). *Birds of a Feather: Homophily in Social Networks*. Annual Review of Sociology, 27, 415–444. DOI: https://doi.org/10.1146/annurev.soc.27.1.415
2. Watts, D. J., & Strogatz, S. H. (1998). *Collective dynamics of ‘small-world’ networks*. Nature, 393, 440–442. DOI: https://doi.org/10.1038/30918
3. Barabási, A.-L., & Albert, R. (1999). *Emergence of Scaling in Random Networks*. Science, 286(5439), 509–512. DOI: https://doi.org/10.1126/science.286.5439.509
4. Conover, M. D., et al. (2011). *Political Polarization on Twitter*. ICWSM 2011. DOI: https://doi.org/10.1609/icwsm.v5i1.14126
5. Yang, Z., et al. (2024). *OASIS: Open Agents Social Interaction Simulations on One Million Agents*. NeurIPS 2024. https://arxiv.org/abs/2411.11581

## 20.2 意见动力学

6. DeGroot, M. H. (1974). *Reaching a Consensus*. JASA, 69(345), 118–121. DOI: https://doi.org/10.2307/2285509
7. Friedkin, N. E., & Johnsen, E. C. (1990). *Social influence and opinions*. The Journal of Mathematical Sociology, 15(3–4), 193–206. DOI: https://doi.org/10.1080/0022250X.1990.9990069
8. Hegselmann, R., & Krause, U. (2002). *Opinion dynamics and bounded confidence models, analysis and simulation*. JASSS, 5(3). https://www.jasss.org/5/3/2.html

## 20.3 极化测量与预警

9. Esteban, J.-M., & Ray, D. (1994). *On the Measurement of Polarization*. Econometrica, 62(4), 819–851. DOI: https://doi.org/10.2307/2951734
10. Bramson, A., et al. (2016). *Disambiguation of social polarization concepts and measures*. Journal of Mathematical Sociology, 40(2), 80–111. DOI: https://doi.org/10.1080/0022250X.2016.1147443
11. Scheffer, M., et al. (2009). *Early-warning signals for critical transitions*. Nature, 461, 53–59. DOI: https://doi.org/10.1038/nature08227
12. Dakos, V., et al. (2012). *Methods for Detecting Early Warnings of Critical Transitions in Time Series Illustrated Using Simulated Ecological Data*. PLOS ONE, 7(7), e41010. DOI: https://doi.org/10.1371/journal.pone.0041010

## 20.4 治理策略

13. Pettigrew, T. F., & Tropp, L. R. (2006). *A meta-analytic test of intergroup contact theory*. Journal of Personality and Social Psychology, 90(5), 751–783. DOI: https://doi.org/10.1037/0022-3514.90.5.751
14. Bail, C. A., et al. (2018). *Exposure to opposing views on social media can increase political polarization*. PNAS, 115(37), 9216–9221. DOI: https://doi.org/10.1073/pnas.1804840115
15. van der Linden, S., et al. (2017). *Inoculating the Public against Misinformation about Climate Change*. Global Challenges. DOI: https://doi.org/10.1002/gch2.201600008

## 20.5 Agent-Based Model 描述与复现

16. Grimm, V., et al. (2006). *A standard protocol for describing individual-based and agent-based models*. Ecological Modelling, 198(1–2), 115–126. DOI: https://doi.org/10.1016/j.ecolmodel.2006.04.023
17. Grimm, V., et al. (2010). *The ODD protocol: A review and first update*. Ecological Modelling, 221(23), 2760–2768. DOI: https://doi.org/10.1016/j.ecolmodel.2010.08.019

---

# 21. 最终开发验收清单

项目第一版只有在以下各项全部通过后，才算形成最小可用仿真闭环：

- [ ] 能加载 Persona Library，但不修改其内容。
- [ ] 能读取议题和意见维度 Schema。
- [ ] 能独立生成初始意见与社会网络。
- [ ] 能生成初始状态 \(S_0\) 并计算 \(P_0\)。
- [ ] 能模拟帖子、评论、回复、转发等基本平台行为。
- [ ] 能生成 Feed 并记录实际曝光。
- [ ] 能根据曝光与交互运行意见更新。
- [ ] 能生成每轮状态 \(S_t\) 和极化指标 \(P_t\)。
- [ ] 能根据指标时间序列生成风险预警。
- [ ] 能运行对照组和至少两种治理策略组。
- [ ] 各组从相同 \(S_0\) 独立运行。
- [ ] 能记录治理决策、执行结果和后续反馈。
- [ ] 能导出完整的 `Observation-Action-NextObservation-Feedback` 样本。
- [ ] 能通过最小端到端测试。
- [ ] 保存了代码、配置、种子、模型与数据版本，能够复现一次实验。

**最终原则：每个模块先独立验收，再做相邻模块衔接测试，最后做端到端验证。不要把“模块已写完”当成“整个仿真流程已验证”。**
