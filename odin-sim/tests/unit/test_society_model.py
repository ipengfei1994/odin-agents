"""1000 人规则社会：画像接入、稀疏网络、多维规则更新。"""
import csv
from pathlib import Path

import numpy as np
import pytest

from odin_sim.society.dynamics import apply_delta, propose_delta
from odin_sim.society.loader import load_person_model
from odin_sim.society.metrics import bimodality_coefficient
from odin_sim.society.network import SocialGraph, build_network
from odin_sim.society.simulation import (
    load_society_config,
    resolve_data_path,
    run_society,
)

DATA = Path(__file__).resolve().parents[3] / "data" / "person_model.csv"

COLUMNS = [
    "id", "age", "gender", "education", "occupation", "region",
    "big5_O", "big5_C", "big5_E", "big5_A", "big5_N",
    "value_self_direction", "value_stimulation", "value_hedonism", "value_achievement",
    "value_power", "value_security", "value_conformity", "value_tradition",
    "value_benevolence", "value_universalism",
    "identity_tag", "init_stance", "init_emotion", "init_trust",
]


def _row(index, **replace):
    values = {name: "0.1" for name in COLUMNS if name.startswith("value_")}
    values.update({
        "id": f"A{index:04d}",
        "age": "30",
        "gender": "女",
        "education": "本科",
        "occupation": "程序员",
        "region": "华东" if index % 2 == 0 else "华南",
        "big5_O": "0.40",
        "big5_C": f"{0.2 + (index % 5) * 0.15:.2f}",
        "big5_E": "0.50",
        "big5_A": "0.50",
        "big5_N": "0.50",
        "identity_tag": "甲" if index % 2 == 0 else "乙",
        "init_stance": "",
        "init_emotion": "",
        "init_trust": "",
    })
    values.update(replace)
    return values


def _write(path, rows, extra=None):
    fields = list(COLUMNS)
    if extra:
        fields += list(extra)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _cfg(path, **overrides):
    base = {
        "data.path": str(path),
        "experiment.steps": 2,
        "dynamics.noise": 0.0,
    }
    base.update(overrides)
    return load_society_config(overrides=base)


def test_real_cohort_splits_persona_and_state():
    cfg = load_society_config()
    residents = load_person_model(resolve_data_path(cfg), cfg, seed=7)
    assert len(residents) == 1000
    assert len({r.agent_id for r in residents}) == 1000
    first = residents[0]
    assert first.agent_id == "AGENT-0001"
    assert set(COLUMNS) <= set(first.persona.raw)
    assert first.persona.occupation == first.persona.raw["occupation"]
    assert first.state.opinions.shape == (3,)
    assert first.state.opinions_init.shape == (3,)
    assert first.state.attention.shape == (3,)
    assert np.allclose(first.state.attention.sum(), 1.0)
    stacked = np.stack([r.state.opinions for r in residents])
    assert np.all(np.abs(stacked) <= 1.0)
    assert len({r.behavior.stubbornness for r in residents}) == 1


def test_occupation_does_not_set_opinions_or_edges(tmp_path):
    src = list(csv.DictReader(DATA.open(encoding="utf-8-sig")))
    left = tmp_path / "a.csv"
    right = tmp_path / "b.csv"
    jobs = [row["occupation"] for row in src]
    rotated = jobs[1:] + jobs[:1]
    with left.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=src[0].keys())
        writer.writeheader()
        writer.writerows(src)
    with right.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=src[0].keys())
        writer.writeheader()
        for row, job in zip(src, rotated):
            copied = dict(row)
            copied["occupation"] = job
            writer.writerow(copied)
    cfg_a = _cfg(left, **{"experiment.steps": 1, "network.kind": "layered"})
    cfg_b = _cfg(right, **{"experiment.steps": 1, "network.kind": "layered"})
    run_a = run_society(cfg_a, 11)
    run_b = run_society(cfg_b, 11)
    assert np.array_equal(run_a.traj, run_b.traj)
    assert np.array_equal(run_a.graph.src, run_b.graph.src)
    assert np.array_equal(run_a.graph.dst, run_b.graph.dst)
    assert list(run_a.graph.relation) == list(run_b.graph.relation)


def test_written_stance_is_kept_and_traits_are_optional(tmp_path):
    rows = [_row(i) for i in range(6)]
    rows[0]["init_stance"] = "0.20,-0.40,0.60"
    rows[0]["init_emotion"] = "-0.30"
    rows[0]["init_trust"] = "0.80"
    rows[0]["big5_C"] = "0.90"
    rows[1]["big5_C"] = "0.10"
    path = tmp_path / "people.csv"
    _write(path, [{**row, "note": "保留" if i == 0 else ""} for i, row in enumerate(rows)], extra=["note"])
    plain = _cfg(path, **{"dynamics.trait_influence.stubbornness_conscientiousness": 2.0})
    people = load_person_model(path, plain, seed=3)
    assert people[0].persona.raw["note"] == "保留"
    assert np.allclose(people[0].state.opinions, [0.2, -0.4, 0.6])
    assert people[0].state.emotion == pytest.approx(-0.3)
    assert people[0].state.trust == pytest.approx(0.8)
    assert people[0].behavior.stubbornness == people[1].behavior.stubbornness

    influenced = _cfg(path, **{
        "dynamics.trait_influence.enabled": True,
        "dynamics.trait_influence.stubbornness_conscientiousness": 1.0,
    })
    changed = load_person_model(path, influenced, seed=3)
    assert changed[0].behavior.stubbornness > changed[1].behavior.stubbornness
    assert np.allclose(changed[0].state.opinions, people[0].state.opinions)


def test_bad_table_is_rejected(tmp_path):
    rows = [_row(0), _row(0)]
    path = tmp_path / "dup.csv"
    _write(path, rows)
    cfg = _cfg(path)
    with pytest.raises(ValueError, match="重复"):
        load_person_model(path, cfg, seed=1)
    broken = tmp_path / "missing.csv"
    with broken.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[c for c in COLUMNS if c != "region"])
        writer.writeheader()
        writer.writerow({k: v for k, v in _row(1).items() if k != "region"})
    with pytest.raises(ValueError, match="region"):
        load_person_model(broken, cfg, seed=1)


def test_layered_network_is_sparse_and_reproducible():
    cfg = load_society_config(overrides={"experiment.steps": 1, "dynamics.noise": 0.0})
    first = run_society(cfg, 5)
    second = run_society(cfg, 5)
    stats = first.graph.stats
    assert first.n_agents == 1000
    assert 4.0 < stats["mean_degree"] < 20.0
    assert stats["n_edges"] < 20_000
    assert stats["relation_counts"]["identity"] > 0
    assert stats["relation_counts"]["region"] > 0
    assert stats["relation_counts"]["bridge"] > 0
    assert stats["largest_component_fraction"] > 0.9
    assert stats["n_components"] >= 1
    assert np.isfinite(stats["mean_path_length"])
    assert np.array_equal(first.traj, second.traj)
    assert np.array_equal(first.graph.src, second.graph.src)
    assert first.traj.shape == (2, 1000, 3)
    assert np.max(np.abs(np.diff(first.traj, axis=0))) <= 0.15 + 1e-8
    assert np.all(np.abs(first.traj) <= 1.0)


def test_structural_baselines_and_five_dimensions(tmp_path):
    rows = [_row(i, identity_tag=f"组{i % 4}", region=["华东", "华南", "华北", "西南"][i % 4]) for i in range(40)]
    path = tmp_path / "forty.csv"
    _write(path, rows)
    for kind in ("ba", "ws", "sbm", "er", "ring"):
        cfg = _cfg(path, **{"network.kind": kind, "network.m": 3, "experiment.steps": 0})
        graph = build_network(load_person_model(path, cfg, seed=2), cfg["network"], np.random.default_rng(2))
        assert graph.stats["n_nodes"] == 40
        assert graph.stats["mean_degree"] < 30
        assert graph.stats["min_degree"] >= 0
    zeros = [[0.0] * 5 for _ in range(5)]
    names = ["d0", "d1", "d2", "d3", "d4"]
    cfg = _cfg(path, **{
        "dynamics.n_dims": 5,
        "dynamics.dim_names": names,
        "dynamics.coupling": zeros,
        "dynamics.model": "hk",
        "network.kind": "ring",
        "network.m": 2,
        "experiment.steps": 3,
    })
    result = run_society(cfg, 9)
    assert result.traj.shape == (4, 40, 5)
    assert np.all(np.abs(result.traj) <= 1.0)
    centered = _cfg(path, **{"network.kind": "ring", "network.m": 2, "experiment.steps": 0})
    polarized = _cfg(path, **{
        "network.kind": "ring",
        "network.m": 2,
        "experiment.steps": 0,
        "opinion_init.profile": "polarized",
    })
    left = run_society(centered, 2)
    right = run_society(polarized, 2)
    assert np.array_equal(left.graph.src, right.graph.src)
    assert not np.allclose(left.traj[0], right.traj[0])
    with pytest.raises(ValueError, match="coupling"):
        _cfg(path, **{"dynamics.n_dims": 4, "dynamics.dim_names": names[:4]})


def test_coupling_matches_the_two_agent_calculation():
    cfg = load_society_config(overrides={
        "dynamics.model": "extended",
        "dynamics.n_dims": 2,
        "dynamics.dim_names": ["a", "b"],
        "dynamics.coupling": [[0.0, 0.5], [0.0, 0.0]],
        "dynamics.alpha": 1.0,
        "dynamics.noise": 0.0,
        "dynamics.epsilon": 1.0,
        "dynamics.reactance_threshold": 0.99,
        "dynamics.reactance_strength": 0.05,
    })
    graph = SocialGraph(["a", "b"], np.array([0]), np.array([1]), np.array([1.0]), np.array(["baseline"]), {})
    opinions = np.array([[0.0, 0.0], [0.0, 0.5]])
    delta = propose_delta(
        opinions, graph, np.ones(2), np.zeros(2), cfg, np.random.default_rng(0)
    )
    assert np.allclose(delta[0], [0.25, 0.5])
    assert np.allclose(delta[1], [-0.25, -0.5])
    bounded, capped = apply_delta(opinions, delta, max_delta=0.2)
    assert np.allclose(bounded[0], [0.2, 0.2])
    assert bool(capped[0])


def test_hk_ignores_distant_neighbors_that_degroot_uses():
    cfg = load_society_config(overrides={
        "dynamics.n_dims": 1,
        "dynamics.dim_names": ["only"],
        "dynamics.coupling": [[0.0]],
        "dynamics.alpha": 1.0,
        "dynamics.noise": 0.0,
        "dynamics.epsilon": 0.2,
    })
    graph = SocialGraph(["a", "b"], np.array([0]), np.array([1]), np.array([1.0]), np.array(["baseline"]), {})
    opinions = np.array([[0.0], [0.8]])
    eps = np.full(2, 0.2)
    stub = np.zeros(2)
    rng = np.random.default_rng(0)
    cfg["dynamics"]["model"] = "hk"
    hk = propose_delta(opinions, graph, eps, stub, cfg, rng)
    cfg["dynamics"]["model"] = "degroot"
    degroot = propose_delta(opinions, graph, eps, stub, cfg, rng)
    assert np.allclose(hk, 0.0)
    assert np.allclose(degroot[0], [0.8])
    assert np.allclose(degroot[1], [-0.8])


def test_rule_models_stay_bounded_on_the_full_cohort():
    results = []
    for model in ("degroot", "hk", "extended"):
        cfg = load_society_config(overrides={
            "dynamics.model": model,
            "dynamics.noise": 0.0,
            "experiment.steps": 2,
            "network.kind": "ba",
        })
        results.append(run_society(cfg, 4))
    arrays = [item.traj for item in results]
    assert all(item.shape == (3, 1000, 3) for item in arrays)
    assert np.array_equal(results[0].graph.src, results[1].graph.src)
    assert np.array_equal(results[0].graph.src, results[2].graph.src)
    assert not np.allclose(arrays[0], arrays[1])
    assert not np.allclose(arrays[0], arrays[2])
    assert all(np.all(np.abs(item) <= 1.0) for item in arrays)


def test_bimodality_coefficient_orders_known_shapes():
    uniform = np.linspace(-1.0, 1.0, 4000)
    poles = np.array([-0.8, 0.8] * 2000)
    assert bimodality_coefficient(uniform) == pytest.approx(5.0 / 9.0, abs=0.03)
    assert bimodality_coefficient(poles) > 0.9
    assert bimodality_coefficient(np.zeros(20)) == 0.0
