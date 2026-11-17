# ODIN Sprint 3 · M05 社媒内容与行动执行 / M06 Feed 与信息曝光 · 交接文档

> 交付日期：2026-11-16
> 对应规格：`设计/ODIN_分模块开发实施文档_v1.0.md` §7（M05）、§8（M06）、§19 Sprint 3
> 工程根：`opinion_governance/`（即实施文档建议的 `partner/opinion_governance/`）
> 交接范围：仅 M05 `platform/` 与 M06 `feed/`。M00–M04 为既有交付，M07–M13 尚未实现。
> 风格参考：`设计/HANDOFF.md`（上游 Persona / Agent Runtime 对接说明）。

---

## 0. 一句话

本包交付一个**可复现的社媒仿真底座**：平台负责校验并执行普通社交动作、记录内容/动作/事件；Feed 负责按关注关系生成候选、确定性排序，并把「实际送达的内容」逐条转成曝光记录。

**Sprint 3 完成标志已达成**：Mock Agent 能看到帖子 → 发出 `create_post` → 平台执行并记录事件；Feed 与曝光可逐条对齐验证。

不在本包内：意见更新（M07）、极化指标（M08）、风险预警（M09）、治理策略执行（M10）、实验分组调度（M11）、正式状态存储（M12）、训练数据导出（M13），以及任何真实 Twitter/微博推荐算法还原。

---

## 1. 交付清单

| # | 交付物 | 位置 |
|---|---|---|
| 1 | M05 内容数据结构 | `opinion_governance/src/odin_social/platform/content_models.py` |
| 2 | M05 动作 / 事件模型 | `opinion_governance/src/odin_social/platform/action_models.py` |
| 3 | M05 动作校验器 | `opinion_governance/src/odin_social/platform/action_validator.py` |
| 4 | M05 动作执行器 | `opinion_governance/src/odin_social/platform/action_executor.py` |
| 5 | M05 平台状态 | `opinion_governance/src/odin_social/platform/platform_state.py` |
| 6 | M05 平台事件日志 | `opinion_governance/src/odin_social/platform/event_store.py` |
| 7 | M05 确定性 ID 工具 / 包导出 | `opinion_governance/src/odin_social/platform/ids.py`、`__init__.py` |
| 8 | M06 候选生成 | `opinion_governance/src/odin_social/feed/candidate_generator.py` |
| 9 | M06 排序与抽样 | `opinion_governance/src/odin_social/feed/ranking.py` |
| 10 | M06 Feed 构建 | `opinion_governance/src/odin_social/feed/feed_builder.py` |
| 11 | M06 曝光执行 | `opinion_governance/src/odin_social/feed/exposure_executor.py` |
| 12 | M06 曝光日志与对齐校验 | `opinion_governance/src/odin_social/feed/exposure_log.py` |
| 13 | M06 包导出 | `opinion_governance/src/odin_social/feed/__init__.py` |
| 14 | 单元 / 联调测试（9 项） | `opinion_governance/tests/unit/test_sprint3_platform_feed.py` |
| 15 | 配置示例（Sprint 1 既有，本次**未改动**） | `opinion_governance/configs/platforms/platform_config.yaml`、`configs/feeds/feed_config.yaml` |
| 16 | 设计文档任务勾选 | `设计/ODIN_分模块开发实施文档_v1.0.md` §19 Sprint 3（7 项全部 `[x]`） |
| 17 | 进度同步 | `opinion_governance/README.md` 当前进度章节 |
| 18 | 本交接文档 | `设计/交接/Sprint3_平台与Feed_交接文档.md` |

**改动性质**：M05/M06 全部为新增文件；未修改 M00 公共契约、M01–M04 代码、任何 YAML 配置，未改动上游 `设计/agent_population/`。设计文档与 README 仅做进度勾选/说明。

---

## 2. 快速开始

### 2.1 环境与命令

```bash
cd opinion_governance
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"

pytest                                            # 全量：104 passed
pytest tests/unit/test_sprint3_platform_feed.py    # 仅 Sprint 3：9 passed
```

项目要求 Python `>=3.10`；实测环境 Python 3.14.3 / pydantic 2.14 / pytest 9.2.0。
只跑 M05/M06 的最小依赖为 `pydantic>=2.5`、`PyYAML>=6.0`、`networkx>=3.2`、`pytest>=7.4`；若同时导入 M03 初始化模块还需 `numpy`。

**本次没有新增 CLI 命令**：M05/M06 只暴露 Python API，由 M11 实验调度器装配。

### 2.2 可重复的最小样例（已实测通过）

```python
from odin_social.contracts import ActionType, EdgeType, NetworkEdge, PlatformAction
from odin_social.inputs.config_models import FeedConfig, PlatformConfig
from odin_social.platform import (
    PlatformActionExecutor, PlatformEventStore, PlatformState,
)
from odin_social.feed import (
    ExposureLog, build_feed, create_exposures, verify_feed_exposure_alignment,
)

platform_cfg = PlatformConfig(
    schema_version="1.0",
    max_actions_per_round=2,
    allowed_action_types=["create_post", "reply", "repost", "like", "follow"],
)
feed_cfg = FeedConfig(
    schema_version="1.0", candidate_pool_size=50, feed_size=10,
    ranking="chronological",
)

state, log = PlatformState(), PlatformEventStore()
executor = PlatformActionExecutor(
    platform_cfg,
    experiment_id="exp_demo_001", run_id="r1", arm_id="control",
    state=state, event_store=log, known_agent_ids=["a1", "a2"],
)
posted = executor.execute(
    PlatformAction(actor_id="a2", action_type=ActionType.CREATE_POST,
                   content="第一条帖子"),
    round=0, issue_id="issue_demo",
)

edges = [NetworkEdge(source_id="a1", target_id="a2", edge_type=EdgeType.FOLLOW)]
feed = build_feed(
    "a1", contents=state.contents, follow_edges=edges,
    config=feed_cfg, seed=303, round=0,
)
exposures = create_exposures(
    feed, experiment_id="exp_demo_001", run_id="r1", arm_id="control",
)

assert posted.event.status.value == "executed"
assert [item.content_id for item in feed.items] == [posted.content.content_id]
assert verify_feed_exposure_alignment([feed], exposures).is_consistent

exposure_log = ExposureLog()
exposure_log.add(exposures)
state.save_json("data/output/platform_state.round0.json")
log.save_json("data/output/platform_events.round0.json")
exposure_log.save_json("data/output/exposure_log.round0.json")
```

预期输出摘要：`exposure_count=1`、`unique_viewers=1`、`unique_contents=1`、`source_counts={"follow_feed": 1}`。

### 2.3 配置示例（现有文件原文）

```yaml
# configs/platforms/platform_config.yaml
schema_version: "1.0"
max_actions_per_round: 2
allowed_action_types: ["create_post", "reply", "repost", "like", "follow"]

# configs/feeds/feed_config.yaml
schema_version: "1.0"
candidate_pool_size: 50
feed_size: 10
ranking: "chronological"
```

随机种子取自 `configs/experiments/exp_demo.yaml` 的 `seed_bundle.feed_sampling: 303`；其余用途种子（network / opinion_init / governance）不参与 Feed 抽样。

---

## 3. 模块职责与文件地图

### 3.1 M05 `src/odin_social/platform/`

| 文件 | 职责 |
|---|---|
| `content_models.py` | `ContentRecord` / `Post` / `Comment` / `Repost` / `QuotePost` / `LikeEvent`；`ContentObject` 判别联合保证持久化后子类型不丢失 |
| `action_models.py` | `EventStatus` / `PlatformEvent` / `ActionExecution` |
| `action_validator.py` | `validate_action()`、`ValidationResult`、`current_follow_targets()` |
| `action_executor.py` | `PlatformActionExecutor.execute()` / `execute_batch()`，唯一允许改变平台状态的入口 |
| `platform_state.py` | `PlatformState`：内容、点赞、生成序号，可 `save_json` / `load_json` |
| `event_store.py` | `PlatformEventStore`：事件与原始动作两张表，可按轮次/Actor 查询，可持久化 |
| `ids.py` | `stable_id(prefix, *parts)`：与 M03 同规则的确定性哈希 ID |

### 3.2 M06 `src/odin_social/feed/`

| 文件 | 职责 |
|---|---|
| `candidate_generator.py` | `FeedCandidate` / `generate_candidates()`：Following Feed 候选 + 可开关的干预候选 |
| `ranking.py` | `sample_candidates()`（固定种子抽样）、`rank_candidates()`（`chronological` / `engagement`） |
| `feed_builder.py` | `FeedView` / `build_feed()` / `build_round_feeds()` |
| `exposure_executor.py` | `ExposureRecord` / `create_exposures()` |
| `exposure_log.py` | `ExposureLog` / `AlignmentReport` / `verify_feed_exposure_alignment()` / `collect_exposures()` |

---

## 4. 输入 / 输出 Schema

### 4.1 上游输入（均为既有对象，本模块不重新定义）

| 输入 | 来源 | 用途 |
|---|---|---|
| `PlatformAction(actor_id, action_type, target_id, content, content_id)` | M00 `contracts/platform.py`；由 M02 `NormalizedAgentAction.to_platform_action()` 生成 | 待执行动作；本模块读 `target_id`，`content_id` 字段保留未用 |
| `PlatformConfig` | M01 `inputs/config_models.py` | 动作白名单、每轮上限 |
| `FeedConfig` | M01 `inputs/config_models.py` | 候选池大小、Feed 大小、排序策略 |
| `NetworkEdge(source_id, target_id, edge_type, active, weight)` | M04 `NetworkSnapshot.edges` | 生成关注流候选、判定重复关注 |
| `known_agent_ids` | M02 `adapter.agent_ids()` | 校验动作发起者与目标 Agent 是否存在 |
| `ContentItem` 列表 | M05 `PlatformState.contents` | Feed 候选内容 |
| `SeedBundle.feed_sampling` | M00 `ExperimentConfig` | 候选抽样随机源 |
| `experiment_id / run_id / arm_id / round / issue_id` | M11 调度器 | 写入所有输出对象的通用字段 |

所有输出对象（内容、点赞、平台事件）继承 M00 `ODINBaseModel`，统一带 `schema_version`、`experiment_id`、`run_id`、`arm_id`、`round`、`created_at`，且 `extra="forbid"`。`ExposureRecord` 继承 `ExposureEvent`，其 `round` 为必填 `int >= 0`。

### 4.2 M05 输出对象

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `ContentRecord` | `content_id`、`author_id`、`content_type`、`text`、`parent_id`、`issue_id`、`sequence` | `sequence` 是平台内单调递增生成序号，用于时间排序；不依赖 `created_at` 时钟 |
| `Post` / `Comment` / `Repost` / `QuotePost` | 同上 + `original_content_id`（转发/引用） | 评论必须有 `parent_id`；转发/引用显式关联原始内容 |
| `LikeEvent` | `event_id`、`actor_id`、`content_id` | 与内容本体分开记录 |
| `PlatformEvent` | `event_id`、`source_action_id`、`actor_id`、`action_type`、`status`、`target_id`、`content_id`、`created_content_id`、`follow_event`、`reason` | `status` 为 `executed` / `rejected`；**非法动作也记录事件** |
| `ActionExecution` | `action`、`event`、`content` | 单次执行回执；`content` 仅在新建内容时非空 |
| `PlatformState` | `sequence`、`contents`、`likes` | `get_content()` / `add_content()` / `has_liked()` / `like_counts()` / `save_json()` / `load_json()` |
| `PlatformEventStore` | `events`、`actions` | `append()` / `original_action()` / `executed_count()` / `has_executed()` / `by_round()` / `by_actor()` / `save_json()` / `load_json()` |

**事件字段语义（重要）**

- `target_id`：原始动作目标。内容类动作为内容 ID；关注类动作为 Agent ID；`create_post` 为 `None`。
- `content_id`：与事件相关的主要内容。`create_post` 为新帖 ID；`reply` / `repost` / `quote_post` / `like` 为**被操作的目标内容 ID**；关注类动作为 `None`。
- `created_content_id`：本次新生成的内容 ID（发帖、回复、转发、引用）。
- `follow_event`：`follow` / `unfollow` 产出的 `NetworkEvent`；其他动作为 `None`。
- `source_action_id`：指向事件日志中保存的原始 `PlatformAction`，两者分开记录，不是同一对象。

**ID 规则**：`stable_id(prefix, *parts)` = `prefix_sha256(canonical_json(parts))[:16]`，不含时间戳 / UUID；内容、事件、动作、点赞、曝光 ID 全部可复现。

### 4.3 M06 输出对象

| 对象 | 关键字段 | 说明 |
|---|---|---|
| `FeedCandidate` | `content_id`、`author_id`、`source_type`、`sequence`、`like_count`、`intervention_id` | 待排序候选 |
| `FeedView` | `viewer_id`、`round`、`ranking_policy`、`ranking_policy_version`、`items` | `items` 顺序 = 实际送达顺序，长度 ≤ `feed_size` |
| `ExposureRecord` | `exposure_id`、`viewer_id`、`content_id`、`author_id`、`source_type`、`round`、`rank_in_feed`、`shown_at`、`was_opened`、`was_interacted`、`ranking_policy_version`、`intervention_id` | 继承 M00 `ExposureEvent`；`rank_in_feed` 从 1 开始 |
| `ExposureLog` | `records` | `add()` / `by_round()` / `by_viewer()` / `summary()` / `save_json()` / `load_json()`；`summary()` 返回曝光数、去重观看者/内容数、按来源计数 |
| `AlignmentReport` | `expected_count`、`actual_count`、`missing`、`unexpected`、`mismatches`、`is_consistent` | 逐条对齐结论 |

**字段命名差异（对接 M07/M12/M13 时务必注意）**：实施文档 §8.6 写作 `viewer_agent_id` / `author_agent_id`，实现沿用 M00 契约字段名 `viewer_id` / `author_id`，语义一致。本次未改动 M00 契约以避免破坏 Sprint 1 的合法/非法样例测试。

**送达 ≠ 阅读**：`was_opened` 默认 `None`，`was_interacted` 默认 `False`，`shown_at` 默认 `None`；需要真实打开/互动语义时由 M07/M12 显式回写，本模块不自动推断。

---

## 5. 接口契约（调用方式）

### 5.1 M05 动作执行

```python
PlatformActionExecutor(
    config: PlatformConfig, *,
    experiment_id=None, run_id=None, arm_id=None,
    state: PlatformState | None = None,
    event_store: PlatformEventStore | None = None,
    known_agent_ids: Iterable[str] = (),
    follow_edges: Iterable[NetworkEdge] = (),
)

executor.execute(action: PlatformAction, *, round: int, issue_id: str | None = None) -> ActionExecution
executor.execute_batch(actions, *, round: int, issue_id=None) -> list[ActionExecution]
```

**跨轮必须复用同一 `PlatformActionExecutor` 实例**（或先 `load_json` 恢复 `state` 与 `event_store`）：重复动作判定、每轮动作数上限、当前关注集合都依赖实例内累积的事件日志。
`known_agent_ids` 为空（默认）时跳过 Agent 存在性校验，正式实验务必注入 M02 的 `agent_ids()`；`PlatformConfig.allowed_action_types` 为空列表时表示不限制动作类型。

校验顺序与拒绝原因（`validate_action()`）：发起者存在 → 动作白名单 → 第一版不支持的动作 → 每轮上限 → 目标内容/Agent 存在 → 空文本 → 重复动作/重复关注/未关注却取消关注。任何拒绝都产生 `status=REJECTED` 的 `PlatformEvent` 并附 `reason`，不会改变平台状态。

**动作名称映射**（实施文档 §7.3 ↔ M00 `ActionType` ↔ 本模块）：

| 文档动作 | M00 枚举值 | 本模块 | 备注 |
|---|---|---|---|
| `create_post` | `create_post` | 支持 | 默认白名单内 |
| `create_comment` | `reply` | 支持 | 名称差异，用 `reply` |
| `repost` | `repost` | 支持 | 默认白名单内 |
| `quote_post` | `quote_post` | 支持 | **默认白名单未含，需加配置** |
| `like_post` | `like` | 支持 | 名称差异，用 `like` |
| `follow` | `follow` | 支持 | 只产 `NetworkEvent`，不改关注图 |
| `unfollow` | `unfollow` | 支持 | **默认白名单未含，需加配置** |
| `do_nothing` | 无 | 不适用 | M02 中表现为 `NormalizedAgentAction.action_type is None`，不得调用 `to_platform_action()`，也不得传给执行器 |
| （新增） | `mute` | 拒绝 | `UNSUPPORTED_ACTIONS`，第一版不支持 |

### 5.2 M06 Feed 与曝光

```python
generate_candidates(viewer_id, *, contents, follow_edges,
                    extra_content_ids=(), extra_source_type=SourceType.INTERVENTION,
                    intervention_enabled=True, intervention_id=None,
                    like_counts=None) -> list[FeedCandidate]

build_feed(viewer_id, *, contents, follow_edges, config: FeedConfig, seed: int,
           round: int, extra_content_ids=(), extra_source_type=SourceType.INTERVENTION,
           intervention_enabled=True, intervention_id=None, like_counts=None,
           ranking_policy_version=RANKING_POLICY_VERSION) -> FeedView

build_round_feeds(viewer_ids, **kwargs) -> dict[str, FeedView]   # 按 viewer_id 排序

rank_candidates(candidates, policy: str) -> list[FeedCandidate]
sample_candidates(candidates, *, pool_size: int, seed: int) -> list[FeedCandidate]

create_exposures(feed: FeedView, *, experiment_id=None, run_id=None,
                 arm_id=None, shown_at=None) -> list[ExposureRecord]
collect_exposures(feeds: Mapping[str, FeedView], **kwargs) -> list[ExposureRecord]

verify_feed_exposure_alignment(feeds, records, *, round=None) -> AlignmentReport
```

规则摘要：

1. Following Feed 只取 `source_id=viewer`、`edge_type=FOLLOW`、`active=true` 的关注对象内容；排除观看者自己的内容。
2. 候选数超过 `candidate_pool_size` 时，用 `sha256(feed_sampling, round, viewer_id)` 派生的种子抽样；同一输入 + 固定种子结果完全一致。
3. `chronological` 按 `(sequence, content_id)` 升序；`engagement` 按 `(-like_count, sequence, content_id)`；未知策略抛 `ValueError`。两者都是可解释的仿真规则，**不是真实平台推荐算法**。
4. 排序后截断为 `feed_size` 条，写入 `FeedView.items`；**只有 `items` 内内容会产生曝光**，候选池中被淘汰的内容不会记为已曝光。
5. `extra_content_ids` + `intervention_enabled` 构成治理干预对 Feed 影响的独立开关；干预候选带 `intervention_id` 与 `source_type=INTERVENTION`（可覆盖为其他 `SourceType`）。
6. `verify_feed_exposure_alignment()` 检查：无遗漏、无多余、无重复曝光，`rank_in_feed`、`source_type`、`ranking_policy_version`、`intervention_id` 与 Feed 一致；返回 `is_consistent`。

---

## 6. 边界与红线

| 不要做 | 原因 |
|---|---|
| 把 follow / reply / exposure 事件直接写成持久关注边 | 三类关系必须分开记录；本模块只产出 `NetworkEvent`，由 M04 `apply_network_events()` 决定是否改图 |
| 绕过 `PlatformActionExecutor` 直接 `state.add_content()` | 会跳过白名单、目标存在性、重复动作、每轮上限校验，破坏事件溯源 |
| 把 `REJECTED` 事件当成互动 / 曝光喂给 M07 | 只有 `EXECUTED` 事件才代表真实发生的平台状态变化 |
| 用 `created_at` 做时间排序，或用时间戳/UUID 生成 ID | 破坏可复现性；用 `sequence` 与 `stable_id` |
| 把 `was_opened` 默认设为 `True` 或据此推断「阅读理解」 | 本模块只模拟内容送达 |
| 把治理动作写进普通 Agent 的 `action_space` | M02 `FORBIDDEN_ACTION_TOKENS` 会拒绝；治理动作属于 M10 |
| 把意见、连边、曝光、治理动作写回 Persona | 实施文档 §0.2 红线；Persona 只读 |
| 让 M07 引用候选池而非实际曝光 ID | 未曝光内容不得影响意见更新（集成测试 IT-05 / IT-07） |
| 在建 Feed 时把观看者自己的帖子作为候选 | 会虚增自我曝光 |
| 修改 M00 契约字段名以贴合 §8.6 的 `viewer_agent_id` 命名 | 会破坏 Sprint 1 契约测试；差异在 §4.3 明确记录即可 |

---

## 7. 上下游衔接点

| 衔接 | 数据 | 交接说明 |
|---|---|---|
| M02 → M05 | `NormalizedAgentAction.to_platform_action()` → `PlatformAction` | `action_type is None`（do_nothing）时不要转换；`persona_hash` 校验仍在 M02 |
| M04 → M05 | `NetworkSnapshot.edges` | 作为 `follow_edges` 注入执行器，用于重复关注判定 |
| M05 → M04 | `PlatformEvent.follow_event` | M11 需调用 `apply_network_events(edges, events)` 才会真正更新关注图 |
| M03/M04 → M06 | `S0Bundle.state`、`NetworkSnapshot.edges` | `SocialState.content_ids` 当前为空（M03 未填充），见 §9 |
| M05 → M06 | `PlatformState.contents` | 作为 `build_feed(contents=...)` 输入；`like_counts()` 可传给 `like_counts` 供 engagement 排序 |
| M06 → M02 | `FeedView.items` | 放进 `adapter.act(agent_id, context)` 的 `context["feed"]`，Agent 只能看到本轮实际送达内容 |
| M05/M06 → M07 | `EXECUTED` 的 `PlatformEvent` + `ExposureRecord` | 意见更新必须引用有效的曝光/互动 ID |
| M10 → M06 | `InterventionPlan` → `extra_content_ids` / `intervention_enabled` / `intervention_id` | 干预影响的开、关、作用点由 M10/M11 决定，本模块只提供机制 |
| M05/M06 → M12 | `PlatformState.save_json()`、`PlatformEventStore.save_json()`、`ExposureLog.save_json()` | 三类产物分别落盘；`FeedView` 无专用日志类，需要时由 M12 定义 schema |
| M11 调度顺序 | 见实施文档 §17 | `S_t` → Feed/曝光 → Agent 动作 → M05 执行 → M07 更新意见 → M08/M09/M10 |

建议每轮固定顺序：`build_round_feeds()` → `collect_exposures()` → `adapter.act()` → `executor.execute_batch()` → `verify_feed_exposure_alignment()` → 保存三类日志。

---

## 8. 验收与实测

| Sprint 3 任务 | 对应用例 |
|---|---|
| M05 内容数据结构 | `test_content_objects_link_parents_and_originals` |
| M05 基础社媒动作执行器 | `test_executor_creates_contents_and_keeps_action_separate_from_event`、`test_executor_rejects_invalid_targets_whitelist_and_round_limit`、`test_follow_events_do_not_mutate_existing_follow_graph` |
| M05 平台事件日志 | `test_platform_state_and_event_log_roundtrip` |
| M06 关注流候选生成 | `test_following_candidates_and_intervention_toggle` |
| M06 时间排序 | `test_feed_ranking_is_chronological_and_reproducible` |
| M06 曝光记录 | `test_exposures_match_feed_items_one_to_one` |
| 曝光与 Feed 内容逐条对应 | `verify_feed_exposure_alignment()` 断言 + 缺失/重复曝光的不一致检测 |
| 完成标志联调 | `test_mock_agent_sees_feed_and_platform_executes_its_action` |

| 项 | 结果 |
|---|---|
| Sprint 3 新增测试 | 9 项，全部通过 |
| 全量测试 | `pytest -o addopts="" -q` → **104 passed in 4.05s**（Sprint 1/2 既有 95 项 + Sprint 3 的 9 项） |
| 确定性 | 同一 `seed` 下 Feed 构建结果对象相等；ID 由哈希生成，无时间戳 |
| 持久化 | `PlatformState` / `PlatformEventStore` / `ExposureLog` 保存-加载后与内存对象相等（含内容子类型） |
| 对齐校验 | 正常场景 `is_consistent=True`；删除一条或重复一条曝光即检出 |
| 诊断 | 新增/修改文件无 lint error / warning |

复现命令：

```bash
cd opinion_governance
pytest -o addopts="" -q
pytest -o addopts="" -q tests/unit/test_sprint3_platform_feed.py -vv
```

---

## 9. 已知限制

1. **`do_nothing` 未进入 M00 枚举**：M02 用 `action_type=None` 表示；M05 执行器不接收它。若后续统一动作空间，需要先改 M00 契约并补契约测试。
2. **`mute` 明确不支持**：M00 枚举存在，但执行器按 `UNSUPPORTED_ACTIONS` 拒绝。
3. **默认白名单不含 `quote_post` / `unfollow`**：功能已实现，但需把它们加入 `configs/platforms/platform_config.yaml` 的 `allowed_action_types` 才会放行。
4. **没有 `show_at` / 已读 / 去重策略**：`shown_at`、`was_opened` 默认 `None`，`was_interacted` 固定 `False`；跨轮重复曝光、已读过滤、内容可见性/删除/审核均未实现。
5. **候选内容范围简化**：关注对象的主帖、评论、转发、引用都会被当作候选，未做父子内容去重，也未实现推荐流、热搜、搜索等来源。
6. **排序策略仅两种**：`chronological`、`engagement`（仅按点赞数）；治理干预目前只能注入额外候选并开关，不能直接调整排序权重或 Top-K 规则。
7. **候选池抽样是均匀随机抽样**（固定种子可复现），不是真实推荐模型；`candidate_pool_size < 候选数` 时部分关注内容可能不进入 Feed。
8. **`SocialState.content_ids` 仍为空**：M03 的 `build_initial_social_state()` 未填充该字段；M11/M12 需要从 `PlatformState.contents` 回填内容 ID 引用。
9. **字段命名差异**：见 §4.3，实现使用 `viewer_id` / `author_id` 而非 §8.6 的 `viewer_agent_id` / `author_agent_id`。
10. **状态全量驻留内存**：`PlatformState` 无分页、无数据库、无并发控制；大规模实验需由 M12 分轮落盘并释放。
11. **`FeedView` 未提供专用日志类**：仍可用 Pydantic `model_dump_json()` 自行落盘，但本模块只有 `ExposureLog` 带 `save_json()`；若 M12 需要复盘 Feed 排序结果，建议新增 `FeedLog` 或扩展存储 schema。
12. **评论只校验父内容存在**：不校验父内容作者、不限制回复层级；点赞不拒绝点赞自己的内容。
13. **未接入真实 LLM / 上游 Runtime 的社交动作**：联调使用 `MockAgentAdapter` 的固定脚本；上游动作归一化逻辑已在 M02 提供，但未在本 Sprint 做端到端实测。

---

## 10. 需要下游（M07–M13）提供 / 后续待办

| 项 | 用途 |
|---|---|
| 意见更新引用的曝光 / 互动 ID 规范 | M07 需明确是 `ExposureRecord.exposure_id` 还是 `PlatformEvent.event_id`，或两者都要 |
| `InterventionPlan` → `extra_content_ids` 的映射与生效轮次 | M10/M11 决定干预作用点；本模块只提供 `intervention_enabled` 开关 |
| 每轮状态存储 schema | M12 需定义平台状态、事件日志、曝光日志、Feed 视图的落盘命名与索引 |
| 跨轮状态恢复约定 | M11 需保证同一 `run_id` / `arm_id` 复用或恢复同一 `state` + `event_store` |
| `SocialState.content_ids` 回填逻辑 | 让 S_t 能引用本轮平台内容 |
| Sprint 4 | M07 数学意见引擎、M08 指标注册表（见实施文档 §19） |

---

## 11. 变更清单与提交纪律

本次涉及的精确路径：

```text
设计/ODIN_分模块开发实施文档_v1.0.md          # §19 Sprint 3 勾选
设计/交接/Sprint3_平台与Feed_交接文档.md       # 本文件（新增）
opinion_governance/README.md                   # 进度清单同步
opinion_governance/src/odin_social/platform/  # 新增 8 个 .py
opinion_governance/src/odin_social/feed/      # 新增 6 个 .py
opinion_governance/tests/unit/test_sprint3_platform_feed.py  # 新增
```

工作区存在大量未跟踪的内部研究材料，提交时**只用精确路径**，不要 `git add -A` / `git add .`；不要提交 `__pycache__`、`.pytest_cache`、`data/output/` 下的运行产物。上游 `设计/agent_population/` 与 `configs/` 下任何 YAML 均不在本次提交范围。

接口如需调整（尤其是 M00 契约字段名、`ActionType` 枚举、曝光记录字段），请先提 issue 协商并同步更新 `tests/unit/test_contracts.py` 的合法/非法样例，不要只在 M05/M06 内单方面改动。
