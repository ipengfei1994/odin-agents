# odin-foundation

ODIN 架构 v0.2 中的**通用数据/工具底座**：独立仓库、独立版本，不依赖 `odin-sim` 或
`odin-expand`，不携带任何课题数据、维度定义或领域阈值。

## 边界

| 做什么 | 不做什么 |
|---|---|
| 稳定数据契约（Schema + 版本）、Canonical Bundle、Action/Event Envelope | 预设意见是 7 维/3 维、正向即「支持」 |
| 字段/范围/引用/时序/完整性校验、数据集质量报告 | 写死 BC/HK 阈值、极化定义、治理目标 |
| JSON / JSONL / CSV / Parquet I/O、原子写、分片、checkpoint | 平台爬虫、小黑盒字段、LLM Provider |
| 向量空间工具、距离、投影器**接口** | 具体的立场投影模型或预警模型 |
| 主种子 → 独立子随机流、配置哈希、Run ID、配对计划、Manifest | 把研究结果/原始数据写进本仓库 |

具体 OpinionSpace、Claim/立场投影、领域指标由研究配置或 `odin-expand` 声明。

## 安装

```bash
cd odin-foundation
pip install -e .                    # 核心零第三方依赖
pip install -e ".[parquet]"         # 可选：Parquet I/O
pip install -e ".[jsonschema]"      # 可选：按根目录 schemas/*.json 校验
pip install -e ".[dev]"             # pytest / ruff
```

`requires-python >= 3.11`。核心能力只用标准库；`pyarrow` 与 `jsonschema` 缺失时
抛出明确的 `MissingDependencyError`，不会静默降级。

## 快速示例

```python
from odin_foundation import (
    AgentRecord, OpinionSpace, OpinionState, CanonicalBundle, validate_bundle,
)
from odin_foundation.schemas.entities import OpinionDimension
from odin_foundation.experiments import config_hash, repeat_plan, build_manifest
from odin_foundation.random import SeedStream, derive_seed

space = OpinionSpace(
    space_id="demo-space",
    dimensions=(OpinionDimension("d0", lower=0, upper=1),
                OpinionDimension("d1", lower=0, upper=1)),
)
bundle = CanonicalBundle(
    bundle_id="demo",
    spaces=(space,),
    agents=(AgentRecord(agent_id="agent-0001"),),
    # None 表示缺失，不会被补成 0
    opinions=(OpinionState(agent_id="agent-0001", space_id="demo-space",
                           values=(0.2, None)),),
)
report = validate_bundle(bundle)
print(report.ok, report.warnings)

cfg = {"n_agents": 10, "seed": 7}
print(config_hash(cfg), [p.run_id for p in repeat_plan(cfg, [1, 2])])
```

## 模块地图

| 包 | 职责 |
|---|---|
| `schemas/` | F0 稳定契约：Agent / OpinionSpace / OpinionState / Issue / Claim / Edge / Content / Event / Snapshot / RunManifest |
| `contracts/` | Canonical Bundle、Action/Event Envelope（跨平台交换协议） |
| `validation/` | 校验规则、报告、质量报告、可选 JSON Schema 桥接 |
| `io/` | JSON/JSONL/CSV/Parquet、分块、Bundle 编解码 |
| `storage/` | 原子写、分片 JSONL、一实体一文件、checkpoint |
| `vectors/` | 归一化、距离、线性投影、Projector 协议与 ProjectionResult |
| `random/` | 稳定子种子派生、独立 SeedStream、抽样日志 |
| `experiments/` | 配置规范化/哈希、Run ID、配对种子、重复计划、Manifest |
| `metrics/` | 通用统计、距离、网络基础统计（不含领域指标） |
| `provenance/` | 来源、变换 lineage、缺失原因、置信度、哈希审计链 |
| `utilities/` | 错误类型、规范化哈希、时间、日志、配置、路径 |
| `../schemas/*.json` | 可被非 Python 工具读取的 JSON Schema + 索引 |

## 版本与兼容性

* 所有顶层记录带 `schema_version`（当前 `1.0.0`）；主版本不兼容时读取抛
  `SchemaVersionError`，必须提供迁移脚本。
* `from_dict()` 对未知字段**报错**而非静默丢弃；扩展信息请放 `attributes` /
  `metadata`。
* `run_id = "run-" + sha256(canonical(config, seed, components, salt))[:16]`，
  与输出目录和执行时间无关。

## 验证与回归

本次开发已用临时测试完成验证（Schema 版本兼容、Bundle 校验、I/O/分片/checkpoint、
随机性、指标、溯源与架构独立性等 48 项），并通过 ruff 静态检查。按项目约定，
**测试代码在验证完成后不随工程保留**，`tests/` 仅保留目录占位。

随包可用的持续检查手段：

```bash
ruff check src                 # 静态检查
python -c "import odin_foundation; print(odin_foundation.__version__)"   # 独立导入
```

如需回归，可在 `tests/` 临时重建用例后运行 `pytest -q`。
