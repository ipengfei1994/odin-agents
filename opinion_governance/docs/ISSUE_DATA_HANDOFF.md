# 议题数据交接与三维实验说明

本文档说明 `data/issue_discovery` → `data/issue_content` → `configs/issues` → M01/M03/M07/M08 的交接方式。
`设计/` 目录只读，未做任何修改。

## 1. 数据放置

| 目标路径 | 来源 | 说明 |
|---|---|---|
| `data/raw/issue_discovery/` | `设计/issue_discovery/data/raw/` | 原始语料与 `source_manifest.json`（已 gitignore，170MB） |
| `data/intermediate/issue_discovery/` | `设计/issue_discovery/data/interim/` | v1 中间结果 + v2 运行统计、翻译缓存、问题映射（已 gitignore） |
| `data/output/issue_discovery/v1_original/` | `设计/issue_discovery/output/` | 原始交接物留档（已 gitignore） |
| `data/output/issue_discovery/v2/` | 本工程重跑 | 修复计数口径后的 v2 交付物（已 gitignore） |
| `data/issue_content/` | 本工程生成 | 可提交的小体积交接包：3 维 bundle、Schema、语料、索引 |
| `tools/issue_discovery/` | `设计/issue_discovery/code/` | 复制后修改的流水线代码 |
| `configs/issues/generated/` | `04_build_issue_spec.py` | 244 个推荐议题的 IssueSpec YAML |

## 2. 流水线顺序

```bash
# 0) 用本机 Ollama Qwen 4B 生成 x-stance 德/法问题映射（一次性，可缓存）
.venv/Scripts/python.exe tools/issue_discovery/01b_map_xstance_questions.py

# 1) 抽取 / 标准化 / 去重 / 准入 / 评分 / 语料导出
.venv/Scripts/python.exe tools/issue_discovery/02_build_issues.py

# 2) xlsx / html / 输入包 / QA
.venv/Scripts/python.exe tools/issue_discovery/03_deliver.py

# 3) 三维 IssueSpec bundle + 维度 Schema + 逐议题 YAML
.venv/Scripts/python.exe tools/issue_discovery/04_build_issue_spec.py
```

### v2 修复的关键问题

- 立场计数的粒度统一为 **去重后的 `(text, stance)` 标注对**：
  `evidence_count == favor + against + neutral + unknown`，比例与熵不再混用未去重计数。
- 新增 `issue_key`（内容稳定 ID）；`issue_id` 保留为兼容 ID。
- x-stance 不再按评论 `id` 归并（`id` 是评论 ID），改为按问题文本分组，再用
  Ollama 翻译 + 一对一匈牙利匹配把德/法同一议题合并；无映射的问题标
  `cross_language_status=single_language/unmatched_no_map`，不强行合并。
- 新增 `issue_corpus.jsonl`，供 M02/M05/M06 读取代表文本。

## 3. 三维立场 Schema

`data/issue_content/dimension_schema_abc_3d.v1.json`（M01 读取 `configs/issues/dimension_schema_abc_3d.yaml`）：

| index | key | 含义 | 范围 | 权重 |
|---|---|---|---|---|
| 0 | `belief_stance` | 认知立场：认为主张是否成立 | [-1, 1] | 0.4 |
| 1 | `affective_stance` | 情感立场：好恶 | [-1, 1] | 0.3 |
| 2 | `behavioral_stance` | 行为立场：支持/参与/抵制 | [-1, 1] | 0.3 |

约束：

- 三维都是**实验构念**，不是从 favor/against 标签推导的测量值；`evidence_status=assumed_experimental_construct`。
- 三维同用 `[-1,1]`，因此 sptin4 的全局 `opinion_min/opinion_max` 仍适用。
- `stance_evidence` 只描述议题级总体立场，`grain=dedup_text_stance_pair`，不进入任何维度初值。
- `context_timeline` 目前为空数组 + `undated_no_source_field`；不伪造时间线。
- B3 仍为 NA：新增维度不能把 B3 补成分数。

## 4. 初始分布：六个独立实验

初始意见完全由 M03 按维度独立设定，议题包不含先验。

| 实验 | preset | 形态 |
|---|---|---|
| 01 | `configs/opinions/presets/01_single_peak.yaml` | 单峰 |
| 02 | `02_bimodal_symmetric.yaml` | 对称双峰（等权重、等方差） |
| 03 | `03_bimodal_asymmetric.yaml` | 非对称双峰（少数派更极端） |
| 04 | `04_multimodal.yaml` | 四峰 |
| 05 | `05_multidim_correlated.yaml` | 多维相关（3×3 协方差，相关约 0.8） |
| 06 | `06_mixed_heterogeneous.yaml` | 高斯 + 均匀 + Beta 混合异质 |
| 07 | `01_single_peak.yaml` + 中文派生议题 | 中文表述对照 |

**这些是不同实验，不能混在一次运行里。** 六个英文分布实验共享 Persona、网络与随机种子，只改变 `initial_opinion`，便于对照。

```bash
# 逐个运行（默认 2 个 seed、30 轮、Mock 运行时）
.venv/Scripts/python.exe scripts/run_issue_experiments.py --rounds 30

# 只跑某一个
.venv/Scripts/python.exe scripts/run_issue_experiments.py \
  --only exp_issue_05_multidim_correlated.yaml --rounds 10
```

输出：`data/output/issue_experiments/<experiment_id>/seed_<seed>.json` 与 `summary.json`。

## 5. 初始 Ollama Qwen 4B 冒烟运行

`configs/agents/agent_runtime.ollama.yaml`：

```yaml
llm:
  backend: "ollama"
  model: "qwen3-4b-instruct-2507:latest"
  base_url: "http://127.0.0.1:11434"
  prompt_template_id: "odin.agent.v1"
```

`prompt_template_id` 会透传到上游 `RuntimeConfig`，并在仿真元数据中记录
`llm_backend / llm_model_id / prompt_template_id`。

```bash
.venv/Scripts/python.exe -m odin_social.cli run-simulation \
  --config configs/experiments/issue_smoke_ollama.yaml \
  --runtime-config configs/agents/agent_runtime.ollama.yaml \
  --rounds 1 \
  --output data/output/issue_experiments/smoke_ollama.json
```

该冒烟运行使用 3 个演示 Agent、5 轮配置（命令行可覆盖）、单峰预设。它不是研究数据。

## 6. 语言策略

- en/de/fr 全部可用，不按语言设质量门槛。
- x-stance 德/法版本合并为一条 issue family，`available_languages` 与
  `language_variants` 记录各语言计数；`pooled` 口径需单独标注。
- 中文：现有语料没有中文原始标注。`configs/issues/issue_odin_is_000156_zh.yaml`
  是 `ODIN-IS-000156` 的人工翻译派生表述，证据统计仍来自英文语料，
  不声称中文独立标注。

## 7. 版本控制与体积

- `data/raw/issue_discovery/`（170MB）、`data/output/issue_discovery/`、`data/intermediate/issue_discovery/`
  以及 `data/logs/issue_discovery/` 已在 `.gitignore` 中排除。
- 可提交的交接物是 `data/issue_content/`（约 10MB，含 bundle、Schema、推荐议题语料、
  问题映射与 manifest）和 `configs/`。
- 若在另一台机器复现 v2，需要先从 `设计/issue_discovery/data/raw` 或原始 URL 取得语料，
  再用 `source_manifest_sha256` 校验；bundle 中的 `evidence_locator` 指向本地 v2 输出目录。
- `data/issue_content/mappings/xstance_question_map.json` 与翻译缓存是模型生成的对齐辅助物，
  已随包提交，避免每次重跑都依赖 Ollama。

## 8. 工程验收结果（非研究结论）

20 个合成 Agent、30 轮、`seed=7001`、Mock 运行时下的 `polarization_score.score`：

| 实验 | P0 | P30 |
|---|---:|---:|
| 01 单峰 | 0.017 | 0.011 |
| 02 对称双峰 | 0.203 | 0.206 |
| 03 非对称双峰 | 0.204 | 0.215 |
| 04 四峰 | 0.145 | 0.137 |
| 05 多维相关 | 0.170 | 0.154 |
| 06 混合异质 | 0.147 | 0.143 |
| 07 中文单峰 | 0.017 | 0.011 |

这说明不同初始分布确实产生不同轨迹，且 07 与 01 在相同预设下一致（议题文本不参与初始意见生成）。
两个 seed 的数值相同，是因为当前 HK 更新是确定性的；这不代表随机性实验已完成。
以上仅为工程验收，不是研究结论；Agent 为合成样本，不能外推到真实人群。

## 9. 已知限制

- 当前实验用 20 个合成 Agent（`persona_manifest_sprint6.json`），仅用于工程验收，不是研究样本。
- `01b` 的德/法问题映射是 Ollama 翻译 + 相似度 + 匈牙利匹配（阈值 0.48，134 对），
  `model_generated=true`，正式使用前需人工抽查。
- 推荐线仍是 75 分，244 个推荐议题中 150 个进入 `recommended_primary`；没有 A 级议题（B3=NA）。
- 初始分布是实验假设，极化轨迹不能解释为经验校准结果。
- `data/issue_content/issue_corpus.jsonl` 只含推荐议题的代表文本；全量语料在
  `data/output/issue_discovery/v2/issue_corpus.jsonl`（gitignored）。
