# PERSONA_GENERATION.md — 人物生成方法与数据处理流程

> **阶段**：Phase 3　|　**对应代码**：`odin_persona/`　|　**日期**：2026-11-15
> **依据**：`DATASET_AUDIT.md`（事实）+ `PERSONA_SCHEMA.md`（结构）

---

## 0. 结论先行

六步 Pipeline 已实现并跑通。**正式交付的 `data/library/personas.real.jsonl` 为 150 条真实记录**（SPB-2508 完整官方文件 5,000 行分层抽样，`source_verified=true`），V1–V9 全绿；`demo` 模式另产出 150 条明确标注的内部技术演示 Library。

部分网络环境下 Hugging Face 主域与 datasets-server 不可直连；**本构建经镜像通道 `hf-mirror.com` 取得完整文件**：完整 `data.jsonl` 3,209,643 字节 / 5,000 行已下载，SHA-256 `4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5`；`--probe` 核对 8 个表头字段；前 25 行与先前从官方 `hf.co` raw 端点逐字转录的 25 行**完全一致**。

因此交付为**三轨**，绝不混同：

| 轨道 | 文件 | 来源 | 状态 |
|---|---|---|---|
| **R 正式真实** | `personas.real.jsonl`（150 条） | SPB-2508 完整文件分层抽样 | `source_verified=true`，**可用于实验** |
| **R 历史预览** | `personas.real_preview.jsonl`（25 条） | 官方 raw 前 25 行逐字原文 | `source_verified=false`，仅作通道核对，不得做统计结论 |
| **D 演示** | `personas.jsonl`（150 条） | `INTERNAL_TECHNICAL_DEMO/offline-fixture-v1` 本地程序化夹具 | **不是任何外部数据集记录，不得用于实验、不得引用** |

> 保留 `--source demo` 的 150 条是为了在无网环境演示机制；把它伪装成 SPB / PsyAgent 记录会直接违反任务原则。

---

## 1. 六步流程总览

```
Step 1 Ingestion      JSON / JSONL / CSV / Parquet  →  list[dict]
Step 2 Normalization  DatasetAdapter                →  PersonaRecord (odin.persona.v1)
Step 3 Deduplication  token Jaccard, 贪心去近重复    →  保留集 + DedupReport
Step 4 Generation     NullEnricher (默认) / LLMEnricher (可选) →  补全 + 溯源
Step 5 Validation     V1–V9                        →  ValidationReport
Step 6 Export         personas.jsonl + *.report.json
```

入口：`python -m odin_persona.pipeline ...`。全流程纯函数化、固定种子，可逐字节复现（V9 校验）。

---

## 2. Step 1 — Dataset Ingestion

`odin_persona/io.py` 按扩展名分派，**Parquet 时才惰性导入 pyarrow**，其余格式零额外依赖：

| 格式 | 扩展名 | 读取方式 |
|---|---|---|
| JSONL / NDJSON | `.jsonl` `.ndjson` | 逐行 `json.loads`，行号级报错 |
| JSON | `.json` | 顶层对象或对象数组 |
| CSV / TSV | `.csv` `.tsv` | `csv.DictReader`，TSV 自动用 `\t` |
| Parquet | `.parquet` `.pq` | `pyarrow.parquet.read_table(...).to_pylist()` |

**首个实现件 = 表头与校验和实测**（Pipeline 前置条件 C4）：

```bash
python -m odin_persona.pipeline --probe data/raw/spb_2508_full.jsonl
```

本次实测输出：

```json
{
  "format": "jsonl", "rows": 5000,
  "columns": ["age","background","chatting_style","id","model","name","traits","username"],
  "sha256": "4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5"
}
```

> `--probe` 的输出是**锁定字段映射前的唯一依据**。若列名与适配器期望不符，先改适配器，不得猜列。下载脚本内置该期望 SHA-256，不一致即报错并尝试下一通道。

`--source real` 的输入由 manifest 描述，避免 Windows 路径中的冒号与分隔符冲突。现行 `data/raw/manifest.json`：

```json
{
  "sources": [{
    "adapter": "spb",
    "path": "data/raw/spb_2508_full.jsonl",
    "target_size": 150,
    "source_version": "marcodsn/SPB-2508:data.jsonl@sha256:4fcc12ec71ac731a",
    "source_verified": true,
    "confidence_note": "Full official data.jsonl; SHA verified; first 25 lines byte-identical to the official hf.co raw endpoint; CC BY 4.0."
  }]
}
```

历史 25 行预览改用 `data/raw/manifest.preview.json`（`source_verified=false`），用于复现 `personas.real_preview.jsonl`。

**分层抽样**：`stratified_sample()` 先固定种子打乱，再按 `age_bucket_v1` 分桶轮转取数，保证年龄分布不被前 N 行偏置。这是「不为数量牺牲差异性」的第一步。

---

## 3. Step 2 — Normalization

`odin_persona/adapters/` 可插拔；新增数据集只需实现 `DatasetAdapter` 并在 `ADAPTERS` 注册，Pipeline 不改一行。

| 适配器 | 源 | 许可 | 状态 |
|---|---|---|---|
| `SPBAdapter` | SPB-2508 | CC BY 4.0 | **主源，已用真实数据验证** |
| `PsyAgentAdapter` | PsyAgent HF Release 1.0 | CC BY 4.0 | 次源，独立成组（代码就绪，需下载 Parquet 实测） |
| `PersonaHubAdapter` | PersonaHub `persona.jsonl` | CC BY-NC-SA-4.0 | 可选，默认不启用（D3） |
| `DemoSeedAdapter` | 内部程序化夹具 | internal | 仅技术演示 |

**三条实现级硬约束**（由 `adapters/base.py::build_provenance` 强制）：

1. 任何**非 null 的内容叶字段**若在 `observed` / `derived` 映射中缺失，函数直接抛 `ValueError`，拒绝导出。从机制上杜绝「LLM 生成内容伪装成数据集事实」。
2. `null` 字段一律写入 `origin=unavailable`，并附缺省说明；`observed` / `derived` 字段若为 null 同样报错。
3. `derived` 必须引用 `rules.py::DERIVATION_RULES` 中已登记的规则 ID。

**字段映射（主源 SPB）**

| Schema 路径 | 源字段 | 来源等级 |
|---|---|---|
| `identity.name` / `username` / `age` / `background` | 同名 | `observed` |
| `identity.age_group` | `age` → `age_bucket_v1` | `derived` |
| `personality.personality_traits` | `traits` | `observed` |
| `social_profile.expression_style` | `chatting_style` | `observed` |
| 其余 16 个内容字段 | — | `unavailable`（值 `null`） |

`identity.occupation` **故意留空**：SPB 没有独立职业字段，职业只散见于 `background` 文本。若将来启用 `occupation_extract_v1`，必须用确定性词典 + 人工抽检并标 `derived`，不得静默用 LLM 生成。

**PsyAgent 的实现决策**（比设计稿更保守）：13 个 output block 全部逐字存入 `personality.context_profiles`（`observed`），`identity.background` 由 `psyagent_background_join_v1` 拼接 4 块（`derived`），`identity.life_experience` 留空以避免同一原文重复落两处。`BigFive.semantics` 这一 schema 守卫常量由 `schema_constant_v1` 提供 `derived` 溯源。

**单源约束**：一条 `PersonaRecord` 只有一个 `source_dataset`。A 组（SPB）与 B 组（PsyAgent）是**不同的 Agent 集合**，不做任何字段合并。

---

## 4. Step 3 — Deduplication

`odin_persona/dedup.py`：

- 签名 = `identity.background` + `social_profile.expression_style` 的小写词元集合（支持中英文）。
- 相似度 = Jaccard 系数；贪心扫描，与任一已保留记录相似度 ≥ 阈值即剔除。
- 阈值 `0.85` 标注为「**建议，需在规格中锁定**」，不作为验收线。
- 输出 `DedupReport`：总数、保留数、剔除数、最高两两相似度、前 10 条重复样例。

本次 150 条演示 Library：`removed=0`，`max_pair_similarity=0.6786`。

> 该步骤不可省略：SPB 官方已声明「5,000 次迭代仍可能落入细微套路」，且 Phase 1 观察样本中 `retired` / `tiny house` / `Portland` / `learned from grandkids` 反复出现。官方自带的相似度检查不能替代本步骤的独立量化。

---

## 5. Step 4 — Persona Generation

**默认是 `NullEnricher`：初始 Library 的 `generated` 字段数为 0。**

| 组件 | 行为 |
|---|---|
| `NullEnricher` | 空操作。保证导出库完全由 `observed` / `derived` / `unavailable` 构成 |
| `LLMEnricher` | 显式 `--enricher llm` 才启用；白名单仅 `identity.education` / `social_profile.communication_style` / `social_profile.interaction_style` |

`LLMEnricher` 的每次生成都会写入完整证据链：`origin=generated`、`model_id`、`prompt_id`、`prompt_hash`、输入字段列表，并追加 `transformation_history`。白名单与 `OBSERVED_ONLY_FIELDS` 取交集为空（模块加载时断言），因此**不可能用 LLM 补姓名、年龄、Big Five 或表达风格**。

> 任务要求「利用 LLM 补充必要的自然语言背景、人物描述和表达风格」，但现有主源已直接提供 `background` 与 `chatting_style`。据此实现选择**默认不生成**：无必要即不补，避免为了满足流程名称而制造 `generated` 字段。

---

## 6. Step 5 — Validation 与 Step 6 — Export

`odin_persona/validate.py` 实现 V1–V9：

| 编号 | 内容 | 类型 |
|---|---|---|
| V1 | 溯源完备（每个叶字段有条目；null ↔ `unavailable` 一致） | 硬门禁 |
| V2 | `OBSERVED_ONLY_FIELDS` 不得为 `generated` / `assumed` | 硬门禁 |
| V3 | 四类来源各自证据齐备、派生规则已登记 | 硬门禁 |
| V4 | 单源约束、源标识完整 | 硬门禁 |
| V5 | 内部一致性（年龄分桶、Big Five 取值域、13 块、`semantics` 守卫） | 硬门禁 |
| V6 | 许可与署名完整 | 硬门禁 |
| V7 | 边界（禁 `opinion` / `edge` / `exposure` / `governance` 等字段名） | 硬门禁 |
| V8 | 人物差异性（两两相似度、重复 ID） | **建议性**，阈值未锁定 |
| V9 | 可重建性（`id_v1`、派生规则逐字节复算） | 硬门禁 |

导出为 JSONL（每行一个 `PersonaRecord`）+ 同级 `*.report.json`（六步计数、去重报告、校验报告、输出 SHA-256、警告）。

**本次实测结果**

| 运行 | 记录数 | 剔除 | 校验 | 输出 SHA-256（前 12 位） |
|---|---:|---:|---|---|
| `real` **正式 150 条** | 150 | 0 | V1–V7/V9 全通过，`source_verified_records=150` | `66b46c28847f…` |
| `demo` 150 条 | 150 | 0 | V1–V7/V9 全通过 | `6db20431cc25…` |
| `real` 历史预览 25 条 | 25 | 0 | V1–V7/V9 全通过 | `f1a0241f820a…` |
| `--verify-only` 复验真实库 | 150 | — | 全通过，`generated_field_count=0`，`high_similarity_pairs=0` | `66b46c28847f…` |

`mean_field_coverage = 0.2917` —— 约 29% 内容字段有值，其余是**诚实的留空**，不是缺失实现。真实库 `max_pair_similarity = 0.2442`（演示夹具为 0.6786），人物差异性更好。

---

## 7. 生成 100–200 条真实 Library（已完成，可复现）

```bash
# 1) 下载（--mirror auto 先试 hf-mirror.com，失败回退官方主域；内置 SHA 校验）
python scripts/fetch_datasets.py --only spb

# 2) 实测表头与校验和
python -m odin_persona.pipeline --probe data/raw/spb_2508_full.jsonl

# 3) 生成真实 Library（manifest.json 已按实测结果锁定，无需手工编辑）
python -m odin_persona.pipeline --source real --manifest data/raw/manifest.json \
    --output data/library/personas.real.jsonl

# 4) 可选：B 组独立成组（PsyAgent）
python scripts/fetch_datasets.py --only psyagent_8b
python -m odin_persona.pipeline --probe data/raw/psyagent_8b.parquet
# 另写一份 manifest，adapter=psyagent，target_size=30，独立输出

# 5) 复验
python -m odin_persona.pipeline --verify-only --input data/library/personas.real.jsonl
```

脚本内 `NOT_RECOMMENDED` 明确列出 PIPPA（真实人类日志 + NSFW）与 divdata（结果层运行记录）不下载，与 `DATASET_AUDIT.md` 结论一致。**A 组 SPB 与 B 组 PsyAgent 必须各用一份 manifest、各自单独输出**，不得按行合并。

---

## 8. 可复现性与扩展点

| 需求 | 做法 |
|---|---|
| 复现同一 Library | 固定 `--demo-seed` / `--sample-seed`，V9 校验 `id_v1` 与派生规则逐字节一致 |
| 新增数据集 | 实现 `DatasetAdapter.normalize` + 在 `adapters/__init__.py` 注册 |
| 新增派生规则 | 在 `rules.py` 登记规则 ID 并实现纯函数 |
| 更换 LLM | `--enricher llm` + `ODIN_LLM_BACKEND`，见 `AGENT_RUNTIME.md` |
| 锁定差异性阈值 | 在实验规格中写入数值后，把 V8 从建议性升级为硬门禁 |

---

## 9. Phase 3 检查结论

| 项 | 状态 |
|---|---|
| 六步流程可重复运行 | ✅ 两次 demo 运行结果一致，`--verify-only` 复验通过 |
| 支持 JSON / JSONL / CSV / Parquet | ✅ `io.py`，Parquet 惰性依赖 pyarrow |
| 字段标准化与单源约束 | ✅ 4 个适配器，`build_provenance` 强制溯源 |
| 去重与人物差异性 | ✅ 真实库 150 条 `max_pair_similarity=0.2442`；演示夹具 0.6786，均无高相似对 |
| LLM 补全可插拔且默认关闭 | ✅ `generated_field_count=0` |
| 来源可追溯、不伪装 | ✅ 每条含 `source_dataset` / `source_record_id` / `field_provenance` / `transformation_history` |
| 标准 JSONL 导出 | ✅ 150 条真实 + 150 条演示 + 25 条历史预览 |
| **真实数据下载** | ✅ `hf-mirror.com` 镜像通道实测下载 5,000 行，表头 + 全文件 SHA-256 + 官方 raw 前 25 行逐字比对三重核对，`source_verified=true` |
| 来源可追溯、不跨库拼接 | ✅ 每条记录含完整 provenance |

> **交付边界**：正式 Library 是 `personas.real.jsonl`；`personas.jsonl` 是技术演示，不得用于实验或对外引用为数据集记录。这一限制在 README、`data/raw/README.md`、`VALIDATION.md` 中重复声明。
