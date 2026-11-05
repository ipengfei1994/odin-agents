# AI 小镇 3~5 家庭本机试点：文档索引

> **停用说明（2026-11-02）**：这里是研究设计记录。`pilot/` 引擎和 `family-town-v1` 已删除，不能再按文中命令运行。学到的规则社会在 [`odin-sim/docs/society.md`](../../odin-sim/docs/society.md)。剧本、prompt 文本和人物表保留在 [`data/`](../../data/README.md)。

- **完整方案**：[`plan.md`](plan.md)（18 个章节 + 附录，当时的执行记录）
- **保留的剧本与 prompt 文本**：[`../../data/town/`](../../data/town/)
- **当前仿真**：[`../../odin-sim/docs/society.md`](../../odin-sim/docs/society.md)（`society-v1`，不再使用家庭小镇适配器）

## 各章节 prompt

每个文件对应方案的一个章节，包含：用途、需要一并提供的材料、可直接复制的 prompt、期望产出。
涉及本地模型的章节还附有运行时 prompt 全文与设计理由（运行时以 `pilot/prompts/*.txt` 为准）。

| 文件 | 章节 | 主要用途 |
|---|---|---|
| [`00_master.md`](prompts/00_master.md) | 总控 | 新对话开场，交代背景与工作纪律 |
| [`01_goals.md`](prompts/01_goals.md) | §1 试点定位 | 审查目标；试点后判定 Go / No-Go |
| [`02_scenario.md`](prompts/02_scenario.md) | §2 场景与议题 | 审查维度与事件；生成第二个对照场景 |
| [`03_families_agents.md`](prompts/03_families_agents.md) | §3 家庭与居民 | 审查人设；改进居民 prompt；**附居民运行时 prompt** |
| [`04_network_flow.md`](prompts/04_network_flow.md) | §4 网络与流程 | 审查信息流；实现网络扩展 |
| [`05_dynamics.md`](prompts/05_dynamics.md) | §5 意见更新 | 审查公式；参数扫描；小规模理论推导 |
| [`06_amplifier_governance.md`](prompts/06_amplifier_governance.md) | §6 风险源与治理 | 生成 / 审查话术库；审查治理设计；**附治理与风险源运行时 prompt** |
| [`07_matrix_budget.md`](prompts/07_matrix_budget.md) | §7 实验矩阵 | 按实测核算机时；审查对照逻辑 |
| [`08_deployment.md`](prompts/08_deployment.md) | §8 本机部署 | 安装清单；部署排错 |
| [`09_e0_benchmark.md`](prompts/09_e0_benchmark.md) | §9 E0 基准 | 解读基准、选择主模型 |
| [`10_data_logging.md`](prompts/10_data_logging.md) | §10 数据记录 | 审查可复现性；完整性检查脚本；个体追溯 |
| [`11_metrics_analysis.md`](prompts/11_metrics_analysis.md) | §11 指标分析 | 审查指标；解读报告；样本量规划 |
| [`12_quality_ethics.md`](prompts/12_quality_ethics.md) | §12 质控与伦理 | **附 probe 与标注运行时 prompt**；人工复核指南；伦理自查 |
| [`13_execution.md`](prompts/13_execution.md) | §13 执行步骤 | “实验操作员”模式逐步执行 M0~M7 |
| [`14_risks_debug.md`](prompts/14_risks_debug.md) | §14 风险与应对 | 行为异常与程序错误诊断 |
| [`15_report_next.md`](prompts/15_report_next.md) | §15 汇报与扩展 | 撰写试点报告；规划后续路线 |
| [`16_odin_platform.md`](prompts/16_odin_platform.md) | §17 ODIN-Sim 平台 | 研究问题→sweep 配置；设计类似的新小镇；平台诊断 |
| [`17_social_media.md`](prompts/17_social_media.md) | §18 社交平台与数据底座 | 设计社交平台实验；把一份新数据写成 datakit spec；写一个新的信息环境插件 |

## 推荐使用顺序

`00` → `01`（审查目标）→ `13`（开始执行 M0、M1）→ `08` / `09`（部署与 E0）→ `03` Prompt B（如需改 prompt）
→ `13`（M3、M4）→ `11` Prompt B、`12`（分析与复核）→ `01` Prompt B（Go / No-Go）→ `15`（报告与后续）。
