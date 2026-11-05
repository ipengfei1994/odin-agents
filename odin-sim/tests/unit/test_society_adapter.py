"""society-v1 适配器。规则社会不需要 LLM。"""
from __future__ import annotations

import numpy as np
import pytest

from odin_sim.model import DYNAMICS, METRICS, extension_errors
from odin_sim.model.protocol import MetricContext, RunRequest

pytestmark = pytest.mark.skipif(
    not DYNAMICS.has("society-v1"),
    reason=f"society-v1 不可用：{extension_errors().get('society')}",
)


def _run(**kwargs):
    fields = {
        "mode": "extended",
        "placement": "layered",
        "scenario": "centered",
        "beta_gov": 0.0,
        "tau": 0,
        "seed": 1,
        "param_overrides": {"experiment.steps": 2, "dynamics.noise": 0.0},
    }
    overrides = dict(fields["param_overrides"])
    overrides.update(kwargs.pop("param_overrides", {}))
    fields.update(kwargs)
    fields["param_overrides"] = overrides
    seed = fields.pop("seed")
    return DYNAMICS.get("society-v1").run(RunRequest(seed=seed, **fields))


def test_thousand_agents_are_reproducible_without_llm():
    first = _run()
    second = _run()
    assert first.traj.shape == (3, 1000, 3)
    assert first.cost["llm_calls"] == 0
    assert first.cost["n_agents"] == 1000
    assert np.array_equal(first.traj, second.traj)
    assert first.meta["traj_hash"] == second.meta["traj_hash"]
    assert first.meta["network_hash"] == second.meta["network_hash"]
    assert np.all(np.abs(first.traj) <= 1.0)
    assert 4.0 < first.params["mean_degree"] < 20.0
    summary = METRICS.get("society.summary").compute(MetricContext(
        traj=first.traj,
        is_adv=first.is_adv,
        is_gov=first.is_gov,
        params=first.params,
    ))
    network = METRICS.get("society.network").compute(MetricContext(
        traj=first.traj,
        is_adv=first.is_adv,
        is_gov=first.is_gov,
        params=first.params,
    ))
    assert summary["extreme_final"] is not None
    assert summary["community_separation_final"] is not None
    assert summary["disagreement_final"] is not None
    assert network["n_edges"] == first.params["n_edges"]
    assert network["modularity"] == pytest.approx(first.params["modularity"])


def test_none_uses_the_configured_model_and_governance_is_rejected():
    baseline = _run(mode="none")
    explicit = _run(mode="extended")
    assert np.array_equal(baseline.traj, explicit.traj)
    with pytest.raises(ValueError, match="治理"):
        _run(mode="direct")
    with pytest.raises(ValueError, match="beta_gov"):
        _run(beta_gov=0.2)
    with pytest.raises(ValueError, match="param_overrides"):
        _run(param_overrides={"network.kind": "ba"})
