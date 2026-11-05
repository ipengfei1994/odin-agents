# 10｜数据记录规范

**对应方案**：plan.md §10；代码 `pilot/aitown/storage.py`、`simulation.py` 中的 `_log_*` 与 `_write_static`
**用途**：
- Prompt A：审查记录是否足以复现与审计任一运行；
- Prompt B：实现数据完整性检查脚本；
- Prompt C：把一次运行的原始记录“讲成故事”，用于人工追溯某个居民的变化。

---

## Prompt A：审查记录完整性

```text
附件是试点的数据记录规范（plan.md 第 10 节）和一次运行目录中每个文件的前 5 行。

请从“复现、审计、分析”三个角度检查：
1. 复现：仅凭 config.json（含完整配置、场景全文、prompt 哈希、git commit、模型名）和代码，能否重现这次运行？还缺什么（例如 Ollama 版本、模型文件的 digest、GPU 型号、驱动版本）？给出获取这些信息的方法和写入 config.json 的代码补丁。
2. 审计：任取一位居民第 t 天的意见变化，能否追溯到：他当天收到了哪些消息（deliveries）、消息原文与发送者立场（messages）、模型的完整输入与原始输出（llm_calls）、是否被截断（opinion_states.capped）、给出的理由（reasons）？若有断点，指出缺失的字段。
3. 分析：analyze.py 需要的字段是否都有？是否存在同一信息在两个文件中重复、可能不一致的情况？
4. 隐私与体积：save_full_prompt=true 时 llm_calls.jsonl 大约多大（按 336 次调用、每次 prompt 约 3KB 估算）？15 个 LLM 运行总计多大？是否需要压缩或拆分？
```

## Prompt B：实现完整性检查脚本

```text
请编写 pilot/scripts/check_runs.py，对 runs/<实验名>/ 下所有运行做完整性检查，输出一张表（每个运行一行）和总结论。检查项：
1. 必需文件是否齐全：config.json、agents.csv、edges.csv、opinion_states.csv、messages.jsonl、metrics.csv、done.json；LLM 组还需要 llm_calls.jsonl、reasons.jsonl、probes.csv。
2. opinion_states.csv 的行数 = 人数 × 2 维 × (步数 + 1)；每个 (agent, dim) 的 step 从 0 连续到 T。
3. 每条 deliveries 的 msg_id 都能在 messages.jsonl 中找到；每条 reasons 中的 influenced_by / pushed_away_by 都能在当天该居民的 deliveries 中找到。
4. after 均在 [-1,1]，相邻步变化不超过 max_delta。
5. config.json 中 git_commit 不含 "-dirty"（含则警告）；同一条件下所有种子的 prompt_versions 与 scenario_sha 一致（不一致则报错）。
6. done.json 中 llm_failed / llm_calls、fallback_updates 的比例，超过 2% 时警告。
使用 pandas 与标准库，不引入新依赖；输出到 analysis/<实验名>/run_check.csv，并在终端打印通过 / 警告 / 失败的数量。附带 pytest 测试（用 mock 后端生成一个运行再检查）。
```

## Prompt C：追溯某位居民的变化

```text
下面是某次运行中居民 ${agent_id}（${姓名}）从第 ${t1} 天到第 ${t2} 天的记录：
- opinion_states.csv 中该居民的行；
- deliveries.jsonl 中他收到的消息编号与渠道；
- messages.jsonl 中对应消息的原文与发送者立场；
- reasons.jsonl 中他每天的 reason、influenced_by、pushed_away_by、memory；
- interventions.jsonl 中针对他的治理记录。

请按天写出他的“意见变化日志”：当天听到了什么 → 他说了什么 → 两维意见如何变化 → 他自述的原因 → 你对这一变化是否合理的判断（是否与人设一致、是否与听到的内容一致、是否有编造）。
最后总结：他的变化主要由家人、跨家庭熟人、论坛还是调解员驱动？是否出现“被推远”（pushed_away_by 非空且 |dim0| 增大）的反弹迹象？
只依据给出的记录，不要推测记录以外的信息。
```

---

## 期望产出

- 复现信息补丁（Ollama 版本、模型 digest 等）；
- `check_runs.py` 与测试；
- 个体变化日志（可直接作为试点报告中的案例）。
