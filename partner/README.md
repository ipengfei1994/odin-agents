# partner/ — 协作方代码位置

本目录为**下游实验系统**预留，与 `agent_population/` 并列、互不侵入。

## 谁用这里

意见传播动力学、意见—网络共演化、群体极化、外部事件干预、社交网络拓扑生成、实验假设与结果分析等，**不在** `agent_population/` 内实现，请放在本目录。

## 建议结构

```
partner/
├── README.md          # 本文件（可追加你的模块说明）
├── .gitkeep
├── src/               # 你的模块
├── configs/           # 你的实验配置
├── tests/             # 你的测试
└── results/           # 你的产物（大文件请自行 .gitignore）
```

结构不强制，但请写明入口与运行命令。

## 接口契约（唯一入口）

只读 `agent_population/data/library/personas.real.jsonl`：每行一个 `PersonaRecord`（`odin.persona.v1`），带字段级 `field_provenance`。调用 `runtime.agent.AgentRuntime`：

| 方法 | 返回 |
|---|---|
| `agent_ids()` | `list[str]` |
| `load_persona(agent_id)` | `PersonaRecord`（冻结，不可写） |
| `act(agent_id, context, action_space=None)` | `AgentAction` |
| `observe_interaction(agent_id, other_agent_id, content)` | — |
| `get_actions(agent_id)` | 行动日志 |

最小示例（在 `partner/` 目录下执行）：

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

`context` 至少含 `prompt`。`AgentAction` 带 `turn` / `action_type` / `content` / `prompt_hash` / `model_id` / `persona_sha256` / `context_snapshot` / `created_at`。换真实模型设 `ODIN_LLM_BACKEND=openai_compat` 及 `ODIN_LLM_BASE_URL` / `ODIN_LLM_API_KEY` / `ODIN_LLM_MODEL`，**不会改动任何 Persona 记录**。

## 红线

| 不要做 | 原因 |
|---|---|
| 改写 `agent_population/` 里的任何文件 | 已验证交付物；需要变更请先协商再提 PR |
| 把意见初值、连边、曝光位、治理动作写回 Persona | `PersonaRecord` 冻结且 `extra="forbid"`，V7 边界门禁会拒绝 |
| 在 `action_space` 里传治理 / 极化 / 网络干预类动作 | `FORBIDDEN_ACTION_TOKENS` 会直接抛错 |
| 把 `data/library/personas.jsonl` 当数据源 | 它是程序化演示夹具，不是任何外部数据集记录 |
| 按行合并 A 组 SPB 与 B 组 PsyAgent | 单源约束 V4，不得假设不同记录来自同一人 |
| 用 LLM 扩写姓名 / 年龄 / 人格 / 表达风格 | `OBSERVED_ONLY_FIELDS` 禁止；补写只能落白名单字段并标 `generated` |

## 提交纪律（重要）

仓库工作区存在大量**未跟踪**的内部研究材料。提交时**只用精确路径**：

```bash
git add partner/ REPOSITORY_MAP.md
git add agent_population/    # 其内部 .gitignore 已排除运行时产物
```

**不要用 `git add -A` / `git add .`**，否则会把与研究无关的内部文件一并纳入。

## 依赖

本包运行时只需 `pydantic`（读 Parquet 才需要 `pyarrow`），其余全用标准库。你的模块若引入额外依赖，请在 `partner/` 内自行声明 `requirements.txt` / `pyproject.toml`，不要修改 `agent_population/pyproject.toml`。
