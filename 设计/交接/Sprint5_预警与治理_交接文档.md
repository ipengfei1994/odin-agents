# ODIN Sprint 5 · M09 极化风险预警 / M10 多策略治理与执行 · 交接文档

> 交付日期：2026-11-16
> 对应规格：`设计/ODIN_分模块开发实施文档_v1.0.md` §11（M09）、§12（M10）、§17（IT-09～IT-11）、§19 Sprint 5；`设计/sptin4--.md` §6–§9、§15 Sprint 5
> 工程根：`opinion_governance/`
> 交接范围：仅 M09 `warning/`、M10 `governance/`，以及把 M08 → M09 → M10 → M06 串起来的最小闭环驱动与 CLI 子命令。M00–M08 为既有交付，M11–M13 尚未实现。
> 风格参考：`设计/交接/Sprint4_意见演化与极化测量_交接文档.md`

---

## 0. 一句话

本包交付一条**只用当前与历史观测、可追溯生效轮次、可验证环境变量变化的预警治理链路**：`P_t` → 滚动特征 → 规则预警 → 策略决策 → 计划（下一轮生效）→ 环境变量补丁 → 后续 Feed / 曝光 / 网络边 → 反馈分项。

**Sprint 5 完成标志已达成**：默认 `exposure_diversification` 策略在第 5 轮因预警触发决策、第 6 轮生效，`feed.intervention_enabled` 由 `False` 变 `True`、`exposure_mix` 由 `0.0` 变 `0.3`，第 6 轮起每轮产生 2 条带 `intervention_id` 的曝光；`bridge_contact` 策略只增加 1 条跨群 follow 边；`no_op` 组全程环境哈希不变。

不在本包内：LLM 意见引擎（M07 后端 B）、实验组工厂与多 seed 调度（M11）、正式状态存储与 Parquet 导出（M12）、Transition Builder（M13）、真实推荐算法还原，以及把 Feed 接入意见更新的耦合。

---

## 1. 交付清单

| # | 交付物 | 位置 |
|---|---|---|
| 1 | M09 滚动统计（均值 / OLS 斜率 + 标准误 + CI / 固定 ddof 方差 / AC1） | `opinion_governance/src/odin_social/warning/rolling_statistics.py` |
| 2 | M09 预警结果 Schema（含 `to_contract()`） | `warning/warning_schema.py` |
| 3 | M09 滑动特征提取（只读取当前与历史） | `warning/feature_extractor.py` |
| 4 | M09 规则引擎（组合规则、连续窗口、基线 z 分数、版本） | `warning/rule_based_warning.py` |
| 5 | M09 构造序列评估器（误报 / 漏报 / 提前量分项） | `warning/warning_evaluator.py` |
| 6 | M09 包导出 | `warning/__init__.py` |
| 7 | M10 计划 / 动作记录 / append-only 日志 | `governance/models.py` |
| 8 | M10 明确的环境变量与补丁应用 / 还原 | `governance/environment.py` |
| 9 | M10 统一策略接口、`no_op` 与两种策略插件 | `governance/policies.py` |
| 10 | M10 执行器（生命周期、生效轮次、幂等、测量） | `governance/executor.py` |
| 11 | M10 反馈分项与跨群曝光率 | `governance/feedback.py` |
| 12 | M10 策略清单加载与 `config_hash` | `governance/config.py` |
| 13 | 最小闭环驱动与结果导出 | `governance/loop.py` |
| 14 | M10 包导出 | `governance/__init__.py` |
| 15 | M01 配置模型扩展（预警规则 / 策略配置 / 闭环口径） | `inputs/config_models.py`、`inputs/__init__.py` |
| 16 | CLI 新增 `run-governance`（`build-s0` / `run-simulation` 保持兼容） | `src/odin_social/cli.py` |
| 17 | 预警配置扩展 + 3 份治理配置 | `configs/warnings/warning_config.yaml`、`configs/governance/loop_config.yaml`、`exposure_diversification.yaml`、`bridge_contact.yaml` |
| 18 | 单元测试（32 项） | `tests/unit/test_sprint5_warning.py`、`test_sprint5_governance.py` |
| 19 | 集成测试（7 项） | `tests/integration/test_sprint5_loop.py` |
| 20 | 设计文档任务勾选 | `设计/ODIN_分模块开发实施文档_v1.0.md` §19 Sprint 5（7 项全部 `[x]`） |
| 21 | 进度与用法同步 | `opinion_governance/README.md` |
| 22 | 本交接文档 | `设计/交接/Sprint5_预警与治理_交接文档.md` |

**改动性质**：`warning/`（6 个 `.py`）与 `governance/`（8 个 `.py`）为全新包；`inputs/config_models.py`、`inputs/__init__.py`、`cli.py`、`configs/warnings/warning_config.yaml` 为扩展式修改；3 份治理 YAML 与 3 份测试为新增。**未修改** M00 公共契约、M02–M08 源码、`configs/experiments/exp_demo.yaml` 的 `governance.arms`（避免影响 M01 manifest 文件数与既有契约测试），也未新增第三方依赖。

---

## 2. 快速开始

### 2.1 环境与命令

```bash
cd opinion_governance
.venv/Scripts/python.exe -m pytest -o addopts="" -q                  # 全量：164 passed
.venv/Scripts/python.exe -m pytest -o addopts="" -q tests/unit/test_sprint5_warning.py       # 15 passed
.venv/Scripts/python.exe -m pytest -o addopts="" -q tests/unit/test_sprint5_governance.py   # 17 passed
.venv/Scripts/python.exe -m pytest -o addopts="" -q tests/integration/test_sprint5_loop.py  # 7 passed
```

仅依赖既有 `pydantic>=2.5`、`PyYAML>=6.0`、`numpy>=1.26`、`networkx>=3.2`、`pytest>=7.4`；`scipy` / `pandas` / `pyarrow` 本 Sprint 仍未使用。

### 2.2 CLI

```bash
PYTHONPATH=src .venv/Scripts/python.exe -m odin_social.cli run-governance \
  --config configs/experiments/exp_demo.yaml \
  --runtime-config configs/agents/agent_runtime.mock.yaml \
  --policy-id exposure_diversification \
  --rounds 12 \
  --output data/output/governance.demo.json
```

`--policy-id` 可选 `exposure_diversification`（默认）/ `bridge_contact` / `no_op`；`--loop-config` 缺省为 `configs/governance/loop_config.yaml`；`--rounds` 缺省取 `ExperimentConfig.rounds`。输出为**单个 JSON**，顶层键：

| 键 | 内容 |
|---|---|
| `run_metadata` | 运行 ID、轮次语义、生效口径、策略与预警版本、窗口与 ddof、配置哈希、动作状态计数、`completion_flag` |
| `warnings` | 逐轮 `WarningResult`：特征向量、规则证据、触发规则、未触发原因、风险等级、证据充分性 |
| `governance_actions` | 每条动作的 `GovernancePlan`、生命周期状态迁移、before/after 环境哈希、`changed_fields`、还原快照、反馈分项 |
| `environment_history` | 每轮 `feed.*` 环境变量、桥接边数、活跃动作与环境哈希 |
| `feed_history` | 每轮 Feed 数、曝光数、干预曝光数、跨群曝光率、桥接边数 |
| `feedback` | 动作前后指标 / 多样性 / 跨群曝光 / 参与度 / 覆盖率 / 成本分项 |

### 2.3 可重复的最小样例（已实测通过）

```python
from odin_social.governance import run_governance_from_experiment

result = run_governance_from_experiment(
    "configs/experiments/exp_demo.yaml", rounds=8
)
assert result.completion_flag
assert result.metadata["effective_from"] == "next_round"
changed = [r for r in result.actions.records if r.changed_fields]
assert changed[0].applied_at_step == changed[0].planned_at_step + 1
assert changed[0].before_environment_hash != changed[0].after_environment_hash
assert result.feed_history[6].intervention_exposure_count > 0
result.save_json("data/output/governance.demo.json")
```

只调用 M09、不装配 M10 时：

```python
from odin_social.inputs import load_experiment
from odin_social.warning import RuleBasedWarningModel, series_from_values

config = load_experiment("configs/experiments/exp_demo.yaml").loaded_experiment.warning_config
results = RuleBasedWarningModel(config).evaluate_timeseries(
    series_from_values([0.20 + 0.02 * i for i in range(12)]), run_id="r1"
)
assert results[0].status == "insufficient_history"
assert results[0].to_contract() is None
```

### 2.4 配置示例（本次改动后的关键片段）

```yaml
# configs/warnings/warning_config.yaml（节选）
window_size: 5
variance_ddof: 1
warning_model_version: "rule_based@1.0.0"
threshold_config_version: "warn_thresholds@1.0.0"
metric_keys: ["polarization_score.score"]
baseline: {variance_zscore: {mean: 0.0, std: 0.001}}
rules:
  - rule_id: "risk_high"                 # 单条件简易写法
    metric: "polarization_score.score"
    operator: "gte"
    threshold: 0.75
    risk_level: "high"
    min_consecutive_windows: 1
  - rule_id: "critical_slowing_candidate"  # all 组合 + 连续窗口 + 基线来源
    all:
      - {feature: "ac1", operator: "gte", threshold: 0.3}
      - {feature: "variance_zscore", operator: "gte", threshold: 0.0,
         threshold_source: "baseline_zscore"}
    min_consecutive_windows: 2
    risk_level: "medium"
```

```yaml
# configs/governance/loop_config.yaml
effective_from: "next_round"     # 全局唯一口径，不允许各策略混用
default_policy_id: "exposure_diversification"
fallback_policy_id: "no_op"
policies:
  - {policy_id: "no_op", strategy_id: "none", path: "configs/governance/control.yaml"}
  - {policy_id: "exposure_diversification", strategy_id: "exposure_diversification",
     path: "configs/governance/exposure_diversification.yaml"}
  - {policy_id: "bridge_contact", strategy_id: "bridge_contact",
     path: "configs/governance/bridge_contact.yaml"}
```

**演示阈值说明**：`ac1 >= 0.3` 是让 demo 的单调下降序列产生一条「临界减速候选信号」的工程模板值，不是文献通用阈值；`variance_zscore` 基线 `std=0.001` 也是演示预注册值。正式实验必须用基线分布法 / 已知转变模拟重新校准，并记录 `threshold_config_version`。

---

## 3. 模块职责与文件地图

### 3.1 M09 `src/odin_social/warning/`

| 文件 | 职责 |
|---|---|
| `rolling_statistics.py` | `compute_rolling()`、`RollingStats`：最近 W 个有效观测的均值、方差、AC1、OLS 斜率 + 标准误 + 95% CI + R² |
| `warning_schema.py` | `FeatureVector`、`ConditionEvidence`、`RuleEvidence`、`WarningResult`、确定性 `warning_result_id()` |
| `feature_extractor.py` | `FeatureExtractor`、`history_from_timeseries()`、`resolve_metric_key()`：固定基线 z 分数，遇未来轮次立即停止遍历 |
| `rule_based_warning.py` | `RuleBasedWarningModel`：单条件 / `all` 组合、连续窗口计数、阈值来源与版本、未触发原因 |
| `warning_evaluator.py` | 上升 / 稳定 / 波动 / 转变构造序列，逐轮评估误报率、漏报率与提前量，并对比特征响应 |
| `__init__.py` | 统一导出 |

### 3.2 M10 `src/odin_social/governance/`

| 文件 | 职责 |
|---|---|
| `models.py` | `GovernancePlan`（`to_contract()` 投影到 M00 `InterventionPlan`）、`ActionExecutionRecord`、`GovernanceActionLog` |
| `environment.py` | `FeedEnvironment` / `NetworkEnvironment` / `GovernanceEnvironment`、`EnvironmentPatch`、`apply_patch()` / `restore_patch()` |
| `policies.py` | `GovernancePolicy` 接口、`NoOpPolicy`、`ExposureDiversificationPolicy`、`BridgeContactPolicy`、注册表 |
| `executor.py` | `GovernanceExecutor.decide()` / `apply_due()` / `expire()` / `measure()`：生命周期与幂等 |
| `feedback.py` | `cross_group_exposure_rate()`、`compute_feedback()`：分项反馈，不合成唯一奖励 |
| `config.py` | `load_governance_setup()`：加载闭环口径与每个策略独立配置，生成 `config_hash` |
| `loop.py` | `run_governance_loop()` / `run_governance_from_experiment()`、`FeedInputs`、环境与 Feed 汇总、结果导出 |
| `__init__.py` | 统一导出 |

---

## 4. 输入 / 输出 Schema

### 4.1 上游输入（均为既有对象，本模块不重新定义）

| 输入 | 来源 | 用途 |
|---|---|---|
| `PolarizationTimeSeries`（`P_0..P_T`） | M08 | M09 唯一输入；扁平指标键 `f"{metric_id}.{key}"` |
| `WarningConfig` | M01（本次扩展） | 窗口 W、ddof、规则、基线、模型与阈值版本 |
| `GovernanceConfigFile` | M01（本次扩展） | 每个策略独立 `strategy_version`、`trigger_on`、`duration_rounds`、参数与 `target_scope` |
| `GovernanceLoopConfig` | M01（本次新增） | 全局生效口径、默认 / 回退策略与策略文件引用 |
| `FeedConfig` / `NetworkSnapshot.edges` | M01 / M04 | 构建每轮 Feed 与可接触集合 |
| `SeedBundle.feed_sampling` / `governance` | M00 | Feed 抽样种子；治理种子仅登记，当前规则策略不消耗随机数 |
| `ContentItem`（演示用 `Post`） | M05 | Feed 候选；工程联调内容由 `build_demo_contents()` 确定性构造 |

`WarningConfig` 新增可选字段 `window_size`、`variance_ddof`、`metric_keys`、`warning_model_version`、`threshold_config_version`、`baseline`、`min_baseline_std`；`WarningRule` 新增 `feature`、`min_consecutive_windows`、`all`、`threshold_source`，并把 `operator` / `threshold` 改为组合规则下可选。`GovernanceConfigFile` 新增 `strategy_version`、`policy_id`、`duration_rounds`、`trigger_on`、`intervention_surface`。全部向后兼容，Sprint 1–4 的配置与契约测试无需改动。

### 4.2 M09 输出对象

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `FeatureVector` | `metric_key`、`round`、`window_size`、`ddof`、`status`、`valid_observations`、`values`、`ci95_slope`、`undefined_features`、`notes` | `values` 含 `level/mean/variance/ac1/trend_slope/slope_stderr/r_squared/change` 与可选基线 z 分数 |
| `RuleEvidence` | `rule_id`、`conditions`、`consecutive_windows`、`required_consecutive_windows`、`threshold_sources`、`reasons`、`feature_snapshot` | 未触发原因逐条记录 |
| `WarningResult` | `warning_id`、`round`、`status`、`risk_score`、`risk_level`、`triggered_rules`、`feature_values`、`reasons`、`warning_model_version`、`threshold_config_version`、`evidence_sufficiency` | `status` 为 `ok` / `no_trigger` / `insufficient_history`；`to_contract()` 仅在触发时返回 M00 `WarningEvent` |

### 4.3 M10 输出对象

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `GovernancePlan` | `action_id`、`decision_id`、`policy_id/version`、`strategy_id/version`、`action_type`、`intervention_surface`、`target_*`、`parameters`、`dose`、`planned_at_step`、`effective_from_step`、`duration_steps`、`ended_at_step`、`execution_constraints` | `to_contract()` 生成 M00 `InterventionPlan`，动作类型恒为治理枚举 |
| `ActionExecutionRecord` | 生命周期状态、`applied_at_step`、`expired_at_step`、`before/after_environment_hash`、`changed_fields`、`result_summary`、`feedback`、`status_history` | 状态迁移以追加方式记录；`restore` 保存应用前的环境值 |
| `GovernanceActionLog` | `records` | `append()` 强制 `action_id` 唯一；`applied_ids()` / `scheduled_at()` / `active_at()` / `expirable_at()` / `save_json()` |
| `FeedRoundSummary` / `EnvironmentSnapshot` | 每轮曝光数、干预曝光数、跨群曝光率、桥接边数、`feed.*` 环境、环境哈希 | 逐轮可核对 |
| `FeedbackRecord` | `components`、`notes` | 分项：极化变化、各维度变化、多样性变化、跨群曝光变化、参与度、执行成本、覆盖率、反弹代理 |

### 4.4 关键字段语义与命名差异（对接 M11–M13 时务必注意）

1. **两套生效轮次字段**：M00 `InterventionPlan` 用 `start_round` / `end_round`；M10 计划与日志用 `planned_at_step` / `effective_from_step` / `duration_steps` / `ended_at_step`。`to_contract()` 做单向映射，M12 落表时按此对齐。
2. **`P_t` 是扁平指标向量**：M09 规则里的 `metric` 既可以是完整扁平键（如 `polarization_score.score`），也可以是 metric_id（唯一分项时自动解析）；多分项必须写完整键，否则拒绝。
3. **`variance_ddof=1` 是样本方差**，与 M08 的总体方差（`ddof=0`）口径不同；每条特征结果都记录 `ddof`，跨实验比较前必须统一。
4. **AC1 未定义时是 `None`**：常数窗口分母为 0，列入 `undefined_features`，规则记 `threshold_unavailable`，不按 0 处理。
5. **`exposure_mix` 是简化实现**：`rho` 决定注入的跨群候选数量，而不是完整实现 `p^new=(1-rho)p_base+rho p_cross` 的采样；不要把 `exposure_mix` 解释为真实平台推荐分布。
6. **`intervention_surface` 与 `changed_fields` 必须一致**：Feed 策略只出现 `feed.*`，桥接策略只出现 `network.bridge_edges`，`no_op` 为空。
7. **状态会继续推进**：`measured` 之后动作到期会变成 `expired`；完整顺序保留在 `status_history`，不要只看最终 `status`。
8. **治理不改意见值**：`P_t` 变化来自 M07 自然演化，不得归因于治理；`feedback.polarization_change` 只是动作前后的观测差。
9. **`no_op` 也走完整生命周期**：`proposed → … → applied → measured → expired`，但 `changed_fields=[]`、before/after 哈希相同。

---

## 5. 接口契约（调用方式）

### 5.1 M09

```python
compute_rolling(values, *, window_size, ddof=1) -> RollingStats
rolling_mean(values, window_size) / rolling_variance(values, window_size, *, ddof=1)
autocorrelation_lag1(window) -> float | None
ols_slope(window) -> (slope, stderr, ci95, r_squared)

FeatureExtractor(config).metric_keys(snapshot.values) -> list[str]
FeatureExtractor(config).extract(history, *, round, metric_key) -> FeatureVector
FeatureExtractor(config).extract_round(series, *, up_to_round) -> list[FeatureVector]
history_from_timeseries(series, *, up_to_round, metric_key) -> list[float | None]
resolve_metric_key(values, metric) -> str

RuleBasedWarningModel(config).evaluate(features, *, round, run_id=None) -> WarningResult
RuleBasedWarningModel(config).evaluate_timeseries(series, *, run_id, up_to_round) -> list[WarningResult]
WarningResult.to_contract() -> WarningEvent | None

evaluate_warning_signals(values, config, *, change_point, metric_key, label) -> WarningEvaluation
compare_feature_responses(config, *, length, seed) -> dict[str, dict[str, float | None]]
```

规则摘要：

1. 至少 W 个有效观测才计算完整窗口特征；`None` / NaN / Inf 只计数并排除，不填 0。
2. `evaluate()` 轮次必须严格递增，连续窗口计数不能由未来数据回写。
3. 算子 `gte / gt / lte / lt`（对特征值）与 `increase / decrease`（对变化量或趋势斜率）；`decrease` 对应 `observed <= -threshold`。
4. `all` 组合规则要求全部条件 `hit`；再满足 `min_consecutive_windows` 才触发。
5. 阈值来源 `configured` / `baseline_zscore` / `baseline_quantile`；基线 `std < min_baseline_std` 时标记阈值不可用。
6. `risk_score` 取触发规则中的最高等级分值（`none=0 / low=0.2 / medium=0.5 / high=0.8 / critical=1.0`），`evidence_sufficiency` 单独记录，不参与加权。

### 5.2 M10

```python
load_governance_setup(path, project_root) -> GovernanceSetup
GovernanceSetup.policies() -> dict[str, GovernancePolicy]

GovernancePolicy.trigger(observation, warning_event) -> bool
GovernancePolicy.plan(observation, warning_event, *, effective_offset=1) -> GovernancePlan
GovernancePolicy.validate(plan, environment) -> PlanValidation
GovernancePolicy.apply(plan, environment, effective_step) -> EnvironmentPatch
GovernancePolicy.report(plan, before_state, after_state) -> dict

apply_patch(environment, patch) -> (before_hash, after_hash, restore)
restore_patch(environment, restore) -> (before_hash, after_hash)

GovernanceExecutor(run_id=..., policy=..., fallback_policy=..., effective_offset=1)
    .decide(observation) / .apply_due(round) / .expire(round) / .measure(round=..., feedback=...)

run_governance_loop(timeseries, *, warning_config, policy, fallback_policy,
                    effective_offset, feed_inputs, rounds, run_id, ...) -> GovernanceRunResult
run_governance_from_experiment(root_config_path, project_root, *,
                    loop_config_path, policy_id, rounds, seed, output_path) -> GovernanceRunResult
```

生命周期：`proposed → validated → scheduled → applied → measured → expired`，校验失败走 `rejected`。`apply_due()` 只处理 `effective_from_step == round` 的 `scheduled` 记录，并按 `applied_ids()` 做幂等保护；`expire()` 在 `ended_at_step < round` 时按应用前的值还原环境。配置层统一声明 `effective_from: next_round`，`same_round` 被明确拒绝（需 M11 调整调度顺序）。

**并发约束**：策略配置 `max_active_actions` 默认 1；已有活跃动作时本轮触发被抑制并回退 `no_op`，同时在 `result_summary.suppressed_reason` 记录，避免多个补丁叠加导致还原歧义。

---

## 6. 边界与红线

| 不要做 | 原因 |
|---|---|
| 用未来轮次的 `P_t` 计算预警特征 | 违反 IT-09；特征与规则判定必须只用 `round <= t` 的观测 |
| 窗口不足时填 0 或把 AC1 未定义当作 0 | 会产生虚假的稳定 / 低风险信号；必须返回明确状态 |
| 在代码里硬编码全局风险阈值并宣称普适 | 阈值应来自基线分布 / 已知转变模拟；配置与版本必须可追溯 |
| 把规则命中解释为「系统即将极化」 | 更严谨的标签是「极化相关风险信号」或「临界减速候选信号」 |
| 每轮重算基线均值 / 标准差或权重 | 轮次之间不可比；基线固定或预注册 |
| 让治理策略直接改写 `X_t`、Persona 或普通 Agent 的 `action_space` | 实施文档 §0.2 红线；策略只改明确环境变量 |
| Feed 策略顺手改网络边，或桥接策略顺手改 Feed 参数 | 同时改变多个变量会破坏作用机制识别；`changed_fields` 必须与 `intervention_surface` 一致 |
| 把 `no_op` 跳过日志 | 它是评估净效应的必要对照，必须同样生成决策与执行记录 |
| 在同一轮既有「本轮生效」又有「下一轮生效」的动作 | 生效口径混用；`loop_config.yaml` 全局声明、配置层拒绝 `same_round` |
| 把 `P_t` 的变化归因于治理效果 | 本 Sprint 数学引擎不消费 Feed；接入意见更新属于 M11 |
| 把反馈分项压成唯一奖励分数，或伪造反弹代理指标 | §12.6 / M00 `GovernanceTransition` 红线；缺失项保持 `None` |
| 用候选池内容或未送达内容计算跨群曝光率 | 呼应 Sprint 3 §6；只统计 `ExposureRecord` 中实际送达的条目 |

---

## 7. 上下游衔接点

| 衔接 | 数据 | 交接说明 |
|---|---|---|
| M08 → M09 | `PolarizationTimeSeries.pt()` / `PolarizationSnapshot.values` | **Sprint 4 待办已回答**：按扁平键取序列，窗口不足 `insufficient_history`，不填 0 |
| M01 → M09 | `WarningConfig` | 窗口、ddof、规则、基线、版本唯一来源 |
| M09 → M10 | `WarningResult.to_contract()` → M00 `WarningEvent` | **IT-10**：触发则选策略，未触发回退 `no_op`；决策记录带 `trigger_warning_id` 与 `trigger_rules` |
| M10 → M06 | `feed.extra_content_ids` / `intervention_enabled` / `intervention_id` / `top_k` | **IT-11**：直接映射到 `build_round_feeds()` 参数，曝光记录携带 `intervention_id` |
| M10 → M04 | `network.bridge_edges` | 桥接边并入该轮 `follow_edges`；只改网络边，不直接改 Feed 参数 |
| M10 → M07/M08 | 动作前后指标 | **Sprint 4 待办已回答**：统一「下一轮生效」，并在动作前后各记录一次指标；同轮 `P_t` 不因治理改变 |
| M10 → M13 | `feedback.components` / `status_history` | 分项反馈与生效轮次可供 Transition Builder 使用；本 Sprint 不生成 transition |
| M11 → 驱动 | `clone_state(S0)`、多 seed、实验组 | 本驱动为单臂最小闭环；策略清单独立于 `ExperimentConfigFile.governance.arms` |
| M12 → 日志 | `warnings` / `governance_actions` / `environment_history` / `feed_history` | 已可按 `run_id` + `round` + `action_id` 关联；正式表结构由 M12 定义 |

---

## 8. 验收与实测

| Sprint 5 任务 | 对应用例 |
|---|---|
| M09 滑动趋势特征 | `test_rolling_features_match_closed_form_values`、`test_ols_slope_reports_standard_error_and_confidence_interval` |
| M09 滑动方差和 AC1 | `test_variance_ddof_is_fixed_and_recorded`、`test_ac1_is_none_for_constant_window_and_not_zero`、`test_missing_and_non_finite_observations_are_not_filled` |
| 预警规则与阈值配置 | `test_warning_config_thresholds_and_versions_are_traceable`、`test_rule_combination_and_min_consecutive_windows`、`test_baseline_zscore_unavailable_when_std_is_zero` |
| M10 `no_op` | `test_no_op_does_not_change_environment_but_logs_decision`、`test_empty_patch_restores_original_hash` |
| 至少两种治理策略插件 | `test_exposure_policy_changes_only_feed_fields`、`test_bridge_policy_changes_only_network_fields`、`test_governance_setup_loads_three_policies_with_versions` |
| 治理计划和执行结果日志 | `test_action_log_roundtrip_and_status_history`、`test_action_lifecycle_before_after_hash_and_idempotency` |
| 验证动作生效轮次 | `test_action_applies_only_at_effective_round`、`test_action_duration_and_expiry_restores_environment`、`test_repeated_apply_is_idempotent`、`test_effective_round_offset_is_configurable_at_executor_level` |
| 完成标志联调 | `test_completion_flag_feed_exposure_changes_after_action`、`test_bridge_policy_affects_follow_edges_and_environment`、`test_it09/10/11`、`test_cli_run_governance_writes_output_and_is_deterministic` |

| 项 | 结果 |
|---|---|
| Sprint 5 新增测试 | 39 项（单元 32 + 集成 7），全部通过 |
| 全量测试 | `pytest -o addopts="" -q` → **164 passed in 6.87s**（Sprint 1–4 既有 125 项 + 本次 39 项） |
| 确定性 | 同配置两次 `run-governance --rounds 6` 的 `warnings`、`governance_actions`、`environment_history`、`feed_history` 与 `run_id` 完全一致 |
| 生效轮次 | 决策第 5 轮 → `effective_from_step=6`；第 5 轮环境仍 `False / 0.0`，第 6 轮变 `True / 0.3`；`expired_at_step=10` 且 `restore_hash.after == before_environment_hash` |
| 完成标志 | 默认策略 `completion_flag=true`；`bridge_contact` 改变 1 条网络边且 `intervention_exposure_count=0`；`no_op` 环境哈希全程唯一、`completion_flag=false` |
| 输入溯源 | `config_hash` = M01 manifest 哈希 + 策略清单 / 策略配置哈希 + `policy_id`；预警与阈值版本进入 `run_metadata` |
| 兼容性 | `build-s0` / `run-simulation` 子命令与 M00 契约测试未改动；M01 manifest 仍为 13 个文件 |
| 诊断 | 新增/修改文件无 lint error / warning |

演示配置实测（`rounds=8`，`policy_id=exposure_diversification`）：预警触发轮次 `[5, 6, 7, 8]`，动作状态计数 `expired=6 / measured=2 / scheduled=1`，`changed_fields_total=5`，`intervention_exposure_total=6`；`rounds=12` 时第 6–9 轮每轮 2 条干预曝光，第 10 轮因动作到期回到 0，第 11 轮新动作生效后恢复为 2。

---

## 9. 已知限制

1. **Feed 未接入意见更新**：治理改变 Feed / 曝光 / 网络边，但 M07 数学引擎只使用 `NetworkSnapshot`；`P_t` 变化不得归因于治理，`feedback.polarization_change` 只是观测差。M11 需装配 `build_round_feeds()` → `create_exposures()` → 意见影响机制。
2. **单臂闭环，不是实验组工厂**：无 `clone_state(S0)`、无配对随机种子、无组间净效应比较；`governance_seed` 只登记，当前规则策略不消耗随机数。
3. **`same_round` 未实现**：配置层明确拒绝；「本轮更新前生效」需要 M11 调整 Feed 与决策顺序后实现。
4. **并发动作只支持一个活跃策略**：`max_active_actions=1`，触发被抑制时回退 `no_op`；多个补丁叠加的精确回滚需要 M11 定义事务语义。
5. **`exposure_mix` 是简化实现**：按 `rho` 决定注入的跨群候选数量，不是完整的推荐分布混合；demo 中跨群曝光率因此可能不变，作用点以 `intervention_exposure_count` 与 `bridge_edge_count` 验证。
6. **演示阈值与基线未校准**：`ac1 >= 0.3`、`variance_zscore` 基线 `std=0.001` 仅用于工程联调；`evaluate_warning_signals()` 的误报 / 漏报 / 提前量是构造序列上的流水线验收，不是统计结论。
7. **窗口 W=5 的 AC1 估计不稳定**：短窗口、趋势、周期与非平稳均值都会影响 AC1；CI 使用正态近似而非显著性检验。
8. **演示内容是工程构造**：`build_demo_contents()` 生成 3 条确定性帖子；`SocialState.content_ids` 仍为空（Sprint 3 遗留待办），正式实验需从 `PlatformState.contents` 回填。
9. **反馈分项是代理量**：参与度用曝光条数、执行成本用改变的环境字段数；反弹代理保持 `None`，未实现对应仿真机制。
10. **桥接边只并入 Feed 的 `follow_edges`**：不回写 M04 `NetworkSnapshot`，也不重算 `NetworkStats`；跨轮持久化与网络版本由 M12 定义。
11. **`WarningRule.operator` / `threshold` 改为可选**：组合规则下允许缺省，非法组合在 `model_validator` 运行时拒绝；M01 若需更严格可升级为 `Literal` 并补契约测试。
12. **`GovernanceObservation` 不含隐藏状态**：策略只能看到 `P_t`、预警、Agent/群体标签、跨群内容候选与当前环境哈希；M13 需区分 `observation` 与 `full_state`。

---

## 10. 需要下游（M11–M13）提供 / 后续待办

| 项 | 用途 / 当前状态 |
|---|---|
| 把实际曝光映射为意见影响 | M07/M11 需定义内容立场 → 影响权重；当前治理只影响 Feed / 曝光 / 网络边 |
| 实验组工厂与配对随机种子 | M11 从同一 S0 复制 `no_op` / Feed / 桥接组，比较净效应与 AUC；当前单臂 |
| `same_round` 生效口径 | M11 调整 Feed 与决策顺序后，可在 `loop_config.yaml` 放开并补测 |
| 每轮状态 / 指标 / 事件存储 schema | M12 需把 `warnings` / `governance_actions` / `environment_history` / `feed_history` 落成可关联表，关联 `config_hash` 与代码 commit |
| 跨轮状态恢复 | M12 需支持从 `run_id` + `round` 恢复环境、动作生命周期与 rng 流 |
| Transition Builder | M13 使用 `status_history`、`effective_from_step`、`feedback.components` 构造 `(s_t, a_t, r_t, s_{t+1}, done)`；`no_op` 也必须能生成 transition |
| 阈值校准实验 | 用无干预重复实验的基线分布、已知转变 / 未转变模拟校准阈值，评估提前量与误报 / 漏报 |
| LLM 意见引擎与抽取器 | 输出统一 `OpinionUpdate`，数值必须过 `OpinionValidator`；与 M09/M10 无关但影响端到端实验 |
| `SocialState.content_ids` 回填 | 仍是 Sprint 3 遗留待办 |

---

## 11. 变更清单与提交纪律

本次涉及的精确路径：

```text
设计/ODIN_分模块开发实施文档_v1.0.md                     # §19 Sprint 5 勾选
设计/交接/Sprint5_预警与治理_交接文档.md                  # 本文件（新增）
opinion_governance/README.md                              # 进度与 run-governance 用法
opinion_governance/src/odin_social/inputs/config_models.py  # 预警 / 治理 / 闭环配置模型
opinion_governance/src/odin_social/inputs/__init__.py      # 新增导出
opinion_governance/src/odin_social/cli.py                  # run-governance 子命令
opinion_governance/src/odin_social/warning/                # 新增 6 个 .py
opinion_governance/src/odin_social/governance/             # 新增 8 个 .py
opinion_governance/configs/warnings/warning_config.yaml    # 窗口 / 规则 / 基线 / 版本
opinion_governance/configs/governance/loop_config.yaml     # 新增：闭环口径与策略清单
opinion_governance/configs/governance/exposure_diversification.yaml  # 新增
opinion_governance/configs/governance/bridge_contact.yaml  # 新增
opinion_governance/tests/unit/test_sprint5_warning.py      # 新增 15 项
opinion_governance/tests/unit/test_sprint5_governance.py   # 新增 17 项
opinion_governance/tests/integration/test_sprint5_loop.py  # 新增 7 项
```

工作区存在未跟踪的内部研究材料（如 `设计/sptin4--.md`），提交时**只用精确路径**，不要 `git add -A` / `git add .`；不要提交 `__pycache__`、`.pytest_cache`、`data/output/` 下的运行产物。上游 `设计/agent_population/`、`configs/experiments/exp_demo.yaml`、M00 契约与 M02–M08 源码均不在本次提交范围。

接口如需调整（尤其是 `WarningResult` 字段、`GovernancePlan` 生效轮次命名、`P_t` 扁平键规则、`FeedRoundSummary` 口径），请先同步
`tests/unit/test_sprint5_warning.py`、`tests/unit/test_sprint5_governance.py` 与
`tests/integration/test_sprint5_loop.py`，不要只改单侧实现。
