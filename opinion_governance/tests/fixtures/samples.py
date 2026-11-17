"""M00 每个核心对象的合法 / 非法 JSON 样例。

样例均为 JSON 可序列化的 dict，可直接用于序列化 / 反序列化测试。
非法样例包含字段缺失、未知字段、边界值与越界值，覆盖实施文档 2.4 节验收项。
"""

from __future__ import annotations

from typing import Any

HASH_A = "a1b2c3d4" * 8  # 64 位十六进制，合法 SHA-256 形式

# 结构：{对象名: {"valid": {...}, "invalid": [{"data": {...}, "reason": "..."}]}}
SAMPLES: dict[str, dict[str, Any]] = {
    "ExperimentConfig": {
        "valid": {
            "schema_version": "1.0",
            "experiment_id": "exp_samples",
            "simulation_mode": "math",
            "rounds": 10,
            "seed_bundle": {
                "network": 1,
                "opinion_init": 2,
                "feed_sampling": 3,
                "governance": 4,
            },
            "persona_library_ref": "persona_manifest_v1",
        },
        "invalid": [
            {"data": {"experiment_id": "e", "simulation_mode": "math", "rounds": 0,
                      "seed_bundle": {"network": 1, "opinion_init": 2,
                                      "feed_sampling": 3, "governance": 4},
                      "persona_library_ref": "lib"},
             "reason": "rounds 必须大于 0"},
            {"data": {"experiment_id": "e", "simulation_mode": "math", "rounds": 10,
                      "persona_library_ref": "lib"},
             "reason": "缺少 seed_bundle"},
            {"data": {"experiment_id": "e", "simulation_mode": "quantum", "rounds": 10,
                      "seed_bundle": {"network": 1, "opinion_init": 2,
                                      "feed_sampling": 3, "governance": 4},
                      "persona_library_ref": "lib"},
             "reason": "simulation_mode 非法"},
            {"data": {"experiment_id": "e", "simulation_mode": "math", "rounds": 10,
                      "seed_bundle": {"network": 1, "opinion_init": 2,
                                      "feed_sampling": 3, "governance": 4},
                      "persona_library_ref": "lib", "surprise_field": 1},
             "reason": "未知字段必须拒绝"},
        ],
    },
    "IssueSpec": {
        "valid": {
            "schema_version": "1.0",
            "experiment_id": "exp_samples",
            "issue_id": "issue_001",
            "dimension_schema_ref": "dim_v1",
            "title": "样例议题",
            "context_timeline": [
                {"round": 0, "event_type": "topic_introduced", "description": "议题引入"}
            ],
        },
        "invalid": [
            {"data": {"dimension_schema_ref": "dim_v1"}, "reason": "缺少 issue_id"},
            {"data": {"issue_id": "i1", "dimension_schema_ref": "dim_v1",
                      "context_timeline": [{"round": -1, "event_type": "e"}]},
             "reason": "上下文事件轮次不能为负"},
            {"data": {"issue_id": "i1", "dimension_schema_ref": "dim_v1", "extra": 1},
             "reason": "未知字段必须拒绝"},
        ],
    },
    "AgentRef": {
        "valid": {
            "agent_id": "a001",
            "persona_hash": HASH_A,
            "persona_schema_version": "1.0",
        },
        "invalid": [
            {"data": {"agent_id": "a001", "persona_hash": "abc",
                      "persona_schema_version": "1.0"},
             "reason": "persona_hash 不是 64 位 SHA-256"},
            {"data": {"agent_id": "a001", "persona_hash": HASH_A},
             "reason": "缺少 persona_schema_version"},
            {"data": {"agent_id": "a001", "persona_hash": HASH_A,
                      "persona_schema_version": "1.0", "opinion_values": {"economy": 0.5}},
             "reason": "AgentRef 不得携带意见（不得写回 Persona）"},
        ],
    },
    "OpinionState": {
        "valid": {
            "agent_id": "a001",
            "issue_id": "issue_001",
            "round": 0,
            "dimension_schema_version": "1.0",
            "values": {"economy": 0.3, "environment": -0.2},
        },
        "invalid": [
            {"data": {"agent_id": "a001", "issue_id": "issue_001", "round": 0,
                      "dimension_schema_version": "1.0", "values": {}},
             "reason": "意见向量不能为空"},
            {"data": {"agent_id": "a001", "issue_id": "issue_001", "round": 0,
                      "dimension_schema_version": "1.0",
                      "values": {"economy": "not_a_number"}},
             "reason": "意见值必须是数值"},
            {"data": {"agent_id": "a001", "issue_id": "issue_001", "round": -1,
                      "dimension_schema_version": "1.0", "values": {"economy": 0.1}},
             "reason": "轮次不能为负"},
            {"data": {"agent_id": "a001", "issue_id": "issue_001", "round": 0,
                      "dimension_schema_version": "1.0", "values": {"economy": 0.1},
                      "persona_record": {"identity": {}}},
             "reason": "OpinionState 不得写入 PersonaRecord"},
        ],
    },
    "NetworkEdge": {
        "valid": {
            "source_id": "a001",
            "target_id": "a002",
            "edge_type": "follow",
            "active": True,
            "weight": 0.8,
        },
        "invalid": [
            {"data": {"source_id": "a001", "target_id": "a001", "edge_type": "follow"},
             "reason": "不允许自环"},
            {"data": {"source_id": "a001", "target_id": "a002", "edge_type": "friendship"},
             "reason": "边类型非法"},
            {"data": {"source_id": "a001", "target_id": "a002", "edge_type": "follow",
                      "weight": 1.5},
             "reason": "权重越界"},
        ],
    },
    "PlatformAction": {
        "valid": {
            "actor_id": "a001",
            "action_type": "create_post",
            "content": "测试帖子内容",
        },
        "invalid": [
            {"data": {"actor_id": "a001", "action_type": "create_post"},
             "reason": "create_post 缺少 content"},
            {"data": {"actor_id": "a001", "action_type": "reply", "content": "回复"},
             "reason": "reply 缺少 target_id"},
            {"data": {"actor_id": "a001", "action_type": "counter_speech",
                      "target_id": "a002"},
             "reason": "治理动作不得作为普通社交行动"},
        ],
    },
    "ContentItem": {
        "valid": {
            "content_id": "c001",
            "author_id": "a001",
            "content_type": "post",
            "text": "一条测试帖子",
        },
        "invalid": [
            {"data": {"content_id": "c001", "author_id": "a001",
                      "content_type": "post", "text": ""},
             "reason": "正文不能为空"},
            {"data": {"content_id": "c001", "author_id": "a001",
                      "content_type": "governance", "text": "x"},
             "reason": "内容类型非法"},
            {"data": {"author_id": "a001", "content_type": "post", "text": "x"},
             "reason": "缺少 content_id"},
        ],
    },
    "ExposureEvent": {
        "valid": {
            "exposure_id": "e001",
            "viewer_id": "a001",
            "content_id": "c001",
            "source_type": "follow_feed",
            "round": 1,
        },
        "invalid": [
            {"data": {"exposure_id": "e001", "viewer_id": "a001", "content_id": "c001",
                      "source_type": "unknown", "round": 1},
             "reason": "曝光来源类型非法"},
            {"data": {"exposure_id": "e001", "viewer_id": "a001", "content_id": "c001",
                      "source_type": "follow_feed", "round": -1},
             "reason": "轮次不能为负"},
            {"data": {"exposure_id": "e001", "content_id": "c001",
                      "source_type": "follow_feed", "round": 1},
             "reason": "缺少 viewer_id"},
        ],
    },
    "SocialState": {
        "valid": {
            "state_id": "s0",
            "round": 0,
            "opinion_state_ids": ["os_a001", "os_a002"],
            "network_snapshot_id": "net_s0",
        },
        "invalid": [
            {"data": {"round": 0}, "reason": "缺少 state_id"},
            {"data": {"state_id": "s0", "round": -1}, "reason": "轮次不能为负"},
            {"data": {"state_id": "s0", "round": 0, "opinions": {}},
             "reason": "未知字段必须拒绝"},
        ],
    },
    "PolarizationMetrics": {
        "valid": {
            "metric_id": "m001",
            "round": 0,
            "dimension_values": {"economy": 0.7, "environment": 0.4},
            "overall_score": 0.6,
        },
        "invalid": [
            {"data": {"metric_id": "m001", "round": 0, "dimension_values": {}},
             "reason": "维度指标不能为空"},
            {"data": {"metric_id": "m001", "round": 0,
                      "dimension_values": {"economy": 0.7}, "overall_score": 1.5},
             "reason": "总分越界"},
        ],
    },
    "WarningEvent": {
        "valid": {
            "warning_id": "w001",
            "round": 3,
            "risk_score": 0.8,
            "risk_level": "high",
            "triggered_rules": ["risk_high"],
        },
        "invalid": [
            {"data": {"warning_id": "w001", "round": 3, "risk_score": 1.2,
                      "risk_level": "high", "triggered_rules": ["risk_high"]},
             "reason": "风险分越界"},
            {"data": {"warning_id": "w001", "round": 3, "risk_score": 0.8,
                      "risk_level": "apocalypse", "triggered_rules": ["risk_high"]},
             "reason": "风险等级非法"},
            {"data": {"warning_id": "w001", "round": 3, "risk_score": 0.8,
                      "risk_level": "high", "triggered_rules": []},
             "reason": "触发规则不能为空"},
        ],
    },
    "InterventionPlan": {
        "valid": {
            "plan_id": "p001",
            "strategy_id": "counter_speech",
            "action_type": "counter_speech",
            "target_scope": {"scope_type": "agent_list", "agent_ids": ["a002"]},
            "parameters": {"message": "请参考多方信息来源"},
            "start_round": 2,
            "end_round": 5,
        },
        "invalid": [
            {"data": {"plan_id": "p001", "strategy_id": "s", "action_type": "counter_speech",
                      "target_scope": {"scope_type": "all"}, "start_round": 5,
                      "end_round": 2},
             "reason": "end_round 早于 start_round"},
            {"data": {"plan_id": "p001", "strategy_id": "s", "action_type": "create_post",
                      "target_scope": {"scope_type": "all"}, "start_round": 0},
             "reason": "治理计划不得使用普通社交行动类型"},
            {"data": {"plan_id": "p001", "action_type": "counter_speech",
                      "target_scope": {"scope_type": "all"}, "start_round": 0},
             "reason": "缺少 strategy_id"},
        ],
    },
    "GovernanceTransition": {
        "valid": {
            "decision_id": "d001",
            "observation": {"polarization_score": 0.7},
            "action": {"action_type": "counter_speech", "target": "a002"},
            "next_observation": {"polarization_score": 0.55},
            "feedback": {"risk_reduced": True},
        },
        "invalid": [
            {"data": {"decision_id": "d001", "observation": {"x": 1},
                      "action": {"y": 2}, "next_observation": {"z": 3}, "feedback": {}},
             "reason": "反馈不得为空（不得伪造缺失反馈）"},
            {"data": {"decision_id": "d001", "observation": {"x": 1},
                      "action": {"y": 2}, "next_observation": {"z": 3},
                      "feedback": {"note": None}},
             "reason": "反馈不得全为 None"},
            {"data": {"decision_id": "d001", "observation": {"x": 1},
                      "action": {"y": 2}, "feedback": {"ok": True}},
             "reason": "缺少动作后状态 next_observation"},
        ],
    },
}
