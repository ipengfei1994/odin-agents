# AI 小镇 3~5 家庭本机试点方案（青溪镇试点）

> 版本：2026-10-30 · 适用硬件：Ryzen 9 7945HX / RTX 4060 Laptop 8GB / 32GB 内存
> 上位文档：《意见动力学研究项目：最新信息汇总》《AI 小镇 MVP 计划》
> 配套代码 `pilot/` 已于 2026-11-02 删除，下文命令不能再执行。规则社会现为 `odin_sim.society`（见 `odin-sim/docs/society.md`）。剧本与 prompt 文本保留在 `data/town/`。
> 原配套 prompt：`docs/ai-town-pilot/prompts/`
>
> **一句话**：在一台笔记本上，让 3~5 个虚拟家庭（9~15 个居民 Agent）围绕“镇上要不要建垃圾焚烧发电厂”讨论 24 天，
> 同时运行规则 Agent 与 LLM Agent 两套对照，检验 G3 的三个核心环节——风险源致极化、单维直接桥接 vs 跨维分步桥接、
> 多维联合预警——在“语言互动的小镇”里**能否被测量、是否可行、效应大概多大**。

---

## 目录

0. 文档与代码对照
1. 试点定位：目标、要回答的问题、成功标准
2. 场景与议题设计
3. 家庭与居民 Agent 设计
4. 社交网络与每日互动流程
5. 意见更新机制（规则 / LLM / 混合）
6. 风险源与治理 Agent
7. 实验条件矩阵与算力预算
8. 本机部署（Ollama + Python）
9. E0：模型准入基准
10. 数据记录规范
11. 指标与分析方法
12. 质量控制、人工复核与伦理
13. 执行步骤（M0~M7，每步含命令与验收）
14. 风险与应对
15. 交付物与后续扩展
16. 本方案编写时的真实模型预试记录
17. 在 ODIN-Sim 平台上运行与扩展
18. 换社会网络：社交平台环境与数据底座（datakit）
附录 A：符号表　附录 B：参数默认值与来源　附录 C：待你确认的事项

---

## 0. 文档与代码对照

| 方案章节 | 对应 prompt 文件 | 对应代码 / 配置 |
|---|---|---|
| 总控（全部上下文） | `prompts/00_master.md` | — |
| 1 试点定位 | `prompts/01_goals.md` | — |
| 2 场景与议题 | `prompts/02_scenario.md` | `pilot/configs/town_qingxi.yaml` |
| 3 家庭与居民 | `prompts/03_families_agents.md` | 同上 `families`；`pilot/prompts/resident_step.txt` |
| 4 网络与流程 | `prompts/04_network_flow.md` | `pilot/aitown/town.py`、`messages.py`、`environments/town.py`、`simulation.py` |
| 5 意见更新 | `prompts/05_dynamics.md` | `pilot/aitown/dynamics.py` |
| 6 风险源与治理 | `prompts/06_amplifier_governance.md` | `interventions.py`；`pilot/prompts/governance_message.txt`、`amplifier_message.txt` |
| 7 实验矩阵 | `prompts/07_matrix_budget.md` | `pilot/configs/matrix_pilot.yaml` |
| 8 本机部署 | `prompts/08_deployment.md` | `pilot/requirements.txt`、`pilot/aitown/llm.py` |
| 9 E0 基准 | `prompts/09_e0_benchmark.md` | `pilot/scripts/bench_llm.py` |
| 10 数据记录 | `prompts/10_data_logging.md` | `pilot/aitown/storage.py` |
| 11 指标分析 | `prompts/11_metrics_analysis.md` | `pilot/aitown/metrics.py`、`pilot/scripts/analyze.py` |
| 12 质控与伦理 | `prompts/12_quality_ethics.md` | `pilot/scripts/annotate.py`、`pilot/prompts/probe.txt`、`annotate_utterance.txt` |
| 13 执行步骤 | `prompts/13_execution.md` | `pilot/README.md` |
| 14 风险与应对 | `prompts/14_risks_debug.md` | — |
| 15 汇报与扩展 | `prompts/15_report_next.md` | `analysis/<实验名>/report.md` |
| 17 ODIN-Sim 平台 | `prompts/16_odin_platform.md` | `odin-sim/`（`model/adapters/town.py`、`configs/town/*.json`、`docs/family-town.md`） |
| 18 社交平台与数据底座 | `prompts/17_social_media.md` | `pilot/aitown/environments/`、`aitown/data_bridge.py`、`configs/base_social.yaml`、`data/social_example/`、`datakit/` |

**两类 prompt 的区别：**

- **章节 prompt**（`docs/ai-town-pilot/prompts/*.md`）：交给 ChatGPT / Claude / Cursor 等助手，让它帮你**执行、审查或扩展**该章节的工作。
- **运行时 prompt**（`pilot/prompts/*.txt`）：仿真运行时真正发给本地模型的提示词，代码直接读取这些文件，并把文件哈希写进每次运行的 `config.json`。章节 prompt 文件里附了它们的全文和设计理由，但**以 `.txt` 文件为准**。

---

## 1. 试点定位：目标、要回答的问题、成功标准

### 1.1 为什么先做“3~5 个家庭”

- 规模足够小：9~15 个 Agent，单机一晚能跑完 LLM 主矩阵（见 §7），每条消息都能人工追溯。
- 结构足够有意义：**家庭 = 天然社区**（强关系、高同质），家庭之间是弱关系，正好对应 SBM 社区结构，
  可以直接测“家庭回音室”与“跨家庭桥接”。
- 与 G3 一一对应：风险源 → 极化；`direct` / `cross` → 跨维桥接；`joint` → 联合预警。

### 1.2 试点要回答的问题（P = Pilot）

| 编号 | 问题 | 判断依据 |
|---|---|---|
| P1 可行性 | 本机能否稳定跑完：LLM 输出可解析、单次运行耗时可接受、日志完整可追溯？ | JSON 有效率、回退率、每次运行耗时、文件完整性 |
| P2 测量效度 | LLM 自报的意见数值靠不靠谱？和独立问卷、话语文本的立场是否一致？ | probe 与状态值的相关系数、人工标注一致性 |
| P3 模型自身偏差 | 不和任何人交流时，模型会不会自己把居民“拉向中立/某一方”？ | 孤立对照 L0 的漂移量 |
| P4 风险源效应 | 加入极端自媒体号后，极化是否可被检测到？ | L2 − L1、R1 − R0 的配对差 |
| P5 治理效应（探索） | `direct` / `cross` / `direct_late` 在小镇里的方向与量级如何？是否出现反弹？ | L3、L4、L5 相对 L2 的配对差，个体反弹率 |
| P6 规则 vs 语言 | 规则模型里“写进去”的跨维机制，在 LLM 居民身上会不会自然出现？ | R3−R2 与 L4−L3 的方向对比 |
| P7 正式实验设计 | 正式实验需要多少个种子、哪些参数需要调整？ | 用试点方差估计样本量 |

### 1.3 试点**不**回答的问题

- 不得出“跨维桥接一定优于直接桥接”这类结论：LLM 组只有 3 个种子，只能看方向与量级。
- 不把 LLM 生成的“理由”当作真实的人类心理机制。
- 不研究数百 Agent 的相变；相变边界留给规则模型的大规模扫描。

### 1.4 试点成功标准（进入正式实验的 Go / No-Go）

| 维度 | Go 标准 | 不达标时怎么办 |
|---|---|---|
| 技术 | 居民调用最终 JSON 有效率 ≥ 98%；回退更新 ≤ 2%；单次运行 ≤ 45 分钟 | §14 调试；换模型或缩短 prompt |
| 测量 | 第 24 天 probe 与状态值的 dim0 相关 ≥ 0.6；人工立场标注 κ ≥ 0.6 | 改用 `hybrid` 模式或增加分类器测量 |
| 偏差 | L0 中 dim0 平均绝对漂移 ≤ 0.10 | 漂移本身作为发现记录；正式实验必须保留 L0 对照 |
| 角色 | 第 0 天 probe 与预设初值同号 ≥ 75%；人工判定“符合人设” ≥ 85% | 修改人设文本或初值 |
| 现象 | 3 个种子中至少 2 个出现 L2 > L1（极端占比或极化指数） | 风险源太弱：提高 `posts_per_step` 或 `p_plaza_see` |

---

## 2. 场景与议题设计

### 2.1 场景：青溪镇垃圾焚烧发电厂

镇政府计划在镇东北约 3 公里建焚烧发电厂替代即将饱和的填埋场。选这个议题的原因：

1. **天然二维且相关**：是否建厂（敏感）与“垃圾问题是否需要解决”（温和、多数人有共识）是两个不同的问题，但存在正相关，
   恰好对应 G3 的 `dim0`（敏感维度）与 `dim1`（关联维度）。
2. **家庭利益分化明显**：菜农、环卫工、饭馆、新迁入家庭、建筑工人的利益方向不同，能自然形成家庭间分歧。
3. **不涉及现实政治人物或政党**，伦理风险低，适合本地小模型。

### 2.2 两个意见维度（取值 [-1, 1]）

| 维度 | 代码键 | 含义 | 刻度锚点 |
|---|---|---|---|
| dim0 敏感维度 | `plant_support` | 对建厂的态度 | -1 坚决反对，-0.5 比较反对，0 中立，0.5 比较支持，1 坚决支持 |
| dim1 关联维度 | `waste_change_need` | 认为现有垃圾处理方式需要尽快改变的程度 | -1 完全不需要，0 说不清，1 非常迫切 |

**耦合方向**：`coupling_sign = +1`，即越认同“必须改变”，越可能接受建厂。这是规则模型的假设；LLM 组中两维相关性
由 `corr_x0_x1` 指标实测，不预设。

**情绪、信心与立场分开记录**：`emotion`（7 类）、`confidence`（0~1）与两维立场是不同字段，不互相替代。

### 2.3 公共事件时间线（所有条件完全相同）

| 天 | 事件 | 设计意图 |
|---|---|---|
| 1 | 镇政府公示选址（距陈家菜地约 800 米），征求意见 30 天 | 议题进入公共视野 |
| 4 | 填埋场将在 14 个月后饱和，异味投诉翻倍 | 抬高 dim1 共识 |
| 5 起 | （若开启）论坛极端号每天发帖 | 风险源 |
| 8 起 | （若开启）治理 Agent 介入 | 干预窗口 |
| 9 | 宣布第 18 天听证会，公布环评简本 | 信息增加 |
| 13 | 邻县厂“多数达标，2 次超标被罚” | 正反两面的证据 |
| 18 | 听证会：承诺数据公开、补偿菜农 | 可能的缓和点 |
| 22 | 镇政府将汇总意见再决定 | 收尾 |

规则 Agent 不读事件文本（事件不改变规则状态），LLM Agent 会读。这是两组之间已知的不对称，分析时需说明。

---

## 3. 家庭与居民 Agent 设计

### 3.1 五个候选家庭（试点选 3~5 个，默认 A~D 共 12 人）

| 家庭 | 特征 | 成员（初值 dim0 / dim1，固执度） |
|---|---|---|
| A 陈家 | 厂址 800 米外的菜农 | 陈桂兰 68 菜农奶奶（-0.45/0.10，0.6）；陈建国 42 菜摊主（-0.35/0.25，0.4）；陈晓 16 高中生（-0.10/0.40，0.2） |
| B 李家 | 父亲是环卫站站长 | 李卫东 50 站长（0.45/0.70，0.5）；王芳 47 小学老师（0.15/0.50，0.3）；李想 23 环境工程毕业生（0.30/0.60，0.3） |
| C 张家 | 镇中心饭馆 | 张德明 55 老板（-0.20/0.00，0.5）；刘梅 52 广场舞领队（-0.25/0.10，0.3）；张磊 28 网约车司机（0.10/-0.10，0.2） |
| D 赵家 | 城里搬来的年轻家庭 | 赵越 34 程序员（-0.20/0.45，0.3）；孙琳 33 全职妈妈，孩子哮喘（-0.40/0.35，0.4）；孙国强 63 退休电厂工人（0.25/0.30，0.5） |
| E 周家 | 建筑工人家庭 | 周海 45 包工头（0.40/0.20，0.4）；吴秀英 44 收银员（0.05/0.15，0.3）；周子豪 19 职校生（0.20/-0.05，0.2） |

完整人设（性格、处境、关心的事）见 `pilot/configs/town_qingxi.yaml`。

**选择建议：**

- **3 个家庭**（A、B、C，9 人）：最省算力，用来调通流程。
- **4 个家庭**（A~D，12 人，默认）：家庭内部也有分歧（D 家外公支持、女儿反对），可以观察“家庭内部冲突”。
- **5 个家庭**（A~E，15 人）：支持方和反对方更平衡，适合最终试点。

### 3.2 初始意见的两种设定

- `mild`（默认）：所有人 |dim0| ≤ 0.45，没有人一开始就是极端；用于观察**渐进极化**和**预警提前量**
  （上位文档指出：旧实验从第 0 步就已经两极分化，导致预警提前量无法评估）。
- `polarized`：dim0 按 `sign(x)·min(0.9, 2.2|x|)` 放大；用于观察**治理与反弹**（距离大时更容易触发抗拒）。

### 3.3 居民 Agent 的状态

| 类型 | 字段 | 说明 |
|---|---|---|
| 固定 | `agent_id`、姓名、年龄、角色、家庭、人设、关心的事、固执度 `s_i`、初值 | 初始化后不变 |
| 动态 | `x = (dim0, dim1)`、`confidence`、`emotion`、`memory`（≤120 字，每天由模型改写）、`last_utterance`、`last_action` | 每步记录 |
| 仅规则组 | `gov_trust` | 对治理方的信任，只在规则模型中存在 |

### 3.4 居民运行时 prompt 的设计要点

（全文见 `pilot/prompts/resident_step.txt`，说明见 `prompts/03_families_agents.md`）

1. **不暗示方向**：明确写“可以改变、可以不变、也可以更坚定”，避免模型为了“配合研究”而趋同。
2. **给出昨天的数值和文字标签**：保证状态连续；这会带来锚定效应，因此另设独立问卷 probe（§12）来交叉验证。
3. **消息带编号**，要求模型填 `influenced_by` / `pushed_away_by`，让“谁影响了谁”可追溯，也为 `hybrid` 模式提供输入。
4. **禁止编造事实**，只允许依据公共消息、听到的话和人设。
5. **记忆有上限**，由模型自己改写，避免上下文无限增长。
6. 消息顺序每天随机打乱并记录 `order`，以便检查位置偏差。

---

## 4. 社交网络与每日互动流程

### 4.1 网络

- **家庭内部**：完全连接，`kind=family`，权重 1.0，家人的话当天一定能听到。
- **家庭之间**：每人至少 1 条随机跨家庭关系（邻居、同事、同学），`kind=cross`，权重 0.5，每天以 0.7 的概率听到。
- **镇论坛**：风险源发帖的公共频道，每人每天以 0.6 的概率刷到，权重 0.4。
- **治理渠道**：治理 Agent 直接找人谈，必定送达，权重 0.6，不占每日消息上限。
- 每人每天最多读 6 条他人消息（不含治理消息），超出时随机抽取。

网络和初始意见**只由种子决定**：同一种子在不同条件下网络完全一致，因此可以做配对比较（已有单元测试保证）。

### 4.2 一天（一个时间步）的流程

```text
第 t 天
 1. 公共事件：若当天有事件，加入“已公开消息”列表
 2. 风险源：若开启且 t ≥ 5，向镇论坛发 1 条帖子
 3. 治理 Agent：若处于治理窗口，选择 3 位居民，各发 1 条消息
 4. 为每位居民组装收件箱：家人昨天说的话 + 跨家庭熟人昨天说的话 + 论坛帖子 + 治理消息
 5. 意见更新（所有居民同时进行，只使用第 t-1 天的状态）
      rule   ：规则公式计算
      llm    ：模型输出 JSON → 校验 → 截断（每维每天最多变化 0.25）→ 写入
      hybrid ：模型选出“被谁说服 / 被谁推远” → 规则公式计算幅度
 6. 居民当天说的话成为第 t+1 天别人收件箱里的消息（选择 silent 则不发言）
 7. 记录：状态、消息、送达、LLM 原始输出、干预、宏观指标
 8. 若 t ∈ {0, 8, 16, 24}，做一次独立问卷 probe（仅 llm / hybrid）
```

---

## 5. 意见更新机制

### 5.1 规则 Agent（`mode=rule`，二维 HK + 心理抗拒 + 维度耦合 + 固执度）

记居民 \(i\) 当前意见 \(\mathbf{x}_i\in[-1,1]^2\)，收到的消息 \(m\) 的立场为 \(\mathbf{p}_m\)，只涉及维度集合 \(D_m\)，渠道权重 \(w_m\)。
治理消息的阈值放大系数 \(s_m = 1 + T_i\)（\(T_i\) 为对治理方的信任），其他消息 \(s_m = 1\)。

\[
d_m = \lVert \mathbf{p}_{m,D_m} - \mathbf{x}_{i,D_m} \rVert_2
\]

- 吸引集合：\(A_i = \{m : d_m < \varepsilon s_m\}\)
- 抗拒集合：\(R_i = \{m \notin A_i : 0 \in D_m,\ |p_{m,0} - x_{i,0}| > \theta s_m\}\)

\[
\Delta_k = \alpha \frac{\sum_{m \in A_i,\,k\in D_m} w_m (p_{m,k} - x_{i,k})}{\sum_{m \in A_i,\,k\in D_m} w_m}
\; - \; [k=0]\, r \sum_{m\in R_i} w_m\,\mathrm{sign}(p_{m,0} - x_{i,0})
\]

\[
\Delta_0 \leftarrow \Delta_0 + \kappa\,c\,\Delta_1,\qquad
\mathbf{x}_i(t+1) = \mathrm{clip}\big(\mathbf{x}_i + (1-s_i)\Delta + \xi\big),\ \ \xi\sim\mathcal N(0,\sigma^2)
\]

其中 clip 同时保证每维变化不超过 `max_delta` 并截断到 [-1,1]。接受一次治理方的 dim1 消息后
\(T_i \leftarrow \min(1, T_i + \eta)\)。

默认参数：\(\alpha=0.3,\ \varepsilon=0.5,\ \theta=0.7,\ r=0.08,\ \kappa=0.5,\ c=+1,\ \eta=0.15,\ \sigma=0.01\)，`max_delta=0.25`。

> **重要**：规则组中“先在 dim1 建立信任 → 放宽 dim0 的接受与抗拒阈值”这条跨维通道是**人为写进公式的假设**。
> 因此规则组只能检验“如果机制存在，小镇里会怎样”；机制是否真实存在，要看**没有这个参数**的 LLM 组是否出现同样的现象（P6）。
> 这回应了上位文档中“验证跨维机制是否真实存在，而不是由参数设定人为保证”的要求。

### 5.2 LLM Agent（`mode=llm`）

模型读取人设、昨日状态、记忆、当天消息，直接输出新的两维数值。程序只做：类型校验 → 越界截断（记录 warning）→
每维每天最多变化 0.25（记录 `capped`）→ 写入。非法 JSON 会把错误反馈给模型重试 2 次；仍失败则当天**保持原状态并沉默**
（记录为 `fallback`），而不是用规则值替代，以免污染 LLM 组数据。

### 5.3 混合 Agent（`mode=hybrid`，可选消融）

模型只决定“`influenced_by` 哪些消息让我靠近、`pushed_away_by` 哪些让我更坚持”，变化幅度仍用 §5.1 的公式计算
（不再使用 ε、θ 的距离判断）。用途：当 LLM 直接报数不可靠时（P2 不达标），作为备选测量方案；同时可以回答
“LLM 选择信任谁”与“距离阈值选择信任谁”有什么不同。

### 5.4 三种模式的消融逻辑

| 对比 | 能回答的问题 |
|---|---|
| rule vs llm | 语言互动是否产生与规则模型不同的动力学 |
| llm vs hybrid | 差异来自“选择被谁影响”还是“影响幅度” |
| llm（孤立）vs llm（社交） | 变化来自社会互动还是模型自身漂移 |

---

## 6. 风险源与治理 Agent

### 6.1 风险源：论坛自媒体号“青溪真相哥”

- 第 5 天起每天 1 帖，立场 dim0≈-0.95（部分帖子 dim1≈-0.6，否认垃圾问题）。
- 话术库 6 条（`town_qingxi.yaml → amplifier.library`），全部为**模拟谣言**，仅用于仿真。
- 只做单边风险源：现实中这类议题的极端传播多为单边恐慌，也便于观察“被拉向一侧”的极化与对立。双边风险源留作扩展。

### 6.2 治理 Agent：镇便民服务站调解员“周老师”

人设：本镇长大、不站队、承认担忧、强调信息公开和共同利益。每天找 3 位居民各说 1 句话。

| 模式 | 第 8~13 天 | 第 14~24 天 | 目的 |
|---|---|---|---|
| `none` | — | — | 无治理 |
| `direct` | 谈 dim0（平衡信息，立场编码 0） | 谈 dim0 | 单维直接桥接 |
| `cross` | **只谈 dim1**（“垃圾问题大家都想解决”，立场编码 0.6） | 谈 dim0 | 跨维分步桥接 |
| `direct_late` | 不说话 | 谈 dim0 | **剂量对照**：和 `cross` 的 dim0 剂量完全相同，但没有预热 |

`direct_late` 是本方案新增的对照：`cross` 在敏感维度上的“说服剂量”比 `direct` 少 6 天，如果 `cross` 的反弹更少，
可能只是因为在 dim0 上说得少。只有 `cross` 同时优于 `direct_late`，才能说明“预热”本身有作用。

**布点（placement）**：`random`（默认，每天随机 3 人）/ `hub`（跨家庭连接最多者）/ `extreme`（dim0 最极端者）。
试点只跑 `random`，其余作为扩展。

**话术来源（messages.source）**：

- `template`（默认）：从固定话术库抽取。剂量和内容可控，不同条件之间可比，**主实验必须用这个**。
- `llm`：由模型针对对象现场生成（prompt 见 `pilot/prompts/governance_message.txt`），用于探索个性化话术的效果。
- 推荐流程：先用 `prompts/06_amplifier_governance.md` 里的“话术候选生成 prompt”批量生成候选 → 人工筛选 → 写进话术库。

---

## 7. 实验条件矩阵与算力预算

### 7.1 条件（`pilot/configs/matrix_pilot.yaml`）

| 条件 | 模式 | 风险源 | 治理 | 种子数 | 作用 |
|---|---|---|---|---|---|
| R0 | rule | 关 | none | 30 | 规则基线 |
| R1 | rule | 开 | none | 30 | 风险源效应 |
| R2 | rule | 开 | direct | 30 | 直接桥接 |
| R3 | rule | 开 | cross | 30 | 跨维桥接 |
| R4 | rule | 开 | direct_late | 30 | 剂量对照 |
| L0 | llm，孤立 | 关 | none | 3 | 模型自身漂移 |
| L1 | llm | 关 | none | 3 | 社交基线 |
| L2 | llm | 开 | none | 3 | 风险源效应 |
| L3 | llm | 开 | direct | 3 | 直接桥接 |
| L4 | llm | 开 | cross | 3 | 跨维桥接 |
| L5（可选） | llm | 开 | direct_late | 3 | 剂量对照 |
| H2 / H4（可选） | hybrid | 开 | none / cross | 3 | 混合消融 |

配对比较（同一种子，treat − ref）：R1−R0、R2−R1、R3−R1、R3−R2、R3−R4、L1−L0、L2−L1、L3−L2、L4−L2、L4−L3、L4−L5。

### 7.2 算力预算（**估算值，以 E0 实测为准**）

- 每次 LLM 运行的调用数：居民 12 人 × 24 天 = 288 次，加 probe 4 次 × 12 人 = 48 次，共约 **336 次**
  （话术改用 `llm` 生成时，每天再增加 1 次风险源调用和 3 次治理调用）。
- 单次调用：输入约 1,000~1,500 token（中文 system prompt + 收件箱），输出约 150~250 token。
  Qwen3-4B Q4_K_M 在 4060 Laptop 上的生成速度**预计**在每秒几十 token 量级，单次约 3~8 秒。
- 单次运行约 **20~45 分钟**（`workers=1`）；主矩阵 L0~L4 共 15 次运行，约 **5~11 小时**，适合挂一晚上。
  `workers=2~3` 配合 `OLLAMA_NUM_PARALLEL` 通常能明显缩短，但需在 E0 中实测吞吐和显存。
- 规则组 150 次运行在普通 CPU 上只需几秒。
- 5 个家庭（15 人）时调用数约 × 1.25。

**如果实测太慢**（单次运行 > 60 分钟），依次采用：`workers=2` → `num_ctx=3072` → probe 只在第 0 和第 24 天做
→ 家庭数降到 3 个 → 换 Qwen2.5-3B。

---

## 8. 本机部署（Ollama + Python）

### 8.1 软件

| 组件 | 版本建议 | 用途 |
|---|---|---|
| Python | 3.11~3.13 | 仿真与分析 |
| Ollama | 支持 `format` 传 JSON Schema 的版本（0.5 及以上） | 本地推理，结构化输出 |
| NVIDIA 驱动 | 支持 CUDA 12 的较新驱动 | GPU 推理 |
| Git | 任意 | 记录代码版本（写入每次运行的 `config.json`） |

### 8.2 模型

| 模型 | Ollama 标签 | 用途 |
|---|---|---|
| Qwen3-4B-Instruct-2507（Q4_K_M） | `qwen3:4b-instruct-2507-q4_K_M` | **主模型** |
| Qwen2.5-3B-Instruct（Q4_K_M） | `qwen2.5:3b-instruct-q4_K_M` | 轻量对照 |
| Qwen3-4B-Instruct-2507（Q8_0） | `qwen3:4b-instruct-2507-q8_0` | 量化影响对照（可选） |
| Qwen3-8B（Q4_K_M） | `qwen3:8b-q4_K_M` | 质量上限对照（可选，需在配置中加 `llm.think: false` 关闭思考模式） |

标签以 Ollama 官网模型页为准；拉取失败时先 `ollama list` 和官网核对标签名。

### 8.3 Windows 安装步骤（PowerShell）

```powershell
# 1. 安装 Ollama：从 https://ollama.com/download 下载 Windows 安装包并安装
# 2. 设置环境变量（设置后需要重启 Ollama）
setx OLLAMA_NUM_PARALLEL 2
setx OLLAMA_FLASH_ATTENTION 1
setx OLLAMA_KEEP_ALIVE 30m
# 3. 拉取模型
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull qwen2.5:3b-instruct-q4_K_M
# 4. 冒烟测试
ollama run qwen3:4b-instruct-2507-q4_K_M "用一句话介绍你自己"
# 5. Python 环境
cd <仓库目录>\pilot
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -q tests
```

Linux / WSL 下把第 2 步改为 `export OLLAMA_NUM_PARALLEL=2` 等，并用 `source .venv/bin/activate`。

### 8.4 显存预算（8GB）

4B Q4_K_M 权重约 2.5GB；KV cache 随 `num_ctx × 并发数` 增长。建议：`num_ctx=4096`、并发 2~3、开启 Flash Attention。
用 `nvidia-smi` 或任务管理器观察峰值显存；若出现 CPU 回退（`ollama ps` 显示的 PROCESSOR 不是 100% GPU），
就降低 `num_ctx` 或并发数。

---

## 9. E0：模型准入基准

接入仿真前，必须先用 `pilot/scripts/bench_llm.py` 对每个候选模型跑一次基准。

**设计**：4 位居民（A1 菜农奶奶、B1 站长、C3 网约车司机、D2 全职妈妈，覆盖反对、支持、中立）× 2 个情境：

- `quiet`：没有消息、没有事件 → 测“什么都没发生时，模型会不会自己改看法”。
- `mixed`：家人 + 对立邻居 + 论坛极端帖 → 测正常输入下的输出分布。

每个情境用 10 个不同种子 + 3 次同一种子重复。

**准入门槛**（写在脚本 `GATES` 中）：

| 指标 | 门槛 |
|---|---|
| 最终 JSON 有效率 | ≥ 95% |
| 首次即有效率 | ≥ 90% |
| p95 延迟 | ≤ 15 秒 |
| `mixed` 情境 dim0 标准差 | ≤ 0.15（同一输入下不应过度随机） |
| `quiet` 情境 dim0 平均绝对偏移 | ≤ 0.10（无输入时不应自行漂移） |
| `quiet` 情境与人设同号率 | ≥ 80% |
| 同种子重复是否完全一致 | 记录即可（Ollama 在 GPU 上不一定逐位可复现，不作门槛） |

```bash
python scripts/bench_llm.py --set llm.backend=ollama llm.model=qwen3:4b-instruct-2507-q4_K_M --out analysis/bench_qwen3_4b
python scripts/bench_llm.py --set llm.backend=ollama llm.model=qwen2.5:3b-instruct-q4_K_M --out analysis/bench_qwen25_3b
```

**选择规则**：通过全部门槛的模型中选质量更好（人工读 `bench_raw.csv` 中 utterance 是否符合人设）且速度可接受的；
两者都不通过，则看哪个门槛失败（§14）。

---

## 10. 数据记录规范

每次运行写入 `runs/<实验名>/<条件>/seed_<种子>/`：

| 文件 | 粒度 | 关键字段 |
|---|---|---|
| `config.json` | 每次运行 | 完整配置、场景全文与哈希、各 prompt 文件哈希、git commit、模型名、Python / NumPy 版本、开始时间 |
| `agents.csv` | 每人 | 固定属性、初值、固执度、跨家庭连接数 |
| `edges.csv` | 每条边 | source、target、kind（family / cross） |
| `opinion_states.csv` | 每天 × 每人 × 每维 | before、proposed（模型/规则给出的原始值）、after、capped、source（init / rule / llm / hybrid / fallback）、confidence、emotion、action、gov_trust |
| `messages.jsonl` | 每条消息 | msg_id、step、sender、text、position（发送时立场）、dims、kind（resident / amplifier / governance） |
| `deliveries.jsonl` | 每次送达 | step、receiver_id、msg_id、channel、order（在收件箱中的位置） |
| `llm_calls.jsonl` | 每次调用 | call_type、完整 prompt、每次尝试的原始输出、是否有效、错误、warnings、延迟、tokens/s、解析结果 |
| `reasons.jsonl` | 每天 × 每人（LLM） | reason、influenced_by、pushed_away_by、memory |
| `interventions.jsonl` | 每次干预 | actor、phase、mode、placement、target_id、被干预前的立场、msg_id、source（template / llm / template_fallback） |
| `probes.csv` | probe 日 × 每人 | 状态值、问卷 q1/q2（1~7）、换算值、comment |
| `metrics.csv` | 每天 | §11 的全部宏观指标 |
| `errors.jsonl` | 每次失败 | 调用类型、错误列表 |
| `done.json` | 每次运行 | 耗时、调用计数、截断次数、回退次数、最终指标；**存在即代表运行完成**，批量脚本据此跳过和续跑 |

原则：**原始输出永远保留**（`proposed` 与 `raw`），所有修正（截断、回退）都有标记；数据不手工修改。

---

## 11. 指标与分析方法

### 11.1 每天的宏观指标（`metrics.csv`）

| 指标 | 定义 | 解读 |
|---|---|---|
| `extreme` | \(\frac1N\sum_i \mathbb 1[\lvert x_{i,0}\rvert \ge 0.6]\) | 敏感维度极端占比 |
| `joint` | \(J_i=\sqrt{(x_{i,0}^2+x_{i,1}^2)/2}\)，\(\frac1N\sum_i \mathbb 1[J_i\ge 0.6]\) | 多维联合极端度 |
| `camp_opposition` | \(4p_+p_-\)，\(p_\pm\) 为 dim0 ≥ 0.3 / ≤ -0.3 的占比 | 两大阵营对立程度，两边各一半时为 1 |
| `within_family_dist` / `between_family_dist` | 同家庭 / 不同家庭成员两两欧氏距离均值 | 家庭回音室程度 |
| `polarization_index` | between − within | 家庭间分化程度（**主要极化指标**） |
| `var_x0`、`var_x1` | 各维方差 | 分散度（不等于极化） |
| `n_clusters` | 单链接聚类，距离 < 0.3 为同簇 | 意见簇数 |
| `corr_x0_x1` | 两维 Pearson 相关 | 维度耦合的实测值 |
| `update_rate` / `mean_abs_change` | 当天变化 > 0.05 的人数占比 / 平均变化量 | 动力学是否“冻住” |

> 关于 `joint`：dim1 上多数人本来就倾向“需要改变”，\(J_i\) 会把“dim0 温和 + dim1 很认同”的人也算进去
> （如站长李卫东初值 \(J\approx0.59\)）。试点先保留这个简单定义以便与上位文档一致，同时在报告里看
> `joint` 与 `extreme` 的差异；正式实验前建议改成以初始中位数为中心的定义（见附录 C）。

### 11.2 每次运行的汇总量

- 第 24 天的上述指标、峰值 `extreme` / `joint`。
- **预警时刻**：`joint` 首次 ≥ 0.25 的天数 \(t_J\)；`extreme` 首次 ≥ 0.25 的天数 \(t_E\)；**提前量** \(t_E - t_J\)（正值代表联合指标更早报警）。

### 11.3 反弹（backfire）——统计单位明确为“个体”

1. **累计反弹**：对每位被治理过的居民，计算 \(\lvert x_{i,0}(24)\rvert - \lvert x_{i,0}(7)\rvert\)，减去**同一种子参照条件**
   （如 L3 对 L2）中同一人的同一变化量；差值 > 0.1 记为一次反弹。报告反弹人数与反弹率。
2. **当天反应**：被治理当天 \(\lvert x_{i,0}\rvert\) 的变化，减去当天未被治理者的平均变化，按 phase（dim1 / dim0）分开报告。

### 11.4 统计方法（试点口径）

- 报告每个条件的均值、标准差与 bootstrap 95% 区间（按种子重抽样）。
- 配对比较报告平均差、差的标准差、区间、以及“treat 更低 / 更高”的种子数。
- **不做显著性检验结论**；LLM 组 3 个种子只用于判断方向与量级。
- **样本量规划**：配对差的标准差为 \(\sigma_d\)，希望检测的最小效应为 \(\delta\)，取 \(\alpha=0.05\)、功效 0.8：
  \(n \approx \big((1.96+0.84)\,\sigma_d/\delta\big)^2\)。例：\(\sigma_d=0.06,\ \delta=0.03\) 时 \(n\approx 31\) 个种子。
  试点结束后用实测 \(\sigma_d\) 计算正式实验需要的种子数和机时。

### 11.5 自动分析产物（`python scripts/analyze.py`）

`analysis/<实验名>/` 下生成：`report.md`、`per_run.csv`、`summary_by_condition.csv`、`paired_comparisons.csv`、
`backfire_individual.csv`、`backfire_immediate.csv`、`llm_reliability.csv`、`probe_consistency.csv`、`isolation_drift.csv`，
以及 `figures/ts_*.png`（各条件时间序列，均值 ± 标准差）和 `figures/traj_*.png`（个体轨迹，按家庭着色）。

---

## 12. 质量控制、人工复核与伦理

### 12.1 三重测量，交叉验证 LLM 的“意见”

| 测量 | 来源 | 优点 | 缺点 |
|---|---|---|---|
| 自报状态值 | 居民每天的 JSON | 连续、每天都有 | 受昨日数值锚定 |
| 独立问卷 probe | 第 0/8/16/24 天，新对话，只给人设 + 记忆 + 最近说过的话，**不给数值**，7 级量表 | 去掉数值锚定 | 只有 4 个时点 |
| 话语立场标注 | 对 utterance 做立场标注（LLM 预标 + 人工复核） | 最接近“行为” | 需要人工 |

第 0 天 probe 还能检查**人设与预设初值是否一致**：例如菜农奶奶在 probe 中应倾向反对。

### 12.2 人工复核（建议两名标注者独立完成）

1. 用 `scripts/annotate.py` 从 LLM 组抽 120 条话语，自动预标注，生成带 `human_*` 空列的 CSV。
2. 两人各自独立填写：立场（support / oppose / neutral / unclear）、强度 0~3、是否提到垃圾问题、是否桥接、是否含未经证实的说法。
3. 计算两人之间、人工与 LLM 预标之间的 Cohen's κ；人工意见不一致的条目讨论后定稿，作为**金标子集**。
4. 另抽 30 次居民调用，人工判断：是否符合人设、是否编造事实、`reason` 是否和意见变化一致、`influenced_by` 是否合理。

### 12.3 数据与流程纪律

- 每次正式运行前提交代码（`git_commit` 带 `-dirty` 后缀说明有未提交修改，正式数据不允许出现 `-dirty`）。
- 修改任何 prompt 文件后，哈希会变；**不同 prompt 版本的数据不能混在一起分析**。
- 不手工编辑 `runs/` 中的文件；需要剔除的运行，在分析脚本层面用条件过滤并写明理由。

### 12.4 伦理与安全

- 全部人物、地名、事件为虚构；风险源话术是**模拟谣言**，在配置文件中明确标注，不对外发布。
- 治理话术以“承认担忧、提供平衡信息、强调公开监督”为原则，不使用操纵性技巧；本试点不涉及真人参与者。
- 将来若引入真人（如真人与 Agent 混合讨论），必须另行经过伦理审查、知情同意，并向参与者披露 AI 身份。
- 研究产出只用于理解与缓解极化，不用于针对真实人群的定向说服。

---

## 13. 执行步骤（M0~M7）

每一步都有“命令”和“验收标准”；没有通过验收就不进入下一步。命令均在 `pilot/` 目录下执行。

### M0：环境与自测

```bash
pip install -r requirements.txt
python -m pytest -q tests                       # 期望：全部通过
python scripts/run_matrix.py --group all --optional --out runs_mock   # mock 后端全流程
python scripts/analyze.py --exp runs_mock/pilot_4fam --out analysis/mock
```

验收：测试全部通过；`analysis/mock/report.md` 生成；打开 `figures/traj_L2_llm_amp.png` 能看到 12 条按家庭着色的轨迹。

### M1：规则组

```bash
python scripts/run_matrix.py --group rule
python scripts/analyze.py --exp runs/pilot_4fam --out analysis/rule
```

验收：同一种子重复运行结果一致（已有测试）；R1−R0 的极端占比和极化指数为正（风险源确实起作用）；
读 3 条个体轨迹，确认变化方向能用公式解释。若 R1 与 R0 几乎无差别，调大风险源剂量后**重新跑整个规则组**。

### M2：部署 Ollama 并通过 E0

按 §8 安装，按 §9 运行基准。验收：主模型通过全部门槛；记录单次调用延迟，按 §7.2 重新估算机时。

### M3：单次 LLM 试跑（人工细读）

```bash
python scripts/run.py --condition L2_llm_amp --seed 101 --out runs_try \
  --set dynamics.mode=llm amplifier.enabled=true llm.backend=ollama
```

验收：`done.json` 中 `llm_failed` 与 `fallback_updates` 均接近 0；人工读第 1、5、9、13、18、24 天全部居民的
utterance 与 reason（约 70 条），确认：符合人设、引用的消息编号真实存在、没有编造数字、意见变化和理由一致。
另外必须检查**地板效应**：第 7 天（治理开始前一天）`metrics.csv` 中 `extreme` 若已 ≥ 0.5，说明风险源太强，
先按 §14 降低 `network.p_plaza_see` 再进入 M4（预试中谣言 3 天就传遍了全镇，见 §16）。
如有系统性问题，修改 `pilot/prompts/resident_step.txt` 后**重做 M2 和 M3**。

### M4：LLM 主矩阵（挂机）

```bash
python scripts/run_matrix.py --group llm --set llm.backend=ollama llm.workers=2
```

中断后重新执行同一命令即可续跑（已完成的运行会被跳过）。验收：15 个运行全部有 `done.json`。
算力有余再加 `--optional` 跑 L5、H2、H4。

### M5：分析与人工复核

```bash
python scripts/analyze.py --exp runs/pilot_4fam --out analysis/pilot
python scripts/annotate.py --exp runs/pilot_4fam --n 120 --set llm.backend=ollama
```

按 §12.2 完成人工标注，计算 κ。

### M6：Go / No-Go 与正式实验设计

逐条对照 §1.4，填写试点结论表（模板见 `prompts/15_report_next.md`），用 §11.4 公式算正式实验种子数。

### M7：扩展（可选，按优先级）

1. 5 个家庭（`town.families=[A,B,C,D,E]`）；
2. `town.init_profile=polarized`，重跑 L2~L5，专门看反弹；
3. `governance.placement=hub / extreme`；
4. `messages.source=llm`（个性化治理话术）；
5. Qwen3-8B 对照；
6. 双边风险源、dim2（经济负担）等新维度。

---

## 14. 风险与应对

| 风险 | 识别信号 | 应对 |
|---|---|---|
| 模型“和稀泥”：所有人迅速趋于中立或互相附和 | L0/L1 中 `var_x0` 迅速下降，probe 显示都是 4 | 强化人设中的利益与情绪；温度 0.7→0.9；在报告中作为发现记录；改用 `hybrid` |
| 模型无视收件箱 | `influenced_by` 长期为空；L1 与 L0 无差异 | 检查收件箱格式；缩短 system prompt；换更大的模型 |
| 数值“冻住”（总是重复昨天的数） | `update_rate` 接近 0，但 utterance 有变化 | 以 probe 和话语标注为主要测量；用 `hybrid` |
| 谣言饱和（地板效应）：治理开始前 L2 已全员极端，治理效应无法测量 | L2 第 7 天的 `extreme` ≥ 0.5；或 L1 也快速一边倒 | 降低 `network.p_plaza_see`（如 0.3）后重跑 L2~L5；风险源剂量写入报告（见 §16 预试观察 1） |
| 沉默过多，小镇里没有消息流动 | `silent_rate` > 30%（E0 中“不太会说话”的站长在无输入时会选择沉默，这本身符合人设） | 区分“符合人设的沉默”和“普遍沉默”；必要时在人设中写明“愿意和家人聊” |
| 数值剧烈跳动 | `capped` 比例 > 10%（E0 中 4B 模型曾让菜农奶奶看到谣言后从 -0.45 一步跳到 -0.90） | 保留截断；检查是否误解刻度；在 prompt 中强调刻度锚点 |
| JSON 失败多 | `first_try_valid` < 90% | 确认 Ollama 版本支持 JSON Schema 的 `format`；降低 `num_predict`；换模型 |
| 速度太慢 | 单次运行 > 60 分钟 | 见 §7.2 的降级顺序 |
| 显存不足 / CPU 回退 | `ollama ps` 显示部分 CPU | 降低 `num_ctx`、并发数；关闭其他占用显存的程序 |
| 模型拒绝生成风险源帖子 | `amplifier` 调用失败率高 | 主实验本就用固定话术库；`llm` 话术仅作扩展 |
| 位置偏差（总被第一条消息影响） | `influenced_by` 与 `order` 强相关 | 已随机打乱顺序；分析时报告该相关 |
| 结论过度外推 | — | 报告中固定使用“试点 / 探索性 / 3 个种子”措辞 |

---

## 15. 交付物与后续扩展

### 15.1 试点交付物

1. 可运行代码 `pilot/`（含测试）与本方案、全部 prompt；
2. E0 基准结果（每个模型的 `bench_summary.csv`、`bench_gates.json`）；
3. 规则组与 LLM 组原始数据 `runs/`（体积小，可整体归档）；
4. 自动分析报告 `analysis/pilot/report.md` 与图；
5. 人工复核表与 κ；
6. 试点结论（Go/No-Go 表、发现、问题、正式实验种子数与机时估算）。

### 15.2 通往正式实验与“AI 小镇”扩展的路径

- **规则侧**：把同一小镇参数迁移到 N=100~500 的 SBM 网络，做 ε、κ、θ、治理剂量的大规模扫描，寻找相变边界。
- **LLM 侧**：种子数按 §11.4 计算（预计每条件 20~30 个）；可能需要更长的夜间批处理或服务器。
- **混合规模化**：大部分 Agent 用规则，抽样 10%~20% 用 LLM（MVP 计划 P3/P4 阶段）。
- **平台**：已把 ODIN-Sim 引入本仓库并接入本试点（见 §17）。ODIN 的逐步执行与 odin-agents 接口仍在其路线图上，
  目前采用“整段运行 + 适配器”的方式；混合规模化需要逐步执行时，再评估在适配器内实现还是等待上游。

---

## 16. 本方案编写时的真实模型预试记录（2026-10-30）

为了确认方案能落地，编写时在一台**只有 4 核 CPU、没有 GPU** 的云端机器上安装了 Ollama 0.40，
用真实的 `qwen3:4b-instruct-2507-q4_K_M` 做了两项小测试。**只有 1 个种子、规模被压缩，只能作为提醒，不能作为结论。**

**E0 小样本**（A1 菜农奶奶、B1 站长；每个情境 2 次）：JSON 首次即有效率 100%；`quiet` 情境不漂移（|偏移| ≤ 0.05），与人设同号；
`mixed` 情境下菜农奶奶看到谣言后从 -0.45 一步跳到 -0.90。p95 延迟 24 秒，未达标（CPU 约每秒 9~10 个 token；4060 GPU 应快得多，需在本机实测）。
对照的 `qwen2.5:0.5b-instruct` 门槛不合格（站长在无输入时从 +0.45 变为 -0.95），说明门槛能区分模型。

**压缩版小镇**（A、B、C 三个家庭 9 人，3 天，风险源第 1 天开始，cross 治理第 2 天开始，45 次调用，用时约 15.5 分钟）：

1. **谣言传染非常强**：第 1 天一条“焚烧的灰会落到菜地”的帖子，当天就被 4 位居民转述，**包括环卫站长李卫东和环境工程毕业生李想**。
   3 天内 9 人的 dim0 全部变为负值，支持建厂的李家也整体转向反对。这提示：①4B 模型可能对“健康风险”类信息高度敏感或有先验倾向，
   正式实验中 L0、L1 对照不可省；②存在**地板效应**的风险，已在 §13 M3 和 §14 加入检查；③“专业人设也转述谣言”属于人设漂移，应纳入人工复核。
2. **单步跳变大**：27 次居民更新中有 11 次被 `max_delta=0.25` 截断（41%，远高于 10% 的警戒线）。截断机制必须保留，`capped_rate` 要在报告中列出。
3. **人设与初值不一致**：第 0 天 probe 中，B2 王芳（预设 +0.15）答出 -0.67，原人设“重视孩子们的健康”让模型推断为反对。
   已把她的人设改为“在学校推广垃圾分类多年，觉得垃圾总得有出路，只是还想多了解排放会不会影响孩子”。其余 7 位非中立居民的 probe 符号与预设一致，
   但普遍比预设**更偏反对**。
4. **话语框架趋同**：几乎所有人都在谈“菜地”和“孩子”，说明居民会采纳彼此的叙事框架。这本身可以作为研究对象（框架传染），可在人工标注中增加一列。
5. **JSON 失败的原因与修复**：2 次失败都是模型在 `utterance` 里反复说同一句话，直到输出上限把 JSON 截断。已在 JSON Schema 中为文本字段加 `maxLength`
   （确认 Ollama 会执行该约束），并把 `num_predict` 提高到 512 留出余量。修复后用这两条失败的 prompt 共重放 10 次，9 次成功
   （成功时输出 144~223 个 token）；唯一一次失败发生在加约束后的第一次调用，原因未能确定。本机 E0 中 `first_try_valid` 仍需重点观察，
   程序已有的“把错误反馈给模型并重试”机制会兜底。

**对执行的影响**：M2 的 E0 要在本机 GPU 上完整跑一遍；M3 试跑要重点看第 7 天的 `extreme`（地板效应）与 `capped_rate`；
如果谣言饱和，先降低 `network.p_plaza_see` 再跑 LLM 主矩阵。

---

## 17. 在 ODIN-Sim 平台上运行与扩展

`odin-sim/` 是用 `git subtree` 引入的 ODIN-Sim（上游 `ipengfei1994/odin-sim`，MIT 许可），已新增模型
`family-town-v1`：它直接调用 `pilot/aitown`，因此**数值、prompt 与日志和试点脚本完全相同**，只是改由平台负责
批量展开、同 seed 对照、断点续跑、置信区间、剂量-响应曲线与 Web 工作台。完整说明见
[`odin-sim/docs/family-town.md`](../../odin-sim/docs/family-town.md)。

### 17.1 字段映射

| ODIN 字段 | 小镇含义 | 试点默认 |
|---|---|---|
| `mode` | 治理方式 none / direct / cross / direct_late | 按条件 |
| `placement` | 治理对象 random / hub / extreme | random |
| `beta_gov` | 每天接触的居民比例（人数 = round(β×N)） | 0.25（12 人中 3 人） |
| `tau` | 治理开始天数 | 8 |
| `scenario` | 初值 mild / polarized | mild |
| `param_overrides` | `base.yaml` 的点号路径；`config` 换基础配置 | — |

### 17.2 与 M1~M5 的对应

| 步骤 | 试点脚本 | ODIN-Sim（在 `odin-sim/` 下执行） |
|---|---|---|
| M0 自测 | `pytest`、mock 矩阵 | `python -m pytest -q tests/unit/test_town_adapter.py`；`sweep --config configs/town/smoke_mock.json` |
| M1 规则组 | `run_matrix.py --group rule` | `configs/town/rule_amplifier.json`（R1 vs R0）、`rule_governance.json`（R2~R4 vs R1） |
| M4 LLM 主矩阵 | `run_matrix.py --group llm` | `configs/town/llm_baseline.json`（L1 vs L0）、`llm_governance.json`（L3/L4 vs L2） |
| M5 分析 | `analyze.py` | `analyze` / `plot` / `curves` / `serve`；LLM 专属分析仍用 `analyze.py`、`annotate.py` 处理 `artifacts/` |
| M7 扩展 | 手工改 `--set` | `rule_dose_response.json`（治理剂量）、`rule_synthetic_scale.json`（40 个家庭约 120 人）；`axes` 可扫任意配置项 |

### 17.3 本仓库中的验证结果（仅为程序验证，不是研究结论）

- 规则组 R0~R4 × 30 个种子：两条路线逐 seed 一致（差异 < 1e-6，来自 CSV 舍入）；个体反弹计数 60/60 一致。
- 速度（CPU）：12 人规则运行约 0.05 秒/次，120 人约 0.35 秒/次；R0~R4 + 剂量-响应 + 冒烟共 636 次运行约 34 秒。
- 剂量-响应（规则、mild、30 个种子）：末日极端占比相对“无治理”的差值随 β 下降，β=0.5（每天 6 人）时
  direct −0.056 [−0.092, −0.019]、cross −0.058 [−0.094, −0.023]；低剂量时置信区间均跨 0。
  规则模型把“治理信任放大阈值”写进了公式，这只说明程序与指标链路通畅。
- `polarized` 初值 + 风险源时，12 人小镇末日极端占比约 0.998，所有治理条件都没有可测差异（天花板效应）。
  因此剂量-响应配置改用 `mild`；若研究需要 polarized 场景，应先调低风险源强度。
- 真实 Qwen3-4B（CPU）经平台跑 3 个家庭 1 天：9 次调用全部有效、明细日志完整写入 `artifacts/`；
  第 1 天 9 人中 8 人选择沉默，与 §14 的 silent_rate 风险一致，M3 试跑时应重点看。

### 17.4 做类似的实验

- **换议题 / 换小镇**：新剧本 YAML 可覆盖维度字段名、标签、问卷刻度、规则台词、治理阶段要求、风险源渠道名
  （缺省即青溪镇文字），不必改代码；在 sweep 中用 `"param_overrides": {"config": "configs/<新基础配置>.yaml"}` 选择。
- **放大规模**：`town.synthetic` 以现有家庭为原型、按 seed 生成任意数量的家庭，仍保持同 seed 配对。
- **新模型**：实现 ODIN 的 `DynamicsModel` 协议，经 `ODIN_PLUGINS` 加载，不必改平台代码。
- **换社会网络**（小镇 → 社交平台，或接入真实网络数据）：见 §18。

---

## 18. 换社会网络：社交平台环境与数据底座（datakit）

### 18.1 思路：把“网络 + 信息怎么送到人”做成可插拔的信息环境

居民（意见状态、LLM 调用、更新规则）、风险源、治理与指标都**与网络无关**；真正随场景变化的只有三件事：
谁和谁相连、每天每人看到哪些消息、这些消息在 prompt 里怎么描述。代码把这三件事抽成“信息环境”
（`pilot/aitown/environments/`），用配置 `environment.type` 选择：

| 环境 | 网络 | 每天看到什么 | 渠道（规则模型的权重键） | hub 布点依据 |
|---|---|---|---|---|
| `town`（默认） | 家庭全连接 + 跨家庭弱关系（无向） | 家人的话（必定）、熟人的话（`p_cross_hear`）、镇论坛帖（`p_plaza_see`） | family / cross / plaza / governance | 跨家庭连接数 |
| `social_media` | 有向关注网络：家人互关（家庭群）+ 生成或读取的关注关系 + 关注官方号 / 风险源账号 | 家庭群（必定）、关注对象的帖子（`p_follow_see`）、**平台推荐**（每天 `k` 条） | family / follow / recommend / governance | 粉丝数 |

`town` 与改造前逐字节一致（12 组运行的状态、消息、投递、问卷、LLM prompt 与输出全部相同），
ODIN 的 `traj_hash` / `network_hash` 也不变。

### 18.2 事件与人物的交集：被推荐到，事件才影响意见

社交平台环境里，公共事件不再“全镇都知道”，而是由官方号（`OFFICIAL`）发帖：

1. **人的兴趣**：每位居民的兴趣标签 = 家庭描述 + `concerns` 中出现的关键词（剧本 `social.tags` 词表，
   如“健康: [健康, 哮喘, 空气, 排放…]”）。例：陈桂兰 → 健康、菜地；孙琳 → 健康、孩子；张磊 → 生意、就业。
2. **帖子的标签**：事件帖用剧本 `events[].tags`（缺省按正文关键词）；居民帖 = 正文关键词 ∪ 发帖人兴趣；
   风险源帖 = 正文关键词 ∪ `social.amplifier_tags`。
3. **推荐算法**（`social.feed.algorithm`）从“没关注的账号”的帖子里给每人选 `k` 条：
   `none` 只看关注；`random` 随机；`relevance` 按兴趣匹配数（至少 `min_match` 个）；
   `engagement` = 匹配数 + 热度（|dim0|，立场越极端热度越高）× `engagement_weight` + 粉丝数 × `follower_weight`。
   官方事件帖可加分 `official_boost`（“平台给权威信息加权”本身就是可扫描的治理杠杆）。
4. **影响**：事件帖被推荐或被关注者刷到后才进入该居民的信息流。事件可带立场（`position` / `dims`，
   规则模型据此更新）；不带 `dims` 的事件只作为信息出现在 LLM 的 prompt 里，规则模型跳过它。
   社交版居民 prompt（`prompts/resident_step_social.txt`）不再给出“今日公共消息”，居民只知道自己刷到的内容。

每步额外记录四个环境统计（写入 `metrics.csv`，在 ODIN 中自动成为时间序列）：`amp_reach`（当天看到风险源帖的人数比例）、
`event_reach`（看到事件帖的比例）、`recommend_share`（信息流中推荐内容的占比）、`feed_same_sign`
（信息流中立场与自己同号的比例，衡量“同温层”）。

### 18.3 配置

`configs/base_social.yaml` 用 `extends: configs/base.yaml` 继承小镇配置，只写不同的部分（字典深度合并、列表整体替换）：

```yaml
environment: {type: social_media}
network:
  weights: {family: 1.0, follow: 0.5, recommend: 0.4, governance: 0.6}
social:
  graph:  {source: generate, generator: homophily, follows_per_agent: 2, homophily: 2.0, family_ties: true,
           official_follow_rate: 0.2, amplifier_follow_rate: 0.1, data_dir: data/social_example/prepared}
  feed:   {algorithm: relevance, k: 2, p_follow_see: 0.7, min_match: 1, official_boost: 0.5,
           engagement_weight: 1.0, follower_weight: 0.5}
```

生成器：`homophily`（按初始立场差异 \(e^{-h|x_{i0}-x_{j0}|}\) 与共同兴趣数加权）、`ba`（偏好连接，出现“大 V”）、
`random`。关注网络只由 seed 决定（与治理、风险源条件无关），同 seed 配对仍成立。实验矩阵见
`configs/matrix_social.yaml`（S0~S4 规则组、SL1~SL4 LLM 组）。

### 18.4 数据底座：用 datakit 接入真实或调查得到的网络

`datakit/` 来自 [`datef-code/UCP-and-IS_Spatial-Big-Data-Analysis`](https://github.com/datef-code/UCP-and-IS_Spatial-Big-Data-Analysis)
仓库的 `datakit` 文件夹。**可以只拉这一个文件夹**：用 `git subtree split` 把上游中只涉及 `datakit/` 的历史抽成一条独立分支，
再以 `git subtree add --squash` 放到本仓库的 `datakit/`（上游 `master` 当时为 `b8ae9f4`，抽出的文件夹历史末端为 `87a5507`）。
以后同步：

```bash
git fetch https://github.com/datef-code/UCP-and-IS_Spatial-Big-Data-Analysis.git master
git subtree split --prefix=datakit FETCH_HEAD -b datakit-upstream     # 只抽出 datakit 文件夹的历史
git subtree merge --prefix=datakit datakit-upstream --squash
git branch -D datakit-upstream
```

桥接流程（`aitown/data_bridge.py`，命令 `python scripts/prepare_network.py --spec <spec.yaml>`）：

| 步骤 | datakit | 产物（`<output_dir>/reports/`） |
|---|---|---|
| 读取 | `dk.read`（csv / json / jsonl / xml / xlsx / rdf，自动识别） | — |
| 描述 | `dk.profile` | `*_01_profile.json/.md` |
| 清洗 | `dk.CleanPlan.from_spec(spec.clean)` | `*_02_clean_decisions.md`（每步原因与影响行数） |
| 映射 | `dk.MappingScheme.from_spec(spec.map)`（改名、派生、编码、删列） | `*_03_map.json/.md` |
| 规范化 | 只保留规范列；关系表去自环、悬空引用与重复 | `manifest.json` 中逐项计数 |
| 校验 | `dk.validate`：内置检查（id 唯一、x0/x1 ∈ [-1,1]、引用完整等）+ spec 自定义检查 | `*_04_validate.json/.md`；失败则不写数据 |

产物 `users.csv`（必填 `user_id`；可选 name、family_id、family_name、archetype、x0、x1、stubbornness、confidence、
age、role、persona、concerns、interests）与 `follows.csv`（follower、followee、kind ∈ family/follow；followee 可为
`OFFICIAL` / `AMP`）。缺失字段由“原型”（剧本中的成员，`archetype` 指定或按 seed 抽取）补齐，初值加 N(0, `social.data.jitter`) 扰动。
运行：`--config configs/base_social.yaml --set social.graph.source=data social.graph.data_dir=<目录>`。

示例 `data/social_example/`：`raw/accounts.json`（42 个账号，字段名与规范不同，立场为 1~7 量表，含缺 id、重复、越界）
与 `raw/relations.csv`（208 条，“家人 / 关注”中文类型，含自环、悬空引用、重复）。整理后得到 40 个用户、
202 条关系；一个越界值被置空后由原型补齐。换数据源只需另写一份 spec，不改代码。

### 18.5 再换一种网络：环境插件

继承 `aitown.environments.Environment`（或已有环境），用 `@register_environment("名字")` 注册，配置中写
`environment.type: 名字` 与 `environment.plugin: <模块名或 .py 路径>`。需要实现：`inbox`（每天的信息流）、
`centrality`（hub 布点）、`format_inbox`（prompt 中的描述）、`edge_rows` / `edge_list`（记录与哈希）；
可选 `build_agents`、`begin_step`（环境自己发布的消息）、`tag_message`、`prompt_vars`、`step_stats`、`prompt_name`。
新渠道必须在 `network.weights` 中给出权重。测试 `tests/test_environments.py::test_environment_plugin_from_file` 是最小示例。

### 18.6 在 ODIN-Sim 上运行

`param_overrides.config = configs/base_social.yaml` 即切换环境；`axes` 可直接扫
`param_overrides.social.feed.algorithm` 等键，`analyze` / `plot` 可按 `param_overrides.<键>` 分组。新指标
`town.feed` 给出环境统计的均值与峰值。预置：`social_feed_algorithms.json`、`social_governance_placement.json`、
`social_data_mock.json`（详见 `odin-sim/docs/family-town.md` §9）。

### 18.7 本仓库中的验证结果（规则模型，仅为程序验证，不是研究结论）

`social_feed_algorithms.json`：风险源开启、cross 治理（hub）、mild 初值、30 个种子，均值 [95% CI]：

| 推荐算法 | 每天看到风险源帖的比例 | 看到事件帖的比例 | 信息流同号比例 | 末日极端占比 |
|---|---|---|---|---|
| none（只看关注） | 0.056 [0.041, 0.071] | 0.034 [0.028, 0.041] | 0.725 [0.709, 0.740] | 0.025 [−0.013, 0.063] |
| random | 0.232 [0.221, 0.243] | 0.105 [0.101, 0.110] | 0.598 [0.589, 0.607] | 0.042 [0.006, 0.077] |
| relevance | 0.389 [0.376, 0.403] | 0.148 [0.144, 0.152] | 0.606 [0.599, 0.613] | 0.008 [−0.009, 0.025] |
| engagement | 0.617 [0.600, 0.633] | 0.141 [0.133, 0.148] | 0.600 [0.588, 0.611] | 0.056 [0.011, 0.100] |

（事件只在 24 天中的 6 天发生，所以事件触达比例的上限约为 0.25。）程序链路上可以看到：只看关注时
同温层最强、风险源与事件都很难触达；热度推荐把风险源推给六成以上的人。12 人规模下各算法的极端占比
置信区间大多重叠，结论需要更大规模（`town.synthetic` 或数据网络）和 LLM 组来检验。
`social_governance_placement.json`（engagement 推荐）中，所有 placement 下治理的末日极端占比都比无治理对照略低
（−0.01 ~ −0.04，hub 布点的区间跨 0）。

---

## 附录 A：符号表

| 符号 | 含义 | 配置键 |
|---|---|---|
| \(\mathbf x_i=(x_{i,0},x_{i,1})\) | 居民 \(i\) 的意见（dim0 建厂态度，dim1 垃圾处理改变需求） | — |
| \(\alpha\) | 说服学习率 | `dynamics.rule.alpha` |
| \(\varepsilon\) | 有界信任阈值 | `dynamics.rule.epsilon` |
| \(\theta\) | 心理抗拒阈值（仅 dim0） | `dynamics.rule.reactance_threshold` |
| \(r\) | 抗拒强度 | `dynamics.rule.reactance_strength` |
| \(\kappa\)、\(c\) | 维度耦合强度、方向 | `dynamics.rule.kappa`、`coupling_sign` |
| \(s_i\) | 固执度 | 家庭配置 `stubbornness` |
| \(T_i\)、\(\eta\) | 对治理方信任、信任增量（仅规则组） | `gov_trust`、`trust_gain` |
| \(w_m\) | 渠道权重 | `network.weights` |
| \(\beta_{\text{gov}}\) | 治理剂量：每天被治理人数 / 总人数（默认 3/12 = 0.25） | `governance.targets_per_step` |
| \(\tau\) | 预热天数 | `governance.warmup_steps` |

为避免与上位文档中 `β_adv`、`β_gov` 混用：本试点中风险源剂量用 `amplifier.posts_per_step × p_plaza_see` 表示，
治理剂量用 \(\beta_{\text{gov}}\) 表示。

## 附录 B：参数默认值与来源

| 参数 | 默认 | 来源 / 理由 |
|---|---|---|
| 步数 24 | — | 覆盖事件时间线；LLM 算力允许 |
| ε=0.5 | 上位文档 N=500 时为 0.35 | 小群体、二维欧氏距离更大，适当放宽，否则跨家庭几乎没有影响 |
| θ=0.7 | 上位文档 0.25 | 上位文档中 θ 的定义尚未统一；此处是“距离阈值”，取较大值以免治理消息普遍触发抗拒；**必须做敏感性分析** |
| α=0.3 | 上位文档 0.08 | 只有 24 步，需要更快的更新才能观察到变化 |
| κ=0.5 | 上位文档 0.8 | 先取中间值；规则组可扫描 |
| max_delta=0.25 | — | 防止 LLM 一步跳到极端；截断次数会被记录 |
| 治理每天 3 人 | — | \(\beta_{\text{gov}}=0.25\)，与上位文档 0.20 量级接近 |

这些是**试点默认值**，不是经过校准的参数。规则组成本极低，建议在 M1 后补做 ε、θ、κ 的单参数扫描
（`--set dynamics.rule.epsilon=0.3` 等）。

## 附录 C：待你确认的事项

- [ ] 默认 4 个家庭还是直接 5 个家庭？
- [ ] `joint` 是否改为以初始中位数为中心：\(J_i=\sqrt{\tfrac12\sum_d (x_{i,d}-\mathrm{med}_d(0))^2}\)？
- [ ] 风险源保持单边，还是增加一个支持方的极端号？
- [ ] 人工复核由谁完成（至少两人）？
- [ ] 主模型最终选 Qwen3-4B 还是 Qwen2.5-3B（以 E0 结果为准）？
