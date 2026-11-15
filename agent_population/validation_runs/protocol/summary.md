# ODIN 行为一致性验证 — 运行摘要

- Library：`data/library/personas.real.jsonl`（150 条，实际测试 5 个 Agent）
- 固定情境：6 组 / 80 次调用
- LLM 后端：`openai_compat`（真实模型或兼容端点，输出非逐轮确定）
- 模型输出：`outputs.jsonl`（80 条）
- 测试输入：`inputs.jsonl`（80 条）+ `test_situations.json`
- 评价结果：`evaluation.json`
- 人工盲评：**未执行，也不需要**；本模块不判定拟人化，无待填评分表。

## 运行时机制检查

| 项 | 值 |
|---|---|
| 独立 system prompt 数 | 5 / 5 |
| Persona 全程未变 | True |
| 已记录行动数 | 80 |

## 六个维度（描述性统计，非达标判定）

| 维度 | 关键指标 | 值 |
|---|---|---|
| T1 身份一致性 | identity_recall_rate | 1.0 |
| T2 人格一致性 | mean_repeat_style_distance | 0.0104 |
| T3 风格稳定性 | mean_upper_ratio_cv | 0.0238 |
| T4 背景一致性 | background_keyword_recall_rate | 1.0 |
| T5 记忆连续性 | memory_recall_rate | 1.0 |
| T6 Agent 差异 | pairwise_token_jaccard_mean | 0.3892 |

## 结论边界（必须保留）

- `conclusion_allowed = False`
- 理由：This module reports only deterministic, reproducible surface metrics. Anthropomorphism, personality validity and real-world plausibility are subjective constructs OUTSIDE its validation scope: there is no instrument here that could license such a claim. The conclusion channel is structurally closed, not temporarily pending evidence. No LLM self-assessment is used, and no human rating sheet is performed, required, or accepted as a substitute gate.
- T4 只测背景文本一致性；`values_interests` 全为 null，**不得表述为价值观一致性验证**。
- 初始 Library 为 `INTERNAL_TECHNICAL_DEMO` 程序化夹具，不是真实数据集记录，不得用于实验。
- 所有阈值均为描述值，未在规格中锁定，不构成验收线。
- 「Agent 是否成功拟人化」不在本模块验收范围；结论通道结构性关闭，不因填写任何评分表而开启。
