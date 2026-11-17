"""M08：网络分隔与边上意见差异指标（实施文档 §10.4）。

网络分离、意见差异与信息曝光差异分别记录；跨群体边比例与模块度
属于网络分隔指标，不等同于意见极化本身。
"""

from __future__ import annotations

from typing import Any

import networkx as nx
import numpy as np

from .formula_versions import formula_reference, formula_version
from .metric_registry import Metric
from .models import (
    MetricContext,
    MetricDefinition,
    edge_indices,
    group_array,
    resolve_dimension_weights,
)


class CrossGroupEdgeRatioMetric(Metric):
    """跨群体边比例 R_cross 及其加权版本。"""

    definition = MetricDefinition(
        metric_id="cross_group_edge_ratio",
        name="Cross-group edge ratio",
        version=formula_version("cross_group_edge_ratio"),
        scope="network_group",
        category="network_separation",
        input_schema=["edges", "group_labels"],
        parameters={},
        formula_ref=formula_reference("cross_group_edge_ratio"),
        direction="lower_more_separated",
        valid_range=(0.0, 1.0),
        description="网络分隔：跨群体 follow 边比例；低值表示网络更分离",
    )
    required_inputs = ("group_labels", "edges")

    def sample_size(self, context: MetricContext) -> int:
        return len(context.edges or [])

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        del params
        groups = group_array(context)
        pairs = edge_indices(context)
        cross_count = 0
        cross_weight = 0.0
        total_weight = 0.0
        for source, target, weight in pairs:
            total_weight += weight
            if groups is not None and groups[source] != groups[target]:
                cross_count += 1
                cross_weight += weight
        edge_count = len(pairs)
        ratio = cross_count / edge_count if edge_count else 0.0
        weighted_ratio = cross_weight / total_weight if total_weight > 0 else 0.0
        values = {
            "cross_group_edge_ratio": ratio,
            "weighted_cross_group_edge_ratio": weighted_ratio,
            "same_group_edge_ratio": 1.0 - ratio,
        }
        details = {
            "edge_count": edge_count,
            "cross_group_edge_count": cross_count,
            "total_edge_weight": total_weight,
            "group_label_source": context.parameters.get("group_label_source", "unspecified"),
            "note": "仅统计 active follow 边；不合并曝光边或互动边",
        }
        return values, details


class EdgeOpinionDistanceMetric(Metric):
    """关注边两端意见差异 D_edge,k。"""

    definition = MetricDefinition(
        metric_id="edge_opinion_distance",
        name="Edge opinion distance",
        version=formula_version("edge_opinion_distance"),
        scope="network_edge",
        category="network_opinion_homogeneity",
        input_schema=["opinions", "edges"],
        parameters={"dimension_weights": None},
        formula_ref=formula_reference("edge_opinion_distance"),
        direction="lower_more_homogeneous",
        description="网络意见同质性：follow 边两端逐维平均绝对意见差",
    )
    required_inputs = ("edges",)

    def sample_size(self, context: MetricContext) -> int:
        return len(context.edges or [])

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        weights = resolve_dimension_weights(context.n_dimensions, params)
        pairs = edge_indices(context)
        if not pairs:
            return {}, {"edge_count": 0, "note": "无边可计算"}
        differences = np.asarray(
            [
                np.abs(context.opinions[source] - context.opinions[target])
                for source, target, _ in pairs
            ],
            dtype=float,
        )
        mean_difference = differences.mean(axis=0)
        values = {
            f"edge_distance.{name}": float(number)
            for name, number in zip(context.dimension_names, mean_difference)
        }
        values["edge_distance_weighted"] = float(weights @ mean_difference)
        details = {
            "edge_count": len(pairs),
            "dimension_weights": weights.tolist(),
            "note": "按边数平均，未按边权加权",
        }
        return values, details


class ModularityMetric(Metric):
    """基于实验群体标签的网络模块度 Q。"""

    definition = MetricDefinition(
        metric_id="modularity",
        name="Network modularity (experiment groups)",
        version=formula_version("modularity"),
        scope="network_group",
        category="network_separation",
        input_schema=["edges", "group_labels"],
        parameters={},
        formula_ref=formula_reference("modularity"),
        direction="higher_more_separated",
        valid_range=(-1.0, 1.0),
        description="网络群落结构；属于网络分隔指标，不是意见极化",
    )
    required_inputs = ("group_labels", "edges")

    def sample_size(self, context: MetricContext) -> int:
        return len(context.edges or [])

    def _compute(
        self, context: MetricContext, params: dict[str, Any]
    ) -> tuple[dict[str, float], dict[str, Any]]:
        del params
        graph = nx.Graph()
        graph.add_nodes_from(context.agent_ids)
        for source_index, target_index, weight in edge_indices(context):
            source = context.agent_ids[source_index]
            target = context.agent_ids[target_index]
            if source == target or weight <= 0:
                continue
            if graph.has_edge(source, target):
                graph[source][target]["weight"] += weight
            else:
                graph.add_edge(source, target, weight=weight)

        groups = group_array(context)
        labels = sorted({str(item) for item in (groups.tolist() if groups is not None else [])})
        communities = [
            {
                agent_id
                for agent_id, label in zip(context.agent_ids, groups.tolist())
                if str(label) == group
            }
            for group in labels
        ]
        if graph.number_of_edges() == 0 or not communities:
            modularity = 0.0
        else:
            modularity = float(
                nx.algorithms.community.modularity(graph, communities, weight="weight")
            )
        details = {
            "edge_count": graph.number_of_edges(),
            "group_count": len(communities),
            "group_label_source": context.parameters.get("group_label_source", "unspecified"),
            "note": "follow 边投影为无向加权图；社区来自实验标签",
        }
        return {"modularity": modularity}, details


__all__ = [
    "CrossGroupEdgeRatioMetric",
    "EdgeOpinionDistanceMetric",
    "ModularityMetric",
]
