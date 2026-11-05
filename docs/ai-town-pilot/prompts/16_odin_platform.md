# 16｜在 ODIN-Sim 平台上运行与扩展

**对应方案**：plan.md §17；代码 `odin-sim/src/odin_sim/model/adapters/town.py`、配置 `odin-sim/configs/town/*.json`、说明 `odin-sim/docs/family-town.md`
**用途**：
- Prompt A：把一个研究问题写成 ODIN sweep 配置（含同 seed 对照），并给出运行与分析命令；
- Prompt B：设计一个“类似的”新小镇 / 新议题，只改 YAML 就能在平台上跑；
- Prompt C：平台运行出错或结果可疑时的诊断。

---

## Prompt A：研究问题 → sweep 配置

```text
附件：odin-sim/docs/family-town.md、odin-sim/configs/town/rule_governance.json、pilot/configs/base.yaml。

我的研究问题是：${研究问题，例如“治理对象从 random 换成 hub，跨维桥接（cross）的反弹率会不会下降，且在什么剂量以上才显著”}。

请：
1. 说明要比较的“只差一个因素”的条件，以及每个主运行的同 seed 对照是什么（写成 control.overrides）。
2. 写出完整的 sweep JSON：model 为 family-town-v1；mode / placement / beta_gov / tau / scenario 用 RunRequest 字段表达，
   其余配置写在 param_overrides（点号路径，必须是 base.yaml 中已存在的键）；axes 只放真正要扫描的维度。
3. 按规则组（种子 1~30）与 LLM 组（种子 101~103）分别给出配置；估算运行数（含对照）。LLM 组按我实测的
   ${单次运行分钟数} 分钟/次估算机时。
4. 给出 dry-run、执行、analyze、plot、curves 的完整命令；指明我应该看 results.csv 的哪些列（town.* 与 cost_*）。
5. 指出这个设计不能回答什么（例如规则模型把治理信任写进了公式，规则组结果只能说明机制自洽）。
```

## Prompt B：设计一个类似的新小镇

```text
附件：pilot/configs/town_qingxi.yaml、pilot/aitown/topic.py、odin-sim/docs/family-town.md §8。

我想研究的新议题：${议题，例如“河上游建水坝”}；地点与人群：${例如“临河镇，渔民、农户、镇干部、外出务工返乡者”}。

请生成一份新剧本 YAML（结构与 town_qingxi.yaml 完全相同），要求：
1. dim0 为敏感、容易两极分化的维度；dim1 为与之相关、多数人能达成共识的温和维度。为两个维度写 name、anchors，
   并提供可选覆盖字段 key（英文蛇形命名）、labels（5 档）、probe_scale（1~7）。
2. 5 个家庭、每家 3 人；初值 x0/x1 与人设一致（人设里不要出现会让模型推断出相反立场的线索）；
   家庭之间 dim0 有差异、dim1 相对接近。
3. 6 个公共事件（第 1、4、9、13、18、22 天），中性、可核实。
4. 风险源话术 6 条（只推动 dim0 向一端极化，不含可识别的真实人物与机构）；治理话术 dim1 与 dim0 各 6 条；
   rule_utterances 5 句；governance.phase_instructions（dim1 阶段不得提 dim0）；amplifier.channel_label。
5. 再给出对应的基础配置（复制 base.yaml，只改 town.scenario），以及一个 smoke sweep（mock 后端、6 天）
   用于检查剧本能否跑通。
6. 列出需要我人工核对的地方（例如人设与初值是否一致——这正是青溪镇预试中出过问题的地方）。
```

## Prompt C：平台诊断

```text
我在 odin-sim 下运行：${命令}
报错 / 现象：${粘贴输出，或描述“曲线为空”“指标列缺失”“结果和试点脚本不一致”等}
附件：sweep 配置、sweep_manifest.json、出问题那次运行的 manifest.json，以及（如有）artifacts/done.json。

请按以下顺序排查并给出可执行的修正：
1. `python -m odin_sim.cli models` 中 family-town-v1 是否可用；不可用时 unavailable 给出的原因。
2. 配置是否违反字段映射：mode / placement / scenario 取值、beta_gov ∈ [0,1]、param_overrides 拼写、
   是否在 param_overrides 里重复设置了由 RunRequest 表达的键。
3. 指标是否被跳过：sweep_manifest.json 的 skipped_metrics（未配置 control、指标不适用于该模型等）。
4. 是否命中了旧结果：修改过 pilot/configs 下的 YAML 但没有换 --out（run_id 只由 sweep 规格决定；
   对比 manifest 中 params.config_sha）。
5. 作图为空：curves 的列名需要 ord_ 前缀；plot 的 --metric 必须是 results.csv 中存在的列。
6. 与试点脚本结果不一致：用同一 seed、同一配置分别运行两条路线，对比 artifacts/opinion_states.csv 与试点输出。
```

---

## 期望产出

- 可直接运行的 sweep JSON 与命令清单、运行数与机时估算；
- 新剧本 YAML、基础配置与冒烟配置，以及人工核对清单；
- 针对报错的定位结论与修正步骤。
