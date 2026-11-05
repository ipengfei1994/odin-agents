"""事件和信息。消息立场不是居民自己的意见向量。

数值型 agent 先做基础判断：信不信任、距离近不近、这条信息实际讨论了哪些维度。
认知型 agent 如果出场，只能改“接不接受、改哪些维度”，不能直接写新的意见数字。
没被讨论的维度不会因为这条信息发生变化。
"""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Information:
    info_id: str
    step: int
    source_id: str
    stance: tuple
    discussed: tuple
    severity: float


@dataclass(frozen=True)
class InformationJudgment:
    agent_index: int
    info_id: str
    accept_dims: tuple
    by: str
    reason: str


def informations_from_config(cfg):
    n_dims = int(cfg["dynamics"]["n_dims"])
    items = []
    for raw in cfg["information"]["items"] or []:
        stance = tuple(float(value) for value in raw["stance"])
        if len(stance) != n_dims:
            raise ValueError(f"信息 {raw.get('id')!r} 的 stance 长度必须等于 n_dims={n_dims}")
        if any(abs(value) > 1.0 for value in stance):
            raise ValueError(f"信息 {raw.get('id')!r} 的 stance 必须落在 [-1, 1]")
        discussed = tuple(int(dim) for dim in raw["discussed"])
        if len(set(discussed)) != len(discussed) or any(dim < 0 or dim >= n_dims for dim in discussed):
            raise ValueError(f"信息 {raw.get('id')!r} 的 discussed 有重复或越界")
        severity = float(raw.get("severity", 0.0))
        if not 0.0 <= severity <= 1.0:
            raise ValueError(f"信息 {raw.get('id')!r} 的 severity 必须在 [0, 1]")
        step = int(raw["step"])
        if step < 0:
            raise ValueError(f"信息 {raw.get('id')!r} 的 step 不能为负")
        items.append(Information(
            info_id=str(raw["id"]),
            step=step,
            source_id=str(raw.get("source", "")),
            stance=stance,
            discussed=discussed,
            severity=severity,
        ))
    if len({item.info_id for item in items}) != len(items):
        raise ValueError("information.items 的 id 有重复")
    return items


class NumericalAgents:
    """每个居民都是一个数值型 agent。这里是他们共用的规则行为。

    邻居之间的意见更新仍由动力学函数完成。这一层额外负责基础的事件和信息判断，
    以及把判断结果收成意见增量。增量仍受固执度和单步上限约束。
    """

    def __init__(self, cfg):
        self.floor = float(cfg["information"]["credibility_floor"])
        self.alpha = float(cfg["dynamics"]["alpha"])

    def judge(self, opinions, trust, epsilon, informations):
        opinions = np.asarray(opinions, dtype=float)
        judgments = []
        for info in informations:
            for index in range(opinions.shape[0]):
                credible = float(trust[index]) + info.severity >= self.floor
                dims = []
                if credible:
                    for dim in info.discussed:
                        distance = abs(info.stance[dim] - opinions[index, dim])
                        if distance <= float(epsilon[index]):
                            dims.append(dim)
                if not credible:
                    reason = "信任与事件强度都不够，数值型拒绝"
                elif not info.discussed:
                    reason = "信息没有标明讨论的意见维度"
                elif not dims:
                    reason = "讨论维度上的立场距离超出有界信任，数值型拒绝"
                else:
                    reason = "数值型接受所讨论的维度"
                judgments.append(InformationJudgment(
                    index, info.info_id, tuple(dims), "numerical", reason,
                ))
        return judgments

    def information_delta(self, opinions, judgments, informations, stubbornness):
        opinions = np.asarray(opinions, dtype=float)
        num = np.zeros_like(opinions)
        den = np.zeros_like(opinions)
        by_id = {info.info_id: info for info in informations}
        for item in judgments:
            if not item.accept_dims:
                continue
            info = by_id[item.info_id]
            for dim in item.accept_dims:
                gap = info.stance[dim] - opinions[item.agent_index, dim]
                num[item.agent_index, dim] += gap
                den[item.agent_index, dim] += 1.0
        attraction = np.where(den > 0.0, self.alpha * num / np.maximum(den, 1e-12), 0.0)
        return attraction * (1.0 - np.asarray(stubbornness, dtype=float))[:, None]


def apply_cognitive(judgments, proposals, informations):
    """用认知型的判断替换数值型对同一条信息的接受维度。

    认知型点了信息没有讨论的维度时，这些维度会被丢掉。没有被点到的判断保持数值型原样。
    """
    if not proposals:
        return list(judgments)
    by_id = {info.info_id: info for info in informations}
    position = {(item.agent_index, item.info_id): index for index, item in enumerate(judgments)}
    revised = list(judgments)
    for proposal in proposals:
        key = (int(proposal.agent_index), str(proposal.info_id))
        if key not in position:
            continue
        info = by_id[key[1]]
        allowed = tuple(int(dim) for dim in proposal.accept_dims if int(dim) in info.discussed)
        current = revised[position[key]]
        revised[position[key]] = InformationJudgment(
            current.agent_index, current.info_id, allowed, "cognitive", str(proposal.reason),
        )
    return revised
