# output

本目录是完整运行产物，留在本机。除了这个文件，其余内容被 [.gitignore](../.gitignore) 排除。一次全量纯虚拟或真实数据实验会写出大量 JSONL。

| 子目录 | 对应实验 |
| --- | --- |
| `unreal_data_output/` | `research_space/unreal_data_test` |
| `real_data_output/` | `research_space/real_data_test` |

单个 Run 里有初态、事件、指标、快照和审计日志。被设计阻塞的 Run 只有 `run_status.json`，里面写明原因。

分析还没做完，这里的轨迹和任何本地摘要都还不是结论。

`run` 会按 `run_id` 覆盖已有目录。要用 `--limit` 做冒烟时，先把想保留的全量结果拷到仓库外。
