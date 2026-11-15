# ODIN Agent Population

由现有合成 Persona 与 LLM Agent 研究资源驱动的**虚拟人物群落**：标准化 Persona 数据结构、可重复的生成 Pipeline、轻量 Agent Runtime、可复现的一致性验证。

模块独立，**不实现**意见传播动力学、意见与网络共演化、群体极化、外部事件干预、社交网络拓扑、实验假设与结果分析。

---

## ⚠️ 首先阅读：交付数据的性质

部分网络环境下 Hugging Face 主域与 datasets-server 不可直连；构建时经镜像通道 `hf-mirror.com` 取得完整 `data.jsonl` 并核对校验和。因此现在有三轨产物，性质互不混淆：

| 文件 | 条数 | 来源 | 能否用于实验 |
|---|---:|---|---|
| `data/library/personas.real.jsonl` | **150** | `marcodsn/SPB-2508` 完整官方文件 5,000 行中分层抽样，`source_verified=true` | ✅ **这是正式交付的初始 Library** |
| `data/library/personas.jsonl` | 150 | `INTERNAL_TECHNICAL_DEMO/offline-fixture-v1`：本地确定性程序化夹具 | ❌ 不是任何外部数据集的记录，仅用于离线机制演示 |
| `data/library/personas.real_preview.jsonl` | 25 | 官方 raw 文件前 25 行逐字原文，`source_verified=false` | ⚠️ 历史小样本，仅作通道核对，不得做统计结论 |

**真实 Library 的实证链**：`hf-mirror.com` 下载 3,209,643 字节 / 5,000 行 → SHA-256 `4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5` → `--probe` 核对 8 个表头字段 → 前 25 行与先前从官方 `hf.co` raw 端点逐字转录的 25 行**完全一致** → 分层抽样 150 条 → `source_verified_records=150`、`generated_field_count=0`、V1–V7/V9 全绿。

所有记录都带 `source_dataset` / `source_record_id` / `field_provenance` / `transformation_history` / `confidence`，一眼可辨来源；`personas.jsonl` 明确标注为程序化夹具，不会被误当成数据集记录。

---

## 九项交付物对照

| # | 交付物 | 文件 |
|---|---|---|
| 1 | 数据集调查报告 | `DATASET_AUDIT.md`（Phase 1） |
| 2 | 统一 Persona 结构定义 | `PERSONA_SCHEMA.md`（Phase 2） |
| 3 | 人物生成方法与流程 | `PERSONA_GENERATION.md`（Phase 3） |
| 4 | Agent 运行机制与接口 | `AGENT_RUNTIME.md`（Phase 4） |
| 5 | 一致性 / 差异性 / 记忆测试方案 | `VALIDATION.md`（Phase 5） |
| 6 | 可运行 Python 源代码 | `odin_persona/`、`llm/`、`runtime/`、`validation/`、`scripts/` |
| 7 | 100–200 条初始 Persona Library | `data/library/personas.real.jsonl`（**150 条真实记录**） |
| 8 | ≥5 个可运行示例 Agent | `examples/run_agents.py` → `examples/outputs/` |
| 9 | 安装 / 数据准备 / 生成 / 运行 / 测试说明 | 本文件 |

测试产物：`validation_runs/`（默认演示库）、`validation_runs/real_library/`（真实库）、`validation_runs/protocol/`（协议契约验证）。**无人工评分环节。**

---

## 安装

Python ≥ 3.11。请在 `agent_population/` 目录内自建虚拟环境（**不要依赖仓库外的路径**）：

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

或仅安装运行所需依赖：

```bash
pip install pydantic pyarrow pytest
```

**运行时依赖只有 `pydantic` 与 `pyarrow`（仅 Parquet 读取，惰性导入）**；JSON/JSONL/CSV、HTTP 与 SQLite 全部用标准库。未引入 langchain / 复杂 Agent 框架、`datasets` / pandas 等重依赖。

---

## 快速开始

在 `agent_population/` 目录下执行：

```bash
# 1) 核对原始数据文件表头与校验和
python -m odin_persona.pipeline --probe data/raw/spb_2508_full.jsonl

# 2) 由真实源生成 150 条正式 Library
python -m odin_persona.pipeline --source real --manifest data/raw/manifest.json \
    --output data/library/personas.real.jsonl

# 3) 复验导出库（V1–V9）
python -m odin_persona.pipeline --verify-only --input data/library/personas.real.jsonl

# 4) 用真实库运行 5 个示例 Agent（4 轮 / Agent）
python examples/run_agents.py --library data/library/personas.real.jsonl \
    --output examples/outputs/example_agents.real.jsonl

# 5) 用真实库执行六维行为一致性验证
python -m validation.run --library data/library/personas.real.jsonl \
    --out-dir validation_runs/real_library

# 6) 离线演示库（可选，仅机制演示）
python -m odin_persona.pipeline --source demo --target-size 150 \
    --output data/library/personas.jsonl

# 7) OpenAI 兼容后端协议契约验证（无需密钥）
python scripts/verify_llm_protocol.py

# 8) 测试
python -m pytest tests -q
```

**本次实测**：真实库 150 条全通过（V1–V7/V9，`source_verified_records=150`，`generated_field_count=0`，`max_pair_similarity=0.2442`）；示例 Agent 20 次行动、5 份独立 system prompt、Persona 全程未变；真实库验证 80 次调用（身份 / 记忆召回 1.0，`upper_ratio_cv=0.0238`，Jaccard 均值 0.3892）；协议契约 80 次 HTTP 请求全项通过；**35 passed**。

---

## 生成真实 Library（可复现步骤）

```bash
# 默认 --mirror auto：先试 hf-mirror.com，失败回退 huggingface.co
python scripts/fetch_datasets.py --only spb
# 也可显式指定：--mirror hf-mirror / --mirror official

python -m odin_persona.pipeline --probe data/raw/spb_2508_full.jsonl
```

下载脚本内置 SPB 文件的期望 SHA-256，校验不通过会直接报错并尝试下一通道；下载报告写入 `data/raw/download_report.json`。`data/raw/manifest.json` 已按实测结果锁定（`path` / `target_size=150` / `source_version` / `source_verified=true`），无需手工编辑：

```bash
python -m odin_persona.pipeline --source real --manifest data/raw/manifest.json \
    --output data/library/personas.real.jsonl
python -m odin_persona.pipeline --verify-only --input data/library/personas.real.jsonl
```

历史 25 行预览的 manifest 保留为 `data/raw/manifest.preview.json`，用于复现 `personas.real_preview.jsonl`。次源 PsyAgent（`--only psyagent_8b`）请用**单独 manifest 单独输出**，不要与 SPB 按行合并。详见 `PERSONA_GENERATION.md` §7。

---

## 更换 LLM 后端

默认 `mock`（离线确定性，无需密钥）。`examples/run_agents.py` 与 `validation/run.py` 都读取 `ODIN_LLM_BACKEND`（验证脚本另支持 `--backend`），换模型不会改动任何 Persona 记录：

```bash
export ODIN_LLM_BACKEND=openai_compat
export ODIN_LLM_BASE_URL=https://api.openai.com/v1
export ODIN_LLM_API_KEY=...          # 由使用方提供
export ODIN_LLM_MODEL=gpt-4o-mini
python -m validation.run --library data/library/personas.real.jsonl \
    --out-dir validation_runs/real_model
python examples/run_agents.py --library data/library/personas.real.jsonl
```

**交付包不含任何 LLM 凭证，因此默认产物未包含真实模型行为证据。** 已完成的是 `scripts/verify_llm_protocol.py`：进程内起一个符合 OpenAI Chat Completions 格式的本地端点，用 `openai_compat` 后端跑完整条 80 次验证链，检查请求构造、Bearer 鉴权、每 Agent 独立 system prompt 注入、响应解析、状态/记忆/日志、以及后端切换后结论仍关闭。结果见 `validation_runs/protocol/protocol_verification.json`，其中 `evidence_type = "PROTOCOL_CONTRACT_ONLY"`、`real_model_used = false` —— **这是协议契约证据，不是真实模型行为证据，也不构成拟人化证据**。填入上述四个环境变量后重跑即可补齐真实模型那一层。

Pipeline 的 LLM 补全默认**关闭**，仅在 `--enricher llm` 时启用，且只能补白名单字段（不能补姓名、年龄、人格、表达风格）。

---

## 目录结构

```
agent_population/
├── DATASET_AUDIT.md / PERSONA_SCHEMA.md / PERSONA_GENERATION.md
├── AGENT_RUNTIME.md / VALIDATION.md / README.md / pyproject.toml
├── odin_persona/           # Schema、规则、IO、适配器、去重、补全、校验、Pipeline
│   └── adapters/           # spb / psyagent / personahub（可插拔）
├── llm/                    # mock / openai_compat / registry
├── runtime/                # config / prompt / store(SQLite) / agent
├── validation/             # scenarios / evaluate / run
├── scripts/
│   ├── fetch_datasets.py       # 镜像优先下载 + 校验和
│   └── verify_llm_protocol.py  # OpenAI 兼容协议契约验证
├── data/raw/               # 5,000 行原始文件、两份 manifest、来源说明、下载报告
├── data/library/           # 150 条真实 Library + 演示/预览 + report.json
├── examples/               # 5 个可运行示例 Agent 与输出
├── tests/                  # 35 个 pytest 用例
└── validation_runs/        # 演示库 / 真实库 / 协议契约三套产物
```

---

## 关键设计约束

| 约束 | 实现 |
|---|---|
| 字段级溯源，LLM 生成不得伪装成数据事实 | 每个叶字段强制 `field_provenance`；四级来源 + `unavailable` 空值状态；V1–V3 硬门禁 |
| 不为填满字段虚构 | 30 个初步字段中 16 个判为 `unavailable`，`values_interests` 整块留空 |
| 不跨库拼接、不假设同一人 | 单源约束 V4；A/B 组独立 |
| 不共享同一 system prompt | 每 Agent 由自身字段渲染，实测 5/5 不同；协议层亦验证 5 份独立注入 |
| 记忆与人格分离、基础属性不可变 | 三层分离 + `frozen=True` + 每轮 `persona_sha256` 比对 |
| 不提前写入意见/网络/极化 | `extra="forbid"`、V7 边界检查、行动空间白名单、禁用治理动作 |
| 不把合成数据说成真实调查数据 | 每条记录标注来源；演示夹具显式标注；PIPPA / divdata 排除 |
| 不凭 LLM 自评下结论 | 纯规则统计 + `conclusion_allowed=false` 结构性关闭；无人工评分前置，也不以人评解锁 |

---

## 已知限制

1. **真实模型行为证据缺失**：交付包不含 `ODIN_LLM_API_KEY` 或本地模型服务；已跑通协议契约验证，但真实模型下的行为需按上节命令补跑。
2. **PsyAgent / PersonaHub 适配器**：代码就绪，但未用下载文件实测（Parquet 列名、CSV 列名均标注「未核实」，不写死映射）。
3. **mock 后端**：只验证机制，不证明拟人化；换真实模型后输出不再逐轮可复现，但拟人化判定仍不在本模块范围。
4. **阈值**：去重相似度 `0.85`、差异性等均为「建议，需在规格中锁定」，不作验收线。
5. **T4 维度**：因 `values_interests` 全为 `null`，只测背景文本一致性，不得称为价值观验证。
6. **数据通道**：`hf-mirror.com` 为第三方镜像；已用「全文件 SHA-256 + 表头 + 与官方 raw 前 25 行逐字比对」三重核对，许可仍按 SPB-2508 的 CC BY 4.0 署名。

---

## 项目边界

本模块只提供**静态人物档案 + 独立 Agent Runtime + 标准化 `act()` 接口**。意见初值、连边、曝光位、治理动作、网络演化、极化机制均不在本模块内，也不在 `action_space` 中。下游实验系统通过 `runtime.act(agent_id, context)` 接入即可。
