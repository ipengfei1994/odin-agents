# stage1 —— 跨维桥接的机制与边界（理论核心阶段）

> 状态：**代码与预注册文档已就绪，实验尚未执行**（本目录内没有任何 `data/`、`reports/` 产物）。
> 模型 `g3-stage1-v1.0.0` · 预注册 `S1-v1` · 依赖 `../baseline/`（只读）

## 这一阶段要回答什么

阶段 0 已经知道"cross 比 direct 好"（40 种子配对 −0.262 [−0.279, −0.245]）。
阶段 1 不再重复这件事，而是回答三个更要紧的问题：

1. **为什么有效**——优势是否真的经由"先对齐关联维 → 敏感维的抗拒阈值被放宽"这一条通道？
2. **在什么条件下有效**——依赖剂量、抗拒强度 θ、议题相关性 ρ、内部耦合 κ 的哪些组合？
3. **在什么条件下失效**——反噬区在哪里？是否存在稳定的临界阈值？（允许答案是"没找到"）

## 文档

| 文档 | 作用 | 什么时候读 |
|---|---|---|
| `S1-00_阶段1总体规划_v1.md` | 研究问题、理论框架、实验矩阵、模块职责、风险 | 先读这一份 |
| `S1-01_实验设计与预注册判据_v1.md` | 四张设计卡、预算三账本、种子分配、C1–C12 判据（**跑之前冻结**） | 动手前 |
| `S1-02_统计推断规范_v1.md` | 配对、区间、等价检验、多重比较、阈值识别、删失 | 分析前 |
| `S1-03_预期报告_v1.md` | 事前写下的预期方向、判定矩阵与分支剧本（**未执行**） | 想核对"是否按事前说的做" |

## 目录

```
stage1/
├── run_stage1.py            一键入口（design / run / analyze / figures / report / all）
├── src/odin_g3_s1/
│   ├── _baseline.py         与 baseline 的只读对接（network / metrics / t 分位数）
│   ├── config.py            参数、干预配置、路径（唯一事实来源）
│   ├── model.py             动力学内核 + 三个可关开关 + 中介量埋点
│   ├── metrics.py           指标层（baseline 口径 re-export + 时间/中介量）
│   ├── design.py            实验矩阵（cell × seed）、预算账本
│   ├── runner.py            执行与落盘（一行 = 一次运行）
│   ├── stats.py             推断工具箱（配对/等价/趋势/阈值/RMST）
│   ├── exp_a.py ~ exp_d.py  四组实验的分析与判定
│   ├── frames.py            表格工具（索引/分组/渲染）
│   ├── plots.py             图 A1–D3
│   ├── report.py            报告装配
│   └── cli.py               命令行
├── demo/                    原理代码（逐节点循环、未优化，只用于理解机制）
│   ├── demo_cross_bridge.py     顺序如何改变符号（最小可读实现）
│   ├── demo_reactance.py        阈值—回推机制（单节点手算）
│   ├── demo_budget_ledger.py    三种"同等预算"各自等于什么（纯算术）
│   └── demo_paired_stats.py     配对区间/置换检验/TOST/Holm（手算版）
├── tests/                   7 个测试文件（含"与 baseline 逐位一致"的保真测试）
├── configs/  data/  logs/  reports/   运行后生成（当前为空或不存在）
├── pyproject.toml           依赖声明（uv 项目，package=false）
├── uv.lock                  锁定版本（uv sync 生成，进版本库）
├── requirements.txt         等价的 pip 清单（不装 uv 时的退路）
└── pytest.ini
```

## 环境与运行

已建好 `stage1/.venv`（CPython 3.13.15，numpy 2.3.4 / matplotlib 3.10.7 / pytest 8.4.2）。
重建或换机器只需一条命令：

```bash
cd stage1
uv sync                      # 依 uv.lock 还原 .venv（完全可复现）
uv run python -m pytest tests -q     # 90 项全绿（含与 baseline 逐位一致的保真测试）
```

日常命令（`uv run` 会自动用 `.venv`）：

```bash
# 1) 只看设计规模、种子分配、预算账本（不跑仿真，秒级）
uv run run_stage1.py design

# 2) 冒烟（5 个非推断性种子，仅用于打通管线）
uv run run_stage1.py all --exp A --seedset pilot

# 3) 正式：发现集 → 确认集（两个独立种子段）
uv run run_stage1.py all --exp A --seedset discovery
uv run run_stage1.py run --exp A --seedset confirm
uv run run_stage1.py report --exp all

# 4) demo（原理演示，逐节点循环、秒级）
uv run demo/demo_cross_bridge.py
uv run demo/demo_reactance.py
uv run demo/demo_budget_ledger.py
uv run demo/demo_paired_stats.py
```

不用 uv 也行：`python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt`。

若 `baseline/` 不在仓库内，用 `ODIN_BASELINE_SRC=/abs/path/baseline/src` 指定。

**规模预估**（`design` 命令会重算）：311 个 cell / 9 380 次运行 / 约 15.6 分钟串行（N=500、T=150、~0.10 s/run）。
分实验：A 2 160 · A2 200 · B 3 340 · C 1 520 · D 2 160。

## 三条不可妥协的约定

1. **种子隔离**：本阶段只用 200–239（发现）、400–439（确认）、300–319 / 500–519（扫描面）。
   与阶段 0 的 0–39 / 100–139 **零重叠**；`pilot`（900–904）不进入任何结论。
2. **符号统一**：`I` 一律是**改善量**（`I = E_对照 − E_处理`，正 = 更好）；
   `E` 是极端占比（小 = 更好）。`ΔI > 0` 表示前者更优。
3. **口径可比**：cross 与 direct 的预算必须在三种账本（`equal_window` /
   `equal_sensitive` / `equal_messages`）下分别交代；结论必须在 ≥2 种账本下同向。

## 与 baseline 的关系

- **只读引用**：网络生成、`extreme`/`joint`/`backfire` 口径、t 分位数全部来自
  `baseline/src/odin_g3/`。同一 seed 下，本阶段的默认配置与 baseline **逐位相同**
  （`tests/test_baseline_parity.py`，`np.array_equal` 级别）。
- **只新增、不改默认**：`order`（顺序）、`reactance`（抗拒开关）、`gate`（信任门）
  三个开关默认值与 baseline 等价；`rho` 拆成 `rho_init` / `rho_couple`，默认 0.6/0.6
  与 baseline 的单一 `rho` 等价。
- **为什么拆 ρ**：baseline 把"初值相关"和"耦合系数"绑在同一个 0.6 上，
  H3 就无法回答"议题相关性"与"内部耦合"各自贡献多少。
