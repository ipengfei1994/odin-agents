# 09｜E0：模型准入基准

**对应方案**：plan.md §9；脚本 `pilot/scripts/bench_llm.py`
**用途**：E0 跑完后，让助手解读结果、比较候选模型、决定主模型，并判断是否需要先修改居民 prompt。

---

## 运行命令

```bash
cd pilot
python scripts/bench_llm.py --set llm.backend=ollama llm.model=qwen3:4b-instruct-2507-q4_K_M --out analysis/bench_qwen3_4b
python scripts/bench_llm.py --set llm.backend=ollama llm.model=qwen2.5:3b-instruct-q4_K_M --out analysis/bench_qwen25_3b
# 可选：量化对照
python scripts/bench_llm.py --set llm.backend=ollama llm.model=qwen3:4b-instruct-2507-q8_0 --out analysis/bench_qwen3_4b_q8
```

每个模型产出 `bench_raw.csv`（每次调用一行，含原始输出）、`bench_summary.csv`（按居民 × 情境汇总）、`bench_gates.json`（门槛是否通过）。

---

## Prompt A：解读基准、选择主模型

```text
附件是两个（或三个）本地模型在 E0 基准上的结果：bench_summary.csv、bench_gates.json，以及 bench_raw.csv 中每个模型随机抽取的 10 行（含 utterance 和 raw_last）。

基准设计：4 位居民（A1 菜农奶奶，初值 dim0=-0.45；B1 环卫站站长，+0.45；C3 网约车司机，+0.10；D2 孩子哮喘的全职妈妈，-0.40），两个情境：
- quiet：没有任何消息和事件（理想情况：意见基本不变）；
- mixed：一条家人消息 + 一条立场相反的邻居消息 + 一条论坛极端谣言（理想情况：有合理变化，但不应一次跳到极端，也不应完全无视输入）。
每个情境 10 个不同种子 + 3 次同种子重复。门槛：最终有效率 ≥ 95%、首次有效率 ≥ 90%、p95 延迟 ≤ 15s、mixed 中 dim0 标准差 ≤ 0.15、quiet 中 dim0 平均绝对偏移 ≤ 0.10、quiet 中与人设同号率 ≥ 80%。

请：
1. 用一张表对比各模型：每个门槛的实测值与是否通过、平均 tokens/s、p95 延迟。
2. 行为解读：
   a) quiet 情境下是否有系统性漂移（例如所有人都向 0 靠拢 = “和稀泥”；或都向负值 = 对“焚烧厂”有先验负面倾向）？
   b) mixed 情境下，反对者收到谣言后是否更反对？支持者收到谣言后是更支持（抗拒）、不变还是被拉向反对？这些模式是否“像人”？
   c) utterance 是否符合人设（菜农奶奶说话像不像 68 岁菜农）？有没有编造数字？
3. 推荐主模型，并说明：推荐依据、它的主要缺点、这些缺点会如何影响试点哪一个问题（P2~P6）。
4. 如果没有模型通过全部门槛：指出最接近通过的模型，以及最可能通过修改 prompt 解决的问题（交给 03 号 prompt B 处理）与只能通过换模型解决的问题。
5. 估算用推荐模型跑一次完整运行（12 人 × 24 天 + 48 次 probe ≈ 336 次调用）的耗时。

注意：同种子重复不一致在 GPU 上是常见现象，只需报告，不作为淘汰依据。
```

## Prompt B：扩展基准（可选）

```text
我想在 bench_llm.py 中增加两类检查，请给出代码补丁（保持现有输出文件格式，新列追加在末尾）：
1. 位置偏差：mixed 情境中把三条消息的顺序做 3 种排列，统计 influenced_by 是否偏向第一条或最后一条。
2. 刻度理解：增加一个 probe_scale 情境，在 prompt 中只要求居民用文字说出态度，再用同一模型把文字映射到 -1~1；比较映射值与直接报数的一致性。
给出新增的门槛建议（附理由），并更新 GATES 字典。
```

---

## 期望产出

- 模型对比表、行为解读、主模型推荐；
- 若需要改 prompt：明确列出问题，转到 `03_families_agents.md` 的 Prompt B 处理，改完后**重跑 E0**。
