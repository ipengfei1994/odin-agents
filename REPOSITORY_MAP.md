# 仓库目录地图

> 本仓库为私有研究仓库。协作方只需关注 `agent_population/` 与 `partner/`；其余目录为既往研究材料，请勿改动或引用。

## 目录

| 路径 | 性质 | 协作方是否需要 |
|---|---|---|
| `agent_population/` | **本次交付**：合成 Persona 群落（Schema / Pipeline / Runtime / 验证 / 文档 / 150 条真实 Library） | ✅ 主入口，见其 `README.md` |
| `partner/` | **协作方代码预留位** | ✅ 你的代码放这里，见 `partner/README.md` |
| `REPOSITORY_MAP.md` | 本文件 | ✅ |
| `baseline/` | 既往 G3 baseline 代码、配置与实验数据 | ❌ 历史成果，勿动 |
| `stage0/` | 阶段 0 复现文档与图件 | ❌ 历史成果，勿动 |
| `research/` | 既往研究材料与阶段 1 结果 | ❌ 历史成果，勿动 |
| `.datef/` | 早期草稿与模板 | ❌ 历史材料，勿动 |

## 本次提交新增了什么

- `agent_population/`：9 项交付物（6 份文档 + 可运行源码 + 150 条真实 Persona Library + 5 个示例 Agent + README + pyproject）
- `partner/`：协作方代码位置与接口契约
- `REPOSITORY_MAP.md`：本文件

**既有 94 个已跟踪文件零改动**；本次提交为纯新增，未删除、未重命名任何既有文件。

## 首次使用

```bash
git clone git@github.com:ipengfei1994/odin-agents.git
cd odin-agents/agent_population
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS / Linux: source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest tests -q
```

私有仓库需先由所有者添加为 Collaborator。完整命令见 `agent_population/README.md`。

## 提交纪律

工作区存在大量未跟踪的内部研究材料。**只用精确路径 add**，禁止 `git add -A` / `git add .`：

```bash
git add agent_population/ partner/ REPOSITORY_MAP.md
```

`agent_population/.gitignore` 已排除 `.pytest_cache`、`__pycache__`、`*.db`、虚拟环境、历史盲评模板与私发对接说明；3.2 MB 的 `data/raw/spb_2508_full.jsonl` **保留入库**，以支持离线复现与全文件 SHA-256 校验。

## 许可与署名

仓库根 `LICENSE` 为 MIT。`agent_population/data/library/personas.real.jsonl` 源自 `marcodsn/SPB-2508`（CC BY 4.0，Marco De Santis）；每条记录带 `attribution` 与 `source_license`，对外使用须保留署名。
