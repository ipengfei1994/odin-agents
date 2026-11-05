"""规则社会模型（``society-v1``）。

数值在 ``odin_sim.society``。这里只把 ``RunRequest`` 译成那份配置，再把轨迹译成
``RunOutput``。协议、实验执行器和拓扑生成器保持原样。

字段
----
* ``mode``：``none`` 沿用配置里的规则模型；``degroot`` / ``hk`` / ``extended`` 改写
  ``dynamics.model``。``direct``、``cross`` 等名字会报错。治理不从这里开关，
  它在 ``governance.enabled``，默认关闭。
* ``placement``：网络种类，``layered`` / ``ba`` / ``ws`` / ``sbm`` / ``er`` / ``ring``。
* ``scenario``：初始意见分布，``centered`` / ``wide`` / ``polarized``。与职业、性别、年龄无关。
* ``beta_gov``、``tau``：必须为 0。这两个字段不是社会模型内部的治理剂量。
* ``param_overrides``：``configs/society/default.json`` 里的点号路径。``config`` 可改基础 JSON。
  上面四个已经由 RunRequest 表达的项不能再写进覆盖项。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np

from ..protocol import Metric, MetricContext, ModelCapabilities, RunOutput, RunRequest
from ..registry import DYNAMICS, METRICS
from ...society.metrics import (
    bimodality_coefficient,
    community_separation,
    disagreement,
    extreme_rate,
    joint_rate,
    mean_abs_dim_corr,
    neighbor_opinion_corr,
)
from ...society.simulation import config_sha, file_sha256, load_society_config, run_society

__all__ = ["SOCIETY_NAME", "SocietyDynamics", "register"]

SOCIETY_NAME = "society-v1"
DEFAULT_CONFIG = "configs/society/default.json"
RULE_MODES = ("none", "degroot", "hk", "extended")
NETWORK_KINDS = ("layered", "ba", "ws", "sbm", "er", "ring")
PROFILES = ("centered", "wide", "polarized")
RESERVED = {
    "network.kind": "placement",
    "opinion_init.profile": "scenario",
}


def _has_path(cfg: dict, key: str) -> bool:
    node: Any = cfg
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def _build_config(request: RunRequest, load_society_config):
    if request.mode not in RULE_MODES:
        raise ValueError(
            "society-v1 的治理不由 RunRequest.mode 打开。"
            f"mode 只能是 {RULE_MODES} 之一，收到 {request.mode!r}。"
            "治理在配置 governance.enabled，默认关闭。"
        )
    if request.placement not in NETWORK_KINDS:
        raise ValueError(f"placement 表示网络种类，必须是 {NETWORK_KINDS} 之一，收到 {request.placement!r}")
    if request.scenario not in PROFILES:
        raise ValueError(
            f"scenario 表示初始意见分布，必须是 {PROFILES} 之一，收到 {request.scenario!r}"
        )
    if request.beta_gov != 0 or request.tau != 0:
        raise ValueError(
            "beta_gov 和 tau 不是 society-v1 的治理剂量，必须为 0。"
            "治理是否执行由配置里的 governance.enabled 和代价规则决定。"
        )

    overrides = dict(request.param_overrides)
    base_path = str(overrides.pop("config", DEFAULT_CONFIG))
    reserved = dict(RESERVED)
    if request.mode != "none":
        reserved["dynamics.model"] = "mode"
    for key, field in reserved.items():
        if key in overrides:
            raise ValueError(f"{key} 由 RunRequest.{field} 表达，不能写在 param_overrides 里")

    base = load_society_config(base_path)
    for key in overrides:
        if not _has_path(base, key):
            raise ValueError(f"param_overrides 中的 {key!r} 不存在于 {base_path}")

    overrides["network.kind"] = request.placement
    overrides["opinion_init.profile"] = request.scenario
    if request.mode != "none":
        overrides["dynamics.model"] = request.mode
    return load_society_config(base_path, overrides)


def _hash(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha1(payload.encode()).hexdigest()[:16]


class SocietyDynamics:
    """1000 人规则社会。更新在本包的 society 模块里完成，本类不保存跨运行的状态。"""

    name = SOCIETY_NAME
    capabilities = ModelCapabilities(
        stepwise=False,
        multi_dim=True,
        requires_control=False,
        deterministic_given_seed=True,
        writes_artifacts=False,
    )

    def run(self, request: RunRequest) -> RunOutput:
        cfg = _build_config(request, load_society_config)
        result = run_society(cfg, request.seed)
        traj = np.asarray(result.traj, dtype=float)
        n_agents, n_dims = result.n_agents, result.n_dims
        steps = int(traj.shape[0] - 1)
        stats = result.graph.stats
        series = {key: np.asarray(value, dtype=float) for key, value in result.series.items()}
        edges = [
            [int(src), int(dst), str(relation), round(float(weight), 6)]
            for src, dst, relation, weight in zip(
                result.graph.src, result.graph.dst, result.graph.relation, result.graph.weight
            )
        ]
        denom = max(1, n_agents * steps)
        params: dict[str, Any] = {
            "extreme_threshold": float(cfg["metrics"]["extreme_threshold"]),
            "joint_threshold": float(cfg["metrics"]["joint_threshold"]),
            "communities": [r.persona.identity_tag for r in result.residents],
            "edge_src": [int(i) for i in result.graph.src],
            "edge_dst": [int(i) for i in result.graph.dst],
            "n_agents": n_agents,
            "n_dims": n_dims,
            "dim_names": list(cfg["dynamics"]["dim_names"]),
            "dynamics_model": cfg["dynamics"]["model"],
            "network_kind": cfg["network"]["kind"],
            "steps": steps,
            "llm_calls": 0,
            "n_cognitive_calls": int(result.n_cognitive_calls),
            "cognitive_backend": cfg["cognitive"]["backend"],
            "governance_enabled": bool(cfg["governance"]["enabled"]),
            "n_governance_executed": sum(1 for item in result.governance_log if item.executed),
            "mean_degree": float(stats["mean_degree"]),
            "n_edges": int(stats["n_edges"]),
            "modularity": float(stats["modularity"]),
            "cross_edge_ratio": float(stats["cross_edge_ratio"]),
            "n_components": int(stats["n_components"]),
            "largest_component_fraction": float(stats["largest_component_fraction"]),
            "mean_path_length": float(stats["mean_path_length"]),
            "path_length_sources": int(stats["path_length_sources"]),
            "config_sha": config_sha(cfg),
            "data_sha": file_sha256(result.data_path),
        }
        cost = {
            "n_agents": n_agents,
            "steps": steps,
            "n_dims": n_dims,
            "llm_calls": 0,
            "n_cognitive_calls": int(result.n_cognitive_calls),
            "n_governance_executed": sum(1 for item in result.governance_log if item.executed),
            "n_capped": result.n_capped,
            "capped_rate": result.n_capped / denom,
            "mean_degree": float(stats["mean_degree"]),
            "n_edges": int(stats["n_edges"]),
        }
        meta = {
            "traj_hash": hashlib.sha1(np.ascontiguousarray(traj).tobytes()).hexdigest()[:16],
            "network_hash": _hash(edges),
        }
        return RunOutput(
            traj=traj,
            is_adv=np.zeros(n_agents, dtype=bool),
            is_gov=np.zeros(n_agents, dtype=bool),
            series_ord=series,
            series_all={key: value.copy() for key, value in series.items()},
            cost=cost,
            meta=meta,
            model_name=self.name,
            params=params,
        )


def _labels(ctx: MetricContext) -> list[str]:
    labels = list(ctx.params["communities"])
    if len(labels) != ctx.traj.shape[1]:
        raise ValueError("communities 的长度必须等于居民人数")
    return labels


def _edges(ctx: MetricContext) -> tuple[np.ndarray, np.ndarray]:
    src = np.asarray(ctx.params["edge_src"], dtype=int)
    dst = np.asarray(ctx.params["edge_dst"], dtype=int)
    return src, dst


def _finite(value: float) -> float | None:
    number = float(value)
    return number if np.isfinite(number) else None


class SocietySummary:
    """意见分布的初值与末值。分歧、社区分离和极端比例分开报告。"""

    name = "society.summary"
    requires_control = False
    applies_to = (SOCIETY_NAME,)

    def compute(self, ctx: MetricContext) -> dict[str, Any]:
        labels = _labels(ctx)
        src, dst = _edges(ctx)
        thr_ext = float(ctx.params["extreme_threshold"])
        thr_joint = float(ctx.params["joint_threshold"])

        def snap(opinions: np.ndarray) -> dict[str, float | None]:
            groups = community_separation(opinions, labels)
            coefficients = [bimodality_coefficient(opinions[:, dim]) for dim in range(opinions.shape[1])]
            finite = [value for value in coefficients if np.isfinite(value)]
            return {
                "extreme": extreme_rate(opinions, thr_ext),
                "joint": joint_rate(opinions, thr_joint),
                "disagreement": disagreement(opinions),
                "community_separation": groups["community_separation"],
                "within_community": groups["within_community"],
                "between_community": groups["between_community"],
                "neighbor_opinion_corr": neighbor_opinion_corr(opinions, src, dst),
                "mean_var": float(opinions.var(axis=0).mean()),
                "abs_dim_corr": mean_abs_dim_corr(opinions),
                "bc_max": max(finite) if finite else float("nan"),
            }

        initial = snap(ctx.traj[0])
        final = snap(ctx.traj[-1])
        out: dict[str, Any] = {}
        for key in initial:
            out[f"{key}_t0"] = _finite(initial[key])
            out[f"{key}_final"] = _finite(final[key])
        if ctx.traj.shape[0] > 1:
            out["mean_abs_delta"] = float(np.abs(np.diff(ctx.traj, axis=0)).mean())
        else:
            out["mean_abs_delta"] = 0.0
        for dim in range(ctx.traj.shape[2]):
            out[f"mean_d{dim}_final"] = float(ctx.traj[-1, :, dim].mean())
            out[f"var_d{dim}_final"] = float(ctx.traj[-1, :, dim].var())
        return out


class SocietyNetwork:
    """网络结构。这些量由建网时决定，不随意见更新改变。"""

    name = "society.network"
    requires_control = False
    applies_to = (SOCIETY_NAME,)

    def compute(self, ctx: MetricContext) -> dict[str, Any]:
        keys = (
            "n_agents",
            "n_edges",
            "mean_degree",
            "modularity",
            "cross_edge_ratio",
            "n_components",
            "largest_component_fraction",
            "mean_path_length",
            "path_length_sources",
        )
        return {key: ctx.params[key] for key in keys}


_METRICS: tuple[Metric, ...] = (SocietySummary(), SocietyNetwork())


def register(*, overwrite: bool = True) -> None:
    """注册 society-v1 与 society.* 指标。动力学在本包内，不查找外部引擎。"""
    DYNAMICS.register(SOCIETY_NAME, SocietyDynamics(), overwrite=overwrite)
    for metric in _METRICS:
        METRICS.register(metric.name, metric, overwrite=overwrite)
