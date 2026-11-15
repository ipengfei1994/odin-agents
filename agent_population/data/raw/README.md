# data/raw — 原始数据来源与限制

## 数据通道与可用来源

部分网络环境下 `huggingface.co` 主域、`datasets-server.huggingface.co`、`cdn-lfs.huggingface.co` 不可直连；`hf.co` 短域名会 301 回主域。构建时经镜像通道 `https://hf-mirror.com/`（HTTP 200）取得完整文件。`scripts/fetch_datasets.py` 的 `--mirror auto` 默认先试镜像、失败回退官方主域，并对 SPB 文件内置期望 SHA-256，不一致即报错。

数据集字段、规模、许可的一手依据仍来自官方数据卡、`/api/datasets/{id}` 元数据与 Dataset Viewer，见 `DATASET_AUDIT.md` 第 10 节证据清单。

## 换行与校验和（Windows 注意）

仓库通过 `agent_population/.gitattributes` 把 `*.jsonl` / `*.py` / `*.md` 等文本统一锁定为 **LF**。若工作区被 `core.autocrlf` 转成 CRLF，`--probe` 计算的文件 SHA-256 会与 `manifest.json` / `fetch_datasets.py` 内置的期望值不一致，导致校验链误报。clone 后若发现 `--probe` 的 SHA 不匹配，先检查换行，**不要改动期望值**。

## `spb_2508_full.jsonl`（正式源，已实测）

| 项 | 值 |
|---|---|
| 来源 | `marcodsn/SPB-2508` → `https://hf-mirror.com/datasets/marcodsn/SPB-2508/resolve/main/data.jsonl` |
| 条数 | **5,000**（完整文件） |
| 字节 | 3,209,643 |
| SHA-256 | `4fcc12ec71ac731aa7cf8aa7c3f95644a734432a8dff9c1fe3cfbcf7af1ecad5` |
| 字段 | `name`, `username`, `age`, `traits`, `background`, `chatting_style`, `model`, `id` |
| 许可 | CC BY 4.0（数据）/ Apache-2.0（生成代码） |
| 抓取日 | 2026-11-15 |
| `source_verified` | **true** |
| 用途 | `personas.real.jsonl` 150 条正式 Library 的唯一输入 |

`source_verified=true` 的依据：① `--probe` 实测表头与行数；② 下载脚本全文件 SHA-256 校验；③ 本文件前 25 行与先前经服务端通道从**官方 `hf.co` raw 端点**逐字转录的 25 行**完全一致**（镜像可信性交叉印证）。许可署名按 CC BY 4.0 写入每条 `provenance.attribution`。

> `hf-mirror.com` 是第三方镜像，不是 HF 官方域。上述三重核对是把它作为数据源的审计依据；若后续需完全官方通道，可用 `--mirror official` 在可访问主域的环境重下并比对同一 SHA-256。

## `spb_public_preview.jsonl`（历史预览，保留）

| 项 | 值 |
|---|---|
| 来源 | 官方 `https://www.hf.co/datasets/marcodsn/SPB-2508/raw/main/data.jsonl` 前 25 行逐字原文 |
| 条数 | 25 |
| `source_verified` | **false**（当时未取得完整文件校验和） |
| 用途 | 通道核对、复现 `personas.real_preview.jsonl` |

> 第 26 行在服务端读取时被截断且不完整，**未收录**。不存在任何补写、改写或推测填充。现在已由完整文件取代，禁止据此做统计结论。

## 两份 manifest

| 文件 | 指向 | `target_size` | `source_verified` | 产物 |
|---|---|---:|---|---|
| `manifest.json` | `spb_2508_full.jsonl` | 150 | **true** | `personas.real.jsonl`（正式） |
| `manifest.preview.json` | `spb_public_preview.jsonl` | 25 | false | `personas.real_preview.jsonl`（历史） |

每条 source 指定 `adapter` / `path` / `target_size` / `source_version` / `source_verified` / `confidence_note`。`--source real` 会读取全文件后按固定种子分层抽样，因此 `target_size=150` 不会取前 150 行。

## 复现命令

```bash
python scripts/fetch_datasets.py --only spb                 # 下载 + SHA 校验 + 写 download_report.json
python -m odin_persona.pipeline --probe data/raw/spb_2508_full.jsonl
python -m odin_persona.pipeline --source real --manifest data/raw/manifest.json \
    --output data/library/personas.real.jsonl
python -m odin_persona.pipeline --verify-only --input data/library/personas.real.jsonl
```

下载报告：`data/raw/download_report.json`（通道、URL、字节数、SHA、行数、许可）。

## 演示夹具与真实数据的区分

`data/library/personas.jsonl` 由 `--source demo` 生成，是**明确标注的内部技术演示**，`source_dataset = INTERNAL_TECHNICAL_DEMO/offline-fixture-v1`，`source_verified=false`，**不是**任何外部数据集的记录，不得用于实验、不得引用为真实数据。

`data/library/personas.real_preview.jsonl` 由 25 条真实源记录标准化得到，`source_dataset = marcodsn/SPB-2508`，但仍标注 `source_verified=false`。

`data/library/personas.real.jsonl` 才是正式 Library：150 条真实记录、`source_verified=true`、`generated_field_count=0`。
