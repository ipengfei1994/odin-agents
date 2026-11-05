"""无治理、无大步审查的关注—暴露实验。"""
import csv
import json
from pathlib import Path

import numpy as np
import pytest

from odin_sim.society.experiment_export import PROCESSED_FILES, RAW_FILES, export_run
from odin_sim.society.exposure import ROUND_MIX, exposure_probability, load_and_run
from odin_sim.society.order_parameters import BC_BIMODAL_ABOVE, cluster_labels, step_order_parameters

SPEC = json.loads((Path(__file__).parent / "spec.json").read_text(encoding="utf-8"))

COLUMNS = [
    "id", "age", "gender", "education", "occupation", "region",
    "big5_O", "big5_C", "big5_E", "big5_A", "big5_N",
    "value_self_direction", "value_stimulation", "value_hedonism", "value_achievement",
    "value_power", "value_security", "value_conformity", "value_tradition",
    "value_benevolence", "value_universalism",
    "identity_tag", "init_stance", "init_emotion", "init_trust",
]


def _people(path, stances, tags, emotions=None):
    rows = []
    for index, stance in enumerate(stances):
        row = {name: "0.1" for name in COLUMNS if name.startswith("value_")}
        row.update({
            "id": f"P{index:03d}",
            "age": "30",
            "gender": "女",
            "education": "本科",
            "occupation": "程序员",
            "region": "华东",
            "big5_O": "0.50",
            "big5_C": "0.50",
            "big5_E": "0.50",
            "big5_A": "0.50",
            "big5_N": "0.50",
            "identity_tag": tags[index],
            "init_stance": stance,
            "init_emotion": "0" if emotions is None else emotions[index],
            "init_trust": "0.5",
        })
        rows.append(row)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def test_spec_locks_care_exposure_without_the_large_step_gate():
    assert SPEC["architecture"] == "care-exposure"
    assert SPEC["concern"] == "identity_tag"
    assert SPEC["target_in_degree"] == 4
    assert SPEC["governance_enabled"] is False
    assert SPEC["large_change_gate"] is False
    assert SPEC["cognitive_backend"] == "none"
    assert SPEC["alpha"] == 1.0
    assert SPEC["epsilon"] == 0.22
    assert SPEC["cluster_distance"] == SPEC["epsilon"]
    assert SPEC["cluster_norm"] == "euclidean"
    assert SPEC["bc_bimodal_above"] == BC_BIMODAL_ABOVE
    assert SPEC["seeds"] == list(range(1, 11))
    assert exposure_probability(62, 4) == pytest.approx(4 / 61)


def test_edges_stay_inside_a_concern_and_participation_is_random(tmp_path):
    path = tmp_path / "people.csv"
    _people(path, ["0,0,0", "0.1,0,0", "0,0,0", "-0.8,0,0"], ["甲", "甲", "乙", "乙"])
    result = load_and_run(SPEC, 1, path, steps=2)
    concerns = set(result.care_concern.tolist())
    assert concerns == {"甲", "乙"}
    assert result.care_src.size == 2
    participated = [row[4] for row in result.exposure]
    assert set(participated) <= {0, 1}
    assert len(result.exposure) == 8
    assert result.judgments == []
    assert result.n_cognitive_calls == 0
    again = load_and_run(SPEC, 1, path, steps=2)
    assert np.array_equal(result.traj, again.traj)


def test_a_far_concern_neighbor_does_not_move_opinion_inside_epsilon(tmp_path):
    path = tmp_path / "people.csv"
    _people(path, ["0,0,0", "0.9,0,0"], ["甲", "甲"])
    result = load_and_run(SPEC, 3, path, steps=1)
    assert np.allclose(result.traj[1], result.traj[0])


def test_cluster_distance_follows_epsilon_and_emotion_is_not_opinion_distance():
    chain = np.array([[0.0], [0.2], [0.4]])
    assert len(set(cluster_labels(chain, threshold=0.22).tolist())) == 1
    poles = np.array([[-0.8, 0.0], [-0.7, 0.0], [0.8, 0.0], [0.7, 0.0]])
    summary = step_order_parameters(poles, np.array([0.4, 0.4, -0.2, -0.2]), ["a", "b"], 0.22)
    assert summary["k"] == 2 and summary["s1"] == 0.5
    assert summary["d_aff"] == pytest.approx(0.6)
    same_emotion = step_order_parameters(poles, np.zeros(4), ["a", "b"], 0.22)
    assert same_emotion["d_aff"] == 0.0


def test_round_budgets_follow_the_requested_mix(tmp_path):
    path = tmp_path / "people.csv"
    _people(path, ["0,0,0"] * 20, ["甲"] * 20)
    spec = dict(SPEC)
    spec["round_mix"] = list(ROUND_MIX)
    result = load_and_run(spec, 1, path, steps=9)
    budgets = result.round_budgets.tolist()
    assert sum(3 <= value <= 5 for value in budgets) == 8
    assert sum(value in (1, 2) for value in budgets) == 4
    assert sum(6 <= value <= 9 for value in budgets) == 1
    assert sum(value == 0 for value in budgets) == 7
    seen = {}
    for step, viewer, *_rest in result.exposure:
        seen.setdefault(viewer, set()).add(step)
    for index, budget in enumerate(budgets):
        assert len(seen.get(index, ())) == budget


def test_export_names_separate_raw_and_processed(tmp_path):
    path = tmp_path / "people.csv"
    _people(
        path,
        ["0.8,0,0", "0.8,0,0", "0.8,0,0", "-0.8,0,0", "-0.8,0,0", "-0.8,0,0"],
        ["甲", "甲", "乙", "甲", "乙", "乙"],
        ["0.4", "0.4", "-0.2", "0.4", "-0.2", "-0.2"],
    )
    result = load_and_run(SPEC, 1, path, steps=1)
    out = export_run(result, tmp_path / "out", threshold=SPEC["cluster_distance"])
    names = sorted(path.name for path in out.iterdir())
    assert names == sorted(RAW_FILES + PROCESSED_FILES)
    assert all(name.startswith("raw_") or name.startswith("processed_") for name in names)
    judgments = (out / "raw_judgments.csv").read_text(encoding="utf-8").strip().splitlines()
    assert len(judgments) == 1
    exposure = list(csv.DictReader((out / "raw_exposure.csv").open(encoding="utf-8")))
    assert exposure and {"viewer_id", "source_id", "draw", "participated"} <= set(exposure[0])
