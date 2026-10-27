# -*- coding: utf-8 -*-
"""参数、配置与配置空间定义（baseline v1）。

本模块是 baseline v1 的"唯一参数事实来源"：协议文档（stage0/S0-02）中的每一个
数值都必须能在这里找到同名常量。任何新增口径都应先改这里、再改文档。

命名约定
--------
config_id = "{mode}_{placement}_b{beta:03d}_t{tau:02d}"
    mode      : none | noadv | placebo | direct | cross
    placement : ba（不布点） | random | hub
    beta      : beta_gov * 1000（三位整数，便于排序）
    tau       : 预热步数（none/noadv/placebo 记 00）
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace, asdict, fields
from itertools import product

MODEL_VERSION = "g3-baseline-v1.0.0"

# ---------------------------------------------------------------- 模型参数


@dataclass(frozen=True)
class Params:
    """模型参数。来源列见 stage0/S0-02_实验协议_v1.md 表 2-1。"""

    # --- 规模与拓扑（文档 §4.1 固定值）
    N: int = 500
    network: str = "ba"          # 基础网络：无标度 BA(m=3)
    ba_m: int = 3
    homophily: float = 0.85      # 跨立场边的同配重连概率（回声室强度，v1 新增口径）

    # --- 文档给定机制参数（appendix A / §4.1）
    rho: float = 0.6             # 两维相关强度（初值生成用）
    kappa: float = 0.8           # 个体内部维度耦合强度
    eps: float = 0.35            # 有界置信半径
    beta_adv: float = 0.15       # 恶意源占比
    theta: float = 0.25          # 心理抗拒阈值（敏感维）
    alpha: float = 0.08          # 意见更新率
    reactance: float = 0.12      # 抗拒回推强度
    steps: int = 150             # 演化步数

    # --- v1 新增口径（文档未给出，本阶段显式声明，见协议 §2.4）
    w_src: float = 1.5           # 恶意源强制广播的等效权重（相对普通邻居 1.0）
    w_gov: float = 0.35          # 治理源单期说服权重（软性介入，标定见协议 §2.4）
    adv_dims: tuple = (0,)       # 恶意源攻击维：默认只打敏感维（dim0）
    lam_trust: float = 0.75      # 关联维对齐后抗拒阈值的放宽量（0.75 => θ_eff 覆盖全域）
    lam_social: float = 0.50     # 局部治理覆盖对回推强度的指数衰减系数
    tau_ext: float = 0.60        # 单维极端阈值 |x_dim0| >= tau_ext
    delta_backfire: float = 0.01  # 短期反噬判据：逐点超额 >= 1% 总体
    tau_alert: float = 0.55      # 联合预警阈值（J >= tau_alert）
    tau_event: float = 0.80      # 极化事件阈值（J >= tau_event）

    # --- 场景（初值/恶意源时点/干预窗口）
    init: str = "bimodal"        # bimodal（双峰初值）| moderate（渐进极化初值）
    init_mu: float = 0.45        # bimodal: 各峰中心 |x_dim0|（对锚校准，见协议 §2.5）
    init_sigma: float = 0.22     # bimodal: 峰内标准差 / moderate: 初始离散度
    init_noise_dim1: float = 0.10  # 关联维噪声
    adv_start: int = 0           # 恶意源开始强制广播的步
    adv_ramp: int = 0            # >0：恶意源在 adv_start 之后 adv_ramp 步内分批激活
    gov_stop: int = -1           # <0 表示全程治理；>=0 表示该步起停止干预

    @property
    def tau_joint(self) -> float:
        """联合极端阈值：对角线等值口径 sqrt(2)*tau_ext。

        含义：沿对角线 x=(a,a) 时，两维同时达到单维极端阈值的最小模长。
        """
        return math.sqrt(2.0) * self.tau_ext

    def to_dict(self) -> dict:
        d = asdict(self)
        d["tau_joint"] = self.tau_joint
        d["model_version"] = MODEL_VERSION
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Params":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


# ---------------------------------------------------------------- 场景

SCENARIOS: dict[str, dict] = {
    # S1 双峰极化初值：与文档 appendix A 同构，用于复现/检验结论 1-4
    "polarized": {"init": "bimodal", "init_mu": 0.45, "init_sigma": 0.22, "steps": 150},
    # S2 渐进极化初值：初值温和，恶意源逐步推高，用于预警提前量（结论 5）
    "progressive": {"init": "bimodal", "init_mu": 0.35, "init_sigma": 0.15,
                    "steps": 250, "adv_ramp": 120},
    # S3 停投恢复：治理在 gov_stop 步撤出，用于 recovery 指标
    "recovery": {"init": "bimodal", "init_mu": 0.45, "init_sigma": 0.22,
                 "steps": 200, "gov_stop": 100},
}


def scenario_params(name: str, **overrides) -> "Params":
    """按场景名构造参数集（场景覆盖 + 显式覆盖）。"""
    if name not in SCENARIOS:
        raise KeyError(f"unknown scenario: {name}")
    kw = dict(SCENARIOS[name])
    kw.update(overrides)
    return Params(**kw)


# ---------------------------------------------------------------- 配置


@dataclass(frozen=True)
class Config:
    """单次运行的治理配置（不含 seed）。"""

    mode: str                 # none | noadv | placebo | direct | cross
    placement: str = "ba"     # ba | random | hub
    beta_gov: float = 0.0
    tau: int = 0              # cross 模式的切换步（其余模式记 0）

    @property
    def config_id(self) -> str:
        b = int(round(self.beta_gov * 1000))
        return f"{self.mode}_{self.placement}_b{b:03d}_t{self.tau:02d}"

    def to_dict(self) -> dict:
        return {
            "config_id": self.config_id,
            "mode": self.mode,
            "placement": self.placement,
            "beta_gov": self.beta_gov,
            "tau": self.tau,
        }


# 文档 appendix A：24 组治理网格 = 2 模式 × 2 布点 × 3 剂量 × 2 预热
GRID_MODES = ("direct", "cross")
GRID_PLACEMENTS = ("random", "hub")
GRID_BETAS = (0.05, 0.10, 0.20)
GRID_TAUS = (30, 60)

# 3 组基线（对照）
BASE_CONFIGS = (
    Config("none", "ba", 0.0, 0),        # 无治理（恶意源开）——主对照
    Config("noadv", "ba", 0.0, 0),       # 无敌意源、无治理——机制退化对照
    Config("placebo", "random", 0.20, 0),  # 随机话术/附和注入——任何介入都有效？
)


def grid_configs() -> list[Config]:
    """返回 24 组治理配置（顺序固定，保证 config_id 与输出行序可复现）。"""
    out = []
    for mode, placement, beta, tau in product(
        GRID_MODES, GRID_PLACEMENTS, GRID_BETAS, GRID_TAUS
    ):
        out.append(Config(mode, placement, beta, tau))
    return out


def all_configs() -> list[Config]:
    return list(BASE_CONFIGS) + grid_configs()


# 扩大重复阶段选定的代表性配置（协议 §5.2）
def replicate_configs() -> list[Config]:
    by_id = {c.config_id: c for c in all_configs()}
    ids = [
        "none_ba_b000_t00",
        "noadv_ba_b000_t00",
        "placebo_random_b200_t00",
        "direct_random_b100_t60",
        "cross_random_b100_t60",
        "direct_random_b200_t60",
        "cross_random_b200_t60",
        "direct_hub_b200_t60",
        "cross_hub_b200_t60",
        "cross_random_b200_t30",
        "cross_random_b200_t90",
        "cross_random_b200_t120",
        "direct_random_b050_t60",
        "cross_random_b050_t60",
    ]
    # 预热扫描用的额外配置（tau 不限于网格的 {30,60}）
    for tau in (90, 120):
        c = Config("cross", "random", 0.20, tau)
        by_id[c.config_id] = c
    return [by_id[i] for i in ids]


def scenario_configs() -> list[Config]:
    """渐进极化（预警探针）与停投恢复（recovery 探针）两族配置。"""
    return [
        Config("none", "ba", 0.0, 0),
        Config("direct", "random", 0.20, 60),
        Config("cross", "random", 0.20, 60),
    ]


# ---------------------------------------------------------------- 路径

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]      # baseline/
DATA = ROOT / "data"
LOGS = ROOT / "logs"
CONFIGS = ROOT / "configs"
for _p in (DATA, LOGS, CONFIGS):
    _p.mkdir(parents=True, exist_ok=True)
