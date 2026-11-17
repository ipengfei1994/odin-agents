# ODIN Agent Population · 对接说明

> 协作对接文档，不随仓库分发。收到后请先按 §1 取得仓库访问。

## 0. 一句话

本包交付一个**虚拟人物群落**：150 条可溯源的合成 Persona、可重复的生成 Pipeline、轻量 Agent Runtime、标准化 `act()` 接口，以及一套可复现的一致性验证。

**下游实验系统（意见传播、意见—网络共演化、极化、外部事件干预、网络拓扑生成、实验假设与结果分析）不在本包内**，由协作方实现。本包只提供独立参与者与标准调用接口，不预置意见初值、连边、曝光位或治理动作。

---

## 1. 仓库与访问

| 项 | 值 |
|---|---|
| 仓库 | `https://github.com/ipengfei1994/odin-agents`（**私有**） |
| 访问 | 需仓库所有者加为 Collaborator；SSH(22) 或 HTTPS 均可 |
| 本次交付目录 | `agent_population/` |
| 协作方代码位置 | `partner/`（已预留，见该目录 `README.md`） |
| 目录地图 | 仓库根 `REPOSITORY_MAP.md` |

`baseline/`、`stage0/`、`research/`、`.datef/` 是既往研究材料，本次提交**零改动**，请勿修改或引用。本次提交为纯新增，未删除或重命名任何既有文件。

---

## 2. 交付清单

| # | 交付物 | 位置 |
|---|---|---|
| 1 | 数据集审查（7 个资源：字段 / 规模 / 许可 / 风险 / 三类区分） | `DATASET_AUDIT.md` |
| 2 | 统一 Persona Schema（字段级强制溯源） | `PERSONA_SCHEMA.md` |
| 3 | 人物生成方法与六步流程 | `PERSONA_GENERATION.md` |
| 4 | Agent 运行机制与接口 | `AGENT_RUNTIME.md` |
| 5 | 一致性 / 差异性 / 记忆验证方案 | `VALIDATION.md` |
| 6 | 可运行 Python 源码 | `odin_persona/` `llm/` `runtime/` `validation/` `scripts/` |
| 7 | 初始 Persona Library | `data/library/personas.real.jsonl`（**150 条真实记录**） |
| 8 | 可运行示例 Agent | `examples/run_agents.py`（5 个 × 4 轮） |
| 9 | 安装 / 数据准备 / 生成 / 运行 / 测试 | `README.md` |

---

## 3. 快速开始

```bash
git clone git@github.com:ipengfei1994/odin-agents.git
cd odin-agents/agent_population

python -m venv .venv
# Windows: .venv\Scripts\activate     macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"

# 1) 复验导出库（V1–V9）
python -m odin_persona.pipeline --verify-only --input data/library/personas.real.jsonl

# 2) 跑 5 个示例 Agent
python examples/run_agents.py --library data/library/personas.real.jsonl

# 3) 六维行为一致性验证
python -m validation.run --library data/library/personas.real.jsonl \
    --out-dir validation_runs/real_library

# 4) 测试套件
python -m pytest tests -q

# 5) 无密钥的 OpenAI 兼容协议契约验证
python scripts/verify_llm_protocol.py
```

运行时只依赖 `pydantic`（读 Parquet 才需要 `pyarrow`），其余用标准库；无 langchain、无 `datasets` / pandas 等重依赖。

---

## 4. 数据性质（务必先读）

| 文件 | 条数 | 来源 | 能否用于实验 |
|---|---:|---|---|
| `data/library/personas.real.jsonl` | **150** | `marcodsn/SPB-2508` 完整文件 5,000 行分层抽样，`source_verified=true` | ✅ **正式交付的初始 Library** |
| `data/library/personas.jsonl` | 150 | `INTERNAL_TECHNICAL_DEMO` 本地程序化夹具 | ❌ 不是任何外部数据集记录，仅用于离线机制演示 |
| `data/library/personas.real_preview.jsonl` | 25 | 官方 raw 前 25 行逐字原文，`source_verified=false` | ⚠️ 历史小样本，仅作通道核对，不得做统计结论 |

**实证链**：完整 `data.jsonl` 5,000 行 / 3,209,643 字节 → SHA-256 `4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5` → `--probe` 核对 8 个表头字段 → 前 25 行与官方 raw 端点逐字比对一致 → 分层抽样 150 条。原始文件与 `data/raw/manifest.json` 一并入库，支持离线复现。

每条记录带 `source_dataset` / `source_record_id` / `field_provenance` / `transformation_history` / `confidence`；30 个初步字段中只有 11 个 `observed`、3 个 `derived`，**16 个判为 `unavailable` 留空**——`values` / `beliefs` / `interests` 整块为 `null`，不是缺失实现。

**许可**：SPB-2508 为 CC BY 4.0（Marco De Santis）。每条记录含 `attribution` 与 `source_license`，对外发布或引用须保留署名。

---

## 5. 接口契约

**只读 Persona**：`data/library/personas.real.jsonl`，每行一个 `PersonaRecord`（`odin.persona.v1`，Pydantic `extra="forbid"`）。

**唯一调用入口** `runtime.agent.AgentRuntime`：

| 方法 | 返回 |
|---|---|
| `agent_ids()` | `list[str]` |
| `load_persona(agent_id)` | `PersonaRecord`（冻结，不可写） |
| `act(agent_id, context, action_space=None)` | `AgentAction` |
| `observe_interaction(agent_id, other_agent_id, content)` | — |
| `get_actions(agent_id)` | 行动日志 |

```python
import sys
sys.path.insert(0, "../agent_population")

from runtime.agent import AgentRuntime
from runtime.config import RuntimeConfig

cfg = RuntimeConfig(db_path="partner_state.db", llm_backend="mock")
rt = AgentRuntime(
    "../agent_population/data/library/personas.real.jsonl", config=cfg
)
action = rt.act(
    rt.agent_ids()[0],
    {"scenario_id": "S1", "prompt": "Please introduce yourself."},
)
print(action.action_type, action.content, action.persona_sha256)
```

`context` 至少含 `prompt`。`AgentAction` 带 `turn` / `action_type` / `content` / `prompt_hash` / `model_id` / `persona_sha256` / `context_snapshot` / `created_at`。

**换模型**只需四个环境变量，不会改动任何 Persona 记录：

```bash
export ODIN_LLM_BACKEND=openai_compat
export ODIN_LLM_BASE_URL=https://api.openai.com/v1
export ODIN_LLM_API_KEY=...
export ODIN_LLM_MODEL=gpt-4o-mini
```

三层分离：不可变 `PersonaRecord`（JSONL）／`RuntimeConfig`（提示词模板 ID + 模型适配器）／`AgentState`（SQLite 记忆、状态、行动日志）。记忆与人格分开存储，基础属性每轮做 `persona_sha256` 比对，不会在对话中被改写。

---

## 6. 边界与红线

| 不要做 | 原因 |
|---|---|
| 改写 `agent_population/` 里的文件 | 已验证交付物；需要变更请先协商再提 PR |
| 把意见初值、连边、曝光位、治理动作写回 Persona | Schema 禁写 `opinion` / `edge` / `exposure` / `polarization` 等字段，V7 硬门禁 |
| 在 `action_space` 里传治理 / 极化 / 网络干预类动作 | `FORBIDDEN_ACTION_TOKENS` 直接抛错 |
| 把演示夹具 `personas.jsonl` 当数据源 | 它不是数据集记录 |
| 按行合并 SPB 与 PsyAgent 记录 | 单源约束 V4，不得假设不同记录来自同一真人 |
| 用 LLM 补写姓名 / 年龄 / 人格 / 表达风格 | `OBSERVED_ONLY_FIELDS` 禁止；补写只能落白名单字段并标 `generated` |
| 把背景文本里的立场、态度当作意见初值或连边依据 | 这些只作静态背景，属运行时禁用字段 |

**不要把合成数据描述为真实人类调查数据。** PersonaHub、PIPPA、divdata 等未纳入初始 Library，取舍理由见 `DATASET_AUDIT.md`。

---

## 7. 代码放哪

`partner/` 已预留（`README.md` + `.gitkeep`）。建议 `src/` / `configs/` / `tests/` / `results/` 分区，结构不强制，但请写明入口与运行命令。

**提交纪律**：仓库工作区存在大量未跟踪的内部研究材料，提交时**只用精确路径**，禁止 `git add -A` / `git add .`：

```bash
git add partner/ REPOSITORY_MAP.md
git add agent_population/     # 其内部 .gitignore 已排除运行时产物
```

`agent_population/.gitignore` 已排除 `__pycache__`、`.pytest_cache`、`*.db`、`.venv`、历史盲评模板与对接说明；测试输入 / 输出 / 评价结果保留入库。

---

## 8. 已知限制

1. **真实模型行为证据缺失**：默认交付使用离线确定性 `mock` 后端；已完成 OpenAI 兼容**协议契约**验证（80/80 请求全项通过），但 `evidence_type = "PROTOCOL_CONTRACT_ONLY"`、`real_model_used = false`。这是适配器与 Runtime 的契约证据，**不是真实模型行为证据**，填入 §5 的四个变量后需重跑验证链。
2. **PsyAgent / PersonaHub 适配器**：代码就绪，但未用下载文件实测；Parquet / CSV 列名标注「未核实」，未写死映射。两组必须各用一份 manifest、各自单独输出。
3. **阈值**：去重相似度 `0.85`、差异性等均为「建议，需在规格中锁定」，不是验收线。
4. **T4 维度**：因 `values_interests` 全为 `null`，只测背景文本一致性，**不得称为价值观验证**。
5. **评价方法**：纯规则与统计，未使用 LLM 自评；`conclusion_allowed=false` 结构性关闭，本模块不判定「Agent 是否成功拟人化」，无人工评分环节。

---

## 9. 需要协作方提供

| 项 | 用途 |
|---|---|
| LLM 端点 / 模型 / 凭证（可选） | 补齐真实模型行为证据，复跑 §3 的验证链 |
| 下游接口规格 | `context` 字段约定、期望的 `action_space`、行动结果如何回传 |
| 议题维度与语料定义 | 若后续需要接 κ 语料或投影器，对齐输入格式 |
| 你的模块入口与运行命令 | 便于写入 `partner/README.md` 并做联调 |

---

## 10. 实测数字与复现

| 项 | 结果 |
|---|---|
| 真实 Library | 150 条，`source_verified_records=150`、`generated_field_count=0`、`max_pair_similarity=0.2442` |
| Pipeline | V1–V7/V9 全绿；两次重跑 SHA 逐字节一致 |
| 示例 Agent | 5 个 × 4 轮 = 20 次行动，**5/5 独立 system prompt**，Persona 哈希全程未变 |
| 六维验证（真实库） | 80 次调用；身份 / 记忆召回 1.0、`upper_ratio_cv=0.0238`、跨 Agent Jaccard 均值 0.3892 |
| 协议契约 | 80/80 HTTP 请求全项通过（路径、Bearer、system+user、5 份独立注入、解析、状态与日志） |
| 测试套件 | `pytest tests -q` → **35 passed** |

测试输入、模型输出与评价结果分别留在 `validation_runs/`（演示库）、`validation_runs/real_library/`（真实库）、`validation_runs/protocol/`（协议契约）。

---

## 11. 回传

建议以 PR 形式提交到 `partner/`，附：运行命令、依赖声明、`pytest` 结果、以及任何接口变更说明。接口如需调整，请先提 issue 协商，不要直接改 `agent_population/`。
