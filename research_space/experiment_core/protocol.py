"""实验规格：条件矩阵、配对 seed 运行计划、配置校验与参数登记。

设计依据：v0.2 §8 / §9 / §10 / §11、v0.3 §24.2 / §26.4 / §27 / §28 / §31。
本模块只定义「跑什么」，不执行仿真、不落盘仿真结果。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from odin_foundation.experiments import make_run_id
from odin_foundation.utilities.hashing import content_hash, sha256_file

CONFIG_VERSION = "odin_experiment.config.v1"

AGENT_BACKENDS = ("A0_rule", "A1_llm_behavior", "A2_llm_cognition")
IMPLEMENTED_BACKENDS = ("A0_rule",)
FEED_POLICIES = (
    "F0_chronological", "F1_popularity", "F2_personalized", "F3_diversity",
)
WARNING_POLICIES = ("W_off", "W0_single", "W1_multi_domain", "W2_trend")
GOVERNANCE_POLICIES = (
    "G0_none", "G1_warning_only", "G2_bridge_exposure",
    "G3_cross_issue_bridge", "G4_random_control", "G5_fact_check",
)
MECHANISM_LEVELS = ("ALL", "M0", "M1", "M2", "M3", "M4", "M5")
RUN_SPLITS = ("main", "calibration", "development", "test", "stress")


@dataclass(frozen=True)
class Condition:
    """一个实验处理：一次只允许改变预先声明的处理因素。"""

    condition_id: str
    track: str
    series: str
    scenario_id: str
    agent_backend: str = "A0_rule"
    feed_policy: str = "F0_chronological"
    warning_policy: str = "W_off"
    governance_policy: str = "G0_none"
    mechanism_level: str = "ALL"
    run_split: str = "main"
    overrides: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.agent_backend not in AGENT_BACKENDS:
            raise ValueError(f"未知 Agent 后端：{self.agent_backend}")
        if self.feed_policy not in FEED_POLICIES:
            raise ValueError(f"未知 Feed 策略：{self.feed_policy}")
        if self.warning_policy not in WARNING_POLICIES:
            raise ValueError(f"未知预警策略：{self.warning_policy}")
        if self.governance_policy not in GOVERNANCE_POLICIES:
            raise ValueError(f"未知治理策略：{self.governance_policy}")
        if self.mechanism_level not in MECHANISM_LEVELS:
            raise ValueError(f"未知消融层级：{self.mechanism_level}")
        if self.run_split not in RUN_SPLITS:
            raise ValueError(f"未知运行切分：{self.run_split}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "condition_id": self.condition_id,
            "track": self.track,
            "series": self.series,
            "scenario_id": self.scenario_id,
            "agent_backend": self.agent_backend,
            "feed_policy": self.feed_policy,
            "warning_policy": self.warning_policy,
            "governance_policy": self.governance_policy,
            "mechanism_level": self.mechanism_level,
            "run_split": self.run_split,
            "overrides": dict(self.overrides),
        }

    @property
    def blocking_reasons(self) -> list[str]:
        reasons: list[str] = []
        if self.agent_backend not in IMPLEMENTED_BACKENDS:
            reasons.append(
                f"{self.agent_backend} 需要注入 LLM client 并冻结 prompt/模型版本；"
                "当前未提供，禁止静默退化为规则 Agent"
            )
        if self.governance_policy == "G5_fact_check":
            reasons.append(
                "G5 只记录信息类动作；事实核查与来源说明尚未接入状态/记忆模型，"
                "不得据此声称意见干预效果"
            )
        return reasons


@dataclass(frozen=True)
class RunPlan:
    """独立实验单位：``scenario_id + condition_id + seed`` 的一次完整 Run。"""

    run_id: str
    condition: Condition
    seed: int
    pair_id: str
    out_dir: Path
    fingerprint: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "condition": self.condition.to_dict(),
            "seed": self.seed,
            "pair_id": self.pair_id,
            "out_dir": self.out_dir.as_posix(),
            "fingerprint": self.fingerprint,
        }


def load_config(path: str | Path) -> dict[str, Any]:
    file = Path(path)
    data = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"实验配置顶层必须是对象：{file}")
    return data


def validate_experiment_config(config: Mapping[str, Any]) -> list[str]:
    """返回错误信息列表；为空表示规格可用。"""
    errors: list[str] = []
    for key in ("config_version", "track", "master_seed", "seeds", "n_rounds", "conditions"):
        if key not in config:
            errors.append(f"缺少必填字段 {key}")
    if config.get("config_version") != CONFIG_VERSION:
        errors.append(f"config_version 应为 {CONFIG_VERSION}")
    seeds = config.get("seeds")
    if not isinstance(seeds, list) or not seeds or len(set(map(str, seeds))) != len(seeds):
        errors.append("seeds 必须是非空且不重复的整数列表")
    if not isinstance(config.get("n_rounds"), int) or int(config.get("n_rounds", 0)) < 2:
        errors.append("n_rounds 必须是 >= 2 的整数")
    conditions = config.get("conditions")
    if not isinstance(conditions, list) or not conditions:
        errors.append("conditions 必须是非空列表")
    else:
        seen: set[str] = set()
        for index, row in enumerate(conditions):
            try:
                condition = condition_from_dict(row, str(config.get("track", "")))
            except (ValueError, KeyError, TypeError) as exc:
                errors.append(f"conditions[{index}] 非法：{exc}")
                continue
            if condition.condition_id in seen:
                errors.append(f"重复 condition_id：{condition.condition_id}")
            seen.add(condition.condition_id)
    return errors


def condition_from_dict(row: Mapping[str, Any], track: str) -> Condition:
    payload = dict(row)
    payload.setdefault("track", track)
    payload.setdefault("series", "main")
    payload.setdefault("scenario_id", "single-scenario")
    known = {
        "condition_id", "track", "series", "scenario_id", "agent_backend",
        "feed_policy", "warning_policy", "governance_policy",
        "mechanism_level", "run_split", "overrides",
    }
    unknown = sorted(set(payload) - known)
    if unknown:
        raise ValueError(f"条件含未知字段 {unknown}")
    return Condition(**payload)


def build_conditions(config: Mapping[str, Any]) -> list[Condition]:
    return [
        condition_from_dict(row, str(config["track"]))
        for row in config["conditions"]
    ]


def build_run_plans(
    config: Mapping[str, Any],
    conditions: Sequence[Condition],
    output_root: str | Path,
    *,
    components: Mapping[str, str] | None = None,
) -> list[RunPlan]:
    """同 seed 的对照组共享 ``pair_id``，从同一输入快照分叉。"""
    root = Path(output_root)
    comps = dict(components or {})
    plans: list[RunPlan] = []
    for condition in conditions:
        for seed in [int(item) for item in config["seeds"]]:
            identity = {
                "track": config["track"],
                "scenario_id": condition.scenario_id,
                "condition": condition.to_dict(),
                "seed": seed,
                "master_seed": config["master_seed"],
                "config_version": config["config_version"],
            }
            run_id = make_run_id(identity, seed=seed, components=comps)
            fingerprint = content_hash(identity, length=16)
            pair_id = f"{condition.scenario_id}:{seed}"
            out_dir = (
                root / str(config["track"]) / condition.scenario_id
                / condition.condition_id / f"run_{seed}"
            )
            plans.append(RunPlan(run_id, condition, seed, pair_id, out_dir, fingerprint))
    return plans


def mechanism_overrides(level: str, base: Mapping[str, Any]) -> dict[str, Any]:
    """v0.3 §24.2 的 M0–M5 逐层消融：每层只多打开一个算子。"""
    result = dict(base)
    result.update({
        "attraction": 0.0 if level == "M0" else float(base.get("attraction", 0.35)),
        "confidence": 1.0 if level in ("M0", "M1") else float(base.get("confidence", 0.45)),
        "stubborn_fraction": 0.0 if level in ("M0", "M1", "M2")
        else float(base.get("stubborn_fraction", 0.10)),
        "repulsion": 0.0 if level in ("M0", "M1", "M2", "M3")
        else float(base.get("repulsion", 0.05)),
        "coupling": 0.0 if level in ("M0", "M1", "M2", "M3", "M4")
        else float(base.get("coupling", 0.05)),
        "noise": 0.0 if level != "M5" else float(base.get("noise", 0.002)),
    })
    return result


def file_hashes(paths: Sequence[Path], root: Path) -> list[dict[str, Any]]:
    """输出完整性清单；不存在的路径明确记为 missing，不伪造哈希。"""
    rows: list[dict[str, Any]] = []
    for path in paths:
        exists = path.is_file()
        rows.append({
            "path": path.relative_to(root).as_posix() if root in path.parents else path.as_posix(),
            "exists": exists,
            "bytes": path.stat().st_size if exists else None,
            "sha256": sha256_file(path) if exists else None,
        })
    return rows


def write_parameter_registry(rows: Sequence[Mapping[str, Any]], path: Path) -> None:
    """参数来源登记：每行必须有 source_type，纯虚拟线禁用 empirically_calibrated。"""
    from odin_foundation.io import write_csv, write_jsonl

    required = ("parameter_id", "definition", "source_type")
    for index, row in enumerate(rows):
        missing = [key for key in required if key not in row]
        if missing:
            raise ValueError(f"parameter_registry[{index}] 缺少 {missing}")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_jsonl(path.with_suffix(".jsonl"), [dict(row) for row in rows], atomic=True)
    columns = sorted({key for row in rows for key in row})
    write_csv(path.with_suffix(".csv"), [dict(row) for row in rows], fieldnames=columns)
