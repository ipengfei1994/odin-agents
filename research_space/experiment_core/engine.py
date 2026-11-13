"""逐轮实验引擎：把设计稿 §9.1 的 15 步轮次协议落成可审计事件流。

分层原则：
* 意见更新只调用 odin-expand 的公开算子 ``evolve`` / ``apply_interactions``；
* 预警只读 ≤t 的信息；治理动作在 t 轮末生成、最早 t+1 轮 Feed 生效；
* 治理只改变曝光机会（G^E），**不直接改写 Agent 意见 X**（v0.2 §5.2）；
* 风险事件标签、极化画像在轨迹完整后事后回填，只用于评估；
* 不支持的能力（LLM 后端、记忆/反思、回复级联、定向情感）显式标注，不伪造。
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from odin_expand.adapters.bundle import InitialState
from odin_expand.agents import build_policy
from odin_expand.dynamics.config import ExpandConfig
from odin_expand.dynamics.multidimensional_bc import evolve, step_series
from odin_expand.feed import ExposureDecision, update_engagement
from odin_expand.random_compat import component_streams
from odin_expand.vector_utils import normalized_distance
from odin_expand.warning import ThresholdPredictor, compute_features
from odin_foundation.contracts import ActionEnvelope, envelope_id
from odin_foundation.provenance import AuditTrail, action_summary, record_action
from odin_foundation.utilities.hashing import content_hash

from . import measures
from .artifacts import RunArtifacts, opinion_long_rows
from .bootstrap import DETERMINISTIC_TIMESTAMP
from .protocol import RunPlan

CAPABILITY_NOTES = {
    "synchronous_update": "implemented",
    "lagged_popularity": "implemented",
    "fixed_exposure_budget": "implemented",
    "governance_changes_exposure_only": "implemented",
    "online_warning_only_past": "implemented",
    "opinion_operators": "odin_expand.evolve (BC/FJ/attraction/repulsion/coupling/noise)",
    "agent_memory_reflection": "not_implemented",
    "reply_graph_cascade": "not_implemented",
    "affective_state": "not_implemented",
    "llm_backend": "declared_but_blocked_without_client",
    "ttl": "declared_visibility_window",
}


@dataclass
class EngineInput:
    plan: RunPlan
    config: ExpandConfig
    state: InitialState
    content_meta: dict[str, dict[str, Any]]
    role_types: tuple[str, ...]
    warning_cfg: dict[str, Any]
    governance_cfg: dict[str, Any]
    thresholds: dict[str, Any]
    artifacts: RunArtifacts
    components: dict[str, str]
    data_versions: dict[str, str]
    baseline: dict[str, dict[str, float]] | None = None
    has_fact_base: bool = False
    collect_only: bool = False
    opinion_long_enabled: bool = True
    stream_signature: str | None = None
    initial_engagement: dict[int, int] | None = None


@dataclass
class RunResult:
    run_id: str
    plan: RunPlan
    out_dir: Path
    trajectory: list[list[list[float]]]
    macro_rows: list[dict[str, Any]]
    warning_rows: list[dict[str, Any]]
    action_rows: list[dict[str, Any]]
    polarization_rows: list[dict[str, Any]]
    risk_labels: list[dict[str, Any]]
    signals: dict[str, list[float]]
    quality: dict[str, Any]
    cost: dict[str, Any]
    params: dict[str, Any]
    snapshots: dict[str, int]
    status: str = "completed"
    blocking_reasons: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Feed 排序（v0.2 §6.2 / v0.3 §25.2）
# ---------------------------------------------------------------------------
class ExperimentFeedRanker:
    """实现 odin-expand 的 FeedRanker 结构化协议，并保留全部分项分数。"""

    def __init__(
        self,
        policy: str,
        *,
        content_ids: Sequence[str],
        content_meta: Mapping[str, Mapping[str, Any]],
        blocks: Sequence[int],
        author_index: Sequence[int],
        confidence: float,
        repulsion_threshold: float,
        weights: Mapping[str, float] | None = None,
        novelty_window: int = 5,
    ) -> None:
        self.policy = policy
        self.name = f"experiment-{policy}-v1"
        self.content_ids = tuple(content_ids)
        self.meta = content_meta
        self.blocks = tuple(blocks)
        self.author_index = tuple(author_index)
        self.confidence = float(confidence)
        self.repulsion_threshold = float(repulsion_threshold)
        self.weights = dict(weights or {})
        self.novelty_window = int(novelty_window)
        self.components: dict[tuple[int, int], dict[str, float]] = {}
        self.recent: dict[int, list[int]] = defaultdict(list)

    def _candidates(self, step: int) -> list[int]:
        out = []
        for index, content_id in enumerate(self.content_ids):
            meta = self.meta.get(content_id, {})
            published = int(meta.get("published_round", 0))
            ttl = int(meta.get("ttl", 10 ** 6))
            if published <= step < published + ttl:
                out.append(index)
        return sorted(out, key=lambda j: (
            int(self.meta.get(self.content_ids[j], {}).get("published_round", 0)),
            self.content_ids[j],
        ))

    def rank(
        self,
        opinions: Sequence[Sequence[float]],
        content_stances: Sequence[Sequence[float]],
        *,
        step: int,
        feed_size: int,
        engagement: dict[int, int],
        rng: Any,
    ) -> list[ExposureDecision]:
        self.components.clear()
        candidates = self._candidates(step)
        if not candidates:
            return []
        hotness = {j: math.log1p(float(engagement.get(j, 0))) for j in candidates}
        h_max = max(hotness.values()) or 1.0
        chrono = {j: position for position, j in enumerate(candidates)}
        w = {
            "w_h": 0.0, "w_r": 0.0, "w_f": 0.0,
            "w_q": 0.0, "w_b": 0.0, "w_n": 0.0,
            **self.weights,
        }
        decisions: list[ExposureDecision] = []
        for i, opinion in enumerate(opinions):
            scored: list[tuple[float, int, dict[str, float]]] = []
            for j in candidates:
                meta = self.meta.get(self.content_ids[j], {})
                rel = 1.0 / (1.0 + normalized_distance(opinion, content_stances[j]))
                pop = hotness[j] / h_max
                fresh = 1.0 / (1.0 + max(0, step - int(meta.get("published_round", 0))))
                quality = float(meta.get("quality", 0.5))
                peer = self.author_index[j]
                bridge = 0.0
                if 0 <= peer < len(self.blocks) and self.blocks[peer] != self.blocks[i]:
                    distance = normalized_distance(opinion, content_stances[j])
                    if self.confidence < distance <= self.repulsion_threshold:
                        bridge = 1.0
                novelty = 0.0 if j in self.recent[i] else 1.0
                parts = {
                    "Rel_ij": round(rel, 6),
                    "Pop_j_lagged": round(pop, 6),
                    "Recency_j": round(fresh, 6),
                    "Quality_j": round(quality, 6),
                    "BridgeValue_ij": bridge,
                    "Novelty_ij": novelty,
                }
                if self.policy == "F0_chronological":
                    score = -float(chrono[j])
                else:
                    score = (
                        w["w_h"] * pop + w["w_r"] * rel + w["w_f"] * fresh
                        + w["w_q"] * quality + w["w_b"] * bridge + w["w_n"] * novelty
                    )
                scored.append((round(score, 8), j, parts))
            scored.sort(key=lambda item: (-item[0], item[1]))
            for rank, (score, j, parts) in enumerate(scored[:feed_size]):
                decisions.append(ExposureDecision(i, j, rank, score))
                self.components[(i, j)] = parts
        return decisions

    def observe(self, decisions: Sequence[ExposureDecision]) -> None:
        for item in decisions:
            history = self.recent[item.agent_index]
            history.append(item.content_index)
            if len(history) > self.novelty_window:
                del history[:-self.novelty_window]


# ---------------------------------------------------------------------------
# 预警（v0.2 §4 / v0.3 §26）
# ---------------------------------------------------------------------------
DOMAIN_KEYS = ("A_opinion", "B_network", "C_exposure", "D_interaction", "E_trend")


class WarningEngine:
    """多域规则预警状态机；所有输入都由 ≤t 的事件与快照计算。"""

    def __init__(
        self,
        *,
        policy: str,
        config: ExpandConfig,
        warning_cfg: Mapping[str, Any],
        baseline: Mapping[str, Mapping[str, float]] | None,
    ) -> None:
        if policy not in ("W_off", "W0_single", "W1_multi_domain", "W2_trend"):
            raise ValueError(f"未知预警策略：{policy}")
        self.policy = policy
        self.config = config
        self.cfg = dict(warning_cfg)
        self.baseline = {key: dict(value) for key, value in (baseline or {}).items()}
        self.predictor = ThresholdPredictor(float(self.cfg.get("single_threshold", 0.55)))
        self.state = "NORMAL"
        self.persistence: dict[str, int] = {key: 0 for key in DOMAIN_KEYS}
        self.last_warning_onset = -10 ** 6
        self.threshold_version = "warning_rule_v1_uncalibrated"
        if baseline:
            self.threshold_version = "warning_rule_v1_calibrated_" + content_hash(
                {key: dict(sorted(value.items())) for key, value in baseline.items()}, length=8
            )

    def calibrated(self) -> bool:
        return bool(self.baseline)

    def zscores(self, domains: Mapping[str, float]) -> dict[str, float]:
        out: dict[str, float] = {}
        for key in DOMAIN_KEYS:
            value = float(domains.get(key, 0.0))
            ref = self.baseline.get(key, {})
            median = float(ref.get("median", 0.0))
            mad = float(ref.get("mad", 0.0))
            scale = 1.4826 * mad if mad > 1e-9 else float(ref.get("std", 1.0) or 1.0)
            out[key] = (value - median) / scale if scale > 1e-9 else 0.0
        return out

    def update(
        self,
        *,
        step: int,
        features: Any,
        domains: Mapping[str, float],
        run_id: str,
    ) -> dict[str, Any]:
        zscores = self.zscores(domains)
        z_threshold = float(self.cfg.get("z_threshold", 2.0))
        persistence_m = int(self.cfg.get("persistence_m", 2))
        cooldown_c = int(self.cfg.get("cooldown_c", 8))
        horizon = int(self.cfg.get("horizon", 10))
        anomalous = {
            key: zscores[key] >= z_threshold for key in DOMAIN_KEYS
        }
        for key in DOMAIN_KEYS:
            self.persistence[key] = self.persistence[key] + 1 if anomalous[key] else 0
        persistent = {
            key: self.persistence[key] >= persistence_m for key in DOMAIN_KEYS
        }
        n_persistent = sum(persistent.values())
        event_detected = bool(features.joint_extreme > self.config.tau_event)

        previous = self.state
        if self.policy == "W_off":
            state = "NORMAL"
            signal = self.predictor.predict(features)
            score = signal.score
            reason = "monitoring_only_no_alarm_emitted"
        elif self.policy == "W0_single":
            signal = self.predictor.predict(features)
            score = signal.score
            state = "CRITICAL" if event_detected else (
                "WARNING" if signal.alert else "NORMAL"
            )
            reason = "single_threshold" if signal.alert else "below_threshold"
        else:
            score = min(1.0, sum(max(0.0, z) for z in zscores.values()) / (3.0 * len(DOMAIN_KEYS)))
            reason = "multi_domain_rule"
            trend_required = self.policy == "W2_trend" and (
                persistent["E_trend"] or domains.get("E_trend", 0.0) > 0
            )
            if event_detected:
                state = "CRITICAL"
            elif n_persistent >= 2 and (self.policy != "W2_trend" or trend_required):
                state = "WARNING"
            elif n_persistent >= 1:
                state = "WATCH"
            elif previous in ("WARNING", "CRITICAL"):
                state = "RECOVERY"
            else:
                state = "NORMAL"
        if state == "RECOVERY" and self.persistence and sum(self.persistence.values()) == 0 \
                and step - self.last_warning_onset > cooldown_c:
            state = "NORMAL"

        in_cooldown = step - self.last_warning_onset <= cooldown_c
        onset = state == "WARNING" and previous != "WARNING" and not in_cooldown
        if state == "WARNING" and in_cooldown:
            state = "WATCH"
            onset = False
        if onset:
            self.last_warning_onset = step
        return {
            "warning_id": envelope_id("warn", run_id=run_id, step=step, state=state),
            "run_id": run_id,
            "round": step,
            "risk_type": self.cfg.get("target_type", "EV_BIMODAL"),
            "state": state,
            "state_transition": f"{previous}->{state}",
            "score": round(float(score), 6),
            "signals": {key: round(value, 6) for key, value in domains.items()},
            "zscores": {key: round(value, 6) for key, value in zscores.items()},
            "anomalous_domains": [key for key, flag in anomalous.items() if flag],
            "persistence": dict(self.persistence),
            "threshold_version": self.threshold_version,
            "calibration_status": "calibrated" if self.baseline else "uncalibrated_explicit_config",
            "horizon": horizon,
            "persistence_m": persistence_m,
            "cooldown_c": cooldown_c,
            "is_onset_of_warning": bool(onset),
            "early": bool(onset),
            "detected_event": event_detected,
            "reason": reason,
            "data_leakage_check": "features_and_signals_use_round_le_t_only",
            "monitoring_only": self.policy == "W_off",
        }


# ---------------------------------------------------------------------------
# 治理（v0.2 §5 / v0.3 §26.4）
# ---------------------------------------------------------------------------
class GovernanceScheduler:
    """警告之后、下一轮 Feed 之前调度动作；只注入曝光，不改意见。"""

    def __init__(
        self,
        *,
        policy: str,
        state: InitialState,
        content_ids: Sequence[str],
        content_meta: Mapping[str, Mapping[str, Any]],
        author_index: Sequence[int],
        rng: Any,
        governance_cfg: Mapping[str, Any],
    ) -> None:
        self.policy = policy
        self.state = state
        self.content_ids = tuple(content_ids)
        self.meta = content_meta
        self.author_index = tuple(author_index)
        self.rng = rng
        self.cfg = dict(governance_cfg)
        self.last_action_step = -10 ** 6
        self.budget_used = 0.0
        self.n_actions = 0

    @property
    def active(self) -> bool:
        return self.policy not in ("G0_none", "G1_warning_only")

    def _eligible_pairs(self, opinions: Sequence[Sequence[float]]) -> list[tuple[int, int]]:
        pairs: list[tuple[int, int]] = []
        for i in range(len(opinions)):
            for j in range(i + 1, len(opinions)):
                if self.state.blocks[i] == self.state.blocks[j]:
                    continue
                distance = normalized_distance(opinions[i], opinions[j])
                if self.cfg.get("min_distance", 0.0) < distance <= float(
                    self.cfg.get("max_distance", 1.0)
                ):
                    pairs.append((i, j))
        return pairs

    def propose(
        self,
        *,
        step: int,
        opinions: Sequence[Sequence[float]],
        warning: Mapping[str, Any],
        run_id: str,
    ) -> list[ActionEnvelope]:
        if not self.active:
            return []
        if warning["state"] not in ("WARNING", "CRITICAL"):
            return []
        if step < int(self.cfg.get("start_round", 0)):
            return []
        if step - self.last_action_step < int(self.cfg.get("interval_rounds", 3)):
            return []
        total_budget = float(self.cfg.get("total_budget", 60.0))
        if self.budget_used >= total_budget:
            return []
        max_actions = int(self.cfg.get("max_actions_per_step", 3))
        pairs = self._eligible_pairs(opinions)
        actions: list[ActionEnvelope] = []
        if self.policy == "G5_fact_check":
            for i in range(min(max_actions, len(opinions))):
                j = self._content_for_cross_group(i, opinions, require_cross_issue=False)
                actions.append(ActionEnvelope(
                    action_id=envelope_id("act", run_id=run_id, step=step, kind="information",
                                          target=i, seq=i),
                    run_id=run_id, step=step, actor="fact_check_v1", kind="information",
                    target_id=self.state.agent_ids[i], issued_at=DETERMINISTIC_TIMESTAMP,
                    payload={"target_index": i, "content_index": j,
                             "fact_check_status": "recorded_only"},
                    budget_cost=1.0,
                ))
        elif pairs:
            selected: list[tuple[int, int]] = []
            if self.policy == "G4_random_control":
                for _ in range(min(max_actions, len(pairs))):
                    selected.append(pairs[self.rng.randrange(len(pairs))])
            else:
                selected = pairs[:max_actions]
            for seq, (i, j) in enumerate(selected):
                require_cross_issue = self.policy == "G3_cross_issue_bridge"
                content_index = self._content_for_cross_group(
                    i, opinions, require_cross_issue=require_cross_issue
                )
                if content_index is None:
                    continue
                actions.append(ActionEnvelope(
                    action_id=envelope_id("act", run_id=run_id, step=step,
                                          kind="bridge_exposure", target=i, peer=j, seq=seq),
                    run_id=run_id, step=step, actor=self.policy, kind="bridge_exposure",
                    target_id=self.state.agent_ids[i], issued_at=DETERMINISTIC_TIMESTAMP,
                    payload={
                        "target_index": i,
                        "peer_index": j,
                        "content_index": content_index,
                        "target_selection": (
                            "random_nodes" if self.policy == "G4_random_control"
                            else "bridge_nodes_by_opinion_distance"
                        ),
                        "communication_style": (
                            "cross_issue_common_ground" if require_cross_issue
                            else "cross_group_exposure"
                        ),
                        "direct_opinion_change": False,
                    },
                    budget_cost=1.0,
                ))
        if actions:
            self.last_action_step = step
            self.budget_used += sum(float(item.budget_cost) for item in actions)
            self.n_actions += len(actions)
        return actions

    def _content_for_cross_group(
        self,
        target_index: int,
        opinions: Sequence[Sequence[float]],
        *,
        require_cross_issue: bool,
    ) -> int | None:
        candidates: list[tuple[float, int]] = []
        for j, content_id in enumerate(self.content_ids):
            author = self.author_index[j]
            if not (0 <= author < len(self.state.blocks)):
                continue
            if self.state.blocks[author] == self.state.blocks[target_index]:
                continue
            if require_cross_issue:
                target_dim = max(range(len(opinions[target_index])),
                                 key=lambda d: abs(opinions[target_index][d] - 0.5))
                if self.meta.get(content_id, {}).get("target_dimension_index") == target_dim:
                    continue
            distance = normalized_distance(opinions[target_index], self.content_stance(j))
            candidates.append((distance, j))
        if not candidates:
            return None
        return min(candidates, key=lambda item: (item[0], item[1]))[1]

    def content_stance(self, index: int) -> Sequence[float]:
        return self.state.content_stances[index]


# ---------------------------------------------------------------------------
# 主循环
# ---------------------------------------------------------------------------
def run_experiment(inp: EngineInput) -> RunResult:
    plan, cfg, state, art = inp.plan, inp.config, inp.state, inp.artifacts
    run_id = plan.run_id
    blocks = tuple(int(value) for value in state.blocks)
    agent_ids = tuple(state.agent_ids)
    content_ids = tuple(state.content_ids)
    dim_ids = tuple(state.space.dim_ids)
    n_agents, n_dims = state.n_agents, len(dim_ids)
    bounds = tuple(state.space.bounds)
    author_index = tuple(
        next((i for i, aid in enumerate(agent_ids)
              if aid == inp.content_meta.get(cid, {}).get("author_id")), -1)
        for cid in content_ids
    )
    content_meta = {cid: inp.content_meta.get(cid, {}) for cid in content_ids}
    edges = _edge_pairs(state.adjacency)

    weights = {
        "F0_chronological": {},
        "F1_popularity": {"w_h": 1.0, "w_f": 0.3},
        "F2_personalized": {"w_h": 0.6, "w_r": 1.0, "w_f": 0.3, "w_q": 0.2, "w_n": 0.1},
        "F3_diversity": {"w_h": 0.5, "w_r": 0.9, "w_f": 0.3, "w_q": 0.2,
                         "w_n": 0.1, "w_b": 0.8},
    }[plan.condition.feed_policy]
    ranker = ExperimentFeedRanker(
        plan.condition.feed_policy,
        content_ids=content_ids, content_meta=content_meta, blocks=blocks,
        author_index=author_index, confidence=cfg.confidence,
        repulsion_threshold=cfg.repulsion_threshold, weights=weights,
        novelty_window=int(inp.warning_cfg.get("novelty_window", 5)),
    )
    # 配对实验要求同一 seed 的不同条件共享随机流：签名只由主种子与场景决定，
    # 不含条件处理因素，避免对照与干预组从随机性上就分叉。
    signature = inp.stream_signature or cfg.random_signature()
    streams = component_streams(
        cfg.seed, signature, ["noise", "feed", "agents", "governance"],
    )
    policy = build_policy(cfg)
    warning = WarningEngine(
        policy=plan.condition.warning_policy, config=cfg,
        warning_cfg=inp.warning_cfg, baseline=inp.baseline,
    )
    governance = GovernanceScheduler(
        policy=plan.condition.governance_policy, state=state,
        content_ids=content_ids, content_meta=content_meta,
        author_index=author_index, rng=streams["governance"],
        governance_cfg=inp.governance_cfg,
    )
    trail = AuditTrail(run_id)
    trail.append("run_start", actor="odin_experiment_core", step=0, payload={
        "run_id": run_id, "config_hash": cfg.config_hash(),
        "condition": plan.condition.to_dict(),
    })

    opinions = [list(row) for row in state.opinions]
    trajectory: list[list[list[float]]] = [[list(row) for row in opinions]]
    history: list[list[list[float]]] = []
    macro_rows: list[dict[str, Any]] = []
    warning_rows: list[dict[str, Any]] = []
    action_rows: list[dict[str, Any]] = []
    signals: dict[str, list[float]] = {key: [] for key in DOMAIN_KEYS}
    snapshots: dict[str, int] = {"S0_initial": 0}
    engagement: dict[int, int] = dict(inp.initial_engagement or {})
    pending: list[ActionEnvelope] = []
    n_exposures = n_interactions = n_injected = 0
    exposure_counts: dict[int, dict[int, int]] = defaultdict(dict)
    interaction_counts: dict[int, dict[int, int]] = defaultdict(dict)
    update_sources: dict[int, dict[int, str]] = defaultdict(dict)
    exposure_cross_group = 0
    exposure_same_stance = 0
    interaction_cross_group = 0
    fact_scored = 0
    fact_true = 0
    minority_scored = 0
    minority_visible = 0
    interaction_effects_applied = 0
    warning_round: int | None = None
    action_round: int | None = None
    event_counts: Counter[str] = Counter()
    invalid_actions = 0

    for step in range(cfg.n_steps):
        snapshot = [list(row) for row in opinions]
        history.append(snapshot)
        features = compute_features(history, cfg)
        net = measures.network_metrics(edges, blocks, n_agents)
        domains = {
            "A_opinion": float(features.joint_extreme),
            "B_network": 1.0 - (net["cross_community_edge_ratio"] or 0.0),
            "C_exposure": (
                exposure_same_stance / n_exposures if n_exposures else 0.0
            ),
            "D_interaction": (
                1.0 - interaction_cross_group / n_interactions if n_interactions else 0.0
            ),
            "E_trend": float(features.trend),
        }
        for key, value in domains.items():
            signals[key].append(float(value))
        warning_row = warning.update(
            step=step, features=features, domains=domains, run_id=run_id
        )
        warning_rows.append(warning_row)
        art.write("warning_records", warning_row)
        if warning_row["state"] == "WARNING" and warning_round is None:
            warning_round = step
            snapshots.setdefault("S_warn", step)
            snapshots.setdefault("S_pre_warning", max(0, step - 1))
        if warning_row["state"] == "CRITICAL":
            event_counts["critical_detected"] += 1

        decisions_raw = ranker.rank(
            snapshot, state.content_stances, step=step,
            feed_size=cfg.feed_size, engagement=engagement, rng=streams["feed"],
        )
        injected: list[tuple[int, int, ActionEnvelope]] = []
        for action in pending:
            if action.kind == "information":
                action_rows.append(_action_row(action, plan, "recorded_only", step))
                art.write("governance_actions", action_rows[-1])
                continue
            target = int(action.payload.get("target_index", -1))
            content = int(action.payload.get("content_index", -1))
            if not (0 <= target < n_agents and 0 <= content < len(content_ids)):
                invalid_actions += 1
                action_rows.append(_action_row(action, plan, "rejected", step))
                art.write("governance_actions", action_rows[-1])
                continue
            injected.append((target, content, action))
            n_injected += 1
            if action_round is None:
                action_round = step
                snapshots.setdefault("S_pre_action", max(0, step - 1))
                snapshots.setdefault("S_post_action", step)
        pending = []

        exposure_items: list[tuple[ExposureDecision, bool, ActionEnvelope | None]] = [
            (item, False, None) for item in decisions_raw
        ]
        for target, content, action in injected:
            exposure_items.append((
                ExposureDecision(target, content, cfg.feed_size + len(injected), 0.0),
                True, action,
            ))
        decisions = policy.decide([item[0] for item in exposure_items], streams["agents"])

        for (item, is_injected, linked_action), decision in zip(exposure_items, decisions):
            i, j = item.agent_index, item.content_index
            meta = content_meta.get(content_ids[j], {})
            parts = ranker.components.get((i, j), {}) if not is_injected else {}
            visible = float(meta.get("visible_seconds", 1.0)) / (1.0 + 0.1 * item.rank)
            clicked = decision.action.value not in ("silence", "ignore")
            interacted = decision.weight > 0
            row = {
                "exposure_id": envelope_id("exp", run_id=run_id, step=step,
                                           viewer=i, post=j, rank=item.rank,
                                           injected=is_injected),
                "run_id": run_id,
                "round": step,
                "viewer_id": agent_ids[i],
                "post_id": content_ids[j],
                "author_id": meta.get("author_id"),
                "issue_id": meta.get("issue_id"),
                "rank_position": item.rank,
                "feed_policy": plan.condition.feed_policy,
                "score": item.score,
                "score_components": parts,
                "score_parts_logged": bool(parts) or is_injected,
                "visible_duration": round(visible, 6),
                "in_viewport": item.rank < int(inp.governance_cfg.get("viewport_size", 5)),
                "dwell_time": round(visible * (0.5 if clicked else 0.1), 6),
                "scroll_depth": round(min(1.0, 0.2 + 0.1 * item.rank), 6),
                "clicked": clicked,
                "interacted": interacted,
                "governance_injected": is_injected,
                "action_id": linked_action.action_id if linked_action else None,
                "source_condition": plan.condition.condition_id,
                "data_origin": "simulated_exposure",
            }
            art.write("exposure_events", row)
            art.write("agent_decisions", {
                "decision_id": envelope_id("dec", run_id=run_id, step=step,
                                           viewer=i, post=j),
                "run_id": run_id, "round": step, "agent_id": agent_ids[i],
                "observation_ids": [row["exposure_id"]],
                "structured_action": decision.action.value,
                "weight": decision.weight,
                "model_version": "rule-v1/no_llm_call",
                "prompt_hash": None,
                "decision_reason_code": "rule_probability_draw",
                "refusal_or_error": None,
            })
            if interacted:
                art.write("interaction_events", {
                    "interaction_id": envelope_id("int", run_id=run_id, step=step,
                                                  viewer=i, post=j),
                    "run_id": run_id, "round": step, "agent_id": agent_ids[i],
                    "post_id": content_ids[j], "author_id": meta.get("author_id"),
                    "target_agent_id": meta.get("author_id"), "action": decision.action.value,
                    "weight": decision.weight,
                    "is_simulated": True,
                    "source_condition": plan.condition.condition_id,
                })
            n_exposures += 1
            exposure_counts[step][i] = exposure_counts[step].get(i, 0) + 1
            if interacted:
                n_interactions += 1
                interaction_counts[step][i] = interaction_counts[step].get(i, 0) + 1
                if meta.get("author_id"):
                    author = author_index[j] if j < len(author_index) else -1
                    if 0 <= author < n_agents and blocks[author] != blocks[i]:
                        interaction_cross_group += 1
            distance = normalized_distance(snapshot[i], state.content_stances[j])
            if distance <= cfg.confidence:
                exposure_same_stance += 1
            if 0 <= j < len(author_index) and 0 <= author_index[j] < n_agents \
                    and blocks[author_index[j]] != blocks[i]:
                exposure_cross_group += 1
            if inp.has_fact_base and meta.get("fact_status") in ("verified_true", "verified_false"):
                fact_scored += 1
                fact_true += 1 if meta["fact_status"] == "verified_true" else 0
            if meta.get("minority_visible") is not None:
                minority_scored += 1
                minority_visible += int(bool(meta["minority_visible"]))
            if is_injected and linked_action is not None:
                status = "executed" if clicked else "ignored"
                row = _action_row(linked_action, plan, status, step)
                action_rows.append(row)
                art.write("governance_actions", row)

        ranker.observe(decisions_raw)
        # 9–10 意见更新：同步读取本轮统一快照，统一提交到 t+1。
        working = [list(row) for row in snapshot]
        interaction_effects_applied += _apply_interactions(
            working, decisions, state.content_stances, bounds
        )
        next_opinions = evolve(
            working, adjacency=state.adjacency, initial=state.initial_opinions,
            stubbornness=state.stubbornness, config=cfg, rng=streams["noise"],
            actions=(), bounds=bounds,
        )
        for i in range(n_agents):
            before, after = snapshot[i], next_opinions[i]
            if any(abs(a - b) > 1e-9 for a, b in zip(before, after)):
                art.write("state_update_events", {
                    "run_id": run_id, "round": step, "agent_id": agent_ids[i],
                    "dimension_ids": list(dim_ids),
                    "before": before, "after": after,
                    "update_operator": "BC+FJ+attraction/repulsion+coupling+interaction",
                    "evidence_source": "exposure_events+interaction_events",
                    "influence_strength": round(
                        sum(abs(a - b) for a, b in zip(before, after)) / n_dims, 8
                    ),
                })
                update_sources[step][i] = "content_interaction+bounded_confidence"
        opinions = next_opinions
        trajectory.append([list(row) for row in opinions])

        engagement = update_engagement(engagement, decisions)
        macro = step_series(
            snapshot, (True,) * n_agents, cfg,
            alert=warning_row["state"] in ("WARNING", "CRITICAL"),
            risk_score=float(warning_row["score"]),
        )
        macro_row = {
            "run_id": run_id, "round": step,
            "condition_id": plan.condition.condition_id,
            "scenario_id": plan.condition.scenario_id,
            "seed": plan.seed,
            **{key: round(float(value), 8) for key, value in macro.items()},
            "n_exposures": n_exposures,
            "n_interactions": n_interactions,
            "n_injected_exposures": n_injected,
            "cross_group_exposure_ratio": (
                round(exposure_cross_group / n_exposures, 8) if n_exposures else None
            ),
            "warning_state": warning_row["state"],
            "mean_opinion_design_range": round(2.0 * macro["mean_opinion"] - 1.0, 8),
        }
        macro_rows.append(macro_row)
        art.write("macro_timeseries", macro_row)

        # 14 治理动作：只调度，不在本轮生效。
        if warning_row["state"] in ("WARNING", "CRITICAL"):
            pending = governance.propose(
                step=step, opinions=snapshot, warning=warning_row, run_id=run_id
            )
            for action in pending:
                record_action(
                    trail, step=step, actor=action.actor, action=action.kind,
                    target=action.target_id, cost=action.budget_cost,
                    extra={"action_id": action.action_id},
                )
        else:
            art.write("governance_actions", {
                "run_id": run_id, "round": step,
                "condition_id": plan.condition.condition_id,
                "governance_policy": plan.condition.governance_policy,
                "action": None, "eligible": False,
                "reason": f"warning_state={warning_row['state']}",
                "execution_status": "not_triggered", "budget_cost": 0.0,
            })

    # ---- 事后评估（不得回流到在线预警）----
    polarization_rows = measures.polarization_rows(
        trajectory, dim_ids=dim_ids, blocks=blocks, edges=edges,
        thresholds=inp.thresholds,
    )
    for row in polarization_rows:
        row["run_id"] = run_id
        row["condition_id"] = plan.condition.condition_id
        art.write("polarization_state", row)
    risk_labels = measures.risk_event_labels(
        polarization_rows, dim_ids=dim_ids,
        horizon_windows=int(inp.thresholds.get("risk_persistence_windows", 3)),
    )
    for row in risk_labels:
        row["run_id"] = run_id
        art.write("risk_event_labels", row)

    # 关键快照：无预警组在固定时点保存 placebo，不伪造预警记录。
    short_window = int(inp.governance_cfg.get("post_short_window", 5))
    long_window = int(inp.governance_cfg.get("post_long_window", 20))
    anchor = warning_round if warning_round is not None else int(
        inp.governance_cfg.get("placebo_round", cfg.n_steps // 2)
    )
    snapshots.setdefault("S_pre_event", 0)
    snapshots.setdefault("S_post_short", min(cfg.n_steps, anchor + short_window))
    snapshots.setdefault("S_post_long", min(cfg.n_steps, anchor + long_window))
    snapshots.setdefault("S_final", cfg.n_steps)
    if warning_round is None:
        snapshots.setdefault("S_warn", anchor)
        snapshots.setdefault("S_pre_action", anchor)
        snapshots.setdefault("S_post_action", anchor)
    for name, round_index in snapshots.items():
        round_index = min(round_index, len(trajectory) - 1)
        art.write_snapshot(name, {
            "snapshot_type": name,
            "run_id": run_id,
            "round": round_index,
            "warning_occurred": warning_round is not None,
            "placebo": warning_round is None and name in ("S_warn", "S_pre_action", "S_post_action"),
            "agent_ids": list(agent_ids),
            "dimension_ids": list(dim_ids),
            "opinions": trajectory[round_index],
            "macro": macro_rows[min(round_index, len(macro_rows) - 1)],
        })
        snapshots[name] = round_index

    if inp.opinion_long_enabled:
        art.write_many("opinion_long", opinion_long_rows(
            trajectory, run_id=run_id, condition_id=plan.condition.condition_id,
            scenario_id=plan.condition.scenario_id, seed=plan.seed,
            agent_ids=agent_ids, dim_ids=dim_ids, blocks=blocks,
            role_types=inp.role_types,
            exposures_per_agent_round=exposure_counts,
            interactions_per_agent_round=interaction_counts,
            update_sources=update_sources,
        ))

    warning_eval = measures.warning_evaluation(
        warning_rows, risk_labels,
        horizon=int(inp.warning_cfg.get("horizon", 10)), n_rounds=cfg.n_steps,
        target_type=str(inp.warning_cfg.get("target_type", "EV_BIMODAL")),
    )
    cost = measures.governance_cost(
        exposures=[], interactions=[], actions=action_rows,
        content_meta=content_meta, n_rounds=cfg.n_steps,
        has_fact_base=inp.has_fact_base,
    )
    # 参与度与可见度使用累计计数（事件流已流式落盘，这里避免二次内存驻留）。
    cost["participation"].update({
        "n_exposures": n_exposures,
        "n_interactions": n_interactions,
        "interaction_rate": round(n_interactions / n_exposures, 6) if n_exposures else None,
        "exposures_per_round": round(n_exposures / cfg.n_steps, 6),
        "n_governance_injected_exposures": n_injected,
    })
    cost["fact_accuracy"].update({
        "evaluable": inp.has_fact_base and fact_scored > 0,
        "value": round(fact_true / fact_scored, 6) if fact_scored else None,
        "n_scored_exposures": fact_scored,
        "note": "虚拟世界预声明事实库；不确定内容标 uncertain 不计入",
    })
    cost["minority_opinion_visibility"] = {
        "evaluable": minority_scored > 0,
        "value": round(minority_visible / minority_scored, 6) if minority_scored else None,
        "n_scored_exposures": minority_scored,
        "note": "少数群体标签在预警时点固定，不因治理后重聚类而改变",
    }
    cost["cross_group_exposure_ratio"] = (
        round(exposure_cross_group / n_exposures, 6) if n_exposures else None
    )
    cost["action_summary"] = action_summary(trail.events)

    quality = {
        "report_type": "odin_experiment.run_quality.v1",
        "run_id": run_id,
        "status": "completed",
        "missing": {
            "affective_state": "not_modeled",
            "reply_graph": "not_modeled",
            "llm_prompt_hash": "no_llm_call",
        },
        "duplicate_ids": 0,
        "schema_errors": 0,
        "invalid_actions": invalid_actions,
        "dropped_events": 0,
        "truncated": False,
        "exposure_budget_per_agent_round": cfg.feed_size,
        "n_exposures": n_exposures,
        "n_interactions": n_interactions,
        "n_governance_injected_exposures": n_injected,
        "n_interaction_effects_applied": interaction_effects_applied,
        "calibration_only": inp.collect_only,
        "warning_leakage_check": "features_use_history_up_to_current_round",
        "audit_verified": trail.verify(),
        "determinism": {
            "config_hash": cfg.config_hash(),
            "initial_state_hash": content_hash(
                {"opinions": state.initial_opinions, "agent_ids": agent_ids}, length=24
            ),
            "final_state_hash": content_hash({"opinions": trajectory[-1]}, length=24),
        },
        "capability_notes": CAPABILITY_NOTES,
    }
    params = {
        **cfg.to_dict(),
        "run_id": run_id,
        "condition": plan.condition.to_dict(),
        "warning_threshold_version": warning.threshold_version,
        "warning_calibrated": warning.calibrated(),
        "governance_direct_opinion_intervention": False,
        "online_warning_only_past": True,
        "sim_native_stepwise": False,
        "n_agents": n_agents,
        "n_dims": n_dims,
        "n_steps": cfg.n_steps,
        "alert_step": warning_round if warning_round is not None else -1,
        "n_events_by_type": dict(event_counts),
    }
    trail.append("run_end", actor="odin_experiment_core", step=cfg.n_steps - 1, payload={
        "n_exposures": n_exposures, "n_interactions": n_interactions,
        "warning_round": warning_round,
    })
    art.write_json("logs/audit.json", trail.to_dict())
    art.write_json("metrics/warning_performance.json", warning_eval)
    art.write_json("metrics/governance_cost.json", cost)
    art.write_json("metrics/network.json", measures.network_metrics(edges, blocks, n_agents))
    art.write_json("checkpoint.json", {
        "run_id": run_id, "completed_rounds": cfg.n_steps, "truncated": False,
        "finish_reason": "reached_preset_rounds",
        "final_state_hash": quality["determinism"]["final_state_hash"],
        "audit_verified": quality["audit_verified"],
    })
    return RunResult(
        run_id=run_id, plan=plan, out_dir=art.out_dir, trajectory=trajectory,
        macro_rows=macro_rows, warning_rows=warning_rows, action_rows=action_rows,
        polarization_rows=polarization_rows, risk_labels=risk_labels,
        signals=signals, quality=quality, cost=cost, params=params,
        snapshots=snapshots,
    )


def _apply_interactions(working, decisions, stances, bounds) -> int:
    from odin_expand.agents import apply_interactions

    return apply_interactions(working, decisions, stances, bounds=bounds)


def _edge_pairs(adjacency: Sequence[Sequence[int]]) -> list[tuple[int, int, float]]:
    pairs: list[tuple[int, int, float]] = []
    for u, neighbors in enumerate(adjacency):
        for v in neighbors:
            if u < v:
                pairs.append((u, v, 1.0))
    return pairs


def _action_row(action: ActionEnvelope, plan: RunPlan,
                status: str, execution_step: int) -> dict[str, Any]:
    return {
        "action_id": action.action_id,
        "run_id": action.run_id,
        "scheduled_round": action.step,
        "execution_round": execution_step,
        "condition_id": plan.condition.condition_id,
        "governance_policy": plan.condition.governance_policy,
        "action": action.kind,
        "target_id": action.target_id,
        "target_selection": action.payload.get("target_selection"),
        "communication_style": action.payload.get("communication_style"),
        "dose": 1,
        "execution_status": status,
        "validator_result": "within_policy" if status != "rejected" else "rejected",
        "budget_cost": action.budget_cost,
        "direct_opinion_change": action.payload.get("direct_opinion_change", False),
        "warning_link": plan.condition.warning_policy,
    }
