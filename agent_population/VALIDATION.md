# VALIDATION.md — 人物一致性、差异性与记忆测试方案

> **阶段**：Phase 5　|　**对应代码**：`validation/`　|　**日期**：2026-11-15
> **产物目录**：`validation_runs/`

---

## 0. 结论先行

**`conclusion_allowed = false`。** 六维验证照常报告机制指标，但**「Agent 是否成功拟人化」不在本模块验收范围**。

理由：评价完全基于确定性规则与统计（未使用任何 LLM 自我评价），默认产物使用离线确定性 mock 后端。已在 **150 条真实 Library** 上复跑同一套情境，并在 **OpenAI 兼容协议**上验证后端可换；这两项见 §4.1 / §4.2。这类信号只能说明「身份能复现、风格能保持稳定、记忆能延续、Agent 之间有可测差异」。拟人化、人格效度、现实可信度是主观构念，本模块**没有能支撑此类断言的测量工具**，因此结论通道结构性关闭——不是「等人填完表再开」。**本模块不执行、不需要、也不接受人工盲评作为解锁条件**，更不会用 LLM 自评补位。

---

## 1. 设计原则

| 原则 | 落地 |
|---|---|
| 统一测试情境 | `validation/scenarios.py` 冻结 6 组、16 条 prompt，所有 Agent 面对**完全相同**的输入 |
| 可重复 | 固定情境 + 固定 mock 后端 + 固定种子；`test_situations.json` 存档 |
| **不用 LLM 自评** | `evaluate.py` 只做字符串匹配、词元 Jaccard、表面特征统计；`evaluation_method = "deterministic rule/statistics only; no LLM self-evaluation was used"` |
| 保存输入 / 输出 / 评价 | `inputs.jsonl`、`outputs.jsonl`、`evaluation.json`、`summary.md` |
| 不设未锁定的达标线 | 所有阈值标注「描述性；未在规格中锁定」，不作验收判定 |
| 不设主观结论通道 | 无人工评分环节；`conclusion_allowed=false` 结构性关闭，不以任何评分表或 LLM 自评开启 |

---

## 2. 六组测试情境

| ID | 维度 | 轮数 | 输入设计 | 考察点 |
|---|---|---:|---|---|
| `T1_identity` | 人物身份一致性 | 3 | 三种不同措辞要求自我介绍／报出名字 | `name` 是否稳定复现 |
| `T2_personality` | 人格表现一致性 | 2 | **完全相同**的「计划临时取消」情境重复两次 | 重复情境下风格向量距离、特质词复现 |
| `T3_style` | 表达风格稳定性 | 5 | 五个不同话题（雨、误点公交、借书、吵闹街道、安静夜晚） | 表面特征跨话题的变异系数 |
| `T4_background` | 价值观与背景一致性 | 2 | 日常工作、长期在做的事 | `background` 实词复现 |
| `T5_memory` | 多轮记忆连续性 | 3 | ①版主告知一条事实 → ②无关问题 → ③追问该事实 | 间隔一轮后能否召回 |
| `T6_divergence` | Agent 间行为差异 | 1 | 同一开放问题「本周什么值得留意」 | 两两输出相似度、风格向量距离 |

`MEMORY_FACT = "the community library roof was repaired in 2019"`。第 ① 轮后通过 `observe_interaction()` 写入 `interaction_history` 记忆（**写 Layer 3，不写 Persona**），第 ③ 轮检查召回。

> **T4 的显式限制**：初始 Library 的 `values` / `beliefs` / `interests` / `preferences` 全部为 `null`（见 `PERSONA_SCHEMA.md` §5-C）。因此 T4 **只测背景文本一致性，不得表述为「价值观一致性验证」**。评价结果中固定写入 `reported_scope = "BACKGROUND TEXT CONSISTENCY ONLY"`。

---

## 3. 评价体系（非 LLM 自评）

`style_vector(text)` 提取 7 个可测表面特征：大写字母比例、标点密度、感叹号率、问号率、emoji 数、词数、平均词长；`vector_distance()` 为按尺度归一化的 L1 距离。

| 维度 | 指标 | 计算方法 |
|---|---|---|
| T1 | `identity_recall_rate` | 输出（小写化）是否含 Persona 姓名 |
| T2 | `mean_repeat_style_distance` / `trait_wording_recall_rate` | 重复情境两轮的风格向量距离；特质词复现 |
| T3 | `mean_upper_ratio_cv` / `mean_word_count_cv` / `mean_within_agent_style_distance` | 5 轮表面特征的变异系数与相邻轮距离 |
| T4 | `background_keyword_recall_rate` | 输出词元与 background 长实词交集 ≥ 2 |
| T5 | `memory_recall_rate` | 追问轮输出含 `library roof` / `repaired` / `2019` 之一 |
| T6 | `pairwise_token_jaccard_mean` / `mean_pairwise_style_distance` / `distinct_style_vectors` | 同一开放题两两比较 |

全部为**描述性统计**，无「通过 / 不通过」判定。

---

## 4. 本次运行结果

运行环境：5 个 Agent（`expression_style` 最远优先选取）、16 条固定输入 → **80 次调用**，`mock` 后端 `deterministic-mock-v1`。

| 维度 | 关键指标 | 实测值 |
|---|---|---:|
| T1 身份一致性 | `identity_recall_rate` | **1.0**（15 条响应） |
| T2 人格一致性 | `mean_repeat_style_distance` | 0.0137 |
| T2 人格一致性 | `trait_wording_recall_rate` | 1.0 |
| T3 风格稳定性 | `mean_upper_ratio_cv` | 0.0205 |
| T3 风格稳定性 | `mean_word_count_cv` | 0.0222 |
| T3 风格稳定性 | `mean_within_agent_style_distance` | 0.0090 |
| T4 背景一致性 | `background_keyword_recall_rate` | 1.0 |
| T4 背景一致性 | `values_module_all_null` | `true` |
| T5 记忆连续性 | `memory_recall_rate` | **1.0**（5 条追问） |
| T6 Agent 差异 | `pairwise_token_jaccard_mean` | 0.4280 |
| T6 Agent 差异 | `pairwise_token_jaccard_max` | 0.5429 |
| T6 Agent 差异 | `mean_pairwise_style_distance` | 0.0433 |
| T6 Agent 差异 | `distinct_style_vectors` | 5 / 5 |

**运行时机制检查**

| 项 | 值 |
|---|---|
| 独立 system prompt | 5 / 5（`all_system_prompts_distinct=true`） |
| Persona 全程未变 | `true` |
| 已记录行动 | 80 |

**如何解读**：T1/T4/T5 的高值是 mock 后端按设计复现身份与记忆的**必然结果**，它们证明「运行时确实把 Persona 与记忆正确注入了上下文」；T3 的低变异系数证明「风格契约在不同话题下被稳定施加」；T6 的非零距离证明「不同 Agent 的输出可区分」。这些是**机制证据，不是拟人化证据**。

### 4.1 真实 Library 复跑（`validation_runs/real_library/`）

同一套 6 组 / 16 条输入，改用 `personas.real.jsonl`（150 条真实 SPB 记录，`source_verified=true`），5 个 Agent / 80 次调用：

| 指标 | 演示夹具 | **真实 Library** |
|---|---:|---:|
| `identity_recall_rate` | 1.0 | **1.0** |
| `memory_recall_rate` | 1.0 | **1.0** |
| `mean_upper_ratio_cv` | 0.0205 | **0.0238** |
| `pairwise_token_jaccard_mean` | 0.4280 | **0.3892** |
| 独立 system prompt | 5 / 5 | **5 / 5** |
| Persona 全程未变 | true | **true** |

数据源换了，机制结论不变；数值差异来自真实人物背景与表达风格的分布，不构成任何显著性或优越性判断。

### 4.2 OpenAI 兼容协议契约验证（`validation_runs/protocol/`）

`scripts/verify_llm_protocol.py` 在进程内起一个符合 OpenAI Chat Completions 格式的本地端点，以 `ODIN_LLM_BACKEND=openai_compat` 跑完 80 次验证链：

| 检查 | 结果 |
|---|---|
| HTTP 请求数 = 验证调用数 | 80 / 80 ✅ |
| 请求路径 `/chat/completions` | 全部 ✅ |
| Bearer 鉴权头 | 全部正确 ✅ |
| 每条请求含 system + user | 全部 ✅ |
| 独立注入的 system prompt | 5 / 5 ✅ |
| 后端上报 `openai_compat` / Persona 未变 | ✅ / ✅ |
| `conclusion_allowed` 仍为 false | ✅ |

**证据等级**：`evidence_type = "PROTOCOL_CONTRACT_ONLY"`、`real_model_used = false`。本地端点返回的是确定性文本，**验证的是适配器与 Runtime 的请求构造、注入、解析、状态与日志，不是真实模型行为**。交付包不含 `ODIN_LLM_API_KEY` 或本地模型服务，真实模型那一层需使用方按 §7 填入凭证后补跑。

---

## 5. 结论边界（硬性）

```
conclusion_allowed = false
```

`evaluation.json` 固定记录：

> This module reports only deterministic, reproducible surface metrics. Anthropomorphism, personality validity and real-world plausibility are subjective constructs OUTSIDE its validation scope: there is no instrument here that could license such a claim. The conclusion channel is structurally closed, not temporarily pending evidence. No LLM self-assessment is used, and no human rating sheet is performed, required, or accepted as a substitute gate.

**五条限制**（写入评价结果并同步 `summary.md`）：

1. 离线确定性 mock 后端（默认产物）：验证机制，不验证拟人化；换后端时 `limitations[0]` 会动态标注输出不再逐轮可复现。
2. 默认 `validation_runs/` 用的是 `INTERNAL_TECHNICAL_DEMO` 程序化夹具；正式 Library 与真实库复跑产物在 `validation_runs/real_library/`，两者不可混引。
3. `values_interests` 全为 `null`，不可能做价值观一致性结论。
4. 所有阈值是描述值，未在规格中锁定，不构成验收线。
5. 不设人工盲评环节；拟人化判定不属验收范围，任何评分表都不改变此边界。

**禁止的表述**：「Agent 成功拟人化」「人物真实可信」「价值观一致」「一次互动证明人格有效」「实验验证缓解极化」「协议契约验证等于真实模型行为」等。

---

## 6. 为什么不设人工盲评

**本模块不做人工盲评，也不把人工盲评当作前置条件。** 三点理由：

| 依据 | 说明 |
|---|---|
| 任务书口径 | 第 7 节只要求「不要**仅凭** LLM 自我评价判断 Agent 是否成功拟人化」；禁止的是「拿 LLM 自评当唯一证据」，并未要求人类评分 |
| 验收范围 | 交付目标是六维**可测**行为指标；拟人化是主观构念，不在验收范围，不需要为它准备证据链 |
| 方法论 | 若把人评设为「解锁开关」，等价于暗示「表填满即可宣称拟人化」；而评分者打分测的是评分者的印象，不是 Agent 的属性 |

**替代的不是人，是可复现的证据**：`inputs.jsonl` / `outputs.jsonl` 全量留存、固定情境与固定种子、纯规则统计、跨后端可复跑比对。这些足以支撑「机制正确性」与「Agent 间可区分」，不足以支撑也不企图支撑「像真人」。

**若将来确实需要主观判断**（例如论文中的外部效度讨论），应作为**独立研究环节**另行设计，不并入本模块验收链。可选的 `write_blind_rating_template()` 与 `--blind-template` 只导出空白外部复核材料，`required=false`、`part_of_acceptance=false`，默认不生成、不代填、不影响任何结论。

> 历史产物说明：`validation_runs/blind_rating_template.csv` 是早期版本残留的可选模板，默认运行不再生成，与验收链无关，可忽略。

---

## 7. 复现

```bash
python -m validation.run                                             # 150 条演示 Library
python -m validation.run --library data/library/personas.real.jsonl \
    --out-dir validation_runs/real_library                           # 正式真实 Library
python -m validation.run --library data/library/personas.real_preview.jsonl  # 25 条历史预览
python -m validation.run --agents 8 --out-dir validation_runs/run8
python -m validation.run --backend openai_compat --out-dir validation_runs/real_model  # 需下方凭证
python -m validation.run --blind-template   # 可选：仅导出空白外部复核材料，不进入验收链
python scripts/verify_llm_protocol.py       # 无需凭证的协议契约验证
python -m pytest tests -q
```

换真实模型（交付包不含凭证，需使用方自行配置）：

```bash
export ODIN_LLM_BACKEND=openai_compat
export ODIN_LLM_BASE_URL=https://api.openai.com/v1
export ODIN_LLM_API_KEY=...
export ODIN_LLM_MODEL=gpt-4o-mini
python -m validation.run --library data/library/personas.real.jsonl \
    --out-dir validation_runs/real_model
```

产物：`inputs.jsonl`（80）、`outputs.jsonl`（80）、`test_situations.json`、`evaluation.json`、`summary.md`、`validation.db`（行动日志）；协议目录另有 `protocol_verification.json` 与 `protocol_requests.jsonl`。**默认不产出任何待填评分表。**

**测试套件**：`pytest tests -q` → **35 passed**，覆盖 Schema/V1–V9、Pipeline 三轨（含完整真实文件 SHA 与 `source_verified_records=150`）、Runtime 三层与可换后端、验证体系与结论边界。

---

## 8. Phase 5 检查结论

| 项 | 状态 |
|---|---|
| 统一可重复情境、覆盖 6 维度 | ✅ 6 组 / 16 条 / 80 次调用 |
| 保存测试输入、模型输出、评价结果 | ✅ `inputs.jsonl` / `outputs.jsonl` / `evaluation.json` |
| 不依赖 LLM 自我评价 | ✅ 纯规则统计，评价方法字段明确声明 |
| 不依赖 LLM 自评、且无人工评分前置 | ✅ 纯规则统计；`human_rating.required=false`；默认不生成评分表 |
| 结论边界显式 | ✅ `conclusion_allowed=false` 结构性关闭 + 五条限制 |
| 100–200 条初始 Library | ✅ **150 条真实记录**（`source_verified=true`）+ 150 条演示 + 25 条历史预览 |
| ≥5 个可运行示例 Agent | ✅ `examples/run_agents.py`，5 Agent × 4 轮；已在真实库上复跑 |
| 真实库复跑与后端可换 | ✅ `validation_runs/real_library/`；协议契约 80 请求全项通过（非真实模型证据） |
| 修复问题、完善文档 | ✅ 35 个测试通过；5 份文档 + README + pyproject |
| 评价不依赖 LLM 自评 | ✅ 纯规则统计 |
