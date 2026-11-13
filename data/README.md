# data

本目录是实验输入，留在本机。除了这个文件，其余内容被 [.gitignore](../.gitignore) 排除。

| 子目录 | 从哪来 | 谁读取 |
| --- | --- | --- |
| `topic-779045-20261112-131526/` | 本机采集快照。含社区文本和用户标识，不能提交 | `heihe_structure` |
| `heihe_structure_data/` | 上一步构造出的表、基线、Bundle。身份是盐化伪名，正文、URL 和本机路径已去掉，但仍不入库 | 真实数据实验 |
| `unreal_structure_data/` | `unreal_data_test` 的 `build-data` | 纯虚拟实验 |
| `base/` | 本地压缩包或底座数据（若有） | 不入库 |

没有采集快照时，只复现纯虚拟线。不要另造一份假快照来代替 `topic-*`。

构造结果可以删除后按 [README.zh-CN.md](../README.zh-CN.md) 第 2 节重跑。重跑会覆盖同名输出。已有的结构化目录若是在脱敏改动之前生成的，需要重新 `build`，不要把旧目录提交。
