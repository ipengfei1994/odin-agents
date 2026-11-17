"""M09 可解释规则预警（``设计/sptin4--.md`` §7）。

阈值全部来自 ``WarningConfig``；支持单条件简易写法、``all`` 组合规则、
最小连续窗口数、固定基线 z 分数，以及阈值来源 / 版本记录。
规则命中只表示「极化相关风险信号」或「临界减速候选信号」，
不等价于「系统即将极化」。
"""

from __future__ import annotations

import builtins
from typing import Sequence

from odin_social.analysis import PolarizationTimeSeries
from odin_social.contracts import RiskLevel
from odin_social.inputs import RuleCondition, WarningConfig, WarningRule

from .feature_extractor import FeatureExtractor, resolve_metric_key
from .warning_schema import (
    ConditionEvidence,
    FeatureVector,
    RuleEvidence,
    WarningResult,
    warning_result_id,
)

RISK_SCORES: dict[str, float] = {
    RiskLevel.NONE.value: 0.0,
    RiskLevel.LOW.value: 0.2,
    RiskLevel.MEDIUM.value: 0.5,
    RiskLevel.HIGH.value: 0.8,
    RiskLevel.CRITICAL.value: 1.0,
}
OPERATORS = {"gte", "gt", "lte", "lt", "increase", "decrease"}


def compare(operator: str, observed: float, threshold: float) -> bool:
    """比较算子；``increase`` / ``decrease`` 针对变化量或趋势斜率。"""
    if operator not in OPERATORS:
        raise ValueError(f"不支持的预警算子: {operator}")
    if operator in {"gte", "increase"}:
        return observed >= threshold
    if operator == "gt":
        return observed > threshold
    if operator == "decrease":
        return observed <= -threshold
    return observed <= threshold


class RuleBasedWarningModel:
    """按轮次严格递增评估规则的预警模型（内部保存连续窗口计数）。"""

    def __init__(
        self, config: WarningConfig, *, extractor: FeatureExtractor | None = None
    ) -> None:
        self.config = config
        self.extractor = extractor or FeatureExtractor(config)
        self._consecutive: dict[str, int] = {}
        self._last_round: int | None = None

    def reset(self) -> None:
        self._consecutive.clear()
        self._last_round = None

    def _feature_for(
        self, features: Sequence[FeatureVector], metric: str
    ) -> FeatureVector | None:
        keys = {feature.metric_key for feature in features}
        try:
            key = resolve_metric_key({name: 0.0 for name in keys}, metric)
        except ValueError:
            return None
        for feature in features:
            if feature.metric_key == key:
                return feature
        return None

    def _condition_evidence(
        self,
        condition: RuleCondition,
        feature: FeatureVector,
    ) -> ConditionEvidence:
        common = {
            "feature": condition.feature,
            "operator": condition.operator,
            "threshold": condition.threshold,
            "threshold_source": condition.threshold_source,
        }
        if condition.operator not in OPERATORS:
            return ConditionEvidence(
                **common,
                status="unavailable",
                note=f"不支持的算子 {condition.operator}",
            )
        if condition.threshold_source != "configured" and not self.config.baseline:
            return ConditionEvidence(
                **common,
                status="threshold_unavailable",
                note="阈值声明为基线来源，但配置未提供 baseline",
            )
        if condition.feature in feature.undefined_features:
            return ConditionEvidence(
                **common,
                status="threshold_unavailable",
                note=f"特征 {condition.feature} 未定义或基线尺度不可用，不按 0 处理",
            )
        observed = feature.get(condition.feature)
        if observed is None:
            return ConditionEvidence(
                **common,
                status="unavailable",
                note=f"特征 {condition.feature} 在当前窗口不可得",
            )
        hit = compare(condition.operator, observed, condition.threshold)
        return ConditionEvidence(
            **common,
            observed=observed,
            status="hit" if hit else "miss",
            note="条件命中" if hit else "条件未命中",
        )

    def _evaluate_rule(
        self, rule: WarningRule, features: Sequence[FeatureVector]
    ) -> RuleEvidence:
        feature = self._feature_for(features, rule.metric)
        evidence = RuleEvidence(
            rule_id=rule.rule_id,
            metric_key=feature.metric_key if feature else rule.metric,
            risk_level=rule.risk_level,
            required_consecutive_windows=rule.min_consecutive_windows,
            threshold_sources=sorted(
                {condition.threshold_source for condition in rule.conditions()}
            ),
        )
        if feature is None:
            evidence.reasons.append(f"找不到规则声明的指标 {rule.metric}")
            self._consecutive[rule.rule_id] = 0
            return evidence
        if feature.status != "valid":
            evidence.reasons.append(
                f"{feature.status}: 有效观测 {feature.valid_observations}/{feature.window_size}，窗口不足"
            )
            self._consecutive[rule.rule_id] = 0
            return evidence

        evidence.feature_snapshot = {
            name: feature.get(name)
            for name in (
                "level", "mean", "variance", "ac1", "trend_slope", "change",
                *self.config.baseline.keys(),
            )
        }
        conditions = rule.conditions()
        for condition in conditions:
            target = feature
            if condition.metric_key is not None:
                alternate = self._feature_for(features, condition.metric_key)
                if alternate is None:
                    evidence.conditions.append(
                        ConditionEvidence(
                            feature=condition.feature,
                            operator=condition.operator,
                            threshold=condition.threshold,
                            threshold_source=condition.threshold_source,
                            status="unavailable",
                            note=f"找不到指标 {condition.metric_key}",
                        )
                    )
                    continue
                target = alternate
            evidence.conditions.append(self._condition_evidence(condition, target))

        hit = bool(conditions) and all(
            item.status == "hit" for item in evidence.conditions
        ) and len(evidence.conditions) == len(conditions)
        consecutive = self._consecutive.get(rule.rule_id, 0) + 1 if hit else 0
        self._consecutive[rule.rule_id] = consecutive
        evidence.consecutive_windows = consecutive
        evidence.triggered = consecutive >= rule.min_consecutive_windows

        for item in evidence.conditions:
            if item.status != "hit":
                evidence.reasons.append(f"{item.feature}: {item.status}（{item.note}）")
        if hit and not evidence.triggered:
            evidence.reasons.append(
                f"连续命中 {consecutive}/{rule.min_consecutive_windows} 个窗口，尚未达到要求"
            )
        if rule.risk_level not in RISK_SCORES:
            evidence.reasons.append(f"未知风险等级 {rule.risk_level}，不参与评级")
            evidence.triggered = False
        return evidence

    def evaluate(
        self,
        features: Sequence[FeatureVector],
        *,
        round: int,
        run_id: str | None = None,
    ) -> WarningResult:
        """评估一轮；``round`` 必须严格递增，保证连续窗口状态不被未来数据污染。"""
        if self._last_round is not None and round <= self._last_round:
            raise ValueError("预警评估轮次必须严格递增；不得用未来数据回写历史结果")
        self._last_round = round

        evidences = [self._evaluate_rule(rule, features) for rule in self.config.rules]
        triggered = [
            evidence
            for evidence in evidences
            if evidence.triggered and evidence.risk_level in RISK_SCORES
        ]
        triggered_rules = [evidence.rule_id for evidence in triggered]
        level = (
            max((RiskLevel(evidence.risk_level) for evidence in triggered),
                key=lambda item: RISK_SCORES[item.value])
            if triggered
            else RiskLevel.NONE
        )
        all_insufficient = bool(features) and all(
            feature.status != "valid" for feature in features
        )
        status = (
            "insufficient_history"
            if all_insufficient
            else ("ok" if triggered_rules else "no_trigger")
        )

        feature_values: dict[str, float] = {}
        for feature in features:
            feature_values.update(feature.flat_values())
        reasons: list[str] = []
        for evidence in evidences:
            reasons.extend(f"[{evidence.rule_id}] {reason}" for reason in evidence.reasons)
        if status == "insufficient_history":
            reasons.append("所有指标窗口不足，未产生风险判定")
        if status == "no_trigger":
            reasons.append("当前观测未命中任何规则的完整触发条件")

        valid_ratio = (
            min(
                1.0,
                sum(
                    min(1.0, feature.valid_observations / feature.window_size)
                    for feature in features
                )
                / len(features),
            )
            if features
            else 0.0
        )
        consecutive_ratio = (
            min(
                1.0,
                max(
                    evidence.consecutive_windows
                    / evidence.required_consecutive_windows
                    for evidence in triggered
                ),
            )
            if triggered
            else 0.0
        )
        return WarningResult(
            warning_id=warning_result_id(
                run_id=run_id,
                round=round,
                model_version=self.config.warning_model_version,
                threshold_version=self.config.threshold_config_version,
                triggered_rules=triggered_rules,
                status=status,
            ),
            run_id=run_id,
            round=round,
            status=status,
            risk_score=RISK_SCORES[level.value],
            risk_level=level,
            triggered_rules=triggered_rules,
            feature_values=feature_values,
            features=list(features),
            rule_evidence=evidences,
            reasons=reasons,
            warning_model_version=self.config.warning_model_version,
            threshold_config_version=self.config.threshold_config_version,
            evidence_sufficiency=builtins.round(
                valid_ratio * (consecutive_ratio or 1.0), 6
            ),
            metric_ref=features[0].metric_key if features else None,
        )

    def evaluate_timeseries(
        self,
        series: PolarizationTimeSeries,
        *,
        run_id: str | None = None,
        up_to_round: int | None = None,
    ) -> list[WarningResult]:
        """逐轮提取特征并评估，返回一个不含未来信息的预警序列。"""
        self.reset()
        last_round = (
            up_to_round if up_to_round is not None else series.snapshot_rounds[-1]
        )
        results: list[WarningResult] = []
        for snapshot_round in series.snapshot_rounds:
            if snapshot_round > last_round:
                break
            features = self.extractor.extract_round(series, up_to_round=snapshot_round)
            results.append(
                self.evaluate(features, round=snapshot_round, run_id=run_id)
            )
        return results


__all__ = ["RISK_SCORES", "OPERATORS", "RuleBasedWarningModel", "compare"]
