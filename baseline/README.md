# baseline v1 —— 可复现的最小实现

本目录是**阶段 0 的可复现起点**：把文档中的模型机制落成一份代码、一套参数、一套指标和一份逐次运行数据集。
它不追求"复刻原实现的每个细节"（原实现不可得），而是追求**每个机制都可读、可测、可关掉**。

- 模型版本：`g3-baseline-v1.0.0`（`src/odin_g3/config.py: MODEL_VERSION`）
- 参数清单（含源码校验和）：`configs/params_manifest.json`
- 逐次运行数据集：`data/*.csv`（数据字典见 `data/README.md`）
- 机制与指标定义：`../stage0/S0-02_实验协议_v1.md`、`../stage0/S0-03_指标定义与测试映射.md`
- 结果与可信度评估：`../stage0/S0-01_Baseline复现与可信度报告_v1.md`

## 一键复现

```bash
cd baseline
uv venv .venv && uv pip install -r requirements.txt     # 首次
.venv/Scripts/python.exe run_baseline.py                # 全套，约 2 分钟
.venv/Scripts/python.exe run_baseline.py --quick        # 少量种子，约 20 秒（用于改代码后自检）
```

产物：`data/*.csv`（逐次运行）、`logs/*.json`（运行日志）、`configs/params_manifest.json`（参数与源码指纹）、
`../stage0/reports/{tables,figures}`（表 1-9、图 1-5）。

单独跑某一段：

```bash
.venv/Scripts/python.exe scripts/run_grid.py --seeds 0,1,2       # 24+3 组配置
.venv/Scripts/python.exe scripts/run_replicates.py --seeds 0-39  # 代表性配置扩大重复
.venv/Scripts/python.exe scripts/run_scenarios.py --seeds 0-19   # 渐进极化 + 停投恢复
.venv/Scripts/python.exe scripts/run_sensitivity.py --seeds 0-9  # 未标定参数敏感性
.venv/Scripts/python.exe scripts/confirm_holdout.py --seeds 100-139  # 确认性复核（换种子段）
.venv/Scripts/python.exe scripts/check_data.py                      # 数据集体检
.venv/Scripts/python.exe -m pytest tests -q                      # 25 个机制/指标/复现测试
```

## 目录

```
baseline/
├── run_baseline.py          一键入口（自检 → 参数清单 → 网格 → 重复 → 场景 → 敏感性 → 报告）
├── scripts/                 分步骤脚本（可单独运行）
│   ├── run_grid.py          S1 24 组治理配置 + 3 组基线
│   ├── run_replicates.py    S2 代表性配置 × 40 种子
│   ├── run_scenarios.py     S3 渐进极化（预警）/ 停投恢复
│   ├── run_sensitivity.py   S4 w_gov × lam_trust 敏感性
│   ├── probe_metric_thresholds.py  阈值稳健性（τ_ext 扫描）
│   ├── confirm_holdout.py   S5 确认性复核（独立种子 100–139，7 条预注册判据）
│   └── check_data.py        数据集体检（主键/区间/指纹）
├── src/odin_g3/
│   ├── config.py            参数、配置空间（24+3）、场景预设
│   ├── topology.py          BA 网络 + 同配重连（回声室）
│   ├── model.py             动力学：HK 更新、恶意源广播、治理广播、心理抗拒、跨维耦合
│   ├── metrics.py           指标定义（唯一口径来源）
│   ├── runner.py            单次运行 → 一行指标；批量运行、日志
│   ├── analysis.py          区间估计、配对效应、样本量、失败案例
│   ├── plots.py             图 1-5
│   └── report.py            表 1-9 与摘要
├── tests/                   25 个测试（机制退化、指标手算、可复现性）
├── data/                    逐次运行数据集（勿手改）
├── logs/                    运行日志（环境、源码指纹、耗时）
└── configs/params_manifest.json
```

## 可复现性约定

| 约定 | 实现 |
|---|---|
| 随机性来源 | 每个 `(seed, 用途)` 一个 `SeedSequence([seed, 1101/1201/1202/1203])`，分别管网络、初值、角色、立场 |
| 同种子可复现 | `tests/test_reproducibility.py::test_same_seed_same_trajectory` 逐位校验 |
| 换种子有变异 | 网络、初值、角色布点、恶意源立场同时更换（不是只换噪声） |
| 轨迹指纹 | 每次运行写 `traj_hash`（轨迹字节的 blake2b 前 16 位），可跨机器比对 |
| 版本锚定 | `model_version` + 源码 `source_hash` + 依赖版本写入每份日志与参数清单 |
| 数据不做聚合 | `data/*.csv` 一行 = 一次运行；均值/区间一律由分析脚本重建 |

## 与文档的差异（必须知道）

0. **对齐文档版本**：`Project_Proof_G3_2026-10-25.docx`（ODIN 组，阶段节点 "2026-10-25 Project Proof & Baseline"）。该版相对旧版只改了措辞与一条新断言（用 `joint` 论证 H1）、并把 hub 降级为开放问题，**参数与数值全部未变**，因此 v1 数据集无需重跑；差异清单见 `../stage0/S0-00_阶段0执行记录.md` §5。
1. **v1 是重构，不是原码**。文档未给出实现代码，机制按文字描述重写；凡文档未定义的量，v1 显式新增并标注（见协议 §2.4）。
2. **初值做了对锚校准**：`init_mu=0.45, init_sigma=0.22` 使无治理基线落在文档记录的 0.874 附近（v1 = 0.860）。这是本阶段唯一的"拟合"，只拟合基线水平，不拟合任何治理结论。
3. **联合极端度口径与文档不同**：文档的 `joint` 与 `extreme` 几乎相等（7 组配置平均差 0.012），v1 采用"两维同向且模长 ≥ √2·tau_ext"的可区分口径，因此 v1 的 `joint` 明显低于 `extreme`（基线 0.836 vs 0.860，治理配置可低至 0.145）。详见 S0-03 §3。
4. **主口径排除角色节点**：恶意源与治理节点被钉死，天然"非极端/极端"，计入分母会制造组成效应（见 S0-01 §4.2）。
5. **网络实现栈不同**：文档记录的环境含 `networkx`；v1 不依赖它，BA 用自建优先连接（同分布、不同随机序列），网络**不能逐边对齐原实现**，只保证统计性质一致（平均度 5.98）。

## 已知限制

- 治理说服力 `w_gov`、信任门 `lam_trust`、回声室强度 `homophily` 三个参数文档未给出，v1 取"名义值"，其敏感性见 S0-01 §5 与图 5；**在 W1 用语料/真人数据标定前，跨维优势只能算条件性结论**。
- 恶意源按"放大既有倾向"建模（只打敏感维、立场取自自身初值）；不做跨立场说服。
- 恶意源投放在同配网络上随机，未做定向投放（定向投放留待 W2）。
