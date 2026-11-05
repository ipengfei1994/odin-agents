"""数值型、认知型、治理型三类 agent 的分工。"""
import csv
from pathlib import Path

import numpy as np
import pytest

from odin_sim.society.cognitive import CognitiveProposal
from odin_sim.society.governance import CostJudgment, Prediction
from odin_sim.society.information import NumericalAgents, informations_from_config
from odin_sim.society.simulation import load_society_config, run_society

COLUMNS = [
    "id", "age", "gender", "education", "occupation", "region",
    "big5_O", "big5_C", "big5_E", "big5_A", "big5_N",
    "value_self_direction", "value_stimulation", "value_hedonism", "value_achievement",
    "value_power", "value_security", "value_conformity", "value_tradition",
    "value_benevolence", "value_universalism",
    "identity_tag", "init_stance", "init_emotion", "init_trust",
]


def _people(path, stances, trust="0.9"):
    rows = []
    for index, stance in enumerate(stances):
        row = {name: "0.1" for name in COLUMNS if name.startswith("value_")}
        row.update({
            "id": f"P{index:03d}",
            "age": "30",
            "gender": "女",
            "education": "本科",
            "occupation": "程序员",
            "region": "华东" if index % 2 == 0 else "华南",
            "big5_O": "0.50",
            "big5_C": "0.50",
            "big5_E": "0.50",
            "big5_A": "0.50",
            "big5_N": "0.50",
            "identity_tag": "甲" if index % 2 == 0 else "乙",
            "init_stance": stance,
            "init_emotion": "0",
            "init_trust": trust,
        })
        rows.append(row)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def _quiet(**extra):
    base = {
        "experiment.steps": 2,
        "dynamics.alpha": 0.0,
        "dynamics.noise": 0.0,
        "network.kind": "ring",
        "network.m": 1,
        "governance.enabled": True,
        "governance.direct_strength": 0.5,
        "governance.max_fraction": 1.0,
        "governance.alert_threshold": 0.2,
        "governance.mass_threshold": 0.6,
    }
    base.update(extra)
    return base


class _Refuse:
    def predict(self, history):
        raise AssertionError("这一步不应先做治理预测")

    def judge(self, history, prediction, cost):
        raise AssertionError("这一步不应先做代价判断")


class _PredictOnly:
    def __init__(self):
        self.calls = []

    def predict(self, history):
        self.calls.append("predict")
        return None

    def judge(self, history, prediction, cost):
        self.calls.append("judge")
        return CostJudgment(True, "不应被调用")


class _PredictThenJudge:
    def __init__(self, approve=True):
        self.calls = []
        self.approve = approve

    def predict(self, history):
        self.calls.append("predict")
        return Prediction(1.0)

    def judge(self, history, prediction, cost):
        self.calls.append(("judge", prediction.value, cost))
        return CostJudgment(self.approve, "批准" if self.approve else "代价过高，不执行")


class _AcceptDim0:
    def judge(self, step, opinions, informations, numerical_judgments):
        info = informations[0]
        return [
            CognitiveProposal(index, info.info_id, (0, 1), "只应留下被讨论的维度")
            for index in range(len(opinions))
        ]


def test_default_run_keeps_cognitive_and_governance_idle():
    cfg = load_society_config(overrides={"experiment.steps": 1, "dynamics.noise": 0.0})
    result = run_society(cfg, 1)
    assert result.n_cognitive_calls == 0
    assert result.governance_log == []
    assert result.judgments == []
    assert np.all(result.series["governance_action"] == 0.0)


def test_numerical_agent_keeps_undiscussed_dimensions():
    cfg = load_society_config()
    numerical = NumericalAgents(cfg)
    opinions = np.zeros((2, 3))
    trust = np.array([0.9, 0.0])
    epsilon = np.array([1.0, 1.0])
    items = [{
        "id": "e1", "step": 0, "source": "official", "severity": 0.0,
        "stance": [0.4, 0.8, -0.8], "discussed": [0],
    }]
    infos = informations_from_config(
        {**cfg, "information": {**cfg["information"], "items": items}}
    )
    judged = numerical.judge(opinions, trust, epsilon, infos)
    assert judged[0].accept_dims == (0,)
    assert judged[1].accept_dims == ()
    delta = numerical.information_delta(opinions, judged, infos, np.full(2, 0.3))
    assert delta[0, 0] == pytest.approx(0.3 * 0.4 * 0.7)
    assert np.allclose(delta[:, 1:], 0.0)
    assert np.allclose(delta[1], 0.0)


def test_cognitive_agent_can_override_acceptance_but_not_undiscussed_dims(tmp_path):
    path = tmp_path / "people.csv"
    _people(path, ["0,0,0"] * 6, trust="0")
    event = {
        "id": "e1", "step": 0, "source": "official", "severity": 0.0,
        "stance": [0.4, 0.9, -0.9], "discussed": [0],
    }
    common = {
        "data.path": str(path),
        "experiment.steps": 1,
        "dynamics.noise": 0.0,
        "dynamics.max_delta": 1.0,
        "network.kind": "ring",
        "network.m": 1,
        "information.items": [event],
    }
    alone = run_society(load_society_config(overrides=common), 3)
    helped = run_society(load_society_config(overrides=common), 3, cognitive=_AcceptDim0())
    assert alone.n_cognitive_calls == 0
    assert helped.n_cognitive_calls == 1
    assert {item.by for item in helped.judgments} == {"cognitive"}
    assert {item.accept_dims for item in helped.judgments} == {(0,)}
    gap = helped.traj[-1] - alone.traj[-1]
    assert np.all(gap[:, 0] > 0.0)
    assert np.allclose(gap[:, 1:], 0.0)


def test_low_cost_alert_acts_without_prediction(tmp_path):
    path = tmp_path / "people.csv"
    _people(path, ["0.9,0.9,0.9", "0,0,0"] * 3)
    cfg = load_society_config(overrides={
        "data.path": str(path),
        **_quiet(**{"governance.cost": "low", "experiment.steps": 1}),
    })
    result = run_society(cfg, 4, governance_support=_Refuse())
    assert result.governance_log[0].level == "alert"
    assert result.governance_log[0].stage == "direct"
    assert result.governance_log[0].executed
    assert result.series["governance_action"][1] == 1.0
    assert np.max(np.abs(result.traj[-1])) < 0.9


def test_high_cost_and_mass_polarization_wait_for_prediction_then_judgment(tmp_path):
    path = tmp_path / "alert.csv"
    _people(path, ["0.9,0.9,0.9", "0,0,0"] * 3)
    high = load_society_config(overrides={
        "data.path": str(path),
        **_quiet(**{"governance.cost": "high"}),
    })
    waiting = _PredictOnly()
    held = run_society(high, 5, governance_support=waiting)
    assert [item.stage for item in held.governance_log] == ["await_prediction", "await_prediction"]
    assert waiting.calls == ["predict", "predict"]
    assert np.allclose(held.traj,  _replay_without_governance(path))

    path_mass = tmp_path / "mass.csv"
    _people(path_mass, ["0.9,0.9,0.9"] * 6)
    mass = load_society_config(overrides={
        "data.path": str(path_mass),
        **_quiet(**{"governance.cost": "low"}),
    })
    order = _PredictOnly()
    first = run_society(mass, 6, governance_support=order)
    assert first.governance_log[0].level == "mass"
    assert first.governance_log[0].stage == "await_prediction"
    assert order.calls == ["predict", "predict"]
    assert "judge" not in order.calls

    done = _PredictThenJudge(approve=True)
    acted = run_society(mass, 6, governance_support=done)
    assert done.calls[0] == "predict"
    assert done.calls[1][0] == "judge"
    assert acted.governance_log[0].stage == "direct"
    assert acted.governance_log[0].executed
    assert np.max(np.abs(acted.traj[1])) < 0.9

    rejected = run_society(mass, 6, governance_support=_PredictThenJudge(approve=False))
    assert rejected.governance_log[0].stage == "rejected"
    assert not rejected.governance_log[0].executed
    assert np.allclose(rejected.traj, _replay_without_governance(path_mass))


def _replay_without_governance(path):
    cfg = load_society_config(overrides={
        "data.path": str(path),
        **_quiet(**{"governance.enabled": False}),
    })
    return run_society(cfg, 5).traj
