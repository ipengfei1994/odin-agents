# AGENT_RUNTIME.md — Agent 运行机制与接口说明

> **阶段**：Phase 4　|　**对应代码**：`runtime/`、`llm/`　|　**日期**：2026-11-15
> **依据**：`PERSONA_SCHEMA.md` §2、§8、§11.2

---

## 0. 结论先行

Runtime 采用**三层分离**：不可变 Persona（JSONL）／可替换 RuntimeConfig／可变 AgentState（SQLite）。这直接满足六项要求：基础属性不随轮次改变、记忆与人格分开、LLM 只负责情境判断与生成、运行时管理状态与记忆、可换模型、每次行动记录上下文。

**本次实测**：5 个示例 Agent × 4 轮 = 20 次行动，5 份 system prompt **全部不同**，Persona 哈希全程未变，20 条行动日志均含完整上下文快照。

---

## 1. 三层架构

```
┌─ Layer 1  PersonaRecord  【不可变 · JSONL】──────────────────┐
│  identity / personality / values_interests / social_profile │
│  provenance（含 field_provenance）                          │
│  Pydantic frozen=True + extra="forbid"                     │
│  ✗ 无 memory、current_state、渲染后 prompt、意见/连边字段    │
└──────────────────────┬───────────────────────────────────┘
                       │ agent_id（id_v1 确定性派生）
┌──────────────────────▼───────────────────────────────────┐
│ Layer 2  RuntimeConfig  【可替换】                          │
│  prompt_template_id / prompt_input_binding                 │
│  llm_backend / model_id / decoding_params / db_path        │
│  ✗ 不存 system_prompt 文本                                 │
└──────────────────────┬───────────────────────────────────┘
                       │
┌──────────────────────▼───────────────────────────────────┐
│ Layer 3  AgentStateStore  【SQLite · 可变】                 │
│  memories(episodic / interaction_history)                   │
│  states(current_state: turn, last_action_type)              │
│  action_log(context_json, prompt_hash, persona_sha256, …)  │
│  ✗ 永不回写 Layer 1                                        │
└───────────────────────────────────────────────────────────┘
```

| 任务书要求 | 实现位置 |
|---|---|
| 人物基础属性不能每轮被随意修改 | `schema.StrictModel` 用 `frozen=True`；`assert_persona_unchanged()` 比对每次行动记录的 `persona_sha256` |
| 记忆与人格分开存储 | PersonaRecord 无任何记忆字段；`AgentStateStore.memories` 独立 SQLite 表 |
| LLM 负责情境判断与自然语言生成 | `LLMAdapter.generate(messages) -> str`，Runtime 不做内容决策 |
| 运行时负责状态与记忆管理 | `AgentRuntime.act()` 编排取记忆、渲染、调用、写日志、写记忆、更新状态 |
| 支持更换不同 LLM 模型 | `llm/registry.py::build_llm_adapter`；亦可注入任意实现 `generate()` 的对象 |
| 记录每次行动及其上下文 | `action_log` 每行含 `context_json`（含 memories、turn、模板 ID）、`prompt_hash`、`model_id`、`action_json` |

---

## 2. 标准化调用接口

```python
from runtime import AgentRuntime, RuntimeConfig

cfg = RuntimeConfig(db_path="data/runtime/odin_agents.db", llm_backend="mock")
runtime = AgentRuntime("data/library/personas.jsonl", config=cfg)

runtime.agent_ids()                      # -> list[str]
p = runtime.load_persona(agent_id)       # -> PersonaRecord（只读）
action = runtime.act(
    agent_id,
    context={"scenario_id": "S1", "prompt": "A neighbour says hello."},
    action_space=["post", "comment", "like", "follow", "none"],  # 可选
)
runtime.observe_interaction(agent_id, other_agent_id, content)  # 写入互动记忆
runtime.get_actions(agent_id)            # -> 完整行动日志
runtime.assert_persona_unchanged(agent_id)
runtime.close()
```

`AgentAction` 字段：`agent_id`, `turn`, `action_type`, `content`, `prompt_hash`, `model_id`, `persona_sha256`, `context_snapshot`, `created_at`。

**`act()` 内部顺序**

1. 只读取 Persona；校验 `action_space` 不含治理/意见/连边动作。
2. 读 `states` 得 `turn`，读最近 `memory_window` 条记忆。
3. 用该 Agent 自身字段渲染 system prompt；拼装含 `[CONTEXT]` / `[MEMORY]` 的 user message。
4. 调 LLM；解析动作（纯文本 → `post`，或 JSON `{type, content}`）。
5. 写 `action_log`（含完整上下文快照、prompt hash、Persona hash、model id）。
6. 写一条 episodic memory，更新 `current_state.turn`。
7. 返回 `AgentAction`。

> **下游实验系统只需依赖 `act(agent_id, context) -> AgentAction`**。接口不暴露意见值、连边、曝光位或治理开关，与本项目「只做在线社媒意见空间模拟、治理作用点在曝光位」的长期口径保持解耦。

---

## 3. 每个 Agent 独立的 system prompt

`runtime/prompt.py::render_system_prompt()` 由 `prompt_input_binding` 中的字段渲染：

```
[IDENTITY]  name / username / age_group / background
[TRAITS]    personality_traits
[EXPRESSION_STYLE_CONTRACT]  expression_style 原文
[RULES]     保持身份与风格稳定、使用提供的记忆、不输出意见向量/连边/曝光位/治理动作
```

模板共享，**渲染结果不共享**：本次 5 个 Agent 得到 5 个不同 hash。

`runtime.config` 只存 `prompt_template_id` 与字段绑定，不存渲染后文本 —— 避免「所有 Agent 共享同一 system prompt」在配置层固化。

**边界落地**：`values_interests.*` 与 `social_profile.social_participation_tendency` 属 `RUNTIME_FORBIDDEN_FIELDS`，**不进入** `prompt_input_binding`，Runtime 不会读取它们推导意见初值、连边权重、激活概率或曝光位。`identity.background` 可作为静态背景文本进入提示词，但不会被解析成任何行为参数。

---

## 4. 记忆与状态

| 表 | 内容 | 说明 |
|---|---|---|
| `memories` | `kind=episodic`（自己每轮输出）／`kind=interaction_history`（他人消息） | 与 Persona 完全分离；`observe_interaction()` 写他人消息 |
| `states` | `{"turn": n, "last_action_type": ...}` | 唯一可变状态 |
| `action_log` | 每次行动一行 | `context_json` 含当轮 context、注入的 memories、turn、模板 ID |

`assert_persona_unchanged(agent_id)` 取该 Agent 所有日志里的 `persona_sha256` 去重比对，一旦有人试图在轮次间改 Persona，立即返回 `False`。

---

## 5. 可替换 LLM 后端

`llm/registry.py`：

| backend | 类 | 说明 |
|---|---|---|
| `mock`（默认） | `DeterministicMockLLM` | 离线确定性；无需 API key；按各 Agent 的 `expression_style` 施加可测的表面风格特征 |
| `openai_compat` / `openai` | `OpenAICompatLLM` | 标准库 `urllib` 调 `{base}/chat/completions`，兼容任何 OpenAI 格式服务 |

```bash
export ODIN_LLM_BACKEND=openai_compat
export ODIN_LLM_BASE_URL=https://api.openai.com/v1
export ODIN_LLM_API_KEY=...
export ODIN_LLM_MODEL=gpt-4o-mini
python -m validation.run --library data/library/personas.real.jsonl \
    --out-dir validation_runs/real_model
python examples/run_agents.py --library data/library/personas.real.jsonl
```

`examples/run_agents.py` 与 `validation/run.py` 均读取 `ODIN_LLM_BACKEND`（验证脚本另支持 `--backend` 参数），因此换后端会真正生效，不是只换配置文件。`evaluation.json` 会记录实际后端名，并在非 `mock` 时标注「输出不再逐轮可复现」；`conclusion_allowed=false` 不随后端改变。

**无密钥时的协议验证**：`scripts/verify_llm_protocol.py` 在进程内起一个 OpenAI Chat Completions 格式的本地端点，跑完整条 80 次验证链，检查请求构造、Bearer 鉴权、每 Agent 独立 system prompt 注入、响应解析与状态/记忆/日志。产物 `validation_runs/protocol/protocol_verification.json` 明确标注 `evidence_type = "PROTOCOL_CONTRACT_ONLY"`、`real_model_used = false` —— **这是协议契约证据，不是真实模型行为证据**。交付包不含 `ODIN_LLM_API_KEY` 或本地模型服务，真实模型层需使用方填入上述凭证后补跑。

也可直接注入：

```python
runtime = AgentRuntime(personas, config=cfg, llm=MyLLMAdapter())
```

`pytest` 中 `EchoLLM` 验证了换后端不改 Persona：`action.model_id` 变为 `echo-test-v0`，而 `load_persona()` 的 dump 逐字节相同。

> **`mock` 后端的定位**：它让整条链路在无网络、无密钥条件下可运行、可测试，并让「风格稳定性 / 身份复现 / 记忆连续性 / Agent 间差异」有可测信号。它**不是**拟人化能力的证明，见 `VALIDATION.md`。

---

## 6. 行动空间边界

`DEFAULT_ACTION_SPACE = ("post", "comment", "like", "follow", "none")`。

`_check_action_space()` 拒绝任何含 `governance` / `intervention` / `inject_opinion` / `set_opinion` / `set_edge` / `set_exposure` / `boost` / `polarization` 的动作名。意见传播、网络演化、极化与治理机制由其他研究成员负责，Runtime 不预留这些入口。

---

## 7. 运行示例与实测

```bash
python examples/run_agents.py
python examples/run_agents.py --library data/library/personas.real_preview.jsonl
```

输出 `examples/outputs/example_agents.jsonl`（每行动一行）+ `example_agents.summary.json`。本次实测：

| 项 | 值 |
|---|---|
| 示例 Agent 数 | 5（按 `expression_style` 最远优先选取） |
| 情境 / 轮数 | 4 组 × 5 Agent = 20 次行动 |
| 独立 system prompt | 5 / 5 |
| 独立 prompt hash | 20 / 20（含记忆与轮次） |
| Persona 全程未变 | `true` |
| 已记录行动 | 20 |

样例输出可见风格差异：全小写无标点、ALL CAPS、连发短问句、emoji 等各自的 `chatting_style` 契约均体现在文本表面。

---

## 8. Phase 4 检查结论

| 项 | 状态 |
|---|---|
| 加载 Persona、按背景人格理解情境 | ✅ 每 Agent 独立渲染，`[IDENTITY]`/`[TRAITS]`/`[MEMORY]` 注入 |
| 表达风格相对稳定 | ✅ `expression_style` 原文进入契约；`VALIDATION.md` T3 量化 |
| 记住经历与历史互动 | ✅ `memories` 表，两类记忆 |
| 多轮人物一致性 | ✅ 冻结模型 + 每轮 `persona_sha256` 比对 |
| 基础属性不可改 / 记忆人格分离 | ✅ |
| LLM 负责生成、Runtime 管状态 | ✅ |
| 可换模型 | ✅ 注册表 + 注入，测试覆盖 |
| 记录每次行动及上下文 | ✅ 20 条日志含完整快照 |
| 标准化接口、模块独立 | ✅ `act()` 单一入口，不含平台/拓扑/治理 |
| 未实现完整社媒平台 | ✅ 按任务边界，刻意不做 |
| 运行时不回写 Persona | ✅ `frozen=True` + 每轮哈希比对 |
