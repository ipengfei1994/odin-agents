# stage0/reports 索引

全部由 `baseline/run_baseline.py` 从 `baseline/data/*.csv` 自动重建，**不要手改**。

## 表

| 表 | 内容 | 回答的问题 | 数据来源 |
|---|---|---|---|
| `tables/t1_grid_summary.csv` | 27 配置末态（3 种子）+ 与文档逐格差值 + 组成效应 | 基线对得上吗？各配置长什么样？ | `g3_grid_runs.csv` |
| `tables/t2_contrasts.csv` | 11 组配对对比（extreme 与 joint 各一套） | 谁比谁好、好多少、区间多宽 | `g3_replicates_runs.csv` |
| `tables/t3_uncertainty.csv` | 方差分解 + 样本量反推 | 3 个种子够不够 | 同上 |
| `tables/t4_failure_cases.csv` | 499 条被标记的逐次运行 | 哪些运行属于失败/删失 | 同上 |
| `tables/t5_alert_leadtime.csv` | 预警步、提前量、删失数（渐进极化） | 能不能提前预警、提前多久 | `g3_progressive_runs.csv` |
| `tables/t6_recovery.csv` | 撤出时水平与回弹量 | 停投后治理效果能留住吗 | `g3_recovery_runs.csv` |
| `tables/t7_dose_response.csv` | 剂量-反应（random 布点） | 阈值在哪、是否非单调 | `g3_grid_runs.csv` |
| `tables/t8_sensitivity.csv` | `lam_trust × w_gov` 敏感性 | 结论依赖哪个未标定旋钮 | `g3_sensitivity_runs.csv` |
| `tables/t9_preheat_scan.csv` | 预热时长 30/60/90/120 | 预热是否有内点最优 | `g3_replicates_runs.csv` |
| `tables/t10_metric_threshold.csv` | `τ_ext` 从 0.50 扫到 0.70 | 指标结论对阈值敏感吗 | `g3_metric_probe.csv` |
| `tables/t11_confirm_holdout.csv` | 7 条预注册判据在**独立种子 100–139** 上的复核结果 | 结论是不是调参调出来的 | `g3_holdout_criteria.csv` |

## 图

| 图 | 内容 | 对应报告章节 |
|---|---|---|
| `figures/fig1_phase_grid.png` | 治理效果相图（2 模式 × 2 布点 × 3 剂量，上下两行为 τ=30/60 的 extreme 与 backfire 率） | S0-01 §3.2、§3.4 |
| `figures/fig2_paired_forest.png` | 配对效应森林图（Δ 与 95% CI，左=更好） | S0-01 §3.1–§3.4 |
| `figures/fig3_seed_spread.png` | 各配置 40 个种子的末态分布（箱线 + 散点） | S0-01 §5.1 |
| `figures/fig4_alert_leadtime.png` | 渐进极化下 J(t) 均值与 10–90 分位带、预警/事件阈值 | S0-01 §3.5 |
| `figures/fig5_sensitivity.png` | `cross − direct` 在 `lam_trust × w_gov` 上的热力图（绿=跨维更好） | S0-01 §6 |

> 注：图内标签使用英文，避免不同机器上中文字体缺失导致乱码；正文用中文解释。
