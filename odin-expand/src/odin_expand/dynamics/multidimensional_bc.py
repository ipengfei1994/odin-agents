"""多维 BC/HK + FJ + 吸引/排斥 + 跨维耦合的整段式逐轮闭环。

架构 v0.2 §5.3 / Phase 5：当前 ODIN-Sim 没有一等公民逐步 hook，因此 Feed、
Agent、预警与治理的**整个逐轮闭环封装在 Expand 的 ``DynamicsModel.run()`` 内部**，
并如实标注，不宣称是 Sim 原生在线插件。

治理动作只由 ``governance`` 模块提交 ``ActionEnvelope``，经 :func:`apply_actions`
应用；预警只读取 ``history``（当前 + 过去）。
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from odin_foundation.contracts import ActionEnvelope
from odin_foundation.metrics import mean, variance
from odin_foundation.provenance import AuditTrail, action_summary, record_action
from odin_foundation.vectors import clip, weighted_mean

from ..adapters.bundle import InitialState
from ..agents import apply_interactions, build_policy
from ..feed import build_ranker, update_engagement
from ..governance import StrategyContext, apply_actions, build_strategy
from ..random_compat import component_streams
from ..vector_utils import normalized_distance
from ..warning import (
    ThresholdPredictor,
    compute_features,
    extreme_flag,
    find_event_step,
    joint_flag,
)
from .config import ExpandConfig

__all__ = ["ExpandSimulation", "SimulationResult", "evolve", "step_series"]

SERIES_KEYS = ("extreme", "joint", "mean_opinion", "polarization", "alert", "risk_score")


@dataclass
class SimulationResult:
    trajectory: list[list[list[float]]]
    series_ord: dict[str, list[float]]
    series_all: dict[str, list[float]]
    params: dict[str, Any]
    cost: dict[str, Any]
    audit: AuditTrail
    actions: tuple[ActionEnvelope, ...] = ()
    alert_step: int = -1
    event_step: int = -1
    extras: dict[str, Any] = field(default_factory=dict)


def evolve(
    opinions: Sequence[Sequence[float]],
    *,
    adjacency: Sequence[Sequence[int]],
    initial: Sequence[Sequence[float]],
    stubbornness: Sequence[float],
    config: ExpandConfig,
    rng: Any,
    actions: Sequence[ActionEnvelope] = (),
    bounds: Sequence[tuple[float, float]] | None = None,
) -> list[list[float]]:
    """推进一步：动作 -> BC 聚合 -> 排斥 -> 跨维耦合 -> FJ 固执 -> 噪声 -> 裁剪。"""
    limits = tuple(bounds or ((0.0, 1.0),) * len(opinions[0]))
    working = [list(row) for row in opinions]
    apply_actions(working, actions, config=config, bounds=limits)

    out: list[list[float]] = []
    for i, current in enumerate(working):
        near: list[Sequence[float]] = []
        for j in adjacency[i]:
            other = opinions[j]
            if normalized_distance(current, other) <= config.confidence:
                near.append(other)
        target = weighted_mean(near) if near else tuple(current)
        values = [
            current[d] + config.attraction * (float(target[d]) - current[d])
            for d in range(len(current))
        ]
        if config.repulsion > 0:
            for j in adjacency[i]:
                other = opinions[j]
                if normalized_distance(current, other) > config.repulsion_threshold:
                    for d in range(len(values)):
                        values[d] += config.repulsion * (current[d] - other[d])
        if config.coupling > 0:
            center = float(mean(values) or 0.0)
            values = [v + config.coupling * (center - v) for v in values]
        s = float(stubbornness[i])
        if s > 0:
            values = [(1.0 - s) * v + s * float(initial[i][d])
                      for d, v in enumerate(values)]
        if config.noise > 0:
            values = [v + rng.gauss(0.0, config.noise) for v in values]
        out.append([float(v) for v in clip(values, limits) if v is not None])
    return out


def step_series(
    snapshot: Sequence[Sequence[float]],
    mask: Sequence[bool],
    config: ExpandConfig,
    *,
    alert: bool,
    risk_score: float,
) -> dict[str, float]:
    """单个时间切面的一组标量序列值（所有值落在 [0, 1] 量级）。"""
    selected = [vector for vector, keep in zip(snapshot, mask) if keep]
    if not selected:
        return {key: 0.0 for key in SERIES_KEYS}
    n = len(selected)
    flat = [v for vector in selected for v in vector]
    agent_means = [float(mean(vector) or 0.0) for vector in selected]
    return {
        "extreme": sum(extreme_flag(v, config.tau_ext) for v in selected) / n,
        "joint": sum(joint_flag(v, config.tau_joint) for v in selected) / n,
        "mean_opinion": float(mean(flat) or 0.0),
        "polarization": float(variance(agent_means) or 0.0),
        "alert": 1.0 if alert else 0.0,
        "risk_score": float(risk_score),
    }


class ExpandSimulation:
    """一次运行的内部调度器；确定性完全由 (config, seed) 决定。"""

    def __init__(
        self,
        *,
        config: ExpandConfig,
        state: InitialState,
        run_id: str,
        components: dict[str, str] | None = None,
    ) -> None:
        self.config = config
        self.state = state
        self.run_id = run_id
        self.components = dict(components or {})
        self.opinions = [list(row) for row in state.opinions]
        self.history: list[list[list[float]]] = []
        self.trail = AuditTrail(run_id)
        self.rank = build_ranker(config)
        self.policy = build_policy(config)
        self.strategy = build_strategy(config)
        self.predictor = ThresholdPredictor(config.warning_threshold)
        self.engagement: dict[int, int] = {}
        self.alert_step = -1
        self.all_actions: list[ActionEnvelope] = []
        self.n_exposures = 0
        self.n_interactions = 0

        streams = component_streams(
            config.seed, config.random_signature(), ["noise", "feed", "agents"]
        )
        self.rng_noise = streams["noise"]
        self.rng_feed = streams["feed"]
        self.rng_agents = streams["agents"]
        self.bounds = state.space.bounds
        self.ordinary_mask = tuple(
            not (adv or gov) for adv, gov in zip(state.is_adv, state.is_gov)
        )
        self.all_mask = (True,) * state.n_agents
        self.trail.append("run_start", actor="expand", step=0, payload={
            "run_id": run_id,
            "config_hash": config.config_hash(),
            "components": self.components,
        })

    def run(self) -> SimulationResult:
        pending: tuple[ActionEnvelope, ...] = ()
        series_ord: dict[str, list[float]] = {key: [] for key in SERIES_KEYS}
        series_all: dict[str, list[float]] = {key: [] for key in SERIES_KEYS}

        for step in range(self.config.n_steps):
            if step > 0:
                self.opinions = evolve(
                    self.opinions,
                    adjacency=self.state.adjacency,
                    initial=self.state.initial_opinions,
                    stubbornness=self.state.stubbornness,
                    config=self.config,
                    rng=self.rng_noise,
                    actions=pending,
                    bounds=self.bounds,
                )
            snapshot = [list(row) for row in self.opinions]
            self.history.append(snapshot)

            features = compute_features(self.history, self.config)
            signal = self.predictor.predict(features)
            if signal.alert and self.alert_step < 0:
                self.alert_step = step
                self.trail.append("alert", actor=self.predictor.name, step=step,
                                  payload={"score": signal.score,
                                           "threshold": self.predictor.threshold})

            exposures = self.rank.rank(
                self.opinions, self.state.content_stances,
                step=step, feed_size=self.config.feed_size,
                engagement=self.engagement, rng=self.rng_feed,
            )
            decisions = self.policy.decide(exposures, self.rng_agents)
            self.n_exposures += len(exposures)
            self.n_interactions += sum(
                1 for d in decisions if d.weight > 0
            )
            self.engagement = update_engagement(self.engagement, decisions)
            apply_interactions(
                self.opinions, decisions, self.state.content_stances,
                bounds=self.bounds,
            )

            pending = ()
            if self.config.governance_active(step):
                ctx = StrategyContext(
                    step=step,
                    run_id=self.run_id,
                    agent_ids=self.state.agent_ids,
                    opinions=self.opinions,
                    adjacency=self.state.adjacency,
                    blocks=self.state.blocks,
                    confidence=self.config.confidence,
                    repulsion_threshold=self.config.repulsion_threshold,
                )
                pending = self.strategy.propose(ctx)
                for action in pending:
                    record_action(
                        self.trail, step=step, actor=action.actor,
                        action=action.kind, target=action.target_id,
                        cost=action.budget_cost, extra=action.payload,
                    )
                self.all_actions.extend(pending)

            for values, mask in (
                (series_ord, self.ordinary_mask),
                (series_all, self.all_mask),
            ):
                row = step_series(
                    snapshot, mask, self.config,
                    alert=signal.alert, risk_score=signal.score,
                )
                for key, value in row.items():
                    values[key].append(float(value))

        event_step = find_event_step(series_all["joint"], self.config.tau_event)
        self.trail.append("run_end", actor="expand",
                          step=self.config.n_steps - 1,
                          payload={"alert_step": self.alert_step,
                                   "event_step": event_step})
        actions_summary = action_summary(self.trail.events)
        cost: dict[str, Any] = {
            "n_agents": self.state.n_agents,
            "n_dims": self.config.n_dims,
            "steps": self.config.n_steps,
            "n_edges": sum(len(neighbors) for neighbors in self.state.adjacency) // 2,
            "n_exposures": self.n_exposures,
            "n_interactions": self.n_interactions,
            **actions_summary,
        }
        params: dict[str, Any] = {
            "tau_ext": self.config.tau_ext,
            "tau_joint": self.config.tau_joint,
            "tau_event": self.config.tau_event,
            "tau_alert": self.config.warning_threshold,
            "confidence": self.config.confidence,
            "warning_threshold": self.config.warning_threshold,
            "alert_step": self.alert_step,
            "event_step": event_step,
            "governance_active": any(
                self.config.governance_active(s) for s in range(self.config.n_steps)
            ),
            "beta_gov": self.config.beta_gov,
            "tau": self.config.tau,
            "n_agents": self.state.n_agents,
            "n_dims": self.config.n_dims,
            "n_steps": self.config.n_steps,
            "config_hash": self.config.config_hash(),
            "run_id": self.run_id,
            "seed": self.config.seed,
            "online_warning_only_past": True,
            "sim_native_stepwise": False,
        }
        return SimulationResult(
            trajectory=self.history,
            series_ord=series_ord,
            series_all=series_all,
            params=params,
            cost=cost,
            audit=self.trail,
            actions=tuple(self.all_actions),
            alert_step=self.alert_step,
            event_step=event_step,
            extras={
                "feed_policy": self.rank.name,
                "agent_policy": self.policy.name,
                "governance_policy": self.strategy.name,
                "warning_policy": self.predictor.name,
            },
        )
