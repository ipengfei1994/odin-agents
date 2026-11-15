# DATASET_AUDIT.md — ODIN 虚拟人物群落数据源审查报告

> **阶段**：Phase 1（数据集审查）　|　**审查日期**：2026-11-15　|　**状态**：待阶段检查确认
> **范围**：只做事实核查与适用性判断。不含实现代码，不下载数据，不修改工作区任何既有文件。
> **配套**：本报告是 `PERSONA_SCHEMA.md`（Phase 2）与 `PERSONA_GENERATION.md`（Phase 3）的唯一事实输入。

---

## 0. 结论先行

**结论一：7 个资源分属三个互不等价的类别，不能混用。**

| 类别 | 判别标准 | 本次资源 |
|---|---|---|
| ① 合成 Persona（静态人物档案） | 记录本身就是人物设定，可直接作为 Agent 身份源 | PsyAgent(HF Release 1.0)、SPB-2508、PersonaHub `persona.jsonl`、OASIS `data/reddit/user_data_36.json`、PsyAgent(GitHub 早期快照) |
| ② 角色扮演对话 | persona 只是对话的**条件短句**，记录是对话语料 | Synthetic-Persona-Chat、PIPPA |
| ③ Agent 实际运行记录 | 仿真过程产生的动作、曝光、轨迹日志 | divdata（OASIS 主仓库是**模拟器代码**，不是数据集；其运行记录另在独立 HF 数据集） |

**结论二：建议主骨架为 SPB-2508，结构化人格补充为 PsyAgent(HF)，两者禁止按行拼接。**
SPB-2508 的字段（name/age/traits/background/chatting_style/id/model）直接覆盖统一 Schema 的 Identity、Personality、Social Profile、Provenance 四块，5,000 条规模适中，CC BY 4.0 许可最宽松。PsyAgent(HF) 提供 Big Five 数值锚点 + 13 段人生场景文本，但属于不同人物、不同生成机制，只能**各自独立成 Agent**，或在同一 Agent 内以 `derived` / `generated` 显式标注，绝不拼接成「同一个人」。

**结论三：许可与数据性质上有三处硬约束。**

1. PersonaHub 为 **CC BY-NC-SA-4.0**（非商业 + 相同方式共享），官方免责声明另称「for research purposes only」「AS-IS」，且须遵守 GPT-4 / Llama-3 / Qwen 各自的模型条款。若 Persona Library 后续对外发布，SA 条款会传导。
2. PIPPA 是**含真实人类对话日志**的语料（社区同意公开、做过 PII 脱敏），官方明确警告含 NSFW 与「heavily disturbing」内容。它既不是合成 Persona，也不能被描述为合成数据。
3. divdata 的 `posts / comments / impressions / actions / trajectories` 属实验结果层，按本项目边界**不得进入 Persona Schema、不得作为 Agent 初始状态**；仅 `agents.persona` 可作候选身份文本，且其来源为「公共社区档案 + 假名」，许可链需核实。

**取舍总表**

| 资源 | 类别 | 是否纳入 Persona 生成 | 理由 |
|---|---|---|---|
| SPB-2508 | ① | **纳入（主源）** | 字段最贴合、含表达风格、CC BY 4.0、5,000 条 |
| PsyAgent (HF) | ① | **纳入（次源，独立成组）** | Big Five + 13 场景背景，结构化人格唯一来源；CC BY 4.0 |
| PsyAgent (GitHub 快照) | ① | 不纳入（仅登记） | 与 HF 版是不同发布版本，规模/字段不一致 |
| PersonaHub `persona.jsonl` | ① | **可选（需项目方确认）** | 句子级 persona，需大量 LLM 扩写；NC-SA 许可有传导风险 |
| OASIS `user_data_36.json` | ① | 不纳入（仅参考字段） | 数据许可未单独声明；内部一致性问题明显 |
| Synthetic-Persona-Chat | ② | 不纳入 | persona 是短句列表，非人物档案；可作 Phase 5 对照语料 |
| PIPPA | ② | 不纳入 | 真实人类日志 + NSFW 风险 + 数据性质不同 |
| divdata | ③ | 不纳入 | Agent 运行记录；仅作 Runtime 日志字段与验证对照参考 |

---

## 1. 审查方法与证据等级（必读）

### 1.1 访问条件与证据等级

| 通道 | 结果 |
|---|---|
| `curl` 直连 `huggingface.co` / `datasets-server.huggingface.co` | **失败**：`CONNECT tunnel failed, response 502`（代理隧道拒绝） |
| `hf.co` 短域名数据卡、`/raw/main/README.md`、文件页、`/api/datasets/{id}` | **可访问**，为本报告主要一手来源 |
| `raw.githubusercontent.com` 一手 README 与 JSON 数据文件 | **可访问** |
| 公开检索（用于定位官方原文、补充镜像信息） | **可访问** |

> **重要限制**：审查阶段**未实测下载任何数据文件**，未调用 datasets-server，未逐行解析 Parquet/CSV 全量内容。
> 因此本报告中的「字段 / 规模 / 许可」来自官方一手文件，而「可否下载」只能给到 API 门禁状态
> （`gated` / `private` / `disabled`）。**下载可行性、实际列名、文件校验和必须在目标联网环境实测。**

### 1.2 证据等级标注

| 标记 | 含义 |
|---|---|
| **A** | 一手：官方数据卡 / README（`hf.co/.../raw/main/README.md`、GitHub raw README） |
| **B** | 一手：官方 API 元数据（`hf.co/api/datasets/{id}`） |
| **C** | 一手：官方数据文件样本（HF Dataset Viewer、GitHub raw JSON） |
| **D** | 二手索引（检索结果、第三方镜像站），仅作补充，**不作为字段依据** |
| **E** | 未核实 / 官方未声明 |

凡官方不同文件互相矛盾者，本报告**并列列出矛盾**，不代为择一。凡官方未写明者，一律标 **E**，不做推断填充。

---

## 2. 三类数据的严格区分

| 维度 | ① 合成 Persona | ② 角色扮演对话 | ③ Agent 运行记录 |
|---|---|---|---|
| 记录单位 | 一个人物设定 | 一段对话（persona 为条件） | 一次动作 / 一次曝光 / 一次激活 |
| persona 形态 | 结构化字段或完整档案文本 | 若干短句，随对话配对出现 | 通常是一个文本字段，附在一张 agent 表上 |
| 是否可直接作 Agent 身份 | 是 | 否 | 否（需从 agents 表单独抽取） |
| 是否含多轮交互 | 否 | 是 | 是（但是行为轨迹，不是人物设定） |
| 是否含记忆/历史 | 否 | 否（只有当前对话） | 部分（轨迹表含 step / activation_idx） |
| 对 ODIN 的合法用途 | Persona Library 的数据源 | 表达风格与一致性测试的对照语料 | Runtime 日志字段设计参考、Phase 5 外部对照 |

**三条禁令（写入 Phase 2/3 设计约束）**

1. 不得把对话语料中的说话人（User 1 / User 2 / bot）当成人物档案。
2. 不得把运行日志里的 `persona` 字段当成完整人物设定，更不得把 `impressions / actions / trajectories` 当作人物属性。
3. 不得把不同数据集的字段按行拼接并假设它们描述同一人。

---

## 3. 逐库审查

### 3.1 PsyAgent — `zmengal0116/PsyAgent` ⚠️ 存在两个不同发布版本

**版本 A：Hugging Face Release 1.0（推荐作为数据源）** [A][B]

| 项 | 内容 |
|---|---|
| 实际内容 | 合成 Persona 记录；Big Five 人格锚点 + 结构化个人背景 + 13 段多场景交互文本 |
| 规模 | **116,640 条** = 3 配置 × 38,880；每个配置覆盖 `6^5 = 7,776` 个 Big Five 组合 × 5 个 seed |
| 格式 / 文件 | Parquet；`data/{config}/train-00000-of-00001.parquet` ×3；`usedStorage = 730,241,782 B`（约 696 MiB） |
| 配置 | `llama-3.2-1b-instruct` / `llama-3.2-3b-instruct` / `llama-3.1-8b-instruct`，各 38,880 条；70B 配置**未发布** |
| 字段 | `id`(str), `profile_id`(int32), `seed`(int16), `generator_model`(str), `openness`/`conscientiousness`/`extraversion`/`agreeableness`/`neuroticism`(int16, 取值 {0,20,40,60,80,100}), `outputs`(list of `{name, content}` ×13), `source_file`(str) |
| 13 个 output block | Big Five Introduction / Educational Trajectory / Life Experience / Socioeconomic Context / Cultural Capital / Working Interactions / Family Interactions / Friendship & Informal Socialization / Interactions with Strangers / Solitary Reflection & Intrapersonal Discourse / Romantic and Intimate Communication / Learning and Intellectual Engagement / Public Communication & Presentation |
| 生成方式 | 由 Llama-3.2-1B/3B-Instruct、Llama-3.1-8B-Instruct 生成；Big Five 六档全网格作为 **conditioning anchors**（条件锚点），每组合 5 个 seed；文本为服务器观测输出，非估计值 |
| 结构化人格 | **有**（五维数值 + 五维全因子网格） |
| 背景 / 价值观 | **有**（13 段覆盖教育、生活经历、社会经济、文化资本、家庭、亲密关系、公开表达等） |
| 多轮对话 / 行为记录 / 记忆历史 | 均**无** |
| 许可 | **CC BY 4.0**；官方要求遵守 Meta Llama 模型许可与可接受使用条款 |
| 门禁 / 下载 | `gated=false, private=false, disabled=false`，`downloads=35`，`lastModified=2026-08-29` [B]；**审查阶段未实测下载** |
| 质量 | 含空 output block 的记录：1B **803 条 / 814 块**，3B **267 条 / 268 块**，8B **0 条**；空块**保留不填补**。3 条 1B 记录命中 email-like 模式、2 条命中 IPv4-like 模式，官方复核为模板/示例文本。无重复归一化 payload，无密钥/token 泄漏 |
| 限制（官方） | Big Five 是条件锚点，**不是对任何真实个体的心理测量**；可能含幻觉、刻板印象、虚构标识符、不安全内容；结果依生成器而异，不可外推到人群 |

**版本 B：GitHub 公共快照 `dataset/`（`HKUST-FintechLab/PsyAgent`，镜像 `Mengzibin/PsyAgent`）** [A]

| 项 | 内容 |
|---|---|
| 规模 | **1,982 个 JSON 文件**，`64,914,466 B`；**397 个** Big Five 组合 |
| 字段 | 仅两个顶层字段：`big5`（5 个整数分数）、`outputs`（13 个 `{name, content}`，名称同版本 A） |
| 取值分布 | Openness **仅 0**；Conscientiousness **仅 0/20**；E/A/N 为 0–100 六档 → 官方描述为「疑似中断的网格生成」 |
| 缺口 | 若目标为 `6^5 × 5 = 38,880` 文件，则缺 7,379 个组合 / 36,898 个文件；已观测域内也缺 35 个组合 |
| 许可 | CC BY 4.0；无重复整文件内容 |
| 限制（官方） | **未建立**文本生成方式、审核与质控流程；无人口代表性、事实准确性、偏差评估、心理测量等价性的数据声明 |

> **矛盾处理**：版本 A（116,640 条 Parquet、11 字段）与版本 B（1,982 个 JSON、2 字段）**不是同一份数据**。
> Phase 3 必须按 `source_dataset` + 版本/commit 分别登记 `generation_method` 与 `transformation_history`，**禁止混用、禁止互相补齐**。

**ODIN 适用性**：高。唯一提供「数值化人格 + 完整人生背景」的源。建议只取 `llama-3.1-8b-instruct`（空块为 0）或 `llama-3.2-3b-instruct` 单个配置，避免同一 Big Five 组合跨配置重复造成人物同质化。**Big Five 分数是生成条件，不得解释为真实人格测量结果，也不得据此推断行为因果。**

---

### 3.2 PersonaHub — `proj-persona/PersonaHub`

| 项 | 内容 |
|---|---|
| 实际内容 | **单句自由文本 persona**（HF Viewer 显示为一列纯文本，无结构化字段）[C]。例：*"A Political Analyst specialized in El Salvador's political landscape."* |
| 规模 | `persona.jsonl` **21.6 MB / 200,000 条**（early preview）[A][C]；`ElitePersonas/elite_personas.part1–19.jsonl` 共 **370,000,000 条**（2025-02 加入）[A]；论文概念规模为 10 亿 personas [A] |
| 存储 | 仓库 `usedStorage = 616,262,371,187 B`（**约 574 GiB**）[B] → 全量下载不现实 |
| 格式 / 配置 | JSONL；8 个 config：`math` / `instruction` / `reasoning` / `knowledge` / `npc` / `tool` / `persona` / `elite_persona` [A][B] |
| 合成数据样本 | 50k 数学题、50k 逻辑推理题、50k 指令、10k 知识文本、10k 游戏 NPC、5k 工具函数（**这些不是 Persona**）[A] |
| 生成方式 | 从 web 数据自动策划（automatically curated）出 10 亿 personas；已发布数据由 GPT-4 / Llama-3 / Qwen 生成 [A] |
| 结构化人格 / 背景 / 价值观 / 表达风格 | **均无结构化字段**；仅一句话描述，需 LLM 大量扩写才能填 Schema |
| 多轮对话 / 行为记录 / 记忆 | 均无 |
| 许可 | **CC BY-NC-SA-4.0** [A][B]。官方免责声明：数据「intended for research purposes only」、AS-IS 无担保、可能含不准确/不安全/偏见内容，用户须遵守各生成模型的许可协议与使用政策 |
| 门禁 / 下载 | `gated=false, private=false, disabled=false`，`downloads=5,208`，`lastModified=2025-09-26` [B]；**审查阶段未实测下载** |
| 元数据矛盾 | 同一 API 响应中 `cardData.size_categories = 100M<n<1B`，而 `tags` 中为 `size_categories:100K<n<1M` [B] → 以数据卡明确列出的条数为准，规模标签不可靠 |
| 内容风险 | [C] 样本中可见真实人名（如 Sadye L. Logan、Grace Wisnewski、Li Ronghao）、真实机构（CNN、TurpCo Industries）、政党（Die Linke）、疫苗怀疑、宗教与性取向、特定国家/地区政治立场等。自动从 web 策划 → **来源链与隐私状态不明** |

**ODIN 适用性**：中低，且是**可选项**。优点是视角极端多样，适合作为「扩写种子池」；缺点是句子级 persona 会迫使 Schema 中大部分字段标为 `generated`，与「不为填满字段而虚构」原则冲突，且 NC-SA 许可对后续发布有传导。**需项目方确认是否纳入。**

---

### 3.3 Synthetic Persona Bank — `marcodsn/SPB-2508`（推荐主源）

| 项 | 内容 |
|---|---|
| 实际内容 | **5,000 条结构化合成虚构人物**，面向在线对话场景 [A] |
| 格式 / 文件 | 单个 `data.jsonl`；`usedStorage = 1,566,845 B`（约 1.49 MiB）[B]；自动转换 Parquet 1.52 MB [D] |
| 字段 [C] | `name`(str, 5–21), `username`(str, 5–26), `age`(int64, 18–90), `traits`(list, 长度 3–6), `background`(str, 128–298), `chatting_style`(str, 112–408), `model`(单值 `Qwen3-235B-A22B-Instruct-2507`), `id`(str, 32 字符) |
| 生成方式 [A][D] | 程序化：组件化动态 prompt（随机组合职业 / 生活情境 / 若干特质）→ LLM 生成结构化 persona → 相似度检查剔除简单复制与高度相似概念 → 汇入 `data.jsonl`；迭代中用近期生成结果作 few-shot 并周期性从高质量初始列表重播种以防风格漂移；**职业权重按美国 BLS 分布校准**，部分职业限定年龄区间以避免「19 岁退休」「18 岁 PhD」等不合理组合 |
| 结构化人格 | **部分有**：`traits` 为形容词列表（非心理学量表），无 Big Five / MBTI 分数 |
| 背景 / 价值观 | `background` 有简短生活背景；**无独立 values / beliefs 字段** |
| 表达风格 | **有**，且是 7 个资源中唯一显式、独立、可直接利用的 `chatting_style` 字段（如全小写无标点、滥用 emoji、逐条短消息、ALL CAPS 等） |
| 多轮对话 / 行为记录 / 记忆 | 均无 |
| 许可 | 数据 **CC BY 4.0**；生成代码 Apache-2.0 [A][B] |
| 门禁 / 下载 | `gated=false, private=false, disabled=false`，`downloads=62`，`lastModified=2026-03-10` [B]；**审查阶段未实测下载** |
| 已知局限（官方）[A] | ① 继承基座模型偏见与刻板印象；② `background` / `chatting_style` **刻意简短**，缺乏完整人物传记深度；③ 5,000 次迭代仍可能落入细微套路 |
| 补充观察 [C] | 浏览 Viewer 前若干行可见 `retired` / `tiny house` / `Portland` / `learned from grandkids` / `all lowercase no punctuation` 等要素反复出现 → **Phase 3 去重步骤须量化检验同质化，不能仅依赖官方的相似度检查** |
| 内容风险 [C] | 含健康（Crohn's disease）、心理（self-destructive）、性别认同（LGBTQ+）、经济困境等敏感描述；需内容审查与抽样人工复核 |

**ODIN 适用性**：**最高**。字段直接覆盖 Identity（name/username/age/background）、Personality（traits）、Social Profile（chatting_style）、Provenance（id/model）。缺失项（education / values / beliefs / life_experience / 记忆）必须留空或显式标为 `generated` / `assumed`，不得静默填充。

---

### 3.4 Synthetic-Persona-Chat — `google/Synthetic-Persona-Chat`

| 项 | 内容 |
|---|---|
| 实际内容 | **角色扮演对话数据集**，非人物档案库 [A] |
| 记录逻辑格式 [A] | `{"User 1 Persona": [], "User 2 Persona": [], "Conversation": []}` — persona 为**短句列表**，作为对话生成条件 |
| 实际文件 [B] | 4 个 CSV：`data/New-Persona-New-Conversations.csv`、`Synthetic-Persona-Chat_{train,valid,test}.csv`；`usedStorage = 113,185,540 B`（约 108 MiB） |
| **CSV 实际列名 / 分隔符 / 转义方式** | **[E] 未核实**（数据卡给的是逻辑记录格式，未在可访问通道中逐行解析 CSV）→ Phase 3 若使用须先读表头确认 |
| 规模 [A] | 约 **20k 段对话**。Part 1：4,723 personas + 10,906 段对话（沿用 Persona-Chat 的 profile pairs，替换为新合成对话，划分同 Persona-Chat）；Part 2：5,648 个合成 personas + 11,001 段对话 |
| 生成方式 [A] | Generator-Critic 框架：Generator（LLM）产出对话，Critic（专家 LLM 混合）筛选最优对话并回灌改进 Generator；以 Persona-Chat 为种子；论文报告图灵测试败率三轮迭代从 17.2% 降至 8.8% |
| 结构化人格 / 背景 / 价值观 | 无（仅短句） |
| 多轮对话 | **有**（这是其主体） |
| 行为记录 / 记忆历史 | 无 |
| 许可 | **CC BY 4.0** [A][B] |
| 门禁 / 下载 | `gated=false, private=false, disabled=false`，`downloads=2,307`，`lastModified=2024-03-01` [B]；**审查阶段未实测下载** |
| 参考 | 论文 arXiv:2312.10007；代码库 `google-research-datasets/Synthetic-Persona-Chat` |

**ODIN 适用性**：不作为 Persona 来源。可用于 Phase 5「多轮表达风格一致性」测试情境的设计参考或对照语料；但**不得**把其中的 User 1 / User 2 当成 Agent 身份，也不得把对话内容写入 Agent 记忆作为「个人经历」（那是对话语料，不是该人物的经历）。

---

### 3.5 PIPPA — `PygmalionAI/PIPPA`

| 项 | 内容 |
|---|---|
| 实际内容 | **Character.AI 用户与 LLM 的真实提交对话日志**，社区贡献、开源、部分合成；仅收录提交者明确同意公开重分发的日志，并尽力脱敏个人信息 [A] |
| 规模 [A] | 略超 **100 万行对话** / **26,000 段对话** / 超过 **1,000 个不同 persona**（含真实与虚构角色）；`usedStorage = 798,721,132 B`（约 762 MiB）[B] |
| 字段 [A] | `submission_timestamp`(ms), `categories`(可空), `bot_id`, `bot_name`, `bot_greeting`, `bot_definitions`(示例对话，可能为空字符串，采用 Character.AI 特有格式需预处理), `bot_description`, `conversation`(list of `{message, is_human}`) |
| 文件变体 [A] | `pippa.jsonl`（原始）、`pippa_deduped.jsonl`（**官方推荐**：去重并移除 <3 轮对话）、`pippa_metharme.jsonl`（指令微调格式） |
| 生成方式 | **非生成式 Persona 合成**：真实用户日志采集 + 社区提交 + 脱敏；"partially synthetic" 指对话中的模型侧输出 |
| 结构化人格 / 背景 / 价值观 | 无（只有 `bot_description` / `bot_definitions` 文本） |
| 多轮对话 | **有** |
| 行为记录 / 记忆 | 无（是人机对话日志，不是 Agent 自主运行轨迹） |
| 许可 | **Apache-2.0** [A][B] |
| 门禁 / 下载 | `gated=false, private=false, disabled=false`，`downloads=855`，`lastModified=2023-09-07`；数据卡显式 `viewer: false`（关闭在线预览）[B]；**审查阶段未实测下载** |
| ⚠️ 内容风险（官方警告）[A] | 含「not safe for work (NSFW)」及「heavily disturbing」主题与场景；纯 PIPPA 训练的模型倾向生成 X-rated 输出；脱敏不彻底时可联系维护者；`tags: not-for-all-audiences` |
| 数据性质 | **含真实人类数据**，绝不可描述为「合成 Persona 数据集」；也不属于 Agent 运行记录 |

**ODIN 适用性**：**排除**。数据性质、内容风险、persona 粒度三项均不符合人物群落构建要求。若未来需要「人机对话风格」对照，须单独做伦理与内容审查并走独立审批。

---

### 3.6 OASIS — `camel-ai/oasis`（GitHub 仓库）

| 项 | 内容 |
|---|---|
| 性质 | **开源社媒模拟器代码，不是数据集** [A]。支持 Twitter / Reddit 平台、最多 100 万 Agent、**23 种动作**、兴趣型与 hot-score 型推荐系统；论文 arXiv:2411.11581 |
| 许可 | **源码 Apache-2.0** [A]；⚠️ README **未单独声明** `data/` 下 profile 数据文件的许可 → **[E] 未核实，使用前需向项目方确认** |
| 随仓库的 profile 文件 [C] | `data/reddit/user_data_36.json`，**36 条**记录，每条 10 个字段：`realname`, `username`, `bio`, `persona`, `age`, `gender`, `mbti`, `country`, `profession`, `interested_topics`(list) |
| 结构化人格 | **部分**：`mbti`（类型标签，非 Big Five 分数）、`bio` / `persona` 文本、`interested_topics` |
| 背景 / 价值观 / 表达风格 / 记忆 | 均无独立字段 |
| 多轮对话 / 行为记录 | 仓库本身不含可直接复用的轨迹；README 链接独立 HF 数据集 `echo-yiyiyi/oasis-dataset`（**不在本次 7 个清单内，未做一手核实 [E]**） |
| profile 质量问题 [C] | 明显内部不一致：11 岁 `Health Science prodigy` / 11 岁 `aspiring architect`、13 岁 `marketing enthusiast`、14 岁 `Human Services`、94 岁退休仍 "always eager to stay updated" 等；`profession` 与 `age` 组合不合理，说明模板合成缺乏一致性校验 |
| 其他 | README 提供 token 消耗参考（100 Agent / 1 步 → 335,600 input tokens），可用于 Phase 4 Runtime 的成本估算参考 |

**ODIN 适用性**：**仅参考字段范式，不纳入数据源**。其「账号节点」结构（username / bio / persona / interested_topics）与本项目「在线社媒意见空间、agent = 账号节点」的长期口径最一致，值得在 Phase 2 Schema 设计中借鉴；但 36 条样本许可未明且一致性差，不作为 Library 来源。

---

### 3.7 divdata — `anonymousfileupload/divdata`

| 项 | 内容 |
|---|---|
| 性质 | **Agent 实际运行记录**：基于 OASIS 构建共享留言板，带 persona 的 Agent 由约 10 个不同 LLM 驱动，按 `run_id` + `step` 索引 [A] |
| 规模 [A] | **1,296 次仿真** · 89,171 posts · 652,588 comments · 14,020,992 impressions · 748,285 次 agent 激活 · 32 个模型变体；`usedStorage = 508,169,044 B`（约 485 MiB）[B] |
| 格式 / 表 [A] | 7 张 Parquet：`runs` / `agents` / `posts` / `comments` / `impressions` / `actions` / `trajectories`，共享主键 `run_id` |
| `agents.parquet` 字段 [A] | `run_id`, `agent_id`, `model`, `persona`, `join_step` |
| `trajectories.parquet` 字段 [A] | `run_id`, `agent_id`, `model`, `activation_idx`, `step`, `refreshed_at`, `status`, `n_attempts`, `action`, `acted_at`, `latency_s`, `post_id`, `comment_id`, `tool_name`, `tool_args`, `response_text`, `reasoning`, `finish_reason`, `errors`, `extra_in_window` → 含「chosen vs realised action」区分 |
| 结构化人格 / 背景 / 表达风格 | 均无（`persona` 为单一文本字段） |
| 多轮对话 | 有（posts / comments），但属行为产物 |
| **行为记录 / 记忆历史** | **有**，且是 7 个资源中唯一完整的 Agent 运行轨迹（含被动激活：看了信息流但什么都没做） |
| 生成方式 | 多模型异构 LLM 社会仿真；`model` 反规范化到 posts / comments；`is_cross_model` 标记评论者与发帖者模型是否不同 |
| 许可 | **CC BY 4.0**；官方声明 "Generated text; no human-subject data. Personas derive from a public community archive and are pseudonymous." [A] |
| 门禁 / 下载 | `gated=false, private=false, disabled=false`，`downloads=80`，`lastModified=2026-09-28` [B]；**审查阶段未实测下载** |
| 已知质量问题（官方）[A] | ① `step` 为**事后重建**，约 9% 行无 step；覆盖率为 posts 90.2% / comments 91.8% / actions 91.7% / impressions 93.3% / trajectories 89.5%；**2026-09-09 勘误**：此前版本 61% posts、51% comments 的 step 错误，`impressions.step` 整体偏移一次激活，须重新下载；② 曝光极不均，单个 60 步 run 中每帖 6–288 次曝光（**48× 差距**）；③ `OLMo-3.1-32B-Think` 退化，25.5% 文本短于 15 字符；④ assistant-voice 泄漏按模型差约 26×（0.04%–1.65%）；⑤ 无 metadata sidecar 的约 1.6% runs 被整体剔除；⑥ 微调 Magistral 变体非独立模型，比较模型族时须排除 |
| 数据性质风险 | persona 来自「公共社区档案 + 假名」，来源链、同意状态与再分发许可**未在可访问材料中核实 [E]** |

**ODIN 适用性**：**不作为 Persona 来源**。按本项目边界（不负责实验假设与实验结果分析），`posts / comments / impressions / actions / trajectories` 属结果层，不得进入 Persona Schema 或 Agent 初始状态。合法用途仅有两处：
（a）Phase 4 Runtime 的「行动日志 / 上下文记录」字段设计参考；
（b）Phase 5 行为一致性测试的外部对照（用「同 persona 不同模型」的轨迹观察风格漂移）。
若未来考虑 `agents.persona`，必须先独立核实其来源许可链。

---

## 4. 跨库对比矩阵

| 资源 | 类别 | 规模 | 格式 | 结构化人格 | 背景/价值观 | 表达风格 | 多轮对话 | 行为记录 | 记忆/历史 | 许可 | gated | 体积 | 纳入 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PsyAgent (HF) | ① | 116,640 | Parquet | ✅ Big Five 数值 | ✅ 13 场景 | 隐含于文本 | ❌ | ❌ | ❌ | CC BY 4.0 | false | ~696 MiB | **是（次源）** |
| PsyAgent (GitHub) | ① | 1,982 | JSON | ✅ Big Five 数值 | ✅ 13 场景 | 隐含于文本 | ❌ | ❌ | ❌ | CC BY 4.0 | n/a | ~62 MiB | 否（登记） |
| PersonaHub `persona` | ① | 200,000（+370M elite） | JSONL | ❌ 单句 | ❌ | ❌ | ❌ | ❌ | ❌ | CC BY-NC-SA-4.0 | false | 21.6 MB（仓库 ~574 GiB） | 可选 |
| SPB-2508 | ① | 5,000 | JSONL | ◐ traits 列表 | ◐ 简短 background | ✅ 独立字段 | ❌ | ❌ | ❌ | CC BY 4.0 | false | ~1.5 MiB | **是（主源）** |
| Synthetic-Persona-Chat | ② | ~20k 对话；10,371 personas | CSV | ❌ 短句列表 | ❌ | ❌ | ✅ | ❌ | ❌ | CC BY 4.0 | false | ~108 MiB | 否 |
| PIPPA | ② | 26,000 对话；>1,000 personas | JSONL | ❌ | ◐ bot_description | ❌ | ✅ | ❌ | ❌ | Apache-2.0 | false | ~762 MiB | 否 |
| OASIS 仓库 | 框架 + ① | 36 条示例 profile | JSON | ◐ MBTI | ◐ bio/persona | ❌ | ❌ | ❌（另库） | ❌ | 源码 Apache-2.0；数据 **[E]** | n/a | 代码库 | 否（参考字段） |
| divdata | ③ | 1,296 runs / 748,285 激活 | Parquet ×7 | ❌（仅 persona 文本） | ❌ | ❌ | ✅ 行为产物 | ✅ | ◐ step/activation_idx | CC BY 4.0 | false | ~485 MiB | 否 |

> ✅ = 官方明确提供；◐ = 部分/间接；❌ = 无；**[E]** = 未核实。
> Synthetic-Persona-Chat 的 10,371 = 4,723 + 5,648 personas（两部分，可能有重叠，官方未说明 [E]）。

---

## 5. 质量与内容风险清单

| 编号 | 风险 | 涉及资源 | 证据 | Phase 3/5 处理建议 |
|---|---|---|---|---|
| R-01 | **同一项目两个发布版本字段/规模不一致** | PsyAgent | [A] | 按版本分别登记 `source_dataset` + commit，禁止混用/互相补齐 |
| R-02 | 网格化生成导致人格维度人为均匀、叙事可能同质 | PsyAgent (HF) | [A] | 抽样时按 `profile_id` 分层，勿整块取相邻 seed；量化人物差异性 |
| R-03 | 空 output block（1B 803 条 / 3B 267 条） | PsyAgent (HF) | [A] | 优先取 8B 配置；空块保留为 `null`，不得静默用 LLM 填补 |
| R-04 | Big Five 是条件锚点，非心理测量 | PsyAgent | [A] | Schema 中标注 `observed`（生成条件），禁止解释为真实人格分数或推断行为因果 |
| R-05 | 元数据规模标签自相矛盾 | PersonaHub | [B] | 以数据卡明确条数为准，不采信 `size_categories` |
| R-06 | 单句 persona → 大量字段须 LLM 生成 | PersonaHub | [C] | 若纳入，所有补充字段必须标 `generated` 并附 `transformation_history` |
| R-07 | 真实人名 / 政党 / 媒体 / 疫苗态度 / 宗教等敏感内容 | PersonaHub | [C] | 抽样前做敏感内容过滤与人工复核；不得写入仿真意见初值 |
| R-08 | 616 GiB 全量不可下载 | PersonaHub | [B] | 仅取 `persona.jsonl`（21.6 MB），不触碰 `ElitePersonas/*` |
| R-09 | 叙事浅、迭代套路化、职业/地域要素重复 | SPB-2508 | [A][C] | Phase 3 Step 3 必须做「高度相似人物」量化去重，不能只依赖官方相似度检查 |
| R-10 | 健康 / 心理 / 性别认同等敏感描述 | SPB-2508 | [C] | 内容审查清单 + 抽样人工复核；不据此生成立场标签 |
| R-11 | CSV 实际列名未核实 | Synthetic-Persona-Chat | [E] | 若使用，先读表头；**不核实不写死字段映射** |
| R-12 | NSFW / disturbing 内容、真实人类日志、脱敏不彻底 | PIPPA | [A] | 直接排除；若未来启用须独立伦理审查 |
| R-13 | profile 数据许可未单独声明；年龄-职业组合明显不合理 | OASIS `user_data_36.json` | [A][C][E] | 仅借鉴字段，不作为数据源；如确需使用须先取得许可确认 |
| R-14 | `step` 事后重建 + 2026-09-09 勘误（旧版 61% posts step 错误） | divdata | [A] | 若作对照，必须锁定 2026-09-09 之后版本并校验；时间排序优先用 `created_at` |
| R-15 | 曝光 48× 不均、模型退化、assistant-voice 泄漏 | divdata | [A] | 只用于「日志字段设计参考」，不用于任何效果结论 |
| R-16 | persona 来源为「公共社区档案 + 假名」，许可链未核实 | divdata | [A][E] | `agents.persona` 不进入 Library，除非补齐来源与同意证明 |
| R-17 | **审查阶段未实测下载**，字段多来自数据卡而非全量解析 | 全部 | 方法约束 | Pipeline 首个实现件必须是「下载 + 表头/校验和实测」，实测前不锁定字段映射 |

---

## 6. 许可与合规矩阵

| 资源 | 数据许可 | 关键约束 | 对 Persona Library 的影响 |
|---|---|---|---|
| PsyAgent (HF) / (GitHub) | CC BY 4.0 | 署名 + 链接许可 + 标注修改；另须遵守 Meta Llama 模型条款 | 可商用可改编；`transformation_history` 承担「标注修改」义务 |
| SPB-2508 | CC BY 4.0（代码 Apache-2.0） | 署名 + 标注修改 | 最宽松；适合作为主源 |
| Synthetic-Persona-Chat | CC BY 4.0 | 署名 + 标注修改 | 仅作对照语料时同样需署名 |
| divdata | CC BY 4.0 | 署名 + 标注修改；persona 来源链待核实 | 行为表不进入交付物 |
| PersonaHub | **CC BY-NC-SA-4.0** | **非商业 + 相同方式共享**；官方另称仅供研究、AS-IS、须遵守 GPT-4/Llama-3/Qwen 条款 | 若 Library 对外发布，衍生作品须同许可 → **传导风险，需项目方确认** |
| PIPPA | Apache-2.0 | 含真实人类日志、`not-for-all-audiences` | 排除 |
| OASIS 源码 | Apache-2.0 | README 仅声明**源码**；`data/` 下 profile 许可 **[E]** | 仅参考字段，不复制数据 |

**统一要求**：所有纳入的记录必须保留 `source_dataset`、`source_record_id`、`generation_method`、`transformation_history`、`confidence`。CC BY 系的「标注修改」由 `transformation_history` 落地。

---

## 7. 对 ODIN 的取舍建议（Phase 3 输入）

| 层级 | 资源 | 用途 | 约束 |
|---|---|---|---|
| **A 主身份源** | SPB-2508（5,000 条） | 抽取 100–200 个 Persona 的主体 | 单一来源；分层抽样；先量化去重 |
| **B 结构化人格源** | PsyAgent(HF) 单个配置（建议 `llama-3.1-8b-instruct`） | 补充 Big Five 数值 + 13 段人生背景 | **独立成组**，不与 A 层按行拼接；空块保留 `null` |
| **C 字段范式参考** | OASIS `user_data_36.json` | 借鉴「社媒账号节点」的字段组织 | 不复制数据；许可未明 |
| **D 可选扩展池** | PersonaHub `persona.jsonl` | 句子级视角多样性，需 LLM 扩写 | 需项目方确认；补充字段一律 `generated`；NC-SA 传导 |
| **排除** | Synthetic-Persona-Chat、PIPPA、divdata 六张结果表、PsyAgent(GitHub 快照) | — | 见第 0、2 节 |

**100–200 条初始 Library 的抽样原则（供 Phase 3 落实）**

1. **单一主源优先**：100–200 条全部来自 A 层，或分成互不混合的 A 组 / B 组；不做跨库字段拼接。
2. **分层而非随机**：按 `age` 分桶、`traits` 主成分/`background` 主题分桶、`chatting_style` 类型分桶，保证人物差异性优先于数量。
3. **先去重后生成**：Step 3 对 `background` + `chatting_style` 做相似度检测，剔除高度相似人物（R-09），再进入 Step 4 的 LLM 补全。
4. **缺失即留白**：education / values / beliefs / 记忆等无来源字段保持 `null` 并标注 `assumed`/`generated`，不虚构。

---

## 8. 与 ODIN 既有口径的边界对齐

本模块只交付**静态人物档案**与**独立 Agent Runtime**，严格遵守本阶段任务边界：

| 约束 | 落地方式 |
|---|---|
| 不写意见传播 / 网络共演化 / 极化 / 外部事件干预 / 拓扑生成 / 实验假设与结果分析 | Persona Schema 与 Runtime 中不出现意见值、连边、曝光位、治理动作等字段；divdata 结果表不进入交付物 |
| **不把意见动力学提前写入 Agent** | 源数据中出现的政治立场、疫苗态度、宗教等只作为 `observed` **背景文本**保留，**不作为仿真意见初值、不决定连边、不触发治理动作**；运行时禁止由 `values`/`beliefs` 推导意见向量 |
| Persona 不生成意见、不决定连边 | Schema 的 Values/Interests 块仅作静态档案，Runtime 不提供任何意见初始化接口 |
| 不让所有 Agent 共享同一 system_prompt | Phase 4 每个 Agent 由自身 Persona 渲染独立系统提示词（含 `chatting_style` / `traits` / `background`） |
| 不把合成数据写成真实人类调查数据 | 每条记录强制 `source_dataset` + `generation_method`；PIPPA 类含真实人类日志者单独标注并排除 |
| 不为数量牺牲差异性 | 见第 7 节分层抽样与去重约束 |
| 不推断人格—行为因果 | Big Five / MBTI / traits 一律标为生成条件或描述性标签，不作行为预测依据 |

---

## 9. Phase 1 检查点

| 检查项 | 状态 |
|---|---|
| 7 个资源逐一审查（12 个维度） | ✅ 完成，见第 3 节 |
| 三类数据严格区分 | ✅ 完成，见第 2 节 |
| 访问失败如实报告、未编造字段 | ✅ `huggingface.co` 主域与 datasets-server 不可直连，已改用 `hf.co` 官方短域名 + GitHub raw；审查阶段未实测下载已明示；CSV 列名、OASIS 数据许可、divdata persona 许可链均标 [E] |
| 交付物 `DATASET_AUDIT.md` | ✅ 本文件 |
| 未编写大量实现代码 | ✅ 本阶段零实现代码 |
| 审查阶段不编写实现代码、不下载数据 | ✅ 仅产出本审查报告 |

**数据源取舍结论（供后续阶段使用）**

| 编号 | 结论 | 依据 |
|---|---|---|
| **C1** | 全部交付物统一放在 `agent_population/` 独立子目录，模块自洽 | 见第 3 节 |
| **C2** | 数据源按第 7 节 A/B/C/D 分层：SPB-2508 为主源，PsyAgent(HF) 为独立次源；两组各自单独输出，**不按行合并** | 见第 7 节 |
| **C3** | PersonaHub 仅登记为可选扩展池，不纳入初始 Library | NC-SA 许可传导风险 + 句子级 persona 会迫使大量字段标为 `generated` |
| **C4** | Pipeline 首个实现件为「下载 + 表头/校验和实测」，实测前不锁定字段映射 | 该步骤已完成，见 §11 |

---

## 10. 证据来源清单

| 资源 | 一手 URL | 等级 | 抓取日 |
|---|---|---|---|
| PsyAgent (HF) 数据卡 | `https://www.hf.co/datasets/zmengal0116/PsyAgent/raw/main/README.md` | A | 2026-11-15 |
| PsyAgent (HF) 元数据 | `https://www.hf.co/api/datasets/zmengal0116/PsyAgent` | B | 2026-11-15 |
| PsyAgent (GitHub) 数据说明 | `https://raw.githubusercontent.com/Mengzibin/PsyAgent/main/dataset/README.md` | A | 2026-11-15 |
| PsyAgent 项目说明 | `https://github.com/Mengzibin/PsyAgent/blob/main/README.md` | A / D | 2026-11-15 |
| PersonaHub 数据卡 | `https://www.hf.co/datasets/proj-persona/PersonaHub/raw/main/README.md` | A | 2026-11-15 |
| PersonaHub 元数据 | `https://www.hf.co/api/datasets/proj-persona/PersonaHub` | B | 2026-11-15 |
| PersonaHub `persona.jsonl` 文件页 / Viewer | `https://www.hf.co/datasets/proj-persona/PersonaHub/blob/main/persona.jsonl?code=true`；`/viewer/persona/train` | C | 2026-11-15 |
| SPB-2508 数据集页 / Viewer | `https://www.hf.co/datasets/marcodsn/SPB-2508` | C | 2026-11-15 |
| SPB-2508 元数据 | `https://www.hf.co/api/datasets/marcodsn/SPB-2508` | B | 2026-11-15 |
| SPB 项目说明 | `https://github.com/marcodsn/SPB` | A / D | 2026-11-15 |
| Synthetic-Persona-Chat 数据卡 | `https://www.hf.co/datasets/google/Synthetic-Persona-Chat/raw/main/README.md` | A | 2026-11-15 |
| Synthetic-Persona-Chat 元数据 | `https://www.hf.co/api/datasets/google/Synthetic-Persona-Chat` | B | 2026-11-15 |
| PIPPA 数据卡 | `https://www.hf.co/datasets/PygmalionAI/PIPPA/raw/main/README.md` | A | 2026-11-15 |
| PIPPA 元数据 | `https://www.hf.co/api/datasets/PygmalionAI/PIPPA` | B | 2026-11-15 |
| OASIS README | `https://raw.githubusercontent.com/camel-ai/oasis/main/README.md` | A | 2026-11-15 |
| OASIS 示例 profile | `https://raw.githubusercontent.com/camel-ai/oasis/main/data/reddit/user_data_36.json` | C | 2026-11-15 |
| divdata 数据卡 | `https://www.hf.co/datasets/anonymousfileupload/divdata/raw/main/README.md` | A | 2026-11-15 |
| divdata 元数据 | `https://www.hf.co/api/datasets/anonymousfileupload/divdata` | B | 2026-11-15 |

> 检索结果仅用于定位上述官方原文，未作为字段或规模依据。所有 URL 中的 `hf.co` 为 Hugging Face 官方短域名。

---

## 11. 后续闭环：下载与校验和实测

审查阶段 Hugging Face 主域不可达，故 C4 将「下载 + 表头/校验和实测」列为 Pipeline 前置条件。后续经镜像通道 `https://hf-mirror.com/`（HTTP 200）完成实测：

| 项 | 实测结果 |
|---|---|
| 完整文件 | `marcodsn/SPB-2508` `data.jsonl`，5,000 行 / 3,209,643 字节 |
| 通道 | `https://hf-mirror.com/datasets/marcodsn/SPB-2508/resolve/main/data.jsonl` |
| SHA-256 | `4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5` |
| 表头 | `name` / `username` / `age` / `traits` / `background` / `chatting_style` / `model` / `id`，与本报告 §4 审查记录一致 |
| 可信性交叉印证 | 前 25 行与先前从官方 `hf.co` raw 端点逐字转录的 25 行完全一致 |

因此本报告的**规模 / 字段 / 许可结论不变**；仅「下载可行性」与「实际列名、文件校验和未实测」两项对 SPB-2508 已闭环。其余 6 个资源仍未实测下载，口径不变。正式 Library 见 `data/library/personas.real.jsonl`（150 条，`source_verified=true`），完整审计链见 `data/raw/README.md`。
