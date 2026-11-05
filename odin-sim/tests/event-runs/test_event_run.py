"""事件进行期间才连边；实验二只改走得远的一步。"""
import csv
from pathlib import Path

import numpy as np

from odin_sim.society.event_run import (
    LAMBDA_FJ,
    EventPost,
    apply_friedkin,
    propose_topic_delta,
    run_event_experiment,
    schedule_follows,
)
from odin_sim.society.exposure import ROUND_MIX

COLUMNS = [
    "id", "age", "gender", "education", "occupation", "region",
    "big5_O", "big5_C", "big5_E", "big5_A", "big5_N",
    "value_self_direction", "value_stimulation", "value_hedonism", "value_achievement",
    "value_power", "value_security", "value_conformity", "value_tradition",
    "value_benevolence", "value_universalism",
    "identity_tag", "init_stance", "init_emotion", "init_trust",
]


def _people(path):
    rows = []
    for index, stance in enumerate(("0,0", "0.2,0", "0,0", "0.9,0")):
        row = {name: "0.1" for name in COLUMNS if name.startswith("value_")}
        row.update({
            "id": f"P{index}",
            "age": "30",
            "gender": "女",
            "education": "本科",
            "occupation": "租客",
            "region": "华东",
            "big5_O": "0.5",
            "big5_C": "0.5",
            "big5_E": "0.5",
            "big5_A": "0.5",
            "big5_N": "0.5",
            "identity_tag": "租客",
            "init_stance": stance,
            "init_emotion": "0",
            "init_trust": "0.5",
        })
        rows.append(row)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def _posts():
    return [
        EventPost("A", "综艺", "甲", "甲", 0, 0, "综艺", 0.2),
        EventPost("B", "生活", "乙", "乙", 1, 1, "生活", -0.2),
    ]


class _Resident:
    def __init__(self, opinions):
        self.state = type("S", (), {})()
        self.state.opinions = np.array(opinions, dtype=float)
        self.state.opinions_init = np.array(opinions, dtype=float)
        self.behavior = type("B", (), {"epsilon": 0.22})()


def test_links_exist_only_while_the_event_is_live():
    posts = _posts()
    residents = [_Resident([0.0, 0.0]), _Resident([0.2, 0.0])]
    follows = [[(0, 0), (1, 0)], []]
    plain, edges, follow_rows, judgments = run_event_experiment(
        residents, posts, follows, cognitive=False, steps=2,
    )
    assert follow_rows == [(0, 0, "A"), (0, 1, "A")]
    assert edges == [(0, 0, 1, "A")]
    assert judgments == []
    assert plain[1, 0, 0] == np.float64(0.2)
    assert plain[2, 0, 0] == plain[1, 0, 0]


def test_far_cofollowers_do_not_move_and_large_steps_mix_the_initial_opinion():
    opinions = np.array([[0.0, 0.0], [0.9, 0.0]])
    delta = propose_topic_delta(opinions, [([0, 1], 0)], 0.22)
    assert np.allclose(delta, 0.0)
    close = np.array([[0.0, 0.0], [0.2, 0.0]])
    step = propose_topic_delta(close, [([0, 1], 0)], 0.22)
    mixed, rows = apply_friedkin(close, close, step, LAMBDA_FJ, 0.15)
    assert rows[0][0] == 0
    assert mixed[0, 0] == np.float64(0.1)
    assert abs(step[1, 0]) <= 0.15 or mixed[1, 0] != step[1, 0]


def test_round_budgets_only_land_on_live_steps():
    posts = _posts()
    rng = np.random.default_rng(0)
    budgets, follows = schedule_follows(20, 4, posts, rng)
    assert sum(value == 0 for value in budgets) == 7
    for step, pairs in enumerate(follows):
        for _agent, event_index in pairs:
            assert posts[event_index].start_step <= step <= posts[event_index].end_step
    assert ROUND_MIX[0][1] == 0.40
