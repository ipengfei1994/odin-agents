"""治理型 agent。

它观察群体是否越线，再按代价决定能不能动手：

- 低代价预警：直接治理。
- 高代价预警：先有治理预测，再有代价判断，然后才执行。
- 已经大规模极化：即使代价低，也先做治理预测，再判断代价，然后才执行。

预测和判断由 support 提供。默认的规则支持用最近两个观测做线性外推，
外推结果仍不低于预警线才批准。这不是语言模型。没有预测或判断时，动作会被留下，
不会被记成一次已经执行的治理。
"""

from dataclasses import dataclass

import numpy as np

from .dynamics import apply_delta
from .metrics import extreme_rate, joint_rate


@dataclass(frozen=True)
class Prediction:
    value: float


@dataclass(frozen=True)
class CostJudgment:
    approve: bool
    reason: str


@dataclass
class GovernanceDecision:
    step: int
    level: str
    cost: str
    executed: bool
    stage: str
    reason: str
    predicted: float | None
    touched: int


class RuleSupport:
    """没有语言认知时的治理预测和代价判断。"""

    def __init__(self, alert_threshold):
        self.alert_threshold = float(alert_threshold)

    def predict(self, history):
        if len(history) < 2:
            return None
        previous, last = float(history[-2]), float(history[-1])
        return Prediction(last + (last - previous))

    def judge(self, history, prediction, cost):
        if prediction.value >= self.alert_threshold:
            return CostJudgment(True, f"外推后仍不低于预警线，代价为{cost}，批准执行")
        return CostJudgment(False, "外推后回到预警线以下，不执行")


class GovernanceAgent:
    def __init__(self, cfg, support=None):
        block = cfg["governance"]
        self.enabled = bool(block["enabled"])
        self.watch = str(block["watch"])
        self.alert = float(block["alert_threshold"])
        self.mass = float(block["mass_threshold"])
        self.cost = str(block["cost"])
        self.strength = float(block["direct_strength"])
        self.max_fraction = float(block["max_fraction"])
        self.extreme_threshold = float(cfg["metrics"]["extreme_threshold"])
        self.joint_threshold = float(cfg["metrics"]["joint_threshold"])
        self.support = support if support is not None else RuleSupport(self.alert)
        self.history = []

    def observe(self, opinions, step):
        if not self.enabled:
            return None
        value = _watch_value(
            opinions, self.watch, self.extreme_threshold, self.joint_threshold,
        )
        self.history.append(value)
        level = _classify(value, self.alert, self.mass)
        if level == "calm":
            return self._decision(step, level, "observe", False, "未越线，只观察", None)
        if level == "alert" and self.cost == "low":
            return self._approve(step, level, "低代价预警，直接治理", None)
        return self._require_prediction(step, level)

    def _require_prediction(self, step, level):
        prediction = self.support.predict(list(self.history))
        if prediction is None:
            if level == "mass":
                reason = "已大规模极化，先做治理预测，暂不执行"
            else:
                reason = "高代价预警，还没有治理预测，暂不执行"
            return self._decision(step, level, "await_prediction", False, reason, None)
        judgment = self.support.judge(list(self.history), prediction, self.cost)
        predicted = float(prediction.value)
        if judgment is None:
            if level == "mass":
                reason = "治理预测已完成，还没有代价判断，暂不执行"
            else:
                reason = "高代价预警已有预测，还没有判断，暂不执行"
            return self._decision(step, level, "await_judgment", False, reason, predicted)
        if not judgment.approve:
            return self._decision(step, level, "rejected", False, judgment.reason, predicted)
        if level == "mass":
            reason = "已大规模极化：预测完成后已判断代价，执行治理"
        else:
            reason = "高代价预警：预测和判断都已完成，执行治理"
        return self._approve(step, level, reason, predicted)

    def _approve(self, step, level, reason, predicted):
        if self.strength <= 0.0 or self.max_fraction <= 0.0:
            return self._decision(
                step, level, "approved_no_dose", False, reason + "；剂量为 0，不改意见", predicted,
            )
        return self._decision(step, level, "direct", True, reason, predicted)

    def _decision(self, step, level, stage, executed, reason, predicted):
        return GovernanceDecision(step, level, self.cost, executed, stage, reason, predicted, 0)

    def nudge(self, opinions, max_delta):
        """把最极端的一小部分人向中立拉近。只在决策已经允许执行时调用。"""
        opinions = np.asarray(opinions, dtype=float)
        n = opinions.shape[0]
        count = int(round(self.max_fraction * n))
        if count <= 0 or self.strength <= 0.0 or n == 0:
            return opinions, np.zeros(n, dtype=bool), 0
        count = min(count, n)
        score = np.max(np.abs(opinions), axis=1)
        if count == n:
            picked = np.arange(n)
        else:
            picked = np.argpartition(score, -count)[-count:]
        delta = np.zeros_like(opinions)
        delta[picked] = -self.strength * opinions[picked]
        updated, capped = apply_delta(opinions, delta, max_delta)
        return updated, capped, int(picked.size)


def _watch_value(opinions, watch, extreme_threshold, joint_threshold):
    """被观察的是越线人数比例，不是意见均值。"""
    if watch == "joint":
        return joint_rate(opinions, joint_threshold)
    if watch == "extreme":
        return extreme_rate(opinions, extreme_threshold)
    raise ValueError(f"governance.watch 必须是 joint 或 extreme，收到 {watch!r}")


def _classify(value, alert, mass):
    if value >= mass:
        return "mass"
    if value >= alert:
        return "alert"
    return "calm"
