# -*- coding: utf-8 -*-
"""stage1 参数、干预配置与路径（唯一参数事实来源）。

与 stage0 的关系
----------------
1. **数值沿用 baseline v1**：N/ε/α/β_adv/θ/κ/ρ/w_src/w_gov/λ_trust 等默认值
   与 `baseline/src/odin_g3/config.py` 完全一致，同一 seed 下逐位可比
   （`tests/test_baseline_parity.py` 钉死）。
2. **新增 3 个机制开关（只新增、不改默认）**：
   - `order`      : 顺序（sensitive_only / related_first / sensitive_first / related_only）
   - `reactance`  : 抗拒机制 on/off（auto = 与 baseline 同规则）
   - `gate`       : 信任门（align = baseline 口径 / open / closed）
3. **新增 1 个参数分解**：`rho_init`（初值相关）与 `rho_couple`（耦合系数）。
   默认 0.6 / 0.6 与 baseline 的单一 `rho` 等价，用于回答 H3 里
   "议题相关性"与"内部耦合"各自贡献多少——baseline 把两者绑在同一个 rho 上，
   不拆开就无法做 H3 的归因。
4. **新增 1 个指标阈值**：`tau_target`（E 首次 ≤ 该值的时间，替代"未定义"）。

命名约定
--------
config_id = 设计层生成的显式字符串（`design.py` 单一来源），形如
    A-cross-b200-t60-random-eqW
    C-B-b200-random
    B-cross-th025-b200-lt075
    D1-cross-r0.6-k0.8
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path

MODEL_VERSION = "g3-stage1-v1.0.0"
PREREG_ID = "S1-v1"

# ---------------------------------------------------------------- 模型参数


@dataclass(frozen=True)
class Params:
    """模型参数。默认值 = baseline v1（见 stage0/S0-02 表 2-1）。

    只允许在 `design.py` 里通过 `dataclasses.replace` 覆盖；任何新增参数都必须
    (a) 写进本文档字符串，(b) 写进 `to_dict()`，(c) 在 `S1-01` 登记来源。
    """

    # --- 规模与拓扑（文档 §4.1 固定值）
    N: int = 500
    network: str = "ba"
    ba_m: int = 3
    homophily: float = 0.85      # 回声室强度（stage0 v1 新增口径）

    # --- 文档给定机制参数（appendix A / §4.1）
    rho_init: float = 0.6        # 两维初值相关强度（stage1 由 rho 拆出）
    rho_couple: float = 0.6      # 跨维耦合中的相关系数（stage1 由 rho 拆出）
    kappa: float = 0.8           # 个体内部维度耦合强度
    eps: float = 0.35            # 有界置信半径
    beta_adv: float = 0.15       # 恶意源占比
    theta: float = 0.25          # 心理抗拒阈值（只作用于敏感维）
    alpha: float = 0.08          # 意见更新率
    reactance: float = 0.12      # 抗拒回推强度
    steps: int = 150             # 演化步数（可被 Config.steps_override 覆盖）

    # --- stage0 v1 显式新增口径
    w_src: float = 1.5           # 恶意源强制广播权重
    w_gov: float = 0.35          # 治理单期说服权重
    adv_dims: tuple = (0,)       # 恶意源攻击维：只打敏感维
    lam_trust: float = 0.75      # 关联维对齐后抗拒阈值的放宽量
    lam_social: float = 0.50     # 局部治理覆盖对回推强度的指数衰减
    tau_ext: float = 0.60        # 单维极端阈值
    delta_backfire: float = 0.01  # 短期反噬判据：逐点超额 >= 1% 总体

    # --- stage1 新增：时间指标
    tau_target: float = 0.50     # E(t) 首次 <= tau_target 记为"降到阈值以下"

    # --- 场景
    init: str = "bimodal"
    init_mu: float = 0.45
    init_sigma: float = 0.22
    init_noise_dim1: float = 0.10
    adv_start: int = 0
    adv_ramp: int = 0
    gov_stop: int = -1
    tau_alert: float = 0.55
    tau_event: float = 0.80

    # ------------------------------------------------------------ 派生量

    @property
    def tau_joint(self) -> float:
        """联合极端阈值：对角线等值口径 sqrt(2)*tau_ext。"""
        return math.sqrt(2.0) * self.tau_ext

    @property
    def rho(self) -> float:
        """兼容别名：baseline 的 rho（= 初值相关；仅用于与阶段 0 对锚）。"""
        return self.rho_init

    # ------------------------------------------------------------ 序列化

    _ROUND = 10

    def to_dict(self) -> dict:
        d = asdict(self)
        for k, v in list(d.items()):
            if isinstance(v, float):
                d[k] = round(v, self._ROUND)
        d["tau_joint"] = round(self.tau_joint, self._ROUND)
        d["model_version"] = MODEL_VERSION
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Params":
        names = {f.name for f in fields(cls)}
        kw = {k: v for k, v in d.items() if k in names}
        if "rho" in d and "rho_init" not in kw:
            kw["rho_init"] = d["rho"]
        if "rho" in d and "rho_couple" not in kw:
            kw["rho_couple"] = d["rho"]
        if isinstance(kw.get("adv_dims"), list):
            kw["adv_dims"] = tuple(kw["adv_dims"])
        return cls(**kw)

    @classmethod
    def from_baseline(cls, base: object) -> "Params":
        """由 baseline Params 构造 stage1 Params（用于 parity 测试与对锚）。"""
        raw = base.to_dict()          # type: ignore[attr-defined]
        raw.pop("model_version", None)
        raw.pop("tau_joint", None)
        rho = raw.pop("rho", 0.6)
        raw["rho_init"] = rho
        raw["rho_couple"] = rho
        return cls.from_dict(raw)

    def to_baseline_kwargs(self) -> dict:
        """反向：给 baseline Params(**kw) 用的 kwargs（rho 合一，去掉新字段）。"""
        from ._baseline import config as base_config

        base_names = {f.name for f in fields(base_config.Params)}
        d = self.to_dict()
        d.pop("model_version", None)
        d.pop("tau_joint", None)
        d["rho"] = self.rho_init
        return {k: v for k, v in d.items() if k in base_names}

    def with_steps(self, steps: int) -> "Params":
        return Params.from_dict({**self.to_dict(), "steps": int(steps)})

    def key_tuple(self, exclude: tuple[str, ...] = ()) -> tuple:
        """稳定、可哈希的参数键（用于缓存）。"""
        items = sorted(self.to_dict().items())
        return tuple((k, v) for k, v in items if k not in exclude)


# ---------------------------------------------------------------- 干预配置

MODE_TO_ORDER = {
    "none": "none",
    "noadv": "none",
    "placebo": "sensitive_only",
    "direct": "sensitive_only",
    "cross": "related_first",
    "reverse": "sensitive_first",
    "related_only": "related_only",
}

PATH_MODES = tuple(MODE_TO_ORDER)
ORDER_CHOICES = ("auto", "none", "sensitive_only", "related_first",
                 "sensitive_first", "related_only")
REACTANCE_CHOICES = ("auto", "on", "off")
GATE_CHOICES = ("align", "open", "closed")
BUDGET_CHOICES = ("equal_window", "equal_sensitive", "equal_messages")


@dataclass(frozen=True)
class Config:
    """单次运行的干预配置（不含 seed、不含模型参数）。

    mode      : 语义标签；决定治理立场与默认顺序（见 MODE_TO_ORDER）
    placement : ba（不布点）| random | hub
    beta_gov  : **生效**部署比例（预算模式可能已折算，见 design.budget_plan）
    tau       : 顺序切换步（只有 related_first / sensitive_first 用）
    order     : 顺序覆盖；auto = 由 mode 决定
    reactance : 抗拒开关；auto = 与 baseline 同规则（direct/cross 开，placebo 关）
    gate      : 信任门；align = baseline 口径（θ_eff = θ + λ_trust·对齐指示）
    """

    mode: str
    placement: str = "ba"
    beta_gov: float = 0.0
    tau: int = 0
    order: str = "auto"
    reactance: str = "auto"
    gate: str = "align"
    steps_override: int = 0
    budget: str = "equal_window"
    label: str = ""

    def __post_init__(self) -> None:
        if self.mode not in MODE_TO_ORDER:
            raise ValueError(f"unknown mode: {self.mode}")
        if self.order not in ORDER_CHOICES:
            raise ValueError(f"unknown order: {self.order}")
        if self.reactance not in REACTANCE_CHOICES:
            raise ValueError(f"unknown reactance: {self.reactance}")
        if self.gate not in GATE_CHOICES:
            raise ValueError(f"unknown gate: {self.gate}")
        if self.budget not in BUDGET_CHOICES:
            raise ValueError(f"unknown budget: {self.budget}")
        if self.tau < 0:
            raise ValueError("tau must be >= 0")
        if not (0.0 <= self.beta_gov <= 1.0):
            raise ValueError(f"beta_gov out of [0,1]: {self.beta_gov}")

    # ------------------------------------------------------------ 解析

    @property
    def order_resolved(self) -> str:
        return MODE_TO_ORDER[self.mode] if self.order == "auto" else self.order

    @property
    def reactance_on(self) -> bool:
        if self.reactance == "on":
            return True
        if self.reactance == "off":
            return False
        # baseline 规则：只有 direct/cross 家族开抗拒；placebo 是"附和"对照，不开
        return self.mode in ("direct", "cross", "reverse", "related_only")

    def steps_of(self, p: Params) -> int:
        return int(self.steps_override) if self.steps_override else int(p.steps)

    # ------------------------------------------------------------ 命名

    _BUDGET_CODE = {
        "equal_window": "eqW",
        "equal_sensitive": "eqS",
        "equal_messages": "eqM",
    }

    @property
    def config_id(self) -> str:
        if self.label:
            return self.label
        parts = [self.mode, self.placement,
                 f"b{int(round(self.beta_gov * 1000)):03d}",
                 f"t{int(self.tau):02d}"]
        if self.order != "auto":
            parts.append(f"o{self.order}")
        if self.reactance != "auto":
            parts.append(f"r{self.reactance}")
        if self.gate != "align":
            parts.append(f"g{self.gate}")
        if self.steps_override:
            parts.append(f"s{int(self.steps_override)}")
        if self.budget != "equal_window":
            parts.append(self._BUDGET_CODE[self.budget])
        return "-".join(parts)

    def to_dict(self) -> dict:
        return {
            "config_id": self.config_id,
            "mode": self.mode,
            "placement": self.placement,
            "beta_gov": round(float(self.beta_gov), 6),
            "tau": int(self.tau),
            "order": self.order,
            "order_resolved": self.order_resolved,
            "reactance": self.reactance,
            "reactance_on": self.reactance_on,
            "gate": self.gate,
            "steps_override": int(self.steps_override),
            "budget": self.budget,
        }

    def describe(self) -> str:
        return (f"{self.mode}/{self.placement}/β={self.beta_gov:g}/τ={self.tau}"
                f"/order={self.order_resolved}/react={self.reactance_on}"
                f"/gate={self.gate}/T={self.steps_override or 'base'}")


# ---------------------------------------------------------------- 路径

ROOT = Path(__file__).resolve().parents[2]      # stage1/
SRC = ROOT / "src"
DATA = ROOT / "data"
LOGS = ROOT / "logs"
CONFIGS = ROOT / "configs"
REPORTS = ROOT / "reports"
TABLES = REPORTS / "tables"
FIGURES = REPORTS / "figures"

_ALL_DIRS = (DATA, LOGS, CONFIGS, TABLES, FIGURES)


def ensure_dirs() -> None:
    """惰性建目录：import 本模块不产生任何副作用（baseline 是 import 即 mkdir）。"""
    for d in _ALL_DIRS:
        d.mkdir(parents=True, exist_ok=True)


def rel(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)
