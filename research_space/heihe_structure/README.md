# heihe_structure — 小黑盒快照结构化数据构造

依据 `docs/ODIN_完整仿真实验设计与阶段实施路线图_v0.3_含纯虚拟实验线.md` 实现的数据构造代码。
只做**数据准入 / 结构化 / 经验基线 / P2 合成群体初始化 / 纯虚拟场景生成**，不执行仿真、不做立场投影、不生成人工标注。

## 运行

要求 Python >= 3.11；`odin-foundation` 通过本地路径引入（不复制其源码）。

```bash
export PYTHONPATH="<workspace>/research_space/heihe_structure/src"
export ODIN_FOUNDATION_SRC="<workspace>/odin-foundation/src"   # 可选，默认按工作区相对路径查找
python -m heihe_structure build \
  --source "<workspace>/data/topic-779045-20261112-131526" \
  --out   "<workspace>/data/heihe_structure_data"

python -m heihe_structure verify --source ... --out ...   # 重算指纹，检查漂移
python -m heihe_structure audit  --source ... --out ...   # 只跑 P1 准入审计
```

常用覆盖项：`--master-seed`、`--n-agents`、`--synthetic-n`、`--scenarios V-01,V-03`、`--tracks empirical,synthetic`、`--set synthetic.n_agents=200`、`--shard-entities`、`--strict`。

Windows 下若 `python` 是 Microsoft Store 占位程序，请使用工作区虚拟环境的解释器，例如 `<workspace>/.venv/Scripts/python.exe` 或 `<workspace>/odin-sim/.venv/Scripts/python.exe`。

## 输出目录

| 路径 | 内容 |
|---|---|
| `build_manifest.json` | 配置哈希、来源快照哈希、组件版本、输出文件哈希清单、Gate 汇总 |
| `source_data_audit.json` | P1 审计：counts / 去重 / 字段缺失 / 时间精度 / 指针 / 采集覆盖 |
| `source_inventory.json`、`tables/source_inventory.*` | 逐文件 sha256 与快照指纹 |
| `tables/*.jsonl`（权威）+ `*.csv` | `posts` `comments` `users` `user_window_behavior` `interaction_edges` `daily_activity` `missing_masks` |
| `baselines/empirical_baseline.json`、`parameter_registry.*` | 经验分布基线与参数来源登记表 |
| `population/population_seed.*`、`population_opinion_states.jsonl`、`sampling_recipe.json`、`initial_state_report.json` | P2 合成 Agent 与复现配方 |
| `bundles/empirical/` | R 线 Foundation `CanonicalBundle`（意见/立场缺失） |
| `bundles/synthetic/<scenario_id>/` | V 线场景 Bundle、初态表、网络表、议题卡、Feed 配置、校验报告 |
| `scenarios/scenario_index.json` | §23.2 的 V-01..V-10 场景矩阵与派生种子 |
| `validation_report.json` | G1 / G2 / G4 / V1 与输出完整性汇总 |

## 与设计稿的对应

| 设计条款 | 实现 |
|---|---|
| §6.3 缺失字段不填 0 | JSONL 写 `null`；CSV 附 `<field>_observed`；`tables/missing_masks.*` 逐字段登记 |
| §7.5 `parent_id` 缺失 | 不补造评论者回复边，只保留 `author_commenter_proxy`，`causal_claim=false` |
| §10.4 / §P2 匿名化与可复现 | 盐化单向伪名；正文、URL、平台原始 ID、本机路径不导出；`spawn_seeds` 派生独立子流；确定性 `created_at`；逐文件哈希与 `data_fingerprint` |
| §P1 数据准入 G1 | 重算 counts、去重、时间精度、指针、旧 `schema_report.json` 过期检测 |
| §P2 群体初始化 | 分层 bootstrap；意见状态全部缺失；行为向量仅 3 维可观测；动力学参数独立声明 |
| §22–23 / §31 纯虚拟线 | 7 类初始分布、ER/BA/WS/SBM、`Sigma_issue` 与 `C_issue` 分离、参数来源标签、场景矩阵 |
| §28 落盘 | 意见长表、网络 nodes/edges、Bundle JSON/JSONL、每场景 config/validation/manifest |
| §29.1 生成器验证 | 范围/自环/重复边/不同 seed 差异/Foundation Bundle 校验 |

## 边界（务必先读）

1. **经验线 Bundle 不可直接跑仿真**：没有人工标注与立场投影评测，`OpinionState.values` 全为 `None`。
   `odin-expand` 的 `bundle_to_initial_state(missing_policy="raise")` 会按设计拒绝它，这对应 G2 Gate 未通过。
2. 纯虚拟线完全不使用真实帖子/评论/用户属性作为生成输入，参数标签只有 `design_scenario` / `engineering_default`。
3. 设计稿意见值域为 `[-1,1]`，引擎/底座默认 `[0,1]`；通过 `engine=(design+1)/2` 显式映射并写入 `OpinionSpace.metadata`。
4. 真实用户 ID、昵称、平台帖子/评论 ID、正文、URL、页面路径和本机绝对路径都不进入输出。ID 只保留盐化伪名。默认 `keep_raw_text=false`。结构化结果仍留在本机，不入库。
5. 环境无 `pyarrow`，因此不生成 Parquet，改以 CSV + JSONL 交付；缺失语义不因格式改变而降级。

## 验证状态与测试代码处置

按项目约定，测试代码在完成验证后不随交付保留：本次临时自检套件已删除，交付目录中不含 `tests/`。
自检曾覆盖完整构建与 Gate、缺失/回复边语义、意见不伪造、重建一致性与 `verify`、凭据不外泄、不同 seed 样本差异，结果全部通过。

运行期保证由数据管线内置的校验提供（属于产品逻辑与数据产物，不是测试代码）：

- `python -m heihe_structure verify --source ... --out ...`：重算来源快照哈希与输出指纹、回放 Bundle；
- `validation_report.json`：G1 / G2 / G4 / V1 与输出完整性汇总；
- 各 V 场景的 `validation_report.json`：Foundation 校验、分布族特征、网络自环/重复边检查。

本包只依赖 `odin-foundation` 的 `src/odin_foundation/` 公开包，**不引用** `odin-foundation` 或 `odin-expand` 的 `tests/` 目录；两仓库的测试代码删除后不影响本管线。
