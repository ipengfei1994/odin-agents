# 13｜执行步骤（M0~M7）

**对应方案**：plan.md §13；操作说明 `pilot/README.md`
**用途**：让助手作为“实验操作员”陪你一步一步执行：每完成一步，你把输出贴给它，它判断是否通过验收、下一步做什么。

---

## Prompt（操作员模式）

```text
请作为我的“实验操作员”，带我逐步完成 AI 小镇 3~5 家庭试点的 M0~M7（见附件 plan.md 第 13 节）。规则：

1. 每次只给我“当前这一步”的命令（区分 Windows PowerShell 与 Linux/WSL 写法），以及这一步的验收标准。
2. 我执行后会把终端输出或关键文件内容贴给你。你逐条对照验收标准判定：通过 / 未通过 / 需要更多信息。
3. 未通过时，先给出诊断（最多 3 个可能原因与确认命令），修复后重做本步，不要跳步。
4. 通过时，用一行记录写入“试点执行日志”（步骤、时间、关键数字、结论），然后进入下一步。
5. 任何会改变实验设定的操作（改 prompt、改参数、改场景）都必须先说明影响哪些已有数据，并得到我的确认。
6. M4 是长时间挂机任务：给出防止中断的建议（关闭睡眠、接通电源、续跑命令），以及我睡前、醒来后各需要检查什么。

我的环境：${Windows 11 / WSL2 / Ubuntu}；仓库路径：${路径}；每晚可挂机：${小时数} 小时。
现在从 M0 开始。
```

---

## 步骤速查表

| 步骤 | 命令（在 `pilot/` 下） | 验收标准 |
|---|---|---|
| M0 环境自测 | `pip install -r requirements.txt`；`python -m pytest -q tests`；`python scripts/run_matrix.py --group all --optional --out runs_mock`；`python scripts/analyze.py --exp runs_mock/pilot_4fam --out analysis/mock` | 测试全通过；`analysis/mock/report.md` 存在 |
| M1 规则组 | `python scripts/run_matrix.py --group rule`；`python scripts/analyze.py --exp runs/pilot_4fam --out analysis/rule` | R1−R0 的 extreme、polarization_index 为正；轨迹可用公式解释 |
| M2 部署 + E0 | 见 `08_deployment.md`、`09_e0_benchmark.md` | 主模型通过 E0 门槛 |
| M3 单次试跑 | `python scripts/run.py --condition L2_llm_amp --seed 101 --out runs_try --set dynamics.mode=llm amplifier.enabled=true llm.backend=ollama` | 回退≈0；人工细读约 70 条话语与理由无系统性问题 |
| M4 LLM 主矩阵 | `python scripts/run_matrix.py --group llm --set llm.backend=ollama llm.workers=2` | 15 个运行均有 `done.json` |
| M5 分析 + 复核 | `python scripts/analyze.py --exp runs/pilot_4fam --out analysis/pilot`；`python scripts/annotate.py --exp runs/pilot_4fam --n 120 --set llm.backend=ollama` | 报告生成；两人完成标注并计算 κ |
| M6 Go/No-Go | 用 `01_goals.md` Prompt B | 判定表完成；正式实验种子数与机时已估算 |
| M7 扩展 | 例：`--set town.families=[A,B,C,D,E]`、`town.init_profile=polarized`、`governance.placement=hub` | 每个扩展用新的 `experiment.name`，避免与主数据混合 |

> 注意：扩展实验请同时修改 `experiment.name`（例如 `--set experiment.name=pilot_5fam`），否则会写进同一目录并被当作“已完成”跳过。

## 执行日志模板

| 步骤 | 时间（北京时间） | 关键数字 | 结论 | 备注 |
|---|---|---|---|---|
| M0 | | 测试 x/x 通过 | 通过 | |
| M1 | | R1−R0 extreme = ；PI = | | |
| M2 | | 模型 ；首次有效率 ；p95 延迟 | | |
| M3 | | 单次运行耗时 ；回退 | | |
| M4 | | 完成 x/15 | | |
| M5 | | κ = | | |
| M6 | | Go / No-Go | | |
