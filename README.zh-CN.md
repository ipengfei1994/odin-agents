# ODIN 仿真实验工作区

English: [README.md](README.md).

## 1. 项目介绍

这是「深空当铺」课题的仿真实验工作区。代码分成四块：通用数据底座、仿真引擎、外挂扩展，以及本课题的实验入口。实验用仓库根目录的 `.venv`（Python 3.12 或 3.13，`numpy==2.3.4`）。

| 路径 | 作用 |
| --- | --- |
| [odin-foundation/](odin-foundation/README.md) | 契约、校验、I/O、随机性和实验元数据 |
| [odin-sim/](odin-sim/README.md) | 仿真引擎。源码在库里，课题改动不改这里 |
| [odin-expand/](odin-expand/README.md) | 多维意见更新、Feed、预警、治理。挂到引擎上 |
| [research_space/](research_space/README.md) | 结构化构造、纯虚拟实验、真实数据实验 |

`experiment_core` 按目录名 `research_space` 定位工作区，不要改这个文件夹的名字。

两条实验线共用 `research_space/experiment_core`，输入不能混用。

| 线 | 入口 | 输入从哪来 | 运行写到哪 |
| --- | --- | --- | --- |
| 纯虚拟 V | `research_space/unreal_data_test` | 脚本自己构造 `data/unreal_structure_data` | `output/unreal_data_output` |
| 真实数据 R / H | `research_space/real_data_test` | 本机快照经 `heihe_structure` 收成 `data/heihe_structure_data` | `output/real_data_output` |

`research_space/heihe_structure` 只做准入和构造，不跑仿真。R 线在立场投影完成前不能仿真，也不能把缺失意见写成 0。H 线用聚合行为做锚定，意见初值和帖子正文是声明过的虚拟设定。

三个代码包在各自的 `pyproject.toml` 里声明为 MIT。根目录没有单独的 `LICENSE`。`odin-sim/` 使用它自己的 [MIT 许可证](odin-sim/LICENSE)。

仓库只放复现所需的源码、配置、安装脚本和说明。原始采集、结构化表、逐 Run 轨迹、分析工具和设计稿长文留在本机，规则见 [.gitignore](.gitignore)。

## 2. 复现指南

从仓库根目录执行。解释器是根目录 `.venv`，不是系统里的 `python`。

完整 `run` 会覆盖 `output/` 里同名 Run。确认环境时只用 `--limit`。

### 2.1 环境

需要 Python 3.12 或 3.13。`numpy` 必须是 `2.3.4`，引擎的网络和初值序列钉在这个版本上。

```powershell
.\scripts\setup-experiment-env.ps1
```

脚本创建根目录 `.venv`，并以可编辑方式安装 `odin-foundation`、`odin-sim`、`odin-expand`。装完后三个包的版本都是 `0.1.0`，`numpy` 是 `2.3.4`。版本不对就停，不要改三个包的源码来迁就安装。

### 2.2 纯虚拟线

新机器上先跑这一条。它不读真实采集。

```powershell
$py = .\.venv\Scripts\python.exe
& $py research_space\unreal_data_test\run_unreal_experiment.py build-data
& $py research_space\unreal_data_test\run_unreal_experiment.py check
& $py research_space\unreal_data_test\run_unreal_experiment.py plan
& $py research_space\unreal_data_test\run_unreal_experiment.py run --limit 1
```

| 命令 | 写入 | 仿真 |
| --- | --- | --- |
| `build-data` | `data/unreal_structure_data` | 否 |
| `check` | 不写 | 否 |
| `plan` | 不写 | 否 |
| `run` | `output/unreal_data_output` | 是 |

`check` 要通过，并且 `allow_simulation=true`，再执行 `run`。需要 LLM 或尚未实现的条件保持 `blocked`，不要改成规则 Agent。全量是 24 个条件 × 3 个 seed。阈值未锁定，结果只描述所定义的模型，不能写成现实平台效果。

细节：[research_space/unreal_data_test/README.md](research_space/unreal_data_test/README.md)。

### 2.3 小黑盒结构化

只有本机已经有采集快照 `data/topic-779045-20261112-131526` 时才做。没有这份目录就停在纯虚拟线，不要另造一份看起来像的采集。

```powershell
$env:PYTHONPATH = "$PWD\research_space\heihe_structure\src"
$py = .\.venv\Scripts\python.exe
& $py -m heihe_structure audit `
  --source "$PWD\data\topic-779045-20261112-131526" `
  --out "$PWD\data\heihe_structure_data"
& $py -m heihe_structure build `
  --source "$PWD\data\topic-779045-20261112-131526" `
  --out "$PWD\data\heihe_structure_data"
& $py -m heihe_structure verify `
  --source "$PWD\data\topic-779045-20261112-131526" `
  --out "$PWD\data\heihe_structure_data"
```

构造结果里，经验线的意见值保持缺失。这是预期行为。`verify` 里 G2 未通过也是当前设计的预期。

数据脱敏：输出不写昵称、原始用户 ID、平台帖子/评论 ID、标题、正文、评论、URL、页面路径和本机绝对路径。身份只保留盐化伪名，正文默认不导出（`keep_raw_text=false`）。来源目录只读。不要把 `null` 写成 `0`。

这些产物仍然不入库。快照文件名和聚合行为留在本机，避免和盐一起公开后被重识别。

细节：[research_space/heihe_structure/README.md](research_space/heihe_structure/README.md)。

### 2.4 真实数据实验

先有第 2.3 步的 `data/heihe_structure_data`。默认活动线是 H。R 线在 G2 未通过时只允许 `check`。

```powershell
$py = .\.venv\Scripts\python.exe
$entry = "research_space\real_data_test\run_real_experiment.py"
& $py $entry check --line R
& $py $entry check --line H
& $py $entry plan --line H --limit 2
& $py $entry run --line H --limit 1
```

R 线的 `check` 应给出 `allow_simulation=false`。不要绕开这个门槛，也不要执行 `run --line R`。

H 线全量是 13 个条件 × 3 个 seed。需要 LLM 的条件保持 `blocked`。统计口径只报效应量和区间。

细节：[research_space/real_data_test/README.md](research_space/real_data_test/README.md)。

### 2.5 不要做的事

- 不要提交 `data/`、`output/`、任何 `.venv/`，以及 `.zip`、页面快照、本地数据库。
- 不要为了让复现看起来完整而填写缺失的意见、收藏、盒电或分享。
- 不要把纯虚拟结果写成对社区用户的预测。
- 不要修改 `odin-foundation`、`odin-sim`、`odin-expand` 的源码来让某次复现通过。

交给 Agent 的分步提示在 [prompts/README.md](prompts/README.md)。

## 3. 结论

分析尚未完成，这里没有可以报告的结论。

本地如果已经有 pilot 运行，那些数字只说明模型在当前候选阈值下跑通了。阈值没有锁定，不能解释成现实平台上的效果，也不能当成对真实用户的预测。正式结论等分析做完后再写入本节。
