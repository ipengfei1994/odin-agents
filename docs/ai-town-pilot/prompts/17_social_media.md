# 17｜换社会网络：社交平台环境与数据底座

**对应方案**：plan.md §18；代码 `pilot/aitown/environments/`（`social_media.py`、`social_data.py`）、
`pilot/aitown/data_bridge.py`、配置 `pilot/configs/base_social.yaml`、`matrix_social.yaml`、剧本 `town_qingxi.yaml` 的 `social:` 段、
运行时 prompt `pilot/prompts/resident_step_social.txt`、示例数据 `pilot/data/social_example/`、数据底座 `datakit/`
**用途**：
- Prompt A：把一个“平台推荐如何影响意见”的研究问题设计成社交平台实验（矩阵或 ODIN sweep）；
- Prompt B：把一份新的网络 / 用户数据写成 datakit spec，整理成规范数据；
- Prompt C：写一个新的信息环境插件（例如“微信群 + 公众号”“线下社区 + 短视频”）；
- Prompt D：社交平台实验结果可疑时的诊断。

---

## Prompt A：研究问题 → 社交平台实验

```text
附件：docs/ai-town-pilot/plan.md §18、pilot/configs/base_social.yaml、pilot/configs/town_qingxi.yaml（social 段与 events）、
odin-sim/docs/family-town.md §9、odin-sim/configs/town/social_feed_algorithms.json。

我的研究问题是：${例如“热度推荐（engagement）是否让风险源触达更多人，并在多大程度上抵消 cross 治理的效果”}。

请：
1. 写出“只差一个因素”的条件：推荐算法（none / random / relevance / engagement）、official_boost、
   关注网络生成器（homophily / ba / random 与 homophily 系数）、治理方式与 placement（hub = 粉丝最多者）中，
   哪个是自变量，其余固定为何值；每个主运行的同 seed 对照是什么。
2. 给出两种写法：pilot 矩阵（configs/matrix_social.yaml 的格式）与 ODIN sweep JSON
   （param_overrides.config = configs/base_social.yaml；需要扫的配置写成 axes 的 param_overrides.<键>）。
3. 指明要看的指标：town.feed.mean_amp_reach / mean_event_reach / mean_feed_same_sign（触达与同温层），
   town.summary.*（极端与极化），town.backfire.*（需对照）；以及 analyze 的 --group-by 写法。
4. 估算运行数与机时（规则组 30 个种子；LLM 组 3 个种子，按我实测 ${分钟/次}）。
5. 说明 12~15 人规模下哪些差异测不出来，需要放大（town.synthetic 或数据网络）或换 LLM 组。
```

## Prompt B：新数据 → datakit spec

```text
附件：pilot/data/social_example/prepare.yaml、pilot/aitown/environments/social_data.py（规范格式说明）、
datakit/README.md、我的原始数据前 20 行：${粘贴，或说明格式（csv/json/xlsx/xml）、字段含义与取值}。

请为这份数据写一份 spec YAML（结构与 prepare.yaml 相同），要求：
1. users 表映射到规范列：user_id（必填）、name、family_id、family_name、archetype、x0、x1、stubbornness、
   confidence、age、role、persona、concerns、interests（分号分隔，取自剧本 social.tags 的标签）。
   立场类字段换算到 [-1, 1]（写成 derive 表达式并在 reason 里说明口径）；无法对应的字段用 drop 删除。
2. follows 表映射到 follower、followee、kind（family / follow，用 code 映射）；平台官方号、风险源账号用 replace 改成
   OFFICIAL / AMP。
3. clean 中每一步都写 reason；越界值优先 on_violation: to_null（由原型补齐），不要截断伪造数值。
4. validate 中补充与这份数据有关的检查（如 archetype 取值、row_count 下限）。
5. 给出运行命令，以及我应该在 reports/ 与 manifest.json 中核对的内容（各步删除的行数、悬空引用数、校验结果）。
6. 列出这份数据不足以支撑的假设（例如缺少立场时初值全部来自原型，结论只能算半合成数据）。
```

## Prompt C：写一个新的信息环境插件

```text
附件：pilot/aitown/environments/base.py、town.py、social_media.py、pilot/tests/test_environments.py（插件测试）。

我想要的环境：${例如“微信群 + 公众号：每个家庭在 1~2 个群里，群消息必定可见；公众号文章按订阅送达，
没有算法推荐”}。

请：
1. 定义渠道（channels）及其在 network.weights 中的默认权重，并说明理由。
2. 实现一个继承 Environment 的类并用 @register_environment 注册：__init__ 建网（只用传入的 rng，保证同 seed 同网）、
   inbox（治理消息必定送达且不占 inbox_max；dynamics.isolated 时只返回治理消息）、centrality、format_inbox、
   edge_rows / edge_list，按需实现 begin_step、tag_message、prompt_vars、step_stats、prompt_name。
3. 如需新的居民 prompt，给出 pilot/prompts/<名字>.txt 全文（变量与 resident_step.txt 保持一致，输出 JSON 格式不变）。
4. 给出配置片段（environment.type / environment.plugin / 新参数）与 3 个以上 pytest 测试
   （可复现、同 seed 不同条件网络相同、渠道符合设计）。
```

## Prompt D：诊断

```text
现象：${例如“engagement 下 amp_reach 接近 1”“event_reach 一直为 0”“LLM 居民总说没看到消息”}
附件：该次运行的 config.json、agents.csv（含 followers / interests 列）、edges.csv、metrics.csv、
deliveries.jsonl 与 messages.jsonl 的片段（如为 LLM 组，再附 2 条 llm_calls.jsonl）。

请按以下顺序排查：
1. 兴趣标签：agents.csv 的 interests 是否为空或过于集中（social.tags 词表是否覆盖了 concerns 的说法）。
2. 帖子标签：messages.jsonl 中事件帖、风险源帖、居民帖的 tags 是否合理；事件是否写了 tags。
3. 推荐参数：algorithm、k、min_match、official_boost、engagement_weight、follower_weight 的组合是否让某类帖子必然胜出。
4. 关注网络：official_follow_rate / amplifier_follow_rate、generator 与 homophily 是否造成孤立点或超级节点。
5. 信息流容量：inbox_max 与 k、家庭人数的关系（家庭群 + 推荐超过上限时会随机丢弃）。
6. 规则模型中不带 dims 的事件不改变意见（只影响 LLM 组），这是设计而非错误。
给出最小改动与验证用的命令（单 seed、短步数）。
```

---

## 期望产出

- 可运行的矩阵 / sweep 配置、命令与指标清单、运行数估算；
- 新数据的 spec YAML、运行命令与核对清单；
- 新环境插件代码、配置与测试；
- 针对异常的定位结论与修正步骤。
