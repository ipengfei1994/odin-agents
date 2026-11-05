"""规则社会的一次运行。

总体层是三类 agent，而不是把所有判断写进同一个更新函数：

- 数值型：邻居意见的规则更新，以及对事件、信息的基础判断。
- 认知型：有待判断的信息时，决定接不接受、改哪些维度。默认不出场。
- 治理型：按预警代价和是否已经大规模极化决定能否干预。默认关闭。

默认配置下后两类都不改意见，轨迹与只跑数值型规则相同。
"""

import hashlib
import json
from pathlib import Path

import numpy as np

from .cognitive import AbsentCognitive
from .config import apply_overrides, read_config, repo_root
from .dynamics import MODELS, apply_delta, coupling_matrix, propose_delta
from .governance import GovernanceAgent
from .information import NumericalAgents, apply_cognitive, informations_from_config
from .loader import PROFILES, load_person_model, open_streams
from .metrics import trajectory_series
from .network import KINDS, build_network

DEFAULT_CONFIG = "configs/society/default.json"


def resolve_data_path(cfg):
    path = Path(cfg["data"]["path"])
    if not path.is_absolute():
        path = (repo_root() / path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"找不到 person_model：{path}")
    return path


def load_society_config(path=None, overrides=None):
    cfg = apply_overrides(read_config(path or DEFAULT_CONFIG), overrides or {})
    validate_society_config(cfg)
    return cfg


def validate_society_config(cfg):
    n_dims = int(cfg["dynamics"]["n_dims"])
    if n_dims < 1 or n_dims > 32:
        raise ValueError(f"dynamics.n_dims 应在 1 到 32 之间，收到 {n_dims}")
    names = list(cfg["dynamics"]["dim_names"])
    if len(names) != n_dims or len(set(names)) != n_dims:
        raise ValueError("dim_names 必须与 n_dims 等长，且不能重名")
    if cfg["dynamics"]["model"] not in MODELS:
        raise ValueError(f"dynamics.model 必须是 {MODELS} 之一，收到 {cfg['dynamics']['model']!r}")
    if cfg["network"]["kind"] not in KINDS:
        raise ValueError(f"network.kind 必须是 {KINDS} 之一，收到 {cfg['network']['kind']!r}")
    if cfg["opinion_init"]["profile"] not in PROFILES:
        raise ValueError(
            f"opinion_init.profile 必须是 {PROFILES} 之一，收到 {cfg['opinion_init']['profile']!r}"
        )
    coupling_matrix(cfg)
    for key in ("alpha", "noise", "reactance_strength", "reactance_threshold", "epsilon", "max_delta"):
        if float(cfg["dynamics"][key]) < 0:
            raise ValueError(f"dynamics.{key} 不能为负")
    if int(cfg["experiment"]["steps"]) < 0:
        raise ValueError("experiment.steps 不能为负")
    trait = cfg["dynamics"]["trait_influence"]
    for key in ("base_stubbornness", "base_confidence"):
        value = float(trait[key])
        if not 0.0 <= value <= 1.0:
            raise ValueError(f"trait_influence.{key} 必须在 [0, 1]")
    emotion_low = float(cfg["affect_init"]["emotion_low"])
    emotion_high = float(cfg["affect_init"]["emotion_high"])
    trust_low = float(cfg["affect_init"]["trust_low"])
    trust_high = float(cfg["affect_init"]["trust_high"])
    if not -1.0 <= emotion_low <= emotion_high <= 1.0:
        raise ValueError("情绪初值区间必须落在 [-1, 1]，且下界不超过上界")
    if not 0.0 <= trust_low <= trust_high <= 1.0:
        raise ValueError("信任初值区间必须落在 [0, 1]，且下界不超过上界")
    if cfg["cognitive"]["backend"] != "none":
        raise ValueError(
            "认知型 agent 目前只接受 backend=none。"
            "语言认知层的位置已经留下，但不会把没调用的模型记成一次判断。"
        )
    floor = float(cfg["information"]["credibility_floor"])
    if not 0.0 <= floor <= 2.0:
        raise ValueError("information.credibility_floor 必须在 [0, 2]")
    informations_from_config(cfg)
    gov = cfg["governance"]
    if gov["watch"] not in ("joint", "extreme"):
        raise ValueError(f"governance.watch 必须是 joint 或 extreme，收到 {gov['watch']!r}")
    if gov["cost"] not in ("low", "high"):
        raise ValueError(f"governance.cost 必须是 low 或 high，收到 {gov['cost']!r}")
    alert = float(gov["alert_threshold"])
    mass = float(gov["mass_threshold"])
    if not 0.0 <= alert < mass <= 1.0:
        raise ValueError("governance 需要 0 ≤ alert_threshold < mass_threshold ≤ 1")
    strength = float(gov["direct_strength"])
    fraction = float(gov["max_fraction"])
    if not 0.0 <= strength <= 1.0 or not 0.0 <= fraction <= 1.0:
        raise ValueError("direct_strength 和 max_fraction 必须在 [0, 1]")
    return cfg


class SocietyResult:
    def __init__(self, residents, graph, traj, series, n_capped, seed, cfg, data_path,
                 judgments, governance_log, n_cognitive_calls):
        self.residents = residents
        self.graph = graph
        self.traj = traj
        self.series = series
        self.n_capped = int(n_capped)
        self.seed = int(seed)
        self.cfg = cfg
        self.data_path = Path(data_path)
        self.judgments = judgments
        self.governance_log = governance_log
        self.n_cognitive_calls = int(n_cognitive_calls)

    @property
    def n_agents(self):
        return len(self.residents)

    @property
    def n_dims(self):
        return int(self.traj.shape[2])


def run_society(cfg, seed, cognitive=None, governance_support=None):
    """按配置跑完。认知型和治理型只在被显式接上、并且规则允许时才改意见。"""
    validate_society_config(cfg)
    streams = open_streams(seed)
    data_path = resolve_data_path(cfg)
    residents = load_person_model(data_path, cfg, seed)
    graph = build_network(residents, cfg["network"], streams["network"])
    opinions = np.stack([r.state.opinions for r in residents])
    stubbornness = np.array([r.behavior.stubbornness for r in residents], dtype=float)
    epsilon = np.array([r.behavior.epsilon for r in residents], dtype=float)
    trust = np.array([r.state.trust for r in residents], dtype=float)
    steps = int(cfg["experiment"]["steps"])
    max_delta = float(cfg["dynamics"]["max_delta"])
    informations = informations_from_config(cfg)
    numerical = NumericalAgents(cfg)
    cognitive = cognitive if cognitive is not None else AbsentCognitive()
    governance = GovernanceAgent(cfg, governance_support)
    traj = np.empty((steps + 1, opinions.shape[0], opinions.shape[1]), dtype=float)
    traj[0] = opinions
    actions = np.zeros(steps + 1, dtype=float)
    n_capped = 0
    judgments = []
    governance_log = []
    n_cognitive_calls = 0
    for step in range(steps):
        delta = propose_delta(opinions, graph, epsilon, stubbornness, cfg, streams["dynamics"])
        current = [info for info in informations if info.step == step]
        if current:
            judged = numerical.judge(opinions, trust, epsilon, current)
            proposals = None
            if not isinstance(cognitive, AbsentCognitive):
                n_cognitive_calls += 1
                proposals = cognitive.judge(step, opinions, current, judged)
            judged = apply_cognitive(judged, proposals, current)
            judgments.extend(judged)
            delta = delta + numerical.information_delta(opinions, judged, current, stubbornness)
        opinions, capped = apply_delta(opinions, delta, max_delta)
        n_capped += int(np.sum(capped))
        decision = governance.observe(opinions, step)
        if decision is not None:
            if decision.executed:
                opinions, gov_capped, touched = governance.nudge(opinions, max_delta)
                decision.touched = touched
                n_capped += int(np.sum(gov_capped))
                actions[step + 1] = 1.0
            governance_log.append(decision)
        traj[step + 1] = opinions
    for index, resident in enumerate(residents):
        resident.state.opinions = traj[-1, index].copy()
    labels = [r.persona.identity_tag for r in residents]
    series = trajectory_series(traj, labels, graph.src, graph.dst, cfg)
    series["governance_action"] = actions
    return SocietyResult(
        residents, graph, traj, series, n_capped, seed, cfg, data_path,
        judgments, governance_log, n_cognitive_calls,
    )


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:16]


def config_sha(cfg):
    payload = json.dumps(cfg, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]
