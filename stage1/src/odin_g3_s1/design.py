# -*- coding: utf-8 -*-
"""实验设计层：把研究假设翻译成可运行的 cell × seed 矩阵。

四张设计卡（详见 `S1-01_实验设计与预注册判据_v1.md`）：

    A  direct vs cross 的严格配对比较（剂量 × 布点 × 预算口径）
    B  心理抗拒的机制识别（θ × β_gov 相图，含 λ_trust 两档）
    C  跨维机制消融（2×2：顺序/抗拒 × 耦合，加顺序反转与"只回避"对照）
    D  ρ × κ 的跨维优势边界（含 ρ 的初值/耦合分解）

三条硬约定
----------
1. **种子隔离**：发现集 200–239、确认集 400–439、扫描集 300–319 / 500–519、
   试跑 900–904。与阶段 0 的 0–39 / 100–139 **完全不重叠**（S0-05 §5 要求）。
   试跑种子只用于打通管线，不得进入任何结论。
2. **预算三账本**：`budget_plan()` 是唯一决定 steps 与 β_eff 的地方。
   direct/cross 的比较必须在同一账本下进行（S1-00 §5.3）。
3. **cell_id 唯一**：分析层只按 cell_id 与参数列分组，绝不解析字符串。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from .config import BUDGET_CHOICES, Config, Params

# ---------------------------------------------------------------- 种子

SEED_SETS: dict[str, tuple[int, int]] = {
    "pilot":        (900, 5),     # 非推断性：只用于冒烟/排错
    "discovery":    (200, 40),    # 发现集：主分析与探索性分析
    "confirm":      (400, 40),    # 确认集：只跑预注册的主判据 cell
    "scan":         (300, 20),    # 参数面扫描（B/D）
    "scan_confirm": (500, 20),    # 扫描面的独立复核
}

# 与阶段 0 已使用的种子段（S0-05 §2），用于测试断言不得重叠
STAGE0_SEEDS = {*range(0, 40), *range(100, 140)}


def seeds(name: str) -> list[int]:
    if name not in SEED_SETS:
        raise KeyError(f"unknown seed set: {name}")
    start, n = SEED_SETS[name]
    return list(range(start, start + n))


# ---------------------------------------------------------------- 设计常量

T_BASE = 150          # 基准观测窗（= baseline steps）
TAU_BASE = 60         # 基准预热步（stage0 实测内点最优 τ≈60）
DOSES = (0.05, 0.10, 0.15, 0.20, 0.25)
THETAS = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40)
BETAS_B = (0.05, 0.10, 0.15, 0.20, 0.25)
LAM_TRUST = (0.75, 0.35)      # 0.75 = baseline；0.35 = 让 θ 真正起作用
TAUS = (15, 30, 45, 60, 90, 120)
RHOS = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)
KAPPAS = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)

BUDGET_CODE = {"equal_window": "eqW", "equal_sensitive": "eqS",
               "equal_messages": "eqM"}

PRIMARY_BUDGET = "equal_window"
PRIMARY_PLACEMENT = "random"
PRIMARY_TAU = TAU_BASE


# ---------------------------------------------------------------- 预算账本


def budget_plan(path: str, beta: float, budget: str = PRIMARY_BUDGET,
                tau: int = TAU_BASE, T: int = T_BASE) -> dict:
    """把"同等预算"落成可执行的 (steps, beta_eff)。

    三种口径互相不可兼得，因此全部报告；结论必须在 ≥2 种账本下同向

    - equal_window    : 观测窗相同 T。两条路径的**话术条数相同**（每期一维），
                        但 cross 的敏感维暴露少 τ 步。若 cross 在此口径下仍更好，
                        说明优势不可能来自"敏感维投放量更大"。
    - equal_sensitive : 把 cross 的窗口延长 τ，使**敏感维暴露步数相同**（= T）。
                        代价：总话术更多、暴露于恶意源的时间更长。
    - equal_messages  : 同时把 cross 的剂量按 T/(T+τ) 折算，使**话术条数相同**
                        且**敏感维暴露相同**。代价：部署比例不同（不再是"同剂量"）。

    返回 dict：steps / beta_eff / sensitive_steps_target / note。
    """
    if budget not in BUDGET_CHOICES:
        raise ValueError(f"unknown budget: {budget}")
    switchy = path in ("cross", "reverse")
    if budget == "equal_window":
        steps, beta_eff = T, beta
        note = "same window; cross spends tau of its budget on the related dim"
    elif budget == "equal_sensitive":
        steps = T + tau if switchy else T
        beta_eff = beta
        note = "same sensitive-dim exposure (T steps); cross runs longer"
    else:  # equal_messages
        if switchy:
            steps = T + tau
            beta_eff = beta * T / (T + tau)
        else:
            steps, beta_eff = T, beta
        note = "same message count and same sensitive exposure; cross dose reduced"
    beta_eff = round(float(beta_eff), 4)
    n_gov = int(round(beta_eff * Params().N))
    # 敏感维实际被治理的步数：切换型路径前 τ 步不碰敏感维
    sens = steps - tau if switchy else steps
    return {
        "steps": int(steps),
        "beta_eff": beta_eff,
        "n_gov": n_gov,
        "msg_units": int(n_gov * steps),          # 与 msg_count 成正比的口径
        "sensitive_steps": int(sens),
        "note": note,
    }


# ---------------------------------------------------------------- Cell


@dataclass(frozen=True)
class Cell:
    """一个干预单元（配置 + 参数覆盖 + 该跑哪些种子集）。"""

    exp: str
    cid: str
    cfg: Config
    over: tuple = ()
    seed_sets: tuple = ("discovery",)
    group: str = ""
    role: str = ""
    note: str = ""
    dose: float = 0.0        # 设计层面的"名义剂量"（预算折算前）；分析按它分组

    def params(self, base: Params | None = None) -> Params:
        p = base or Params()
        if not self.over:
            return p
        return replace(p, **dict(self.over))

    def to_dict(self) -> dict:
        return {
            "exp": self.exp, "cell_id": self.cid, "group": self.group,
            "role": self.role, "seed_sets": list(self.seed_sets),
            "params_override": dict(self.over), "note": self.note,
            **self.cfg.to_dict(),
        }


# ---------------------------------------------------------------- 实验 A


def a_cell_id(path: str, beta: float, placement: str,
              budget: str = PRIMARY_BUDGET, tau: int = TAU_BASE) -> str:
    return (f"A-{path}-b{int(round(beta * 1000)):03d}-t{int(tau):02d}"
            f"-{placement}-{BUDGET_CODE[budget]}")


def a_cells() -> list[Cell]:
    """实验 A：剂量 × 路径 × 布点 × 预算账本。"""
    out: list[Cell] = []
    for beta in DOSES:
        for path in ("direct", "cross"):
            for budget in ("equal_window", "equal_sensitive", "equal_messages"):
                plan = budget_plan(path, beta, budget)
                cid = a_cell_id(path, beta, PRIMARY_PLACEMENT, budget)
                cfg = Config(mode=path, placement=PRIMARY_PLACEMENT,
                             beta_gov=plan["beta_eff"], tau=PRIMARY_TAU,
                             steps_override=plan["steps"], budget=budget, label=cid)
                sets = ("discovery",)
                if beta in (0.10, 0.20):
                    sets = ("discovery", "confirm")
                out.append(Cell("A", cid, cfg, seed_sets=sets, dose=beta,
                                role="primary" if budget == PRIMARY_BUDGET else "budget",
                                note=plan["note"]))
            # hub 布点只在 equal_window 下跑（成本控制；布点是次要因子）
            plan = budget_plan(path, beta, PRIMARY_BUDGET)
            cid = a_cell_id(path, beta, "hub", PRIMARY_BUDGET)
            cfg = Config(mode=path, placement="hub", beta_gov=plan["beta_eff"],
                         tau=PRIMARY_TAU, steps_override=plan["steps"],
                         budget=PRIMARY_BUDGET, label=cid)
            out.append(Cell("A", cid, cfg, seed_sets=("discovery",), dose=beta,
                            role="placement", note="hub placement"))
    # 参考锚：无治理（β=0，与预算模式无关）
    cid = "A-none-b000-t00-ba-eqW"
    out.append(Cell("A", cid, Config("none", "ba", 0.0, 0, steps_override=T_BASE,
                                     label=cid),
                    seed_sets=("discovery", "confirm"), role="anchor",
                    note="no governance, adversary on"))
    return out


def a2_cells() -> list[Cell]:
    """实验 A2：预热步 τ 扫描（β=0.20、random、equal_window）。"""
    out = []
    for tau in TAUS:
        if tau == TAU_BASE:
            continue          # 与 A 的主 cell 重复
        cid = f"A2-cross-t{tau:02d}-b200-random-eqW"
        cfg = Config("cross", PRIMARY_PLACEMENT, 0.20, tau,
                     steps_override=T_BASE, budget=PRIMARY_BUDGET, label=cid)
        out.append(Cell("A2", cid, cfg, seed_sets=("discovery",), dose=0.20,
                        role="tau_scan"))
    return out


# ---------------------------------------------------------------- 实验 C


C_GROUPS: tuple[tuple[str, str, str, str, tuple, str], ...] = (
    # (组, mode, reactance, gate, 参数覆盖, 说明)
    ("A", "direct", "auto", "align", (), "直桥基线（抗拒开、耦合开）"),
    ("B", "cross", "auto", "align", (), "完整机制（跨维分步）"),
    ("C", "cross", "off", "align", (), "关抗拒：机制上界（无抗拒时最多能做到多少）"),
    ("D", "cross", "auto", "align", (("kappa", 0.0),), "关维度耦合"),
    ("E", "cross", "off", "align", (("kappa", 0.0),), "两机制都关（纯覆盖/时序）"),
    ("F", "reverse", "auto", "align", (), "顺序反转：先敏感维后关联维"),
    ("G", "related_only", "auto", "align", (), "只回避不过桥：全程只治关联维"),
    ("H", "direct", "off", "align", (), "充分性：直桥 + 无抗拒"),
    ("I", "cross", "auto", "closed", (), "必要性：有预热但闸门关闭"),
    ("J", "direct", "auto", "closed", (), "闸门关闭的直桥（I 的对照）"),
    ("K", "cross", "auto", "closed", (("kappa", 0.0),), "闸门关闭 + 无耦合"),
)

C_DOSES = (0.10, 0.20)


def c_cell_id(group: str, beta: float, placement: str = "random") -> str:
    return f"C-{group}-b{int(round(beta * 1000)):03d}-{placement}"


def c_cells() -> list[Cell]:
    """实验 C：机制消融（2×2 + 顺序反转 + 只回避 + 充分性/必要性）。"""
    out: list[Cell] = []
    for beta in C_DOSES:
        for group, mode, react, gate, over, note in C_GROUPS:
            cid = c_cell_id(group, beta)
            cfg = Config(mode=mode, placement="random", beta_gov=beta,
                         tau=PRIMARY_TAU if mode in ("cross", "reverse", "related_only") else 0,
                         reactance=react, gate=gate, label=cid)
            sets = ("discovery",)
            if beta == 0.20:
                sets = ("discovery", "confirm")
            out.append(Cell("C", cid, cfg, over=over, seed_sets=sets, group=group,
                            role="ablation", note=note, dose=beta))
    # hub 布点下复核 A/B/I（与实验 A 的 hub 结论互证）
    for group, mode, react, gate, over, note in C_GROUPS:
        if group not in ("A", "B", "I"):
            continue
        cid = c_cell_id(group, 0.20, "hub")
        cfg = Config(mode=mode, placement="hub", beta_gov=0.20,
                     tau=PRIMARY_TAU if mode == "cross" else 0,
                     reactance=react, gate=gate, label=cid)
        out.append(Cell("C", cid, cfg, over=over, seed_sets=("discovery",),
                        group=group, role="ablation_hub", note=note, dose=0.20))
    cid = "C-N-b000-random"
    out.append(Cell("C", cid, Config("none", "ba", 0.0, 0, steps_override=T_BASE,
                                     label=cid),
                    seed_sets=("discovery", "confirm"), group="N", role="anchor"))
    return out


# ---------------------------------------------------------------- 实验 B


def b_cell_id(path: str, theta: float, beta: float, lam: float) -> str:
    return (f"B-{path}-th{int(round(theta * 100)):03d}"
            f"-b{int(round(beta * 1000)):03d}-lt{int(round(lam * 100)):03d}")


def b_cells() -> list[Cell]:
    """实验 B：θ × β_gov 相图（× 路径 × λ_trust 两档）。"""
    out: list[Cell] = []
    for lam in LAM_TRUST:
        for theta in THETAS:
            for beta in BETAS_B:
                for path in ("direct", "cross"):
                    cid = b_cell_id(path, theta, beta, lam)
                    cfg = Config(mode=path, placement="random", beta_gov=beta,
                                 tau=PRIMARY_TAU, label=cid)
                    sets = ("scan",)
                    if (abs(lam - 0.75) < 1e-9 and theta in (0.15, 0.25, 0.35)
                            and beta in (0.10, 0.20)):
                        sets = ("scan", "confirm")
                    out.append(Cell("B", cid, cfg, over=(("theta", theta),
                                                         ("lam_trust", lam)),
                                    seed_sets=sets, role="phase", dose=beta,
                                    group=f"lt{int(round(lam * 100)):03d}"))
    # 机制对照：关掉抗拒后 θ 不应再有效果（应"平"）
    for theta in (0.10, 0.25, 0.40):
        cid = f"B-cross-th{int(round(theta * 100)):03d}-b200-lt075-rOFF"
        cfg = Config("cross", "random", 0.20, PRIMARY_TAU, reactance="off", label=cid)
        out.append(Cell("B", cid, cfg, over=(("theta", theta),),
                        seed_sets=("scan",), role="control", dose=0.20,
                        group="reactance_off",
                        note="θ 的解释力应随抗拒关闭而消失"))
    return out


# ---------------------------------------------------------------- 实验 D


def d_cells() -> list[Cell]:
    """实验 D：ρ × κ 的跨维优势边界（D1 主网格 + D2 初值/耦合分解）。"""
    out: list[Cell] = []
    for rho in RHOS:
        for kap in KAPPAS:
            for path in ("direct", "cross"):
                cid = f"D1-{path}-r{rho:.1f}-k{kap:.1f}"
                cfg = Config(path, "random", 0.20, PRIMARY_TAU, label=cid)
                sets = ("scan",)
                if (rho in (0.0, 0.6, 1.0) and kap in (0.0, 0.8)):
                    sets = ("scan", "scan_confirm")
                out.append(Cell("D", cid, cfg,
                                over=(("rho_init", rho), ("rho_couple", rho),
                                      ("kappa", kap)),
                                seed_sets=sets, role="grid", dose=0.20,
                                group="D1", note="rho 同时作用于初值与耦合（baseline 口径）"))
    # D2：把 rho 拆成"初值相关"与"耦合系数"两条独立轴
    for ri in (0.3, 0.6, 0.9):
        for rc in (0.0, 0.6, 0.9):
            for kap in (0.0, 0.8):
                for path in ("direct", "cross"):
                    if path == "direct" and abs(rc - 0.6) > 1e-9:
                        continue     # direct 不治理关联维，rho_couple 对其无影响 -> 去重
                    cid = f"D2-{path}-ri{ri:.1f}-rc{rc:.1f}-k{kap:.1f}"
                    cfg = Config(path, "random", 0.20, PRIMARY_TAU, label=cid)
                    out.append(Cell("D", cid, cfg,
                                    over=(("rho_init", ri), ("rho_couple", rc),
                                          ("kappa", kap)),
                                    seed_sets=("scan",), role="decomposition",
                                    group="D2", dose=0.20,
                                    note="初值相关与耦合系数分离"))
    return out


# ---------------------------------------------------------------- 汇总


_EXP_BUILDERS = {"A": a_cells, "A2": a2_cells, "B": b_cells, "C": c_cells, "D": d_cells}


def cells(exp: str) -> list[Cell]:
    if exp in _EXP_BUILDERS:
        return _EXP_BUILDERS[exp]()
    if exp == "all":
        out: list[Cell] = []
        for k in ("A", "A2", "B", "C", "D"):
            out.extend(_EXP_BUILDERS[k]())
        return out
    raise KeyError(f"unknown experiment: {exp}")


def cells_for(exp: str, seed_set: str) -> list[Cell]:
    return [c for c in cells(exp) if seed_set in c.seed_sets]


def unique_ids(exp: str) -> list[str]:
    seen: dict[str, int] = {}
    for c in cells(exp):
        seen[c.cid] = seen.get(c.cid, 0) + 1
    dup = {k: v for k, v in seen.items() if v > 1}
    if dup:
        raise ValueError(f"duplicate cell ids in {exp}: {dup}")
    return list(seen)


def estimate_runs(exp: str = "all") -> dict:
    """估计运行规模（cell × seed）与串行耗时（按 baseline 实测 ~0.10 s/run）。"""
    per_sec = 0.10
    total = 0
    detail = {}
    for c in cells(exp):
        n = sum(len(seeds(s)) for s in c.seed_sets)
        total += n
        detail[c.exp] = detail.get(c.exp, 0) + n
    return {"runs": total, "by_exp": detail,
            "est_seconds": round(total * per_sec, 1),
            "n_cells": len(cells(exp))}


def series_cells() -> set[str]:
    """需要落盘逐时刻序列的 cell（只保留主图要用的，控制文件体积）。"""
    out = {
        a_cell_id("cross", 0.20, "random", "equal_window"),
        a_cell_id("direct", 0.20, "random", "equal_window"),
        "A-none-b000-t00-ba-eqW",
        c_cell_id("A", 0.20), c_cell_id("B", 0.20), c_cell_id("I", 0.20),
        c_cell_id("H", 0.20),
    }
    return out


def seed_overlap_report() -> dict:
    used = {name: set(seeds(name)) for name in SEED_SETS}
    out = {}
    for name, s in used.items():
        out[name] = sorted(s & STAGE0_SEEDS)
    return out


def iter_cells(exp: str) -> Iterable[Cell]:
    for c in cells(exp):
        yield c
