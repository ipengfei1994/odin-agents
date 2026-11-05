# -*- coding: utf-8 -*-
"""原理演示：跨维分步桥接为什么可能优于单维直桥（未优化、逐节点循环）。

这不是实验代码，只用来**肉眼验证机制**：
    - direct：全程只治理敏感维（dim0），绝大多数节点与治理立场距离 > θ，触发抗拒；
    - cross ：前 tau 步只治理关联维（dim1，无抗拒），把 |x1| 拉到 θ 以内；
              之后进入 dim0 时，这些节点的 θ_eff 被放宽，不再被回推。

观察点（本机实测的一次输出，可复现）
-----------------------------------
起点 E≈0.28、|x1|≈0.31、闸门 23%：
1. direct 的 |x1| 一路升到 ~0.5（关联维被同向推动带走），闸门始终 ≤30%；
   E 从 0.28 反噬到 ~0.67 —— 这就是"治理反而更极端"。
2. cross 在预热期内 |x1| 压到 ~0.12，切换时闸门 92%，末态 100%；
   E 稳定在 ~0.49，比 direct 低约 0.18。
3. 两模式每步都只治理一个维度、剂量相同 → 差异只可能来自**顺序**，
   而不是"总投放量"。

（注意：这是 N=60 环形图的单次演示。真实实验里 ΔE≈−0.26，量级更大，
因为 BA 网络 + 同配让治理节点更集中。）

运行：python stage1/demo/demo_cross_bridge.py
"""
from __future__ import annotations

import sys

import numpy as np

# Windows 控制台 cp936 下打印 "−/≥" 会崩，统一切 UTF-8
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

N = 60
DEG = 3                 # 环形图上左右各 3 个邻居
STEPS = 120
TAU = 60
ALPHA = 0.08
EPS = 0.35
KAPPA = 0.8
RHO = 0.6
THETA = 0.25
LAM_TRUST = 0.75
REACT = 0.12
W_GOV = 0.35
W_SRC = 1.5
ADV_FRAC = 0.15
GOV_FRAC = 0.20


def build():
    rng = np.random.default_rng(7)
    sign = np.where(rng.random(N) < 0.5, -1.0, 1.0)
    mag = np.clip(rng.normal(0.55, 0.18, N), 0.10, 1.0)
    x = np.column_stack([sign * mag, RHO * sign * mag])
    n_adv = int(round(ADV_FRAC * N))
    n_gov = int(round(GOV_FRAC * N))
    # 随机布点（与 baseline 同口径）。**不要**用 linspace 均匀铺开：
    # 环形图上均匀铺开会让"每个节点都紧邻一个恶意源"，比真实网络饱和得多，
    # 结果是无论闸门开不开，所有节点都被顶到极端（见 README 的踩坑记录）。
    adv_arr = rng.choice(N, size=n_adv, replace=False)
    adv = set(adv_arr.tolist())
    cand = np.array([i for i in range(N) if i not in adv], dtype=int)
    gov = set(rng.choice(cand, size=n_gov, replace=False).tolist())
    nbrs = [[(i + k) % N for k in range(-DEG, DEG + 1) if k != 0] for i in range(N)]
    return x, adv, gov, nbrs


def step(x, adv, gov, nbrs, t, mode):
    """一次同步更新；mode = 'direct' | 'cross'。"""
    addressed = 0 if (mode == "direct" or t >= TAU) else 1
    new = x.copy()
    for i in range(N):
        if i in adv or i in gov:
            continue
        for d in (0, 1):
            pool = [i] + [j for j in nbrs[i] if j not in adv and j not in gov
                          and abs(x[j, d] - x[i, d]) <= EPS]
            mean = float(np.mean(x[pool, d]))
            delta = ALPHA * (mean - x[i, d])
            # 治理广播（当期只治理一个维度）
            if d == addressed:
                g = [j for j in nbrs[i] if j in gov]
                if g:
                    b = 0.0
                    if d == 0:
                        aligned = abs(x[i, 1] - b) <= THETA
                        theta_eff = THETA + LAM_TRUST * (1.0 if aligned else 0.0)
                        repel = abs(b - x[i, 0]) > theta_eff
                        gain = -REACT if repel else W_GOV
                    else:
                        gain = W_GOV
                    delta += gain * ALPHA * (b - x[i, d])
            # 恶意源只打 dim0，且无视置信窗
            if d == 0:
                a = [j for j in nbrs[i] if j in adv]
                if a:
                    u = float(np.mean([np.sign(x[j, 0]) for j in a]))
                    delta += W_SRC * ALPHA * (u - x[i, d])
            new[i, d] = x[i, d] + delta
    d0 = new[:, 0] - x[:, 0]
    d1 = new[:, 1] - x[:, 1]
    new[:, 1] += KAPPA * RHO * d0
    new[:, 0] += KAPPA * RHO * d1
    np.clip(new, -1.0, 1.0, out=new)
    for i in adv:
        new[i, 0] = np.sign(x[i, 0])
        new[i, 1] = np.sign(x[i, 0])
    for i in gov:
        new[i] = 0.0
    return new


def gate_open(x, adv, gov):
    keep = [i for i in range(N) if i not in adv and i not in gov]
    return float(np.mean(np.abs(x[keep, 1]) <= THETA))


def run(mode):
    x, adv, gov, nbrs = build()
    keep = [i for i in range(N) if i not in adv and i not in gov]
    traj = [x.copy()]
    for t in range(STEPS):
        x = step(x, adv, gov, nbrs, t, mode)
        traj.append(x.copy())
    return traj, keep, adv, gov


def main() -> None:
    print(f"N={N} steps={STEPS} tau={TAU} theta={THETA} kappa={KAPPA} rho={RHO}")
    print("每步两模式都只治理一个维度 -> 话术条数相同；差别只在顺序。\n")
    results = {mode: run(mode) for mode in ("direct", "cross")}
    print(f"{'t':>3} | {'direct E':>9} {'direct gate':>11} | "
          f"{'cross E':>8} {'cross gate':>10}")
    for t in (0, TAU // 2, TAU, TAU + 20, STEPS):
        cells = []
        for mode in ("direct", "cross"):
            traj, keep, adv, gov = results[mode]
            x = traj[t]
            e = float(np.mean(np.abs(x[keep, 0]) >= 0.60))
            cells.append((e, gate_open(x, adv, gov),
                          float(np.mean(np.abs(x[keep, 1])))))
        print(f"{t:>3} | {cells[0][0]:>9.3f} {cells[0][1]:>11.3f} | "
              f"{cells[1][0]:>8.3f} {cells[1][1]:>10.3f}"
              f"   (|x1|: direct {cells[0][2]:.2f} / cross {cells[1][2]:.2f})")

    print()
    finals = {}
    for mode in ("direct", "cross"):
        traj, keep, adv, gov = results[mode]
        x = traj[-1]
        e = float(np.mean(np.abs(x[keep, 0]) >= 0.60))
        j = float(np.mean((np.abs(x[keep, 0]) >= 0.60)
                          & (x[keep, 0] * x[keep, 1] > 0)
                          & (np.linalg.norm(x[keep], axis=1) >= np.sqrt(2) * 0.60)))
        finals[mode] = e
        print(f"{mode:>7}: extreme={e:.3f}  joint={j:.3f}  "
              f"gate_open={gate_open(x, adv, gov):.3f}  "
              f"|x1|={np.mean(np.abs(x[keep, 1])):.3f}")

    print(f"\nΔE = cross − direct = {finals['cross'] - finals['direct']:+.3f}"
          "（负 = cross 更不极端）")
    print("读法：direct 的 |x1| 一路涨（关联维被恶意源的同向推动带走），闸门越来越关；")
    print("      cross 前 τ 步把 |x1| 压进窗内，切换后几乎全员对齐 -> 注入方向从'推开'变'拉近'。")
    print("      两模式的每步治理维度都只有一个、剂量相同，所以差别只能来自**顺序**。")
    print("\n注意：本演示是固定参数的**单次**运行，不能当作效应量；"
          "正式结论必须走 40 种子的配对设计（stage1 的 exp_a）。")


if __name__ == "__main__":
    main()
