# -*- coding: utf-8 -*-
"""原理演示：心理抗拒的"阈值—回推"机制（单节点、手算可核）。

模型（与 baseline 一致的最小版本）
---------------------------------
一个普通个体 x=(x0,x1)，有 n_gov 个治理邻居（立场 b=0），一个恶意邻居（立场 +1）：

    s        = |b0 − x0|                       # 只在当期干预维度上算距离
    g        = 治理邻居数                       # 局部社会支持
    r        = reactance · exp(−lam_social · g)
    θ_eff    = θ + lam_trust · 1[|x1 − b1| ≤ θ] # 信任门
    Δx0^gov  = +w_gov·α·(b0−x0)   若 s ≤ θ_eff   # 被说服
             = −r·(b0−x0)         若 s > θ_eff   # 反向回推（抗拒）

本演示把"一步"的更新拆开打印，用来核对：
    1. 距离跨过 θ_eff 时，治理注入的**方向**会翻转（不是幅度变小）；
    2. 关联维已在窗内（aligned）时，θ_eff 被放宽 lam_trust，回推消失；
    3. 因此"先经营关联维"可以在不改变任何剂量参数的前提下改变符号。

运行：python stage1/demo/demo_reactance.py
"""
from __future__ import annotations

import math
import sys

# Windows 控制台 cp936 下打印 "−/≥" 会崩，统一切 UTF-8
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

ALPHA = 0.08
W_GOV = 0.35
REACTANCE = 0.12
LAM_TRUST = 0.75
LAM_SOCIAL = 0.50
THETA = 0.25
N_GOV = 2
B0 = 0.0
B1 = 0.0
X1 = 0.10          # 关联维已接近治理立场 -> 闸门应打开


def one_step(x0: float, x1: float, theta: float, n_gov: int = N_GOV) -> dict:
    s = abs(B0 - x0)
    aligned = abs(x1 - B1) <= theta
    theta_eff = theta + LAM_TRUST * (1.0 if aligned else 0.0)
    repel = s > theta_eff
    r = REACTANCE * math.exp(-LAM_SOCIAL * n_gov)
    gain = -r / ALPHA if repel else W_GOV          # 与 baseline 同构
    delta = gain * ALPHA * (B0 - x0)
    return {"s": s, "aligned": aligned, "theta_eff": theta_eff,
            "repel": repel, "r": r, "delta": delta,
            "direction": "远离治理" if delta * (B0 - x0) < 0 else "靠近治理"}


def main() -> None:
    print(f"θ_eff = θ + {LAM_TRUST}·1[aligned]，r = {REACTANCE}·exp(−{LAM_SOCIAL}·n_gov)"
          f"，n_gov={N_GOV}，x1={X1}\n")
    print(f"{'θ':>5} {'|x0|':>6} {'s':>6} {'aligned':>8} {'θ_eff':>6} "
          f"{'repel':>6} {'Δx0':>9}  direction")
    x0 = 0.60
    for theta in (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40):
        for x0 in (0.30, 0.60, 0.90):
            r = one_step(x0, X1, theta)
            print(f"{theta:>5.2f} {x0:>6.2f} {r['s']:>6.2f} {str(r['aligned']):>8} "
                  f"{r['theta_eff']:>6.2f} {str(r['repel']):>6} {r['delta']:>+9.4f}  "
                  f"{r['direction']}")

    print("\n同一个 x0=0.60、θ=0.25，只把关联维从'未对齐'改到'已对齐'：")
    for x1, tag in ((0.90, "未对齐"), (0.10, "已对齐")):
        r = one_step(0.60, x1, THETA)
        print(f"  x1={x1:.2f} ({tag}): aligned={r['aligned']}, "
              f"θ_eff={r['theta_eff']:.2f}, repel={r['repel']}, "
              f"Δx0={r['delta']:+.4f} ({r['direction']})")

    print("\n多步轨迹（θ=0.25，只有治理、无邻居平均，看符号是否稳定）：")
    for x1, tag in ((0.90, "未对齐"), (0.10, "已对齐")):
        x = (0.60, x1)
        hist = []
        for _ in range(12):
            r = one_step(x[0], x[1], THETA)
            x = (min(1.0, max(-1.0, x[0] + r["delta"])), x[1])
            hist.append(x[0])
        print(f"  {tag}: " + " ".join(f"{v:.3f}" for v in hist))

    print("\n要点：θ_eff 是**阈值**，不是强度。跨过阈值改变的是符号；"
          "强度由 reactance 与 lam_social 决定（见 S1-01 的 H2b）。")


if __name__ == "__main__":
    main()
