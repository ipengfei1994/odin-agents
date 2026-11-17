# ODIN Sprint 4 · M07 意见演化引擎 / M08 极化指标分析 · 交接文档

> 交付日期：2026-11-16
> 对应规格：`设计/ODIN_分模块开发实施文档_v1.0.md` §9（M07）、§10（M08）、§19 Sprint 4；`设计/sptin4--.md` §1–§5、§15
> 工程根：`opinion_governance/`（即实施文档建议的 `partner/opinion_governance/`）
> 交接范围：仅 M07 `opinion/`、M08 `analysis/`，以及把二者串起来的最小多轮驱动 `simulation.py` 与 CLI 子命令。M00–M06 为既有交付，M09–M13 尚未实现。
> 风格参考：`设计/交接/Sprint3_平台与Feed_交接文档.md`、`设计/HANDOFF.md`

---

## 0. 一句话

本包交付一个**可复现、可解释的多轮意见演化与极化测量链路**：S0 → 逐轮数学意见更新（带范围校验与更新日志）→ `P0` 与每轮 `P_t` 指标向量（带指标定义、公式版本与分组口径）。

**Sprint 4 完成标志已达成**：`run-simulation` 可运行 12 轮意见演化，生成 13 个意见状态、`P0` 到 `P12` 的极化时间序列与 12 条可追溯更新日志；演示中意见方差从 0.277543 单调降至 0.202124，可解释为有界信任下近邻趋同。

不在本包内：LLM 意见引擎与意见抽取器（M07 后端 B）、风险预警（M09）、治理策略与 `no_op`（M10）、实验组工厂与多 seed 调度（M11）、正式状态存储与 Parquet/JSONL 导出（M12）、Transition Builder（M13），以及任何真实平台推荐算法还原。

---

## 1. 交付清单

| # | 交付物 | 位置 |
|---|---|---|
| 1 | M07 统一接口、数据结构、范围定义、哈希工具 | `opinion_governance/src/odin_social/opinion/base.py` |
| 2 | M07 网络可接触矩阵适配 | `opinion_governance/src/odin_social/opinion/network.py` |
| 3 | M07 范围校验器 | `opinion_governance/src/odin_social/opinion/validators.py` |
| 4 | M07 DeGroot 基线模型 | `opinion_governance/src/odin_social/opinion/degroot.py` |
| 5 | M07 多维有界信任 HK（MVP） | `opinion_governance/src/odin_social/opinion/bounded_confidence.py` |
| 6 | M07 模型注册表与配置装配 | `opinion_governance/src/odin_social/opinion/registry.py` |
| 7 | M07 `OpinionEngine` 形态适配与 `OpinionUpdate` | `opinion_governance/src/odin_social/opinion/mathematical_engine.py` |
| 8 | M07 逐轮更新日志（append-only） | `opinion_governance/src/odin_social/opinion/update_log.py` |
| 9 | M07 包导出 | `opinion_governance/src/odin_social/opinion/__init__.py` |
| 10 | M08 指标上下文 / 定义 / 结果结构 | `opinion_governance/src/odin_social/analysis/models.py` |
| 11 | M08 输入与结果校验 | `opinion_governance/src/odin_social/analysis/metric_validator.py` |
| 12 | M08 公式版本库（append-only） | `opinion_governance/src/odin_social/analysis/formula_versions.py` |
| 13 | M08 指标注册表与 `Metric` 基类 | `opinion_governance/src/odin_social/analysis/metric_registry.py` |
| 14 | M08 意见离散 / 群体分离 / 综合对照指标 | `opinion_governance/src/odin_social/analysis/polarization_metrics.py` |
| 15 | M08 网络分隔 / 边上意见差异指标 | `opinion_governance/src/odin_social/analysis/network_metrics.py` |
| 16 | M08 分布形态与双峰诊断 | `opinion_governance/src/odin_social/analysis/distribution_diagnostics.py` |
| 17 | M08 默认装配 | `opinion_governance/src/odin_social/analysis/registry_setup.py` |
| 18 | M08 `P0` / `P_t` 时间序列 | `opinion_governance/src/odin_social/analysis/timeseries.py` |
| 19 | M08 包导出 | `opinion_governance/src/odin_social/analysis/__init__.py` |
| 20 | 最小多轮仿真驱动 | `opinion_governance/src/odin_social/simulation.py` |
| 21 | CLI 新增 `run-simulation`（`build-s0` 保持兼容） | `opinion_governance/src/odin_social/cli.py` |
| 22 | M01 配置模型扩展 | `opinion_governance/src/odin_social/inputs/config_models.py` |
| 23 | 意见模型 / 指标 / 实验配置 | `configs/opinions/opinion_update.yaml`、`configs/metrics/metric_config.yaml`、`configs/experiments/exp_demo.yaml` |
| 24 | 单元测试（16 项） | `opinion_governance/tests/unit/test_sprint4_opinion_metrics.py` |
| 25 | 集成测试（5 项） | `opinion_governance/tests/integration/test_sprint4_simulation.py` |
| 26 | 设计文档任务勾选 | `设计/ODIN_分模块开发实施文档_v1.0.md` §19 Sprint 4（6 项全部 `[x]`） |
| 27 | 进度与用法同步 | `opinion_governance/README.md` |
| 28 | 本交接文档 | `设计/交接/Sprint4_意见演化与极化测量_交接文档.md` |

**改动性质**：`opinion/`（9 个 `.py`）与 `analysis/`（10 个 `.py`）为全新包；`simulation.py` 新增；`cli.py`、`inputs/config_models.py` 为扩展式修改（新增可选字段与子命令，既有行为不变）；3 份 YAML 配置有实质修改（Sprint 3 未改任何 YAML，本次不同）。**未修改** M00 公共契约、M02–M06 代码、上游 `设计/agent_population/`，也未新增第三方依赖。

---

## 2. 快速开始

### 2.1 环境与命令

```bash
cd opinion_governance
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

pytest -o addopts="" -q                          # 全量：125 passed in 4.63s
pytest -o addopts="" -q tests/unit/test_sprint4_opinion_metrics.py        # 16 passed
pytest -o addopts="" -q tests/integration/test_sprint4_simulation.py      # 5 passed
```

项目要求 Python `>=3.10`；实测环境 Python 3.14.3 / pydantic 2.14.3 / numpy 2.5.4 / networkx 3.7 / pytest 9.2.0。
本机的 `python` 是 WindowsApps 占位程序（退出码 49），实测与文档命令均使用工程内 `.venv/Scripts/python.exe`。
只跑 M07/M08 的最小依赖：`pydantic>=2.5`、`PyYAML>=6.0`、`numpy>=1.26`、`networkx>=3.2`、`pytest>=7.4`；`scipy` / `pandas` / `pyarrow` 本 Sprint 未使用。

### 2.2 CLI

```bash
PYTHONPATH=src .venv/Scripts/python.exe -m odin_social.cli run-simulation \
  --config configs/experiments/exp_demo.yaml \
  --runtime-config configs/agents/agent_runtime.mock.yaml \
  --rounds 12 \
  --output data/output/simulation.demo.json
```

可选 `--project-root`、`--seed`；`--rounds` 缺省时取 `ExperimentConfig.rounds`（demo 为 12）。输出为**单个 JSON**，顶层键：

| 键 | 内容 |
|---|---|
| `schema_version` | `"1.0"` |
| `run_metadata` | 模型名/版本、参数哈希、独立种子及来源、意见范围、影响来源、公式版本数、分组标签来源、轮次语义、首末状态哈希、`config_hash` |
| `initial_state` | `X0` 的 `agent_ids` / `dimension_names` / `values` |
| `opinion_history` | `X0`..`XT`，共 `rounds + 1` 个矩阵 |
| `metric_timeseries` | `P0`..`PT` 快照、指标定义、公式版本清单、长表可导出结构 |
| `update_logs` | 每轮模型版本、参数哈希、输入输出状态哈希、诊断、曝光/互动引用、投影记录 |

旧的 `build-s0` 子命令保持兼容，实测仍可生成 `s0.*.json` 与同名网络快照。

### 2.3 可重复的最小样例（已实测通过）

```python
from odin_social.simulation import run_simulation_from_experiment

result = run_simulation_from_experiment(
    "configs/experiments/exp_demo.yaml", rounds=3
)
series = result.timeseries
assert series.snapshot_rounds == [0, 1, 2, 3]
assert len(result.update_logs.records) == 3
assert series.get(3).values["dimension_variance.variance_weighted"] < series.p0.values[
    "dimension_variance.variance_weighted"
]
result.save_json("data/output/simulation.demo.json")
```

只调用 M07、不装配 M08 时：

```python
from odin_social.inputs import load_experiment
from odin_social.opinion import (
    DeGrootModel, OpinionBounds, OpinionMatrix, OpinionValidator,
)

loaded = load_experiment("configs/experiments/exp_demo.yaml").loaded_experiment
schema = loaded.dimension_schema
bounds = OpinionBounds.from_schema(schema, opinion_min=-1.0, opinion_max=1.0)
state = OpinionMatrix(
    agent_ids=["a0", "a1"], dimension_names=schema.dimension_names,
    values=[[-1.0, -1.0], [1.0, 1.0]],
)
model = DeGrootModel({"self_weight": 1.0})
result = model.update(
    state, network=None,
    step_context={
        "bounds": bounds, "agent_ids": state.agent_ids,
        "dimension_names": state.dimension_names, "seed": 11,
    },
)
assert result.opinions_next.shape == (2, 2)
assert (result.opinions_next == 0).all()
assert OpinionValidator(
    bounds, agent_ids=state.agent_ids, dimension_names=schema.dimension_names
).validate(result.opinions_next)[1].ok
```

### 2.4 配置示例（本次改动后的文件原文）

```yaml
# configs/opinions/opinion_update.yaml
schema_version: "1.0"
dimension_schema_ref: "dim_econ_env_v1"
engine: "math"
opinion_min: -1.0
opinion_max: 1.0
range_policy: "strict"   # strict | project
parameters:
  dimensions: ["economy", "environment"]
  model: "bounded_confidence"       # multi_hk 的兼容别名
  confidence_threshold: 0.8
  convergence_rate: 0.15
  dimension_weights: [0.5, 0.5]
  include_self: true
```

```yaml
# configs/metrics/metric_config.yaml（节选）
metrics: ["dimension_variance", "opinion_std", "group_between_variance",
          "group_center_distance", "cross_group_edge_ratio",
          "edge_opinion_distance", "modularity", "distribution_shape",
          "polarization_score"]
missing_value_policy: "strict"
parameters:
  dimension_weights: [0.5, 0.5]
  histogram_bins: 8
  group_label_source: "metric_config.parameters.group_labels"
  group_labels:                    # 演示用固定实验分组，不按当前意见划组
    odin-0302f284dff81a5e: "group_a"
    odin-3b1017463f12649b: "group_a"
    odin-88b26995171feb49: "group_b"
  composite:                       # 固定基线，逐轮不变
    weights: {variance_weighted: 0.5, between_weighted: 0.5}
    reference:
      variance_weighted: {mean: 0.0, std: 1.0}
      between_weighted: {mean: 0.0, std: 1.0}
```

`configs/experiments/exp_demo.yaml` 新增独立随机流：

```yaml
seed_bundle:
  network: 101
  opinion_init: 202
  feed_sampling: 303
  governance: 404
  extra:
    opinion_update: 505
```

**演示阈值说明**：原占位值 `0.35` 在 demo 的 3 Agent 双簇初始意见下会让所有邻居都被拒绝，导致 `P_t` 恒为常数；改为 `0.8` 后近邻可趋同、远端簇仍被拒绝，用于观察有界信任机制。正式实验必须做阈值敏感性分析，不要沿用该值作为结论。

---

## 3. 模块职责与文件地图

### 3.1 M07 `src/odin_social/opinion/`

| 文件 | 职责 |
|---|---|
| `base.py` | `OpinionUpdateModel` 抽象接口、`OpinionMatrix`（N×K + 稳定索引）、`OpinionBounds`（唯一范围定义）、`UpdateResult`、`ValidationResult`、确定性哈希工具 |
| `network.py` | `resolve_adjacency()`：`NetworkSnapshot` / `NetworkEdge` 列表 / N×N 矩阵 / networkx 图 → 可接触权重矩阵 |
| `validators.py` | `OpinionValidator`：形状、有限数、范围、Agent ID 与维度顺序；`strict` / `project` 策略与投影明细 |
| `degroot.py` | `DeGrootModel`（`degroot@1.0.0`），行随机加权平均，数值正确性基线 |
| `bounded_confidence.py` | `MultiHKModel`（`multi_hk@1.0.0`），多维加权欧氏距离 + 有界信任 + 松弛率 |
| `registry.py` | `OpinionModelRegistry`、别名表、`create_model()`、`bounds_from_config()` |
| `mathematical_engine.py` | `MathematicalOpinionEngine`（实施文档 §9.2 形态）、`OpinionUpdate`、`extract_refs()` |
| `update_log.py` | `OpinionUpdateLog`、`OpinionUpdateLogStore`、`build_update_log*()` |
| `__init__.py` | 统一导出 |

### 3.2 M08 `src/odin_social/analysis/`

| 文件 | 职责 |
|---|---|
| `models.py` | `MetricContext`、`MetricDefinition`、`MetricResult`、`MetricValidation`、边/分组/维度权重工具 |
| `metric_validator.py` | `validate_context()` / `validate_result()` |
| `formula_versions.py` | `FORMULA_SPECS`、`FormulaVersion`、append-only `FormulaVersionRegistry`、语义化版本排序 |
| `metric_registry.py` | `Metric` 基类、`MetricRegistry`（定义/版本/公式记录/批量计算） |
| `polarization_metrics.py` | 方差、标准差、组间/组内方差、群体中心距离、固定基线综合分数 |
| `network_metrics.py` | 跨群体边比例、边上意见差异、模块度 |
| `distribution_diagnostics.py` | 偏度、超额峰度、双峰系数 BC、平滑直方图峰数 |
| `registry_setup.py` | `build_default_registry()`：注册 9 个内置指标并校验配置声明 |
| `timeseries.py` | `PolarizationSnapshot`、`PolarizationTimeSeries`、`compute_snapshot()`、`build_timeseries()` |
| `__init__.py` | 统一导出 |

### 3.3 驱动层

| 文件 | 职责 |
|---|---|
| `simulation.py` | `run_simulation()` / `run_simulation_from_experiment()` / `SimulationResult`：S0 → M07 → 校验 → M08 时序，落盘与元数据 |
| `cli.py` | `build-s0`（既有）+ `run-simulation`（新增） |

---

## 4. 输入 / 输出 Schema

### 4.1 上游输入（均为既有对象，本模块不重新定义）

| 输入 | 来源 | 用途 |
|---|---|---|
| `S0Bundle.opinions` / `initial_agents` / `network_snapshot` | M03/M04 | `X0`、`agent_ids`、follow 边 |
| `DimensionSchema` / `IssueSpec` | M00/M01 | 维度顺序、逐维范围、议题 ID |
| `OpinionConfig` | M01（本次扩展） | 模型名、参数、全局意见范围、越界策略 |
| `MetricConfig` | M01（本次扩展） | 指标 ID 列表、分组标签、维度权重、固定基线、缺失值口径 |
| `ExperimentConfig.rounds` / `seed_bundle` | M00/M01 | 轮数、独立随机流 |
| `NetworkSnapshot.edges` | M04 | 网络可接触集合；`source_id`=关注者，`target_id`=被关注者 |
| `ExposureRecord` / `PlatformEvent` | M06/M05 | 可选；仅抽取 ID 写入更新日志，数学引擎不消费内容 |
| `InputManifest.config_hash` | M01 | `run_metadata.config_hash` 溯源 |

`OpinionConfig` 新增可选字段 `opinion_min`、`opinion_max`、`range_policy`（默认 `"strict"`）；`MetricConfig` 新增 `parameters`（默认 `{}`）、`missing_value_policy`（默认 `"strict"`）。均为向后兼容，Sprint 1–3 的配置与契约测试无需改动。

### 4.2 M07 输出对象

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `OpinionMatrix` | `agent_ids`（字典序）、`dimension_names`（Schema 顺序）、`values` (N×K)、`round`、`issue_id`、`dimension_schema_version` | `from_opinion_states()` / `to_opinion_states()` 与 M00 字典视图互转 |
| `OpinionBounds` | `dimension_names`、`lower` / `upper` (K,)、`opinion_min/max`、`policy` | 全局范围 ∩ 逐维 Schema 范围，唯一范围来源 |
| `UpdateResult` | `opinions_next`、`model_name`、`model_version`、`effective_weights`、`interaction_count`、`diagnostics`、`parameters_hash`、`seed`、`exposure_refs`、`interaction_refs`、`input_hash`、`output_hash`、`projections` | Sprint 4 专文 §1.2 统一结果 |
| `ValidationResult` | `ok`、`errors`、`warnings`、`invalid_value_count`、`projected_count`、`projections` | 配置/输入/输出校验明细 |
| `OpinionUpdate` | `from_round`、`round`、`state`、`deltas`、模型版本、参数哈希、种子、曝光/互动引用、诊断、`status`、`errors` | 实施文档 §9.4 的统一结构；`status="failed"` 时不产生意见数值 |
| `OpinionUpdateLog` | `round`、模型名/版本、`parameters_hash`、`seed`、`input_hash`、`output_hash`、`network_snapshot_id`、曝光/互动引用、`diagnostics`、`projections`、`status`、`errors` | 每轮一条，轮次严格递增 |

`diagnostics` 公共键：`max_abs_delta`、`mean_abs_delta`、`invalid_value_count`、`projected_count`。
HK 额外：`interaction_count`、`network_restricted_count`（想接触但网络不可达）、`confidence_rejected_count`（可接触但意见差异超阈值）、`convergence_rate`、`mean_trust_set_size`。
DeGroot 额外：`interaction_count`、`row_stochastic_max_error`。

### 4.3 M08 输出对象

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `MetricDefinition` | `metric_id`、`name`、`version`、`scope`、`category`、`input_schema`、`parameters`、`formula_ref`、`direction`、`valid_range`、`description` | 注册表元数据层，`category` 区分概念 |
| `MetricResult` | `metric_id`、`version`、`formula_ref`、`round`、`values`、`sample_size`、`missing_value_policy`、`parameters`、`computed_at`、`details`、`status`、`notes` | `status` 为 `valid` / `skipped` / `invalid`；`skipped` 不带数值 |
| `FormulaVersion` | `metric_id`、`version`、`formula_ref`、`formula`、`normalization`、`parameters`、`implementation_commit`、`effective_from`、`change_note` | 同 `(metric_id, version)` 内容不同即拒绝注册 |
| `PolarizationSnapshot` | `round`、`values`（扁平指标向量）、`metric_versions`、`formula_refs`、`skipped_metrics`、`sample_size`、`missing_value_policy`、`computed_at` | `to_contract()` 产出 M00 `PolarizationMetrics`，`overall_score=None` |
| `PolarizationTimeSeries` | `experiment_id`、`run_id`、`model_name/version`、`snapshot_rounds`、`snapshots`、`formula_versions`、`metric_definitions`、`created_at` | `append()` / `get(round)` / `pt()` / `rows()` / `save_json()` / `load_json()` |

### 4.4 关键字段语义与命名差异（对接 M09–M13 时务必注意）

1. **两套接口名已对齐**：`sptin4--.md` §1.2 的 `OpinionUpdateModel`（N×K 矩阵）是主接口；实施文档 §9.2 的 `OpinionEngine` 形态由 `MathematicalOpinionEngine.initialize()/update()` 包装，输出统一 `OpinionUpdate`。后续 LLM 后端只需复用 `OpinionUpdate`，不必改 M08。
2. **模型名映射**：配置写 `model: "bounded_confidence"`，注册表别名映射到 `multi_hk`，因此日志与 `run_metadata` 中的 `model_name` 是 `multi_hk`。`degroot` 为第二个可用模型。
3. **`convergence_rate` 是松弛率**：`X' = X + mu * (W_HK X - X)`；`mu=1` 才是经典一步 HK，demo 用 `0.15`。解释演化速度时必须声明该参数。
4. **`P_t` 是扁平指标向量**：键为 `f"{metric_id}.{key}"`，例如 `dimension_variance.variance.economy`、`cross_group_edge_ratio.cross_group_edge_ratio`。demo 的 `P0` 有 34 个键；当 `N>=4` 时会额外多出 2 个 `distribution_shape.bimodality_coefficient.*` 键。
5. **`PolarizationMetrics.dimension_values` 语义扩展**：M00 契约字段名未改，但其中装的是扁平指标键而非纯维度名；`overall_score` 恒为 `None`，因为不提供唯一极化分数。M09/M12 若依赖该契约，按此口径读取。
6. **`pt(metric_id, key=None)`**：未指定 `key` 且该指标含多个分项时返回 `None`；逐维查询请显式传 `key`。
7. **follow 边方向**：`adjacency[i, j] > 0` 表示 Agent `i` 可接触 `j` 的意见，与 M06 `source_id=viewer` 一致；自环由模型决定是否纳入，不在网络层隐式加入。
8. **群体标签口径**：`group_labels` 来自实验配置，按 `agent_ids` 覆盖校验；缺失或两个以下群体时，群体类/网络类指标返回 `skipped` 并记录原因，不填 0。
9. **公式版本时间字段**：`effective_from` 默认取运行当天日期，`implementation_commit` 默认 `None`；正式实验应显式注入代码 commit。

---

## 5. 接口契约（调用方式）

### 5.1 M07

```python
class OpinionUpdateModel:
    model_name: str
    model_version: str
    def validate_config(self, config=None) -> ValidationResult: ...
    def update(self, opinions, network=None, exposure=None, agent_params=None,
               issue_params=None, rng=None, step_context=None) -> UpdateResult: ...

OpinionMatrix.from_opinion_states(states, dimension_names) -> OpinionMatrix
OpinionMatrix.to_opinion_states() -> list[OpinionState]
OpinionBounds.from_schema(schema, *, opinion_min=None, opinion_max=None,
                          policy="strict") -> OpinionBounds
OpinionValidator(bounds, *, agent_ids, dimension_names)
    .validate_state(state) -> ValidationResult
    .validate(values, *, policy=None, model_name=..., model_version=...,
              reason=...) -> tuple[np.ndarray, ValidationResult]

resolve_adjacency(network, agent_ids, *, default_complete=True) -> np.ndarray
create_model(config, *, registry=None) -> OpinionUpdateModel
bounds_from_config(config: OpinionConfig, schema: DimensionSchema) -> OpinionBounds

MathematicalOpinionEngine(model, *, schema, bounds, agent_ids, issue_id, network=None)
    .initialize(agents, issue_spec, init_config, rng=None) -> ValidationResult
    .update(current_state, exposures=None, interactions=None,
            issue_context=None, rng=None) -> OpinionUpdate

build_update_log(result, *, round, network_snapshot_id=None) -> OpinionUpdateLog
build_update_log_from_update(update, *, network_snapshot_id=None) -> OpinionUpdateLog
```

规则摘要：

1. 输入 `X_t` 只读或复制后计算；输出必须是完整 `X_{t+1}`，形状不变、无 NaN/Inf、在范围内。
2. `network=None` 表示无网络约束（完全图，仅用于单测）；正式运行必须传 `NetworkSnapshot`。
3. HK 的信任集合恒包含自己，避免空集合；网络可接触约束与意见相似性约束分开计数。
4. `step_context` 必须提供 `bounds`；裸矩阵输入还必须提供 `agent_ids`。
5. 同一输入 + 参数 + 种子可复现；`parameters_hash = sha256(canonical_json({model_name, model_version, config}))`，状态哈希为 `sha256(canonical_json(round(X, 12).tolist()))`。
6. `range_policy="strict"` 越界即报错；`"project"` 记录 `before/after/agent_id/dimension/model_name/model_version/reason`。
7. `extract_refs()` 的 ID 抽取优先级：`exposure_id` → `event_id` → `interaction_id` → `action_id` → `content_id` → `id`，去重排序后分别写入 `exposure_refs` / `interaction_refs`。这回答了 Sprint 3 交接文档 §10 的待办：**两种 ID 都要，但分列保存**。

### 5.2 M08

```python
build_default_registry(*, metric_config=None,
                       formula_versions=None) -> MetricRegistry
MetricRegistry.register(metric, *, formula=None)
MetricRegistry.get(metric_id, version=None) -> Metric
MetricRegistry.compute(metric_ids, context) -> list[MetricResult]
MetricRegistry.definitions(metric_ids=None) / versions(metric_id) / formula_records(ids)

Metric.validate_input(context) -> MetricValidation
Metric.compute(context) -> MetricResult

MetricContext.from_matrix(matrix, **kwargs)
compute_snapshot(registry, context, metric_ids) -> PolarizationSnapshot
build_timeseries(registry, *, experiment_id, run_id, model_name,
                 model_version, metric_ids, created_at=None) -> PolarizationTimeSeries
PolarizationTimeSeries.append(snapshot) / get(round) / pt(metric_id, key=None) / rows()

FormulaVersionRegistry.with_defaults(effective_from=None, implementation_commit=None)
    .register(record) / get(metric_id, version) / versions(metric_id) / latest(metric_id)
    .history(metric_id) / records_for(ids) / save_json(path) / load_json(path)
```

第一版 9 个指标（均 `1.0.0`）：

| `metric_id` | `category` | 输出要点 |
|---|---|---|
| `dimension_variance` | `opinion_dispersion` | 逐维总体方差 `ddof=0`、加权 `variance_weighted` |
| `opinion_std` | `opinion_dispersion` | 逐维总体标准差、加权 `std_weighted` |
| `group_between_variance` | `group_separation` | `B_k` / `W_k` / 组间占比 / 加权值 |
| `group_center_distance` | `group_separation` | 组间加权欧氏距离、逐维最大差 |
| `cross_group_edge_ratio` | `network_separation` | 计数比例、加权比例、同群比例 |
| `edge_opinion_distance` | `network_opinion_homogeneity` | follow 边两端逐维平均绝对意见差 |
| `modularity` | `network_separation` | 无向加权投影图上的 `Q`（社区来自实验标签） |
| `distribution_shape` | `distribution_shape` | 偏度、超额峰度、BC、直方图峰数（诊断量） |
| `polarization_score` | `composite` | 固定基线 z 分数加权和；缺基线直接 `skipped` |

`valid_range`：方差/标准差 `(0, 1e9)`、跨群边比例 `(0, 1)`、模块度 `(-1, 1)`，其余不设硬范围；结果一律拒绝 NaN/Inf。

**公式版本升级流程**：`FORMULA_SPECS` 与 `FormulaVersionRegistry` 中同版本记录不可改写；公式、归一化、缺失值处理、群体定义或默认口径变化 → 追加新 `FormulaVersion`（PATCH 修 bug、MINOR 兼容扩展、MAJOR 不兼容变化）→ 新 `Metric` 子类定义新 `version` / `formula_ref` → `register(..., formula=record)` → 时间序列表自动携带新的定义与版本清单。旧 `metric_timeseries.json` 保存的是运行当时的快照，重跑新版本不会改写历史文件。

### 5.3 驱动与时序

```python
run_simulation(s0, loaded, *, rounds=None, model=None, registry=None, seed=None,
               output_path=None, input_manifest=None,
               exposure_provider=None, interaction_provider=None) -> SimulationResult
run_simulation_from_experiment(root_config_path, project_root=None, *,
                               runtime_config_path=None, output_path=None,
                               rounds=None, seed=None) -> SimulationResult
SimulationResult.to_dict() / save_json(path) / save_timeseries(path)
```

严格时序（`sptin4--.md` §4.7）：

```text
t=0：由 S0 构造 X0 → 校验范围/索引 → 计算 P0
第 t 轮（t=0..T-1）：
  读取 Xt 与可选 Feed_t（exposure_provider / interaction_provider）
  → 调用 M07 计算 Xt+1（模型名/版本、参数哈希、种子、诊断）
  → 再次校验 Xt+1
  → 计算 P(t+1)
  → append 更新日志与状态快照
```

`P0` 只能计算一次；`append()` 强制轮次严格递增。随机流为 `np.random.SeedSequence([opinion_seed, round_index])`，种子优先取 `seed_bundle.extra.opinion_update`（demo 为 505），依次回退到 `opinion_config.parameters.seed`、`seed_bundle.opinion_init`，来源写入 `run_metadata.opinion_seed_source`。当前两个数学模型是确定性的，不消耗随机数，但 rng 与种子仍逐轮记录以备扩展。

---

## 6. 边界与红线

| 不要做 | 原因 |
|---|---|
| 在代码里另写 `-1` / `1` 作为意见范围 | 范围只由 `OpinionBounds.from_schema()` 解析；否则与维度 Schema 漂移 |
| 原地修改 `X_t` 或复用输入数组当输出 | 会破坏「更新前后差值」与状态哈希链 |
| 把 `project` 裁剪后的合法值当作模型自然结果 | 必须同时保留投影前后值、数量、模型版本与原因 |
| 把方差 / 标准差当成极化结论 | 单峰宽分布也有高方差；需与分布形态、群体差异、网络分隔并列报告 |
| 按当前意见结果事后划组再宣称群体差异显著 | 群体标签必须来自实验设定或可解释的社区识别规则 |
| 每轮重算综合分数的参考均值/标准差或权重 | 轮次之间将不可比；基线必须固定或预注册 |
| 覆盖已有 `(metric_id, version)` 的公式记录 | 历史结果会失去原公式版本；`register()` 会直接抛错 |
| 把 `skipped` 指标填 0，或把 NaN/Inf 静默修正 | 缺失处理口径必须显式；`validate_result()` 会拒绝非有限值 |
| 把 M09 预警 / M10 治理塞进 M08 | 指标计算与风险预警分离；治理动作与普通社交行动分离 |
| 把 follow 边、曝光边、互动边合并成一张图 | 三类关系分别记录；模块度只投影 active follow 边 |
| 用候选池内容或未送达内容计算意见影响 | 呼应 Sprint 3 §6 红线；本 Sprint 数学引擎只用 `NetworkSnapshot` 可接触集合 |
| 把意见、连边、曝光或治理动作写回 Persona | 实施文档 §0.2 红线；Persona 只读 |
| 让 LLM 直接改写数值状态 | LLM 后端（未实现）必须输出同一 `OpinionUpdate` 并经过确定性校验器 |
| 把 `P_t` 压成唯一分数写进 `overall_score` | 契约中该字段恒为 `None`，避免误导下游 |

---

## 7. 上下游衔接点

| 衔接 | 数据 | 交接说明 |
|---|---|---|
| M03/M04 → M07 | `S0Bundle.opinions`、`NetworkSnapshot` | `OpinionMatrix.from_opinion_states()` 固定字典序行索引；follow 边决定可接触集合 |
| M01 → M07 | `OpinionConfig` + `DimensionSchema` | `create_model()` / `bounds_from_config()` 是唯一装配入口 |
| M05/M06 → M07 | `ExposureRecord.exposure_id`、`PlatformEvent.event_id` | 本次明确 ID 规范：分别进 `exposure_refs` / `interaction_refs`；数学引擎只记录引用，不消费内容立场 |
| M07 → M08 | `OpinionMatrix`（每轮） | `MetricContext.from_matrix()`；同轮网络边与群体标签固定 |
| M07 → M12 | `OpinionUpdateLogStore` | 逐轮 `input_hash` / `output_hash` 可串成状态链；M12 需定义正式表结构 |
| M08 → M09 | `PolarizationTimeSeries.pt(metric_id, key)` | 预警以指标向量为输入；窗口不足返回 `insufficient_history`，不得填 0 |
| M08 → M12 | `metric_timeseries.json` | 已含 `formula_versions` + `metric_definitions` 快照；可与 `run_metadata` 关联 |
| M10 → M07/M08 | 治理动作生效轮次 | Sprint 4 无治理动作；M10 必须显式声明「本轮更新前」或「下一轮生效」，并在动作前后各算一次指标 |
| M11 → 驱动 | `clone_state(S0)`、多 seed | 当前 `run_simulation()` 是单臂最小驱动，不是实验组工厂；所有组必须从同一 S0 复制 |
| M02/M06 → 驱动 | `runtime_config_path`、`exposure_provider` | CLI 默认 Mock Runtime；Feed 未接入数学更新，需 M11 装配 `build_round_feeds()` → `create_exposures()` → provider |
| 调度顺序 | 实施文档 §17 | S0 → Feed/曝光 → Agent 动作 → M05 执行 → M07 更新 → M08 指标 → M09 → M10；本驱动只实现 S0 → M07 → M08 |

---

## 8. 验收与实测

| Sprint 4 任务 | 对应用例 |
|---|---|
| M07 数学引擎统一接口 | `test_degroot_consensus_is_reproducible_and_does_not_mutate_input`、`test_engine_update_has_unified_structure_and_traceable_refs`、`test_matrix_view_round_trip_and_stable_index` |
| 至少一个数学更新模型 | `test_multi_hk_keeps_distant_clusters_separate`、`test_hk_records_network_and_confidence_constraints_separately`、`test_model_registry_and_bounds_from_config` |
| 意见向量范围校验 | `test_range_validation_rejects_invalid_values_and_shape`、`test_projection_records_before_after_and_reason`、`test_model_output_range_policy_strict_and_project`、`test_invalid_s0_is_rejected_before_p0` |
| M08 指标注册表 | `test_registry_metadata_and_formula_version_history`、`test_variance_and_std_are_dimension_specific`、`test_group_and_network_metrics_separate_concepts`、`test_metric_result_validation_rejects_non_finite_values` |
| `P0` 与逐轮 `P_t` | `test_p0_and_pt_timeseries_keep_formula_versions`、`test_end_to_end_produces_p0_and_round_by_round_pt`、`test_cli_run_simulation_writes_timeseries` |
| 指标公式版本记录 | `test_registry_metadata_and_formula_version_history`、`test_p0_and_pt_timeseries_keep_formula_versions`、`test_end_to_end_produces_p0_and_round_by_round_pt` |
| 分布形态诊断（补充验收） | `test_distribution_shape_distinguishes_bimodal_from_unimodal` |
| 完成标志联调 | `test_same_seed_reproduces_states_metrics_and_run_id`、`test_exposure_and_interaction_refs_are_traceable` |

| 项 | 结果 |
|---|---|
| Sprint 4 新增测试 | 21 项（单元 16 + 集成 5），全部通过 |
| 全量测试 | `pytest -o addopts="" -q` → **125 passed in 4.63s**（Sprint 1–3 既有 104 项 + 本次 21 项） |
| 确定性 | 同 `seed=77` 两次运行 `run_id`、`final_state_hash`、`timeseries.rows()`、末轮矩阵完全一致 |
| 范围校验 | NaN/Inf、越界、形状错误、Agent ID 变化、维度顺序变化均被拒绝；`project` 记录完整投影明细 |
| 状态溯源 | 12 条日志 `input_hash` 依次等于上一条 `output_hash`；首条等于 `hash(X0)` |
| 双峰诊断 | 单峰样例 `BC=0.349 / peak_count=1`，双峰样例 `BC=0.923 / peak_count=2` |
| 版本保留 | 注册表追加 `2.0.0` 后，已落盘时间序列仍只含 `1.0.0` 定义与公式记录 |
| 诊断 | 新增/修改文件无 lint error / warning |

演示配置 12 轮实测（`run_id=run_3a61910180f938c1`）：

| 轮次 | `dimension_variance.variance_weighted` | `group_between_variance.between_weighted` | `polarization_score.score` |
|---|---:|---:|---:|
| P0 | 0.277543 | 0.251611 | 0.264577 |
| P6 | 0.228148 | 0.217973 | 0.223061 |
| P12 | 0.202124 | 0.198132 | 0.200128 |

首轮 `diagnostics`：`max_abs_delta=0.030487`、`invalid_value_count=0`、`projected_count=0`、`interaction_count=1`、`network_restricted_count=1`、`confidence_rejected_count=1`。即：近邻发生一次有效影响、一个远端邻居因信任阈值被拒、一对相似 Agent 因网络不可达而未接触。

复现命令：

```bash
cd opinion_governance
.venv/Scripts/python.exe -m pytest -o addopts="" -q
PYTHONPATH=src .venv/Scripts/python.exe -m odin_social.cli run-simulation --rounds 12 \
  --output data/output/simulation.demo.json
```

---

## 9. 已知限制

1. **LLM 意见引擎 / `OpinionExtractor` 未实现**：实施文档 §9.3 B 与 §9.6 中「LLM 抽取结果必须经 Schema 校验」「抽取失败有明确状态」「两后端输出同一结构」相关项仍为 `[ ]`；`OpinionUpdate` 已预留统一出口，但尚无 LLM 实现可验证。
2. **`simulation.py` 是最小装配，不是 M11/M12**：无实验组工厂、无多 seed 调度、无 Parquet/JSONL、无跨轮状态恢复；全量意见历史驻留内存，大规模实验需由 M12 分轮落盘。
3. **Feed 未接入数学更新**：`X_{t+1}` 只依赖 `X_t` 与 follow 网络；`exposure_provider` / `interaction_provider` 目前只抽取 ID 写日志，不把内容立场或互动强度映射为意见影响。`feed_coupling` 在 `run_metadata` 中明示为 `none` 或 `exposure_provider`。
4. **网络与群体标签跨轮固定**：不改图、不改 Feed、不改分组；治理动作恒为空，因此本 Sprint 不存在「本轮生效 / 下一轮生效」的选择问题。
5. **群体标签是 demo 硬编码**：`metric_config.yaml` 里写死 3 个演示 Agent 的分组；正式实验必须换成实验设定或可解释的社区识别规则，且不得按意见事后划组。
6. **综合分数基线为演示预注册值**：`mean=0 / std=1` 未经无干预重复实验校准；`polarization_score` 仅作对照，不能作为唯一极化结论。
7. **分布形态是启发式诊断**：`BC` 要求 `N>=4`，demo 的 `N=3` 不输出 `bimodality_coefficient.*`（因此 P0 为 34 键而非 36 键）；直方图峰数受分箱数、边界截断、小样本影响，不是双峰显著性检验，也未做 GMM/AIC-BIC 比较。
8. **第一版指标组未覆盖**：Esteban–Ray 指数、吸引–排斥模型、FJ / HK-FJ、跨群曝光比例、重复曝光率、关注图/转发图/回复图分类型边差异、KDE 与混合模型拟合。`modularity` 是无向投影 + 实验标签的模块度，属于网络分隔而非意见极化。
9. **`convergence_rate=0.15` 是松弛 HK**：不是经典一步平均；跨实验比较前须统一或记录该参数。
10. **`implementation_commit` 默认 `None`**、`effective_from` 默认运行当天；正式实验需注入代码 commit，并把公式版本清单与 `run_metadata` 一起归档。
11. **`OpinionConfig.range_policy` / `MetricConfig.missing_value_policy` 是字符串字段**：Pydantic 层未做枚举约束，非法值分别在 `OpinionBounds.from_schema()` 与 `validate_context()` 运行时拒绝；M01 若要更严格可升级为 `Literal` 并补契约测试。
12. **`MathematicalOpinionEngine.initialize()` 不生成初始意见**：只登记 Agent / 议题上下文并校验引用，初值仍由 M03 负责；`engine.update()` 校验失败返回 `status="failed"` 的 `OpinionUpdate`（不抛异常），多轮驱动会据此抛 `OpinionValidationError`。
13. **`SocialState.content_ids` 仍为空**：Sprint 3 交接文档 §9 的第 8 项未解决，M11/M12 仍需从 `PlatformState.contents` 回填。
14. **`P_t` 扁平键与 M00 契约字段名不同源**：见 §4.4 第 4、5 条；M09/M12 不要假设 `dimension_values` 只含维度名。

---

## 10. 需要下游（M09–M13）提供 / 后续待办

| 项 | 用途 / 当前状态 |
|---|---|
| 意见更新引用的曝光 / 互动 ID 规范 | **Sprint 3 待办已回答**：`exposure_id` → `exposure_refs`，`event_id` → `interaction_refs`，分列保存；见 §5.1 第 7 条 |
| 把实际曝光映射为意见影响 | M07 后续需定义内容立场 → 影响权重的机制；当前数学引擎只使用网络可接触集合 |
| `P_t` → M09 滑动特征 | 窗口 `W`、斜率/方差/AC1、`insufficient_history`；阈值须来自基线分布而非硬编码 |
| 治理动作生效轮次与动作前后指标 | M10 必须声明「本轮更新前 / 下一轮生效」，并在动作前后各计算一次 `P_t`；`no_op` 也要留日志 |
| 实验组工厂与配对随机种子 | M11 从同一 S0 复制各组；当前 `run_simulation()` 单臂，独立种子来源已记录 |
| 每轮状态 / 指标 / 事件存储 schema | M12 需把 `opinion_history`、`metric_timeseries`、`update_logs` 落成可关联的表，并关联 `config_hash` 与代码 commit |
| 跨轮状态恢复约定 | M11/M12 需支持从 `run_id` + `round` 恢复 `X_t`、网络版本与 rng 流 |
| LLM 后端与抽取器 | 输出统一 `OpinionUpdate`，数值必须过 `OpinionValidator`；抽取失败不得补造数值 |
| 公式版本变更流程审计 | 见 §5.2；M12 归档时应校验 `metric_timeseries` 中的版本清单与 `run_metadata.metric_versions` 一致 |
| `SocialState.content_ids` 回填 | 仍是 Sprint 3 遗留待办 |
| Sprint 5 | M09 滑动趋势 / 预警规则、`no_op` 与策略插件、动作生命周期与生效轮次测试（实施文档 §19） |

---

## 11. 变更清单与提交纪律

本次涉及的精确路径：

```text
设计/ODIN_分模块开发实施文档_v1.0.md                     # §19 Sprint 4 勾选
设计/交接/Sprint4_意见演化与极化测量_交接文档.md          # 本文件（新增）
opinion_governance/README.md                              # 进度与 run-simulation 用法
opinion_governance/configs/experiments/exp_demo.yaml      # seed_bundle.extra.opinion_update
opinion_governance/configs/opinions/opinion_update.yaml   # 范围 / 模型参数
opinion_governance/configs/metrics/metric_config.yaml     # 指标组 / 分组 / 固定基线
opinion_governance/src/odin_social/inputs/config_models.py  # OpinionConfig / MetricConfig 扩展
opinion_governance/src/odin_social/cli.py                  # run-simulation 子命令
opinion_governance/src/odin_social/opinion/               # 新增 9 个 .py
opinion_governance/src/odin_social/analysis/              # 新增 10 个 .py
opinion_governance/src/odin_social/simulation.py          # 新增
opinion_governance/tests/unit/test_sprint4_opinion_metrics.py       # 新增
opinion_governance/tests/integration/test_sprint4_simulation.py     # 新增
```

工作区存在未跟踪的内部研究材料（如 `设计/sptin4--.md`），提交时**只用精确路径**，不要 `git add -A` / `git add .`；不要提交 `__pycache__`、`.pytest_cache`、`data/output/` 下的运行产物。上游 `设计/agent_population/`、`configs/` 下未列出的 YAML、M00 契约与 M02–M06 源码均不在本次提交范围。

接口如需调整（尤其是 `OpinionUpdate` 字段、`P_t` 扁平键规则、`PolarizationMetrics` 语义、公式版本字段），请先同步 `tests/unit/test_contracts.py`、`tests/unit/test_sprint4_opinion_metrics.py` 与 `tests/integration/test_sprint4_simulation.py`，不要只改单侧实现。
