"""无治理。大步远离初始立场时，数值认知层把改变量压到 τ。"""
import csv
import json
from pathlib import Path

import numpy as np

from odin_sim.society.experiment_export import export_run
from odin_sim.society.exposure import load_and_run, review_large_delta

HERE = Path(__file__).parent
SPEC = json.loads((HERE / "spec.json").read_text(encoding="utf-8"))
DOUBLE = json.loads((HERE.parent / "double-none" / "spec.json").read_text(encoding="utf-8"))

COLUMNS = [
    "id", "age", "gender", "education", "occupation", "region",
    "big5_O", "big5_C", "big5_E", "big5_A", "big5_N",
    "value_self_direction", "value_stimulation", "value_hedonism", "value_achievement",
    "value_power", "value_security", "value_conformity", "value_tradition",
    "value_benevolence", "value_universalism",
    "identity_tag", "init_stance", "init_emotion", "init_trust",
]


def _pair(path, left, right):
    rows = []
    for index, stance in enumerate((left, right)):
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
            "identity_tag": "甲",
            "init_stance": stance,
            "init_emotion": "0",
            "init_trust": "0.5",
        })
        rows.append(row)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def test_only_the_large_step_gate_differs():
    assert SPEC["large_change_gate"] is True
    assert SPEC["tau_large"] == 0.15
    assert SPEC["governance_enabled"] is False
    assert SPEC["cognitive_backend"] == "none"
    assert SPEC["epsilon_openness"] == 0.0
    left = dict(DOUBLE)
    right = dict(SPEC)
    assert left.pop("large_change_gate") is False
    assert right.pop("large_change_gate") is True
    assert left.pop("experiment") != right.pop("experiment")
    assert left.pop("notes") != right.pop("notes")
    assert left == right


def test_gate_shrinks_a_departure_and_keeps_a_return():
    shrunk, rows = review_large_delta(
        np.array([0.20, 0.0, 0.0]),
        np.array([0.0, 0.0, 0.0]),
        np.array([0.0, 0.0, 0.0]),
        0.15,
    )
    assert rows[0][3] == "shrink"
    assert shrunk[0] == 0.15
    kept, back = review_large_delta(
        np.array([-0.20, 0.0, 0.0]),
        np.array([0.50, 0.0, 0.0]),
        np.array([0.0, 0.0, 0.0]),
        0.15,
    )
    assert back[0][3] == "accept"
    assert kept[0] == -0.20
    quiet, none = review_large_delta(np.array([0.10, 0.0, 0.0]), np.zeros(3), np.zeros(3), 0.15)
    assert none == []
    assert quiet[0] == 0.10


def test_gate_changes_the_trajectory_and_writes_a_judgment(tmp_path):
    path = tmp_path / "people.csv"
    _pair(path, "0,0,0", "0.20,0,0")
    plain = load_and_run(DOUBLE, 1, path, steps=1)
    gated = load_and_run(SPEC, 1, path, steps=1)
    assert np.allclose(plain.traj[1, 0, 0], 0.20)
    assert np.allclose(gated.traj[1, 0, 0], 0.15)
    assert gated.n_cognitive_calls == 2
    assert {item.decision for item in gated.judgments} == {"shrink"}
    assert plain.judgments == []
    out = export_run(gated, tmp_path / "out", threshold=SPEC["cluster_distance"])
    rows = list(csv.DictReader((out / "raw_judgments.csv").open(encoding="utf-8")))
    assert rows and rows[0]["decision"] == "shrink"
    assert (out / "processed_M1_bc.csv").is_file()
