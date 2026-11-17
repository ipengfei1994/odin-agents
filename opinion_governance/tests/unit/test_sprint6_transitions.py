"""Sprint 6 单元测试：M13 从 M12 轨迹构造合法转移样本（IT-14）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from odin_social.dataset import (
    TransitionBuilder,
    filter_transitions,
    read_jsonl,
    validate_transitions,
    write_jsonl,
)
from odin_social.storage import RunStore, RunTrace, common_fields

PRIMARY = "polarization_score.score"


def _fields(step: int, run_id: str = "run_control", arm_id: str = "control") -> dict:
    return common_fields(
        experiment_id="exp_sprint6_001",
        design_id="unit",
        run_id=run_id,
        arm_id=arm_id,
        seed=7001,
        repeat_index=0,
        step=step,
    )


def _observation(step: int) -> dict:
    return {
        "observation_id": f"obs_{step}",
        "state_id": f"state_{step}",
        "round": step,
        "polarization_metrics": {
            PRIMARY: 0.2 + step * 0.1,
            "opinion_std.std_weighted": 0.5,
            "group_between_variance.between_weighted": 0.1 + step * 0.05,
        },
        "exposure_summary": {
            "cross_group_exposure_rate": 0.3 + step * 0.02,
            "exposure_count": 10 + step,
        },
        "network_summary": {"edge_count": 36},
        "warning_features": {"primary_value": 0.2 + step * 0.1},
    }


def _trace(*, with_unapplied: bool = True) -> RunTrace:
    step_state = []
    social_state = []
    decisions = []
    actions = []
    feedback = []
    for step in range(3):
        observation = _observation(step)
        step_state.append(
            {
                **_fields(step),
                "state_id": f"state_{step}",
                "state_hash": f"hash_{step}",
                "snapshot_ref": f"snapshots/run_control/state_{step:04d}.json",
                "observation": observation,
                "observation_id": f"obs_{step}",
                "metric_versions": {"polarization_score": "1.0.0"},
                "model_version": "multi_hk@1.0.0",
            }
        )
        social_state.append(
            {
                **_fields(step),
                "cross_group_exposure_rate": 0.3 + step * 0.02,
                "exposure_count": 10 + step,
            }
        )
    for step in (0, 1):
        is_no_op = step == 0
        action_id = f"act_{step}"
        decisions.append(
            {
                **_fields(step),
                "decision_id": f"dec_{step}",
                "action_id": action_id,
                "policy_id": "no_op" if is_no_op else "bridge_contact",
                "strategy_id": "no_op" if is_no_op else "bridge_contact",
                "strategy_version": "1.0.0",
                "action_type": "no_op" if is_no_op else "network_intervention",
                "effective_from_step": step + 1,
                "duration_steps": 1 if is_no_op else 3,
                "parameters": {"edge_weight": 1.0} if not is_no_op else {},
                "observation": _observation(step),
                "is_no_op": is_no_op,
                "changed_fields": [] if is_no_op else ["network.bridge_edges"],
            }
        )
        actions.append(
            {
                **_fields(step),
                "action_id": action_id,
                "decision_id": f"dec_{step}",
                "applied_at_step": step + 1,
            }
        )
        feedback.append(
            {
                **_fields(step + 1),
                "action_id": action_id,
                "components": {"polarization_delta": -0.01},
            }
        )
    if with_unapplied:
        decisions.append(
            {
                **_fields(2),
                "decision_id": "dec_2",
                "action_id": "act_never_applied",
                "policy_id": "no_op",
                "effective_from_step": 3,
                "duration_steps": 1,
                "observation": _observation(2),
                "is_no_op": True,
            }
        )
    return RunTrace(
        tables={
            "step_state": step_state,
            "social_state": social_state,
            "governance_decisions": decisions,
            "intervention_log": actions,
            "feedback": feedback,
        }
    )


def test_builder_creates_valid_time_ordered_transitions() -> None:
    transitions = TransitionBuilder(_trace()).build()
    assert len(transitions) == 2  # 未执行的动作不形成完整转移
    assert [item.step for item in transitions] == [0, 1]
    assert validate_transitions(transitions)["ok"]
    for item in transitions:
        assert item.action_effective_step == item.step + 1
        assert item.next_observation["next_round"] == item.step + 1
        assert item.next_observation["polarization_metrics"][PRIMARY] == pytest.approx(
            0.3 + item.step * 0.1
        )
        assert not any(key.startswith("next_") for key in item.observation)
        assert item.full_state_ref and item.next_full_state_ref
        assert item.reward is None  # 未预注册权重不合成唯一奖励
        assert item.to_contract().decision_id == item.decision_id
    assert transitions[0].is_no_op is True
    assert transitions[0].action["action_type"] == "no_op"
    assert transitions[1].is_no_op is False
    assert transitions[1].feedback["runtime_components"] == {"polarization_delta": -0.01}


def test_feedback_window_can_be_invalid_and_components_are_null() -> None:
    # 第二轮的桥接动作持续 3 轮，窗口末端 4 > 已记录的最后一轮 2
    transitions = TransitionBuilder(_trace()).build()
    assert transitions[0].feedback_valid is True
    assert transitions[1].feedback_window_end == 4
    assert transitions[1].feedback_valid is False
    assert transitions[1].feedback["polarization_delta"] is None
    assert transitions[1].feedback["cross_group_exposure_delta"] is None
    assert transitions[1].reward is None
    assert validate_transitions(transitions)["ok"]


def test_reward_weights_and_filtering() -> None:
    weights = {"polarization_cost": 2.0, "intervention_cost": 0.5}
    transitions = TransitionBuilder(_trace(), reward_weights=weights).build()
    first = transitions[0]
    expected = -(2.0 * 0.3 + 0.5 * 0.0)
    assert first.reward == pytest.approx(expected)
    assert first.reward_components["polarization_cost"] == pytest.approx(0.3)
    assert filter_transitions(transitions, policy_id="no_op") == [first]
    assert len(filter_transitions(transitions, seed=7001)) == 2
    assert filter_transitions(transitions, arm_id="missing") == []
    assert len(filter_transitions(transitions, step=1)) == 1


def test_jsonl_each_line_is_a_complete_sample(tmp_path: Path) -> None:
    transitions = TransitionBuilder(_trace()).build()
    path = write_jsonl(transitions, tmp_path / "transitions.jsonl")
    rows = read_jsonl(path)
    assert len(rows) == 2
    for row in rows:
        assert row["transition_id"].startswith("tr_")
        assert json.loads(json.dumps(row))["observation"]["round"] == row["step"]
    store = RunStore(tmp_path)
    store.append("governance_transitions", rows)
    assert store.load_trace().rows("governance_transitions")[0]["transition_id"] == rows[0]["transition_id"]
