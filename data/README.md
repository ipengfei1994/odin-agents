# 保留的数据

这些文件是仿真输入和从已停用试点留下的材料。当前引擎是 ODIN-Sim 的 `society-v1`，见 [`odin-sim/docs/society.md`](../odin-sim/docs/society.md)。

| 路径 | 内容 |
|---|---|
| `person_model.csv` | 引擎读取的 1000 人画像。`init_stance`、`init_emotion`、`init_trust` 为空时，意见由配置里的分布和种子生成，不由职业、性别或年龄写入。`identity_tag` 与职业重复，下一轮实验不用它建边。 |
| `events.csv` | 600 条帖子，20 天每天 30 条。十个话题各 60 条。其中 190 条是前一天同话题帖子的改写，400 条同时写了第二个话题。 |
| `person_topic_pref.csv` | 每人 6 个喜欢的话题、2 个不关注、2 个不喜欢。由十个话题打乱分配，不按职业。专一化实验里这张表只用作第 1 天，之后按此人打开的条数收到两个话题。 |
| `processed_feed_human_summary.json` | 2026-11-06 预实验的终态汇总。组合门改过之后的终态在 `outputs/feed-human/summary.json`，不覆盖这份。 |
| `../docs/person_model(1).csv` | 同一张表的原始文件，保持不动。 |
| `social_example/` | 社交示例的原始账号、关系，以及当时的整理说明。说明里提到的准备脚本已随试点引擎删除。 |
| `town/` | 青溪镇剧本 `town_qingxi.yaml` 和运行时 prompt 文本。仅作资料保留，没有对应的可运行模型。 |
