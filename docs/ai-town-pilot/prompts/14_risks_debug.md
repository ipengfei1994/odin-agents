# 14｜风险与应对（调试 prompt）

**对应方案**：plan.md §14
**用途**：当运行结果“看起来不对”时，把症状和数据交给助手，按 plan.md 的风险表做系统诊断。

---

## Prompt A：行为异常诊断

```text
我的 AI 小镇试点 LLM 组出现了异常现象，请帮我诊断。

【现象】${例如：L1 中所有居民在 5 天内都收敛到 0 附近；或 update_rate 几乎为 0；或 L1 与 L0 几乎没有差别；或 capped 比例 30%}
【条件与种子】${例如 L1_llm_none seed 101~103}
【附件】
- metrics.csv（该条件全部种子）
- opinion_states.csv 中 3 位居民的轨迹
- reasons.jsonl 中这 3 位居民第 1、5、10、20 天的记录
- llm_calls.jsonl 中 2 条完整调用（含 prompt 与原始输出）
- E0 的 bench_summary.csv

请按以下顺序排查，并对每项给出“支持 / 不支持 / 无法判断”及依据：
1. 模型先验：E0 的 quiet 情境是否已出现同样的漂移？L0（孤立）是否同样出现？若是，这是模型自身偏差而非社会互动。
2. 锚定与冻结：proposed 是否经常等于 before？utterance 与 reason 是否在变而数值不变？
3. 无视输入：influenced_by 为空的比例；收件箱是否被正确渲染（检查 prompt 原文）；消息是否因为 inbox_max 被截掉。
4. 刻度误解：是否把 waste_change_need 当成 plant_support（两维相关异常高或异常低）？
5. 和稀泥 / 附和：是否几乎所有 action 都是 bridge，emotion 都是平静？
6. 截断：capped 比例；被截断前的 proposed 是否经常是 ±1？

然后给出：最可能的原因、最小修改方案（prompt / 参数 / 模式改为 hybrid / 换模型）、修改后需要重跑的范围。
同时判断：这个“异常”本身是否是一个值得报告的发现（例如“4B 模型在无冲突输入下系统性趋于中立”），以及应当如何在报告中如实描述。
```

## Prompt B：程序错误诊断

```text
运行试点时程序报错或产出的数据不完整，请帮我定位。

【命令】${命令}
【报错】${完整 Traceback}
【运行目录中已有的文件】${ls 结果}
【相关代码】${报错涉及的文件，例如 simulation.py、llm.py}

请：
1. 指出出错的代码位置与原因；
2. 给出最小补丁（与现有代码风格一致）；
3. 给出一个能复现该错误的 pytest 测试（使用 mock 后端，不依赖 Ollama）；
4. 说明已经产生的不完整运行目录应如何处理（删除哪个目录后续跑；done.json 不存在的目录会被 run_matrix 重新运行）。
```

---

## 风险速查（同 plan.md §14）

| 风险 | 识别信号 | 首选应对 |
|---|---|---|
| 和稀泥 / 附和 | L0、L1 中 `var_x0` 迅速下降 | 强化人设利益；提高温度；记录为发现；改用 hybrid |
| 无视收件箱 | `influenced_by` 长期为空，L1≈L0 | 检查收件箱渲染；缩短 system；换模型 |
| 数值冻住 | `update_rate`≈0 而话语在变 | 以 probe 和话语标注为主；hybrid |
| 数值乱跳 | `capped` > 10% | 强调刻度锚点；保留截断 |
| JSON 失败多 | `first_try_valid` < 90% | 确认 Ollama 支持 schema；降 `num_predict`；换模型 |
| 太慢 | 单次 > 60 分钟 | workers=2 → num_ctx 3072 → 减 probe → 3 家庭 → 换 3B |
| 显存不足 | `ollama ps` 显示 CPU 占比 | 降 num_ctx 或并发 |
| 风险源生成被拒 | amplifier 调用失败 | 主实验用话术库 |
| 位置偏差 | `influenced_by` 与 `order` 相关 | 已随机化；报告相关 |
| 过度外推 | — | 固定使用“探索性、3 个种子”措辞 |
