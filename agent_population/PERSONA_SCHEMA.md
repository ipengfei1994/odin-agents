# PERSONA_SCHEMA.md — ODIN 统一 Persona 数据结构定义

> **阶段**：Phase 2（Schema 设计）　|　**日期**：2026-11-15　|　**状态**：待阶段检查确认
> **唯一事实输入**：`DATASET_AUDIT.md`（Phase 1）。本文件不含实现代码，不下载数据，不修改既有文件。
> **版本**：`odin.persona.v1`（设计稿，Phase 3 实现时冻结）

---

## 0. 结论先行

**核心判断：初步建议的 30 个字段中，现有数据能直接支撑的只有 11 个。其余一律留空并标注来源状态，不虚构填充。**

| 来源状态 | 字段数（初步建议 30 个） | 处理方式 |
|---|---:|---|
| `observed`（数据直接提供） | 11 | 原值落库，保留 `source_field` |
| `derived`（明确算法计算） | 3 | 附 `derivation_rule`，可重算 |
| `generated`（LLM 补充） | 0（初始 Library 不启用） | 仅开放给 Phase 3 可选步骤，须全量标注 |
| `assumed`（人为假设） | 0（初始 Library 不启用） | 仅开放给显式登记的决策 |
| `unavailable`（无依据，值为 `null`） | 16 | **留空，不填** |

**三条设计主线**

1. **字段级强制溯源**：每个非 `null` 字段必须在 `field_provenance` 有条目；无条目即校验失败。从机制上杜绝「LLM 生成内容伪装成数据集事实」。
2. **三层分离存储**：不可变 `PersonaRecord`（JSONL）／可替换 `RuntimeConfig`（提示词模板 + 模型适配器）／可变 `AgentState`（记忆、状态、行动日志，SQLite）。这是「基础属性不被每轮修改」「记忆与人格分开」「可换模型」的落地方式。
3. **边界内置**：Schema 显式禁止意见值、连边、曝光位、治理动作等字段；源数据中出现的政治立场等只作背景文本，不进入任何可计算的行为输入。

---

## 1. 设计约束（来自 Phase 1 事实）

### 1.1 可用源及其真实字段

| 源 | 采用层级 | 真实字段 | 许可 |
|---|---|---|---|
| SPB-2508 | A 主源 | `name`, `username`, `age`, `traits`(list 3–6), `background`, `chatting_style`, `model`, `id` | CC BY 4.0 |
| PsyAgent (HF Release 1.0) | B 次源（**独立成组**） | `id`, `profile_id`, `seed`, `generator_model`, `openness`/`conscientiousness`/`extraversion`/`agreeableness`/`neuroticism`, `outputs`(13×`{name,content}`), `source_file` | CC BY 4.0 |
| PersonaHub `persona.jsonl` | D 可选（**默认不纳入**） | 单句自由文本，无结构化字段 | CC BY-NC-SA-4.0 |
| OASIS `user_data_36.json` | C 仅参考字段 | `realname`, `username`, `bio`, `persona`, `age`, `gender`, `mbti`, `country`, `profession`, `interested_topics` | 数据许可未声明 |

### 1.2 由此产生的硬约束

| 编号 | 约束 | 依据 |
|---|---|---|
| C-01 | **一条 Persona 只能有一个主源**，禁止跨库按行拼接 | Phase 1 §0 / 用户原则 |
| C-02 | `occupation` 在 SPB 中**不是独立字段**，只散见于 `background` 文本 → 不得标 `observed` | SPB 字段表 |
| C-03 | PsyAgent 的 Big Five 是**生成条件锚点**，不是心理测量结果，不得解释为真实人格分数或推断行为因果 | PsyAgent 数据卡 Limitations |
| C-04 | `cognitive_style` / `emotional_tendency` / `decision_style` / `values` / `beliefs` / `preferences` 在 7 个源中**均无对应字段** | 逐库审查 |
| C-05 | 记忆与交互历史在任何源中都不存在 → 初始 Library 必须为空 | 逐库审查 |
| C-06 | `chatting_style` 是唯一可直接利用的表达风格字段（SPB） | SPB 字段表 |
| C-07 | PersonaHub 单句 persona 会使大部分字段变 `generated` → 默认不纳入初始 Library | 数据源取舍 C3 |
| C-08 | 不得把政治立场 / 疫苗态度 / 宗教等背景文本抽成价值观标签或意见初值 | 项目边界口径 |

---

## 2. 三层存储模型

```
┌─────────────────────────────────────────────────────────────┐
│ Layer 1  PersonaRecord   【不可变 · JSONL · 交付物】          │
│   Identity / Personality / ValuesInterests / SocialProfile   │
│   + Provenance（含 field_provenance）                        │
│   ✗ 不含 memory、current_state、system_prompt、opinion        │
└───────────────────────────┬─────────────────────────────────┘
                            │ agent_id（确定性派生）
┌───────────────────────────▼─────────────────────────────────┐
│ Layer 2  RuntimeConfig   【可替换 · 每 Agent 独立渲染】       │
│   prompt_template_id / prompt_input_binding / model_adapter  │
│   model_id / decoding_params / action_log_sink               │
│   ✗ 不存渲染后的 system_prompt（避免所有 Agent 共享同一提示词）│
└───────────────────────────┬─────────────────────────────────┘
                            │ agent_id
┌───────────────────────────▼─────────────────────────────────┐
│ Layer 3  AgentState      【可变 · SQLite · 运行时】           │
│   episodic_memory / interaction_history / current_state      │
│   action_log（每次行动 + 完整上下文快照）                     │
│   ✗ 不回写 Layer 1                                           │
└─────────────────────────────────────────────────────────────┘
```

| 要求（用户 §6） | 落地层 |
|---|---|
| 人物基础属性不能每轮被随意修改 | Layer 1 不可变；`extra="forbid"`；运行时只读取 |
| 记忆与人格分开存储 | Layer 1 无记忆字段；Layer 3 独立 SQLite |
| LLM 负责情境判断与自然语言生成 | Layer 2 的 `model_adapter`，只产出 `AgentAction` |
| 运行时负责状态与记忆管理 | Layer 3 |
| 支持更换不同 LLM 模型 | Layer 2 `model_id` / `model_adapter` 可替换，不动 Layer 1 |
| 记录每次行动及其上下文 | Layer 3 `action_log`（含 context snapshot） |

---

## 3. 顶层结构 `PersonaRecord`

```python
# 设计稿类型定义（非实现代码；Phase 3 落地为 Pydantic v2 模型）
from pydantic import BaseModel, ConfigDict
from typing import Literal

class PersonaRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")   # 禁止偷偷追加字段

    schema_version: Literal["odin.persona.v1"]
    agent_id: str                    # derived, 规则 id_v1
    identity: Identity
    personality: Personality
    values_interests: ValuesInterests
    social_profile: SocialProfile
    provenance: Provenance
    # 明确不设：memory / runtime / current_state / opinion / edges / exposure
```

`extra="forbid"` 是边界约束的技术保证：任何试图写入意见值、连边权重、治理动作的代码都会在数据校验层失败。

---

## 4. 四级来源 + 空值状态

### 4.1 `Origin` 枚举

| 值 | 含义 | 必填证据 | 允许用于 |
|---|---|---|---|
| `observed` | 值逐字或经**确定性类型转换**来自指定源记录 | `source_dataset` + `source_record_id` + `source_field` | 事实字段 |
| `derived` | 通过**明确、可重算的算法**从 `observed` 字段得出 | `derivation_rule`（规则 ID + 版本）+ 输入字段列表 | 派生字段 |
| `generated` | 由 LLM 补充生成 | `model_id` + `prompt_id` + `prompt_hash` + 输入字段 + 时间戳 | 仅自然语言补全字段 |
| `assumed` | 人为设定的假设 | `assumption_id` + 理由 + 决策记录引用 | 仅显式登记的假设 |
| `unavailable` | **空值状态**（不是来源等级）：字段无依据且未填充 | 值必须为 `null` | 所有无依据字段 |

> 为什么增加 `unavailable`：四级来源无法表达「什么都没有」的状态。若不显式定义，留空字段容易被静默按 `assumed` 处理，进而伪装成有依据。

### 4.2 `FieldOrigin` 结构

```python
class Origin(str, Enum):
    OBSERVED = "observed"; DERIVED = "derived"
    GENERATED = "generated"; ASSUMED = "assumed"
    UNAVAILABLE = "unavailable"

class FieldOrigin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: Origin
    source_dataset: str | None = None
    source_record_id: str | None = None
    source_field: str | None = None
    derivation_rule: str | None = None
    inputs: list[str] = []
    model_id: str | None = None
    prompt_id: str | None = None
    prompt_hash: str | None = None
    assumption_id: str | None = None
    note: str | None = None
```

**强制规则**

| 规则 | 内容 |
|---|---|
| FP-1 | `field_provenance` 的键为点分路径（如 `identity.name`、`personality.big_five.openness`），覆盖**每一个非 null 叶字段** |
| FP-2 | 值为 `null` 的字段，其条目 `origin` 必须为 `unavailable`；禁止 `unavailable` 对应非 null 值 |
| FP-3 | `observed` 必须同时给出 `source_dataset` / `source_record_id` / `source_field` |
| FP-4 | `derived` 必须给出 `derivation_rule` 与 `inputs`，且规则须在 §7 规则表中登记 |
| FP-5 | `generated` 必须给出全部四项证据；**禁止**用于 §8 的 `OBSERVED_ONLY_FIELDS` |
| FP-6 | 若某字段被多次加工（如先 observed 后 LLM 改写），`origin` 取**最低可信等级**（`generated`），全部步骤记入 `transformation_history` |

### 4.3 `Provenance` 结构

```python
class Provenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_dataset: str              # 例 "marcodsn/SPB-2508"
    source_version: str              # commit sha / release tag / 下载日快照标识
    source_record_id: str            # 源记录主键（SPB.id / PsyAgent.id）
    source_license: str              # 例 "CC BY 4.0"
    attribution: str                 # CC BY 系署名义务落地
    generation_method: str           # 源数据自身的生成方式（照抄数据卡，不改写）
    generator_model: str | None      # 例 "Qwen3-235B-A22B-Instruct-2507"
    transformation_history: list[TransformationStep]
    field_provenance: dict[str, FieldOrigin]
    confidence: Confidence
```

> `generation_method` 描述**源记录怎么来的**，不是本管道怎么加工的；后者属于 `transformation_history`。两者不可混淆。

`Confidence` 只记录**溯源可信度**，不表示「人物像不像真人」：

```python
class Confidence(BaseModel):
    source_verified: bool      # 是否已实测下载并核对表头/校验和（Phase 3 首件后为 true）
    field_coverage: float      # 非 unavailable 叶字段数 / 总叶字段数
    notes: str | None = None
```

---

## 5. 逐模块字段定义

**表头说明**：`初始状态` 指 Phase 5 交付的 100–200 条初始 Library（仅 A 主源 SPB-2508 + B 次源 PsyAgent 独立组）；`允许来源` 指后续扩展时允许出现的最高等级之外的合法等级。

### A. `Identity`

| 字段 | 类型 | 初始状态 | 允许来源 | 映射依据 / 说明 |
|---|---|---|---|---|
| `agent_id` | str | `derived` | derived | 规则 `id_v1`（见 §7） |
| `name` | str \| null | SPB `observed` / PsyAgent `unavailable` | observed | SPB `name`；PsyAgent **无姓名字段，不得生成** |
| `username` | str \| null | SPB `observed` / PsyAgent `unavailable` | observed | SPB `username`；与 ODIN「agent = 账号节点」口径契合 |
| `age` | int \| null | SPB `observed` / PsyAgent `unavailable` | observed | SPB `age`（18–90） |
| `age_group` | str \| null | `derived` | derived | 规则 `age_bucket_v1` |
| `occupation` | str \| null | **`unavailable`** | derived \| generated | SPB 无独立字段（C-02）；若 Phase 3 启用抽取，须标 `derived` 并登记 `occupation_extract_v1` + 人工抽检 |
| `education` | str \| null | **`unavailable`** | observed \| derived \| generated | SPB 无；PsyAgent `outputs[Educational Trajectory]` 可作 derived 候选（**不默认启用**） |
| `background` | str \| null | `observed`(SPB) / `derived`(PsyAgent) | observed \| derived | SPB `background` 原值；PsyAgent 由规则 `psyagent_background_join_v1` 从 4 个 output block 拼接 |
| `life_experience` | str \| null | SPB `unavailable` / PsyAgent `derived` | observed \| derived | PsyAgent `outputs[Life Experience]` 等；SPB 无独立字段 |
| `locale` | str \| null | **`unavailable`** | observed | 仅 OASIS 有 `country`，但 OASIS 不纳入数据源 |

### B. `Personality`

| 字段 | 类型 | 初始状态 | 允许来源 | 映射依据 / 说明 |
|---|---|---|---|---|
| `personality_traits` | list[str] | SPB `observed` / PsyAgent `unavailable` | observed | SPB `traits`（3–6 个形容词，非量表分数） |
| `big_five` | BigFive \| null | PsyAgent `observed` / SPB `unavailable` | observed | PsyAgent 五维整数 {0,20,40,60,80,100}；**必须附 `semantics: "generation_conditioning_anchor"`**（C-03） |
| `mbti` | str \| null | **`unavailable`** | observed | 仅 OASIS 有，OASIS 不纳入 |
| `cognitive_style` | str \| null | **`unavailable`** | generated | 7 源均无（C-04） |
| `emotional_tendency` | str \| null | **`unavailable`** | generated | 7 源均无（C-04） |
| `decision_style` | str \| null | **`unavailable`** | generated | 7 源均无（C-04） |

```python
class BigFive(BaseModel):
    model_config = ConfigDict(extra="forbid")
    openness: int; conscientiousness: int
    extraversion: int; agreeableness: int; neuroticism: int
    semantics: Literal["generation_conditioning_anchor"] = "generation_conditioning_anchor"
```

> `semantics` 是常量字段，防止下游把 Big Five 当心理测量结果使用。

**新增：`context_profiles`**（为不丢失 PsyAgent 原始 13 段文本而设）

| 字段 | 类型 | 初始状态 | 说明 |
|---|---|---|---|
| `context_profiles` | dict[str, str] \| null | PsyAgent `observed` / SPB `unavailable` | 键为 13 个 output block 原名，值为**原文逐字**；不得改写、不得摘要 |

### C. `ValuesInterests`

| 字段 | 类型 | 初始状态 | 允许来源 | 说明 |
|---|---|---|---|---|
| `values` | list[str] \| null | **`unavailable`** | derived \| generated | 7 源均无（C-04） |
| `interests` | list[str] \| null | **`unavailable`** | derived \| generated | SPB 无独立字段；`background` 中的兴趣**不默认抽取** |
| `beliefs` | list[str] \| null | **`unavailable`** | derived \| generated | 见 C-08 |
| `preferences` | list[str] \| null | **`unavailable`** | derived \| generated | 无依据 |

> **本模块是「不为填满字段而虚构」原则的主要体现：初始 Library 四个字段全为 `null`。**
> 即使 `background` 文本中出现政治立场、疫苗态度、宗教表述，也**不得**自动抽取为 `values` / `beliefs`；
> 该文本保留在 `identity.background` 中，标 `observed`，且带 `runtime_forbidden` 标记（§8）。

### D. `SocialProfile`

| 字段 | 类型 | 初始状态 | 允许来源 | 映射依据 / 说明 |
|---|---|---|---|---|
| `expression_style` | str \| null | SPB `observed` / PsyAgent `unavailable` | observed | **SPB `chatting_style` 原值**；字段最贴合、唯一可直接利用（C-06） |
| `communication_style` | str \| null | **`unavailable`** | derived \| generated | 7 源均无独立字段；可从 `expression_style` 分类派生但初始不启用 |
| `interaction_style` | str \| null | **`unavailable`** | derived \| generated | 同上 |
| `social_participation_tendency` | float \| null | **`unavailable`** | assumed | 无依据；且属行为倾向，**标记 `runtime_forbidden`**（§8），不得用于连边或激活概率 |

### E. `Memory` — **不属于 PersonaRecord**

| 初步字段 | 归属 | 理由 |
|---|---|---|
| `personal_experience` | Layer 3 `AgentState` | 源数据无；且属运行时累积 |
| `episodic_memory` | Layer 3 `AgentState` | 同上 |
| `interaction_history` | Layer 3 `AgentState` | 同上 |

PersonaRecord 只保留一个引用：`provenance.memory_namespace`（等价于 `agent_id`），**不存任何记忆内容**。这是「记忆与人格分开存储」的硬保证，也避免把源数据中的对话语料误当成人物经历。

### F. `Runtime` — **不属于 PersonaRecord**

| 初步字段 | 归属 | 理由 |
|---|---|---|
| `system_prompt` | Layer 2（只存 `prompt_template_id` + `prompt_input_binding`） | 不存渲染后提示词，保证每个 Agent 由自身 Persona 独立渲染，不共享同一提示词 |
| `model_config` | Layer 2 `RuntimeConfig` | 可替换模型，不污染人物档案 |
| `current_state` | Layer 3 `AgentState` | 可变状态，绝不写入不可变档案 |

### G. `Provenance` — 见 §4.3

| 初步字段 | 状态 |
|---|---|
| `source_dataset` / `source_record_id` / `generation_method` / `transformation_history` | 保留，扩展为 §4.3 完整结构 |
| `confidence` | 保留，重定义为「溯源可信度」，不表示拟人化程度 |

---

## 6. 源 → Schema 映射表（Phase 3 实现依据）

| Schema 路径 | SPB-2508（A 主源） | PsyAgent HF（B 次源，独立组） | PersonaHub（D 可选） |
|---|---|---|---|
| `agent_id` | derived `id_v1` ← `id` | derived `id_v1` ← `id` | derived `id_v1` ← 行号 + 文件 hash |
| `identity.name` | observed ← `name` | `unavailable` | `unavailable` |
| `identity.username` | observed ← `username` | `unavailable` | `unavailable` |
| `identity.age` | observed ← `age` | `unavailable` | `unavailable` |
| `identity.age_group` | derived `age_bucket_v1` ← `age` | `unavailable` | `unavailable` |
| `identity.occupation` | `unavailable` | `unavailable` | `unavailable` |
| `identity.education` | `unavailable` | `unavailable`（可 derived 候选） | `unavailable` |
| `identity.background` | observed ← `background` | derived `psyagent_background_join_v1` ← 4 个 outputs | `unavailable` |
| `identity.life_experience` | `unavailable` | derived ← `outputs[Life Experience]` | `unavailable` |
| `personality.personality_traits` | observed ← `traits` | `unavailable` | `unavailable` |
| `personality.big_five` | `unavailable` | observed ← 5 个数值字段 | `unavailable` |
| `personality.context_profiles` | `unavailable` | observed ← 13 个 outputs 原文 | `unavailable` |
| `social_profile.expression_style` | observed ← `chatting_style` | `unavailable` | `unavailable` |
| `provenance.generator_model` | observed ← `model` | observed ← `generator_model` | 见源免责声明 |
| 其余字段 | `unavailable` | `unavailable` | `unavailable` |

**PsyAgent 拼接规则** `psyagent_background_join_v1`（derived）：按固定顺序连接 `Educational Trajectory` → `Life Experience` → `Socioeconomic Context` → `Cultural Capital`，以 `\n\n` 分隔；空块保留为空字符串，不补写。完整 13 段另存 `context_profiles`（observed）。

**单源约束**：同一条 `PersonaRecord` 的 `provenance.source_dataset` 只有一个值；B 组与 A 组是**不同的 Agent 集合**，不做字段合并。

---

## 7. 派生规则表（须登记后才可执行）

| 规则 ID | 输入 | 输出 | 定义 |
|---|---|---|---|
| `id_v1` | `source_dataset`, `source_version`, `source_record_id` | `agent_id` | `"odin-" + sha256(f"{dataset}::{version}::{record_id}")[:16]`，确定性可重建 |
| `age_bucket_v1` | `identity.age` | `identity.age_group` | `18–24 / 25–34 / 35–44 / 45–54 / 55–64 / 65+`；`<18` 或 `>120` → `null` 并记 `note` |
| `psyagent_background_join_v1` | `outputs[4 块]` | `identity.background` | 见 §6 |
| `occupation_extract_v1` | `identity.background` | `identity.occupation` | **初始不启用**；启用时须为确定性词典/规则抽取 + 人工抽检，不得用 LLM 静默生成 |

> 所有阈值类参数（如 Phase 3 去重相似度阈值、Phase 5 差异性阈值）一律标注「**建议，需在规格中锁定**」，本设计稿不设验收线。

---

## 8. 禁止生成字段与运行时禁用字段

### 8.1 `OBSERVED_ONLY_FIELDS`（禁止 `generated` / `assumed`）

```
agent_id, identity.name, identity.username, identity.age,
personality.personality_traits, personality.big_five,
personality.context_profiles, social_profile.expression_style,
provenance.source_dataset, provenance.source_version,
provenance.source_record_id, provenance.source_license,
provenance.generation_method, provenance.generator_model
```

理由：这些是身份与事实字段。源数据没有就留 `null`；用 LLM 补一个姓名或年龄，等于把生成内容伪装成数据集事实。

### 8.2 `RUNTIME_FORBIDDEN_FIELDS`（不得作为行为输入）

```
identity.background 中出现的政治立场/疫苗态度/宗教等表述
values_interests.*            （本版全为 null）
social_profile.social_participation_tendency
```

含义：这些字段**允许作为静态背景文本存在**（用于渲染提示词、体现人物差异），但 Layer 3 Runtime **不得**读取它们来推导意见初值、连边权重、激活概率、曝光位或治理动作。对应项目长期口径「Persona 不生成意见、不决定连边；治理作用点是曝光位」。

### 8.3 Schema 层禁止出现的字段（由 `extra="forbid"` + V7 校验保证）

```
opinion / opinion_vector / stance / edge / adjacency / follow_graph /
exposure / impression / governance_action / intervention / polarization
```

任何携带这些字段的记录在 Validation 阶段直接拒绝。

---

## 9. 校验规则（Phase 3 Step 5 / Phase 5 复用）

| 编号 | 规则 | 失败处理 |
|---|---|---|
| V1 | **溯源完备**：每个非 null 叶字段在 `field_provenance` 有条目；每个 null 字段条目的 `origin` 为 `unavailable` | 拒绝导出 |
| V2 | **禁止字段等级**：§8.1 字段不得为 `generated` / `assumed` | 拒绝导出 |
| V3 | **证据齐备**：`observed` / `derived` / `generated` 各自必填证据完整（FP-3/4/5） | 拒绝导出 |
| V4 | **单源约束**：`provenance.source_dataset` 唯一；`source_record_id` 在源文件中存在 | 拒绝导出 |
| V5 | **内部一致性**：`age_group` 与 `age` 相符；Big Five 五值 ∈ {0,20,40,60,80,100}；`context_profiles` 恰为 13 键；`expression_style` 非空 | 拒绝导出 |
| V6 | **许可合规**：`source_license` + `attribution` 非空；CC BY 系已标注修改 | 拒绝导出 |
| V7 | **边界**：无 §8.3 字段；`extra="forbid"` 通过 | 拒绝导出 |
| V8 | **人物差异性**：Library 内 `background` + `expression_style` 两两相似度低于阈值 | 阈值**建议，需在规格中锁定**；超限剔除或告警 |
| V9 | **可重建性**：对同一输入重跑 `id_v1` 与所有 `derived` 规则，结果逐字节一致 | 拒绝导出 |

> V1–V7、V9 是硬门禁；V8 是质量门禁，阈值需锁定后才生效。

---

## 10. JSONL 记录示例

> **声明**：以下为 **Schema 结构示意**。示例 A 的字段值取自 SPB-2508 官方 Dataset Viewer 公开预览行，
> 示例 B 的值为占位符，不代表任何已读取的 Parquet 记录；两例中的 `"source_verified": false` 是结构示意值。
> **2026-11-15 更新**：完整 `data.jsonl`（5,000 行）已通过 `hf-mirror.com` 实测下载并核对 SHA-256，
> 正式 Library `data/library/personas.real.jsonl` 的 150 条记录已标注 `source_verified=true`。
> 需要真实记录时以该文件为准，不要把本节示例当作数据源。

**示例 A：SPB-2508 型（主源）**

```json
{
  "schema_version": "odin.persona.v1",
  "agent_id": "odin-<id_v1 派生，16 hex>",
  "identity": {
    "name": "<SPB.name>",
    "username": "<SPB.username>",
    "age": 70,
    "age_group": "65+",
    "occupation": null,
    "education": null,
    "background": "<SPB.background 原文>",
    "life_experience": null,
    "locale": null
  },
  "personality": {
    "personality_traits": ["curious", "sarcastic", "jaded", "introverted", "friendly"],
    "big_five": null,
    "mbti": null,
    "cognitive_style": null,
    "emotional_tendency": null,
    "decision_style": null,
    "context_profiles": null
  },
  "values_interests": {
    "values": null, "interests": null, "beliefs": null, "preferences": null
  },
  "social_profile": {
    "expression_style": "<SPB.chatting_style 原文>",
    "communication_style": null,
    "interaction_style": null,
    "social_participation_tendency": null
  },
  "provenance": {
    "source_dataset": "marcodsn/SPB-2508",
    "source_version": "<commit sha / 下载快照标识>",
    "source_record_id": "<SPB.id>",
    "source_license": "CC BY 4.0",
    "attribution": "Synthetic Persona Bank (SPB-2508), Marco De Santis, CC BY 4.0; modified: normalized to odin.persona.v1",
    "generation_method": "Programmatic component-based prompting with iterative few-shot novelty sampling, BLS-weighted professions, similarity-checked dedup; generator Qwen3-235B-A22B-Instruct-2507",
    "generator_model": "Qwen3-235B-A22B-Instruct-2507",
    "transformation_history": [],
    "field_provenance": {
      "agent_id": {"origin": "derived", "derivation_rule": "id_v1", "inputs": ["provenance.source_dataset", "provenance.source_version", "provenance.source_record_id"]},
      "identity.name": {"origin": "observed", "source_dataset": "marcodsn/SPB-2508", "source_record_id": "<SPB.id>", "source_field": "name"},
      "identity.age": {"origin": "observed", "source_dataset": "marcodsn/SPB-2508", "source_record_id": "<SPB.id>", "source_field": "age"},
      "identity.age_group": {"origin": "derived", "derivation_rule": "age_bucket_v1", "inputs": ["identity.age"]},
      "identity.background": {"origin": "observed", "source_dataset": "marcodsn/SPB-2508", "source_record_id": "<SPB.id>", "source_field": "background"},
      "identity.occupation": {"origin": "unavailable", "note": "No dedicated field in source; profession only appears inside free-text background (C-02)"},
      "personality.personality_traits": {"origin": "observed", "source_dataset": "marcodsn/SPB-2508", "source_record_id": "<SPB.id>", "source_field": "traits"},
      "personality.big_five": {"origin": "unavailable", "note": "Source has no Big Five field (C-04)"},
      "social_profile.expression_style": {"origin": "observed", "source_dataset": "marcodsn/SPB-2508", "source_record_id": "<SPB.id>", "source_field": "chatting_style"},
      "values_interests.values": {"origin": "unavailable", "note": "No source field; not auto-extracted from background (C-04/C-08)"}
    },
    "confidence": {"source_verified": false, "field_coverage": 0.37, "notes": "Awaiting Phase 3 download verification"}
  }
}
```

> 为控制篇幅，`field_provenance` 仅列出代表性条目；**实际导出必须覆盖全部叶字段（V1）**。

**示例 B：PsyAgent 型（次源，独立成组，骨架）**

```json
{
  "schema_version": "odin.persona.v1",
  "agent_id": "odin-<id_v1 派生，16 hex>",
  "identity": {
    "name": null, "username": null, "age": null, "age_group": null,
    "occupation": null, "education": null,
    "background": "<psyagent_background_join_v1 输出>",
    "life_experience": "<outputs[Life Experience] 原文>",
    "locale": null
  },
  "personality": {
    "personality_traits": null,
    "big_five": {
      "openness": 0, "conscientiousness": 20, "extraversion": 40,
      "agreeableness": 60, "neuroticism": 80,
      "semantics": "generation_conditioning_anchor"
    },
    "mbti": null, "cognitive_style": null,
    "emotional_tendency": null, "decision_style": null,
    "context_profiles": {"<13 个 output block 原名>": "<原文>"}
  },
  "values_interests": {"values": null, "interests": null, "beliefs": null, "preferences": null},
  "social_profile": {
    "expression_style": null, "communication_style": null,
    "interaction_style": null, "social_participation_tendency": null
  },
  "provenance": {
    "source_dataset": "zmengal0116/PsyAgent",
    "source_version": "<commit sha>",
    "source_record_id": "<PsyAgent.id>",
    "source_license": "CC BY 4.0",
    "attribution": "PsyAgent Synthetic Persona Dataset, Zibin Meng and Kani Chen, CC BY 4.0; modified: normalized to odin.persona.v1",
    "generation_method": "LLM-generated synthetic persona conditioned on a full 6-level Big Five grid; scores are conditioning anchors, not psychometric measurements",
    "generator_model": "meta-llama/Llama-3.1-8B-Instruct",
    "transformation_history": [
      {"step": "psyagent_background_join_v1", "inputs": ["outputs[Educational Trajectory]", "outputs[Life Experience]", "outputs[Socioeconomic Context]", "outputs[Cultural Capital]"], "output": "identity.background", "reversible": true}
    ],
    "field_provenance": {
      "personality.big_five.openness": {"origin": "observed", "source_dataset": "zmengal0116/PsyAgent", "source_record_id": "<id>", "source_field": "openness"},
      "identity.background": {"origin": "derived", "derivation_rule": "psyagent_background_join_v1", "inputs": ["outputs"]},
      "social_profile.expression_style": {"origin": "unavailable", "note": "No style field in source; deliberately not LLM-generated"}
    },
    "confidence": {"source_verified": false, "field_coverage": 0.30, "notes": "Big Five = conditioning anchor only (C-03)"}
  }
}
```

---

## 11. 与后续阶段的接口契约

### 11.1 Phase 3（Pipeline）

| 契约 | 内容 |
|---|---|
| 输入 | 按 §6 映射表读取源文件；**首个实现件必须实测下载并核对表头/校验和**（Pipeline 前置条件 C4） |
| 输出 | `personas.jsonl`，每行一个 `PersonaRecord`，通过 V1–V7/V9 |
| 强制 | 每条记录 `extra="forbid"`；`field_provenance` 覆盖全部叶字段；`transformation_history` 记录归一化、去重、分桶全部步骤 |
| 去重 | 作用于 `identity.background` + `social_profile.expression_style`；阈值**建议，需在规格中锁定** |
| 禁止 | 跨库按行拼接；用 LLM 补 §8.1 字段；把背景文本抽成意见/价值观标签 |

### 11.2 Phase 4（Agent Runtime）

| 契约 | 内容 |
|---|---|
| 加载 | `load_persona(agent_id) -> PersonaRecord`（只读） |
| 渲染 | `render_system_prompt(persona, RuntimeConfig)` — 每个 Agent 由自身字段渲染，**不共享同一提示词** |
| 行动 | `act(agent_id, context, action_space) -> AgentAction`；LLM 只负责情境判断与自然语言生成 |
| 状态 | `AgentState` 由运行时写入 SQLite；**不得回写 `PersonaRecord`** |
| 记忆 | `append_memory(agent_id, MemoryEvent)`；`interaction_history` 只在 Layer 3 |
| 日志 | 每次行动记录 `context_snapshot` + `prompt_hash` + `model_id` + `action` + 时间戳 |
| 换模型 | 改 `RuntimeConfig.model_id` / `model_adapter`，Layer 1 不变 |
| 边界 | Runtime 不得读取 §8.2 字段推导意见/连边/曝光；不得暴露 `action_space` 之外的治理动作 |

### 11.3 Phase 5（Validation）

`VALIDATION.md` 的评价维度与本 Schema 的对应关系：身份一致性 → `identity.*`；人格一致性 → `personality.*`；表达风格稳定性 → `social_profile.expression_style`；价值观/背景一致性 → `identity.background` + `values_interests.*`（后者全为 null，故该维度须明确标注「无数据支撑，仅测背景文本一致性」）；多轮记忆连续性 → Layer 3；Agent 间差异 → V8。

> **重要**：`values` / `beliefs` 在初始 Library 中全为 `null`，因此「价值观一致性」测试**不能声称验证了价值观**，只能验证背景文本一致性。此为对齐用户「不要无依据推断」原则的显式限制。

---

## 12. 版本与演进

| 版本 | 变更 |
|---|---|
| `odin.persona.v1` | 本设计稿。三层分离、四级来源 + `unavailable`、字段级强制溯源、边界内置 |

**演进规则**：新增字段必须同时登记「允许来源 + 依据 + 是否 `runtime_forbidden`」；未登记的字段因 `extra="forbid"` 无法写入。禁止通过新增字段把意见动力学、网络演化、极化机制提前引入 Agent。

---

## 13. Phase 2 检查点

| 检查项 | 状态 |
|---|---|
| 依据真实字段调整初步建议，未为填满字段虚构 | ✅ 30 个初步字段中 16 个判为 `unavailable`；`values_interests` 整块留空 |
| 四级来源 + 空值状态，字段级强制溯源 | ✅ §4，V1–V3 强制 |
| 保留来源，杜绝 LLM 生成伪装成数据事实 | ✅ `OBSERVED_ONLY_FIELDS` + `FieldOrigin` 证据链 + FP-6 |
| 三类数据不混用、单源约束 | ✅ §6 映射表、C-01、V4 |
| 模块独立、标准化接口、三层分离 | ✅ §2、§11 |
| 边界：不写意见/网络/极化；背景文本不作意见初值 | ✅ §8.2 / §8.3、V7 |
| 不共享同一 system_prompt | ✅ §2 Layer 2 只存模板 ID + 绑定，运行时独立渲染 |
| 交付物 `PERSONA_SCHEMA.md` | ✅ 本文件 |
| 阶段产出仅 Schema 设计，不写实现代码、不下载数据 | ✅ |

### 新增决策点（可与后续阶段一并确认）

| 编号 | 决策点 | 默认建议 |
|---|---|---|
| **D5** | `occupation` / `education` / `communication_style` 是否在 Phase 3 启用 `derived` 抽取，还是初始 Library 全部保持 `null` | **保持 `null`**（避免从自由文本静默推断） |
| **D6** | 初始 Library 的 A 组 / B 组配比（建议 A 组 120–160 条、B 组 20–40 条，合计 100–200） | 按建议 |
| **D7** | 是否授权**连续推进 Phase 3–5 不再逐阶段停**（若授权，仍会在每阶段末写入检查结论，但不停下等待） | 待您决定 |

---

> 依赖：`DATASET_AUDIT.md`（Phase 1）。下游：`PERSONA_GENERATION.md`（Phase 3）、`AGENT_RUNTIME.md`（Phase 4）、`VALIDATION.md`（Phase 5）。
