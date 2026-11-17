"""M11：实验设计配置（独立于 M01 根配置与 M10 策略清单）。

M01 根配置决定「仿真世界怎么演化」，M10 ``loop_config.yaml`` 决定「有哪些
策略插件」，本文件决定「跑哪些组、哪些 seed、多少轮、导出到哪里、如何比较」。
三者分离的哈希都会写进 ``experiment_manifest``。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from odin_social.inputs.manifest import sha256_text


class ArmDesign(BaseModel):
    """一个实验组；``control`` 组使用 no_op，且必须与治理组从同一 S0 复制。"""

    model_config = ConfigDict(extra="forbid")

    arm_id: str = Field(min_length=1)
    policy_id: str = Field(min_length=1)
    role: Literal["control", "treatment"] = "treatment"
    trigger_on: str | None = None  # 可选：实验设计层覆盖策略触发条件，写入 manifest
    parameters: dict[str, Any] | None = None  # 可选：覆盖策略剂量等参数，写入 manifest
    description: str | None = None


class ExperimentDesign(BaseModel):
    """一次对照实验的完整设计。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0", min_length=1)
    design_id: str = Field(min_length=1)
    rounds: int | None = Field(default=None, ge=1)
    seeds: list[int] = Field(default_factory=list)
    repeat_count: int = Field(default=1, ge=1)
    master_seed: int = 2026
    loop_config: str = "configs/governance/loop_config.yaml"
    runtime_config: str | None = None
    # 每轮由多少 Agent 产生社交动作：single = Sprint 6 单行动者口径，all = 全员行动
    agent_act_mode: Literal["single", "all"] = "single"
    arms: list[ArmDesign] = Field(min_length=2)
    # 默认单次实验只执行一种治理策略；历史链路验收设计可显式放开多策略同跑。
    allow_multi_treatment: bool = False
    primary_metric: str = "polarization_score.score"
    feedback_window_steps: int = Field(default=0, ge=0)
    reward_weights: dict[str, float] | None = None
    output_dir: str = "data/output/sprint6"
    effective_offset: int = Field(default=1, ge=0)
    design_hash: str | None = None
    source_path: str | None = None

    @model_validator(mode="after")
    def check_arms(self) -> "ExperimentDesign":
        ids = [arm.arm_id for arm in self.arms]
        if len(ids) != len(set(ids)):
            raise ValueError("arm_id 必须唯一")
        controls = [arm for arm in self.arms if arm.role == "control"]
        if len(controls) != 1:
            raise ValueError("必须恰好有一个 control 组")
        if controls[0].policy_id != "no_op":
            raise ValueError("control 组必须装配 no_op 策略")
        if any(arm.trigger_on not in (None, "warning", "always", "round") for arm in self.arms):
            raise ValueError("trigger_on 只能是 warning / always / round")
        if self.seeds and len(self.seeds) != len(set(self.seeds)):
            raise ValueError("seeds 必须互不相同")
        return self

    @property
    def control_arm_id(self) -> str:
        return next(arm.arm_id for arm in self.arms if arm.role == "control")

    @property
    def arm_ids(self) -> list[str]:
        return [arm.arm_id for arm in self.arms]

    def seed_list(self, experiment_repeat_count: int) -> list[int]:
        return list(self.seeds) if self.seeds else []

    def select_arms(self, policy_id: str | None = None) -> "ExperimentDesign":
        """单次实验只执行一种治理策略：control + 1 个 treatment。

        设计文件可以登记全部策略（便于统一版本管理），但一次运行只允许一个
        处理组，避免把不同作用点的策略混在同一次对照里。
        """
        treatments = [arm for arm in self.arms if arm.role == "treatment"]
        if policy_id is None:
            if len(treatments) <= 1 or self.allow_multi_treatment:
                return self
            available = sorted({arm.policy_id for arm in treatments})
            raise ValueError(
                f"设计 {self.design_id} 登记了 {len(treatments)} 个治理策略 {available}；"
                "单次实验只执行一种策略，请用 --policy-id 指定"
            )
        matched = [
            arm
            for arm in treatments
            if policy_id in (arm.policy_id, arm.arm_id)
        ]
        if not matched:
            available = sorted({arm.policy_id for arm in treatments})
            raise ValueError(
                f"设计 {self.design_id} 没有 policy_id/arm_id = {policy_id} 的治理组；"
                f"可选: {available}"
            )
        if len(matched) > 1:
            raise ValueError(
                f"policy_id={policy_id} 命中多个治理组 "
                f"{[arm.arm_id for arm in matched]}，请改用 arm_id 指定"
            )
        keep = {self.control_arm_id, matched[0].arm_id}
        return self.model_copy(
            update={"arms": [arm for arm in self.arms if arm.arm_id in keep]}
        )

    def to_manifest(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"design_hash", "source_path"})


def load_experiment_design(
    path: str | Path,
    project_root: str | Path | None = None,
) -> ExperimentDesign:
    """读取并校验实验设计文件，同时登记文件原文哈希。"""
    candidate = Path(path).expanduser()
    if not candidate.is_absolute() and project_root is not None:
        candidate = Path(project_root) / candidate
    candidate = candidate.resolve()
    if not candidate.is_file():
        raise FileNotFoundError(f"实验设计文件不存在: {candidate}")
    raw_text = candidate.read_text(encoding="utf-8")
    payload = yaml.safe_load(raw_text) or {}
    if not isinstance(payload, dict):
        raise ValueError("实验设计文件顶层必须是映射")
    design = ExperimentDesign.model_validate(payload)
    return design.model_copy(
        update={
            "design_hash": sha256_text(raw_text),
            "source_path": str(candidate),
        }
    )


__all__ = ["ArmDesign", "ExperimentDesign", "load_experiment_design"]  # select_arms 为 ExperimentDesign 方法
