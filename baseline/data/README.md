# 数据集说明与体检报告（baseline v1）

> 生成：`run_baseline.py`（模型 `g3-baseline-v1.0.0`）· 体检：`scripts/check_data.py`（全 PASS）
> 纪律：**一行 = 一次独立运行**，不得手改；任何均值/区间都由 `src/odin_g3/analysis.py` 从行重建。

## 1. 文件清单

| 文件 | 行数 | 内容 | 主键 | sha256(前16) |
|---|---|---|---|---|
| `g3_grid_runs.csv` | 81 | S1 网格：27 配置 × 3 种子 | (config_id, seed) | `9c60a6645a5e8b72` |
| `g3_replicates_runs.csv` | 560 | S2 扩大重复：14 配置 × 40 种子 | (config_id, seed) | `4ded9d6f4ec83dab` |
| `g3_progressive_runs.csv` | 60 | S3 渐进极化：3 配置 × 20 种子 | (config_id, seed) | `201bda08b336865c` |
| `g3_recovery_runs.csv` | 40 | S3 停投恢复：2 配置 × 20 种子 | (config_id, seed) | `ae384f84b7090a88` |
| `g3_progressive_series.csv` | 15 060 | 上表对应的 J(t)/E(t) 逐步序列（251 步/序列） | (config_id, seed, t) | `054be9257388edce` |
| `g3_sensitivity_runs.csv` | 240 | S4 敏感性：3×4 参数组合 × 2 模式 × 10 种子 | (lam_trust, w_gov, mode, seed) | `f14ff0e17a9ab45a` |
| `g3_metric_probe.csv` | 150 | 阈值稳健性：5 档 τ_ext × 3 配置 × 10 种子 | (config_id, tau_ext, seed) | `14d4c2b0d0f8c10d` |
| `g3_confirm_runs.csv` | 280 | **确认性复核**：7 配置 × 独立种子 100–139 | (config_id, seed) | `e1f4f030d22f0f3a` |
| `g3_confirm_lam0_runs.csv` | 80 | 确认性复核（关掉信任门 `lam_trust=0`）：2 配置 × 40 种子 | (config_id, seed) | `8d84bd5b8606a41b` |
| `g3_confirm_progressive_runs.csv` | 20 | 确认性复核（渐进场景）：1 配置 × 20 种子 | (config_id, seed) | `7ff33fd2a7680fd1` |
| `g3_holdout_criteria.csv` | 7 | 预注册判据的复核结果（C1–C6b） | (criterion) | `96b1bd75077ab431` |

合计 **1 511 次独立模拟 + 15 060 行逐步序列**（其中 380 次来自确认集种子 100–139，从未参与调参）。单次模拟 ≈ 70–90 ms（N=500、150 步），全流程 ≈ 2 分钟。

## 2. 字段字典（`g3_*_runs.csv`，38 列）

**标识与版本**

| 字段 | 说明 |
|---|---|
| `config_id` | 配置唯一名，格式 `{mode}_{placement}_b{β×1000:03d}_t{τ:02d}`，如 `cross_hub_b200_t60` |
| `mode` / `placement` / `beta_gov` / `tau` | 治理模式 / 布点 / 部署比例 / 预热门步数 |
| `beta_adv` / `network` / `init` / `steps` | 恶意源比例 / 拓扑 / 初值类型 / 演化步数 |
| `model_version` | `g3-baseline-v1.0.0` |
| `seed` | 随机种子（0–39；同种子跨配置同初值、同网络） |
| `network_hash` / `traj_hash` | 网络指纹 / 轨迹指纹（blake2b 前 16 位），用于跨机器复核 |

**规模**

| 字段 | 说明 |
|---|---|
| `n_adv` / `n_gov` / `n_ordinary` | 恶意源 / 治理节点 / 普通节点数（主口径分母 = `n_ordinary`） |

**主指标（普通节点口径）**

| 字段 | 说明 |
|---|---|
| `extreme_t0_ord` / `extreme_final_ord` | 初始 / 末态单维极端占比 |
| `joint_t0_ord` / `joint_final_ord` | 初始 / 末态联合极端占比 |
| `delta_extreme` | 同种子配对：`extreme_final_ord(处理) − extreme_final_ord(对照)`，负值=改善；`none`/`noadv` 行为空 |
| `joint_excess_final` | 同种子配对：`joint_final_ord` 之差 |

**对照口径**

| 字段 | 说明 |
|---|---|
| `extreme_final_all` / `joint_final_all` | 全体节点口径（含被钉死的角色节点）。与 `*_ord` 的差 = 组成效应，见 S0-03 §4.2 |

**反噬（同种子配对，δ=1%）**

| 字段 | 说明 |
|---|---|
| `bf_final` / `bf_transient` / `bf_any` | 末态恶化 / 过程恶化 / 二者之一 |
| `excess_max` / `excess_t_max` | 逐时刻最大超额及其发生步 |

**预警**

| 字段 | 说明 |
|---|---|
| `alert_step` / `event_step` | J 首次 ≥0.55 / ≥0.80 的步；未触发为空 |
| `lead_time` | `event_step − alert_step`；事件未发生则为**空（右删失）**，绝不为负 |
| `censored` | 事件未发生 = True |

**成本与恢复**

| 字段 | 说明 |
|---|---|
| `cost_agent_steps` | `n_gov × 活跃步数`（主成本代理） |
| `cost_msgs` | 话术广播次数（每期每维一次） |
| `cost_beta` | 部署比例 |
| `recovery_E_at_stop` / `recovery_rebound` | 撤出时的 extreme / 撤出后的回升量（仅 S3 恢复场景非空） |

**敏感性 / 阈值探针文件**用各自的主键列 + `extreme_final_ord, joint_final_ord, delta_extreme, bf_any`（或 `extreme, joint`）。

## 3. 体检结果（`scripts/check_data.py`）

```
PASS g3_grid_runs.csv: 81 行, 27 个配置, 每配置 3-3 种子
PASS g3_replicates_runs.csv: 560 行, 14 个配置, 每配置 40-40 种子
PASS g3_progressive_runs.csv: 60 行, 3 个配置, 每配置 20-20 种子
PASS g3_recovery_runs.csv: 40 行, 2 个配置, 每配置 20-20 种子
PASS g3_sensitivity_runs.csv: 240 行, 24 个配置, 每配置 10-10 种子
PASS g3_metric_probe.csv: 150 行, 15 个配置, 每配置 10-10 种子
PASS g3_confirm_runs.csv: 280 行, 7 个配置, 每配置 40-40 种子
PASS g3_confirm_lam0_runs.csv: 80 行, 2 个配置, 每配置 40-40 种子
PASS g3_confirm_progressive_runs.csv: 20 行, 1 个配置, 每配置 20-20 种子
PASS g3_holdout_criteria.csv: 7 行, 1 个配置, 每配置 1-1 种子
PASS g3_progressive_series.csv: 15060 行, 3 个配置, 每序列 251 步
== 结论: 全部通过 ==
```

检查项：字段齐全、主键唯一、比例型字段落在 [0,1]、`lead_time` 非负（用空表示删失）、序列长度完整、每配置种子数达标、文件指纹可核对。

**指纹稳定性已验证**：用两个独立进程各跑一遍 `run_replicates.py`，`g3_replicates_runs.csv` 的 sha256 完全相同（`4ded9d6f…`）。
这是把逐行耗时（`wall_ms`）从数据表移除、改为只进日志的原因——**数据表只保留可复现的数值**，性能数据不污染指纹。

## 4. 已知偏差与使用限制（务必连同数据一起引用）

1. **`delta_extreme` 依赖同种子对照**：它由 `runner._control(seed)` 现场重算，不写入文件。若后续改动模型版本，必须整体重跑，不能只重算处理组。
2. **`noadv` 行的配对字段为空**：它本身就是"无风险源"对照，没有"同种子无治理对照"的概念。
3. **角色节点被排除在主口径分母外**：`n_ordinary = 500 − n_adv − n_gov`；跨配置比较时要注意分母不同（治理剂量越高，分母越小）。
4. **极化场景的极化已接近饱和**（基线 0.88），因此改善空间被压缩；这是模型性质，不是数据缺陷。渐进场景（基线 0.92 但初值 0.01）才是看"增长过程"的地方。
5. **成本不可直接跨 β 比较**：所有 β>0 配置的 `cost_agent_steps` 都等于 `n_gov × 150`，横向比较须连同 β 一起看（S0-03 §2.5）。
6. **预警相关字段在极化场景中大量删失**（cross 配置 40/40 删失）：这是"事件被抑制"，不是数据缺失，分析时必须报删失率。

## 5. 刷新方式

```bash
cd baseline
.venv/Scripts/python.exe run_baseline.py     # 重建全部 CSV/LOG/表/图
.venv/Scripts/python.exe scripts/check_data.py
```

重建后请把上表的 sha256 与行数同步更新（这是数据集"经检查"的证据链）。
