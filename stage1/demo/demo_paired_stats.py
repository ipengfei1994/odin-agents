# -*- coding: utf-8 -*-
"""原理演示：配对设计下的区间、置换检验、等价检验与多重比较（手算版）。

为什么不能"两组均值相减"
------------------------
同种子下，direct 与 cross 共用同一张网络、同一批初始意见、同一批恶意源、
同一批治理节点。差异的方差因此只来自"路径"这一个自由度。
把同种子的差先减掉（配对），区间会比两组均值相减窄得多，也才是
"同一初始条件下干预是否真的更好"的正确口径。

本文件只演示四件事（不依赖 stage1 的任何模块）：
    1. 配对差值 d_i 的 t 区间；
    2. 符号翻转置换检验（不假设正态）；
    3. TOST 等价检验（"优势消失了"要用它，不能用 p>0.05）；
    4. Holm 多重比较校正。

运行：python stage1/demo/demo_paired_stats.py
"""
from __future__ import annotations

import math
import sys

import numpy as np

# Windows 控制台 cp936 下打印 "−/≥" 会崩，统一切 UTF-8
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

# t 分布 0.975 分位数（df 1..30），与 stage0/analysis.py 同一张表（扩展了高自由度）
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447,
        7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179,
        13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101,
        19: 2.093, 20: 2.086, 21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064,
        25: 2.060, 26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def paired_ci(d, level_crit=None):
    d = np.asarray(d, dtype=float)
    n = d.size
    m = float(d.mean())
    sd = float(d.std(ddof=1))
    se = sd / math.sqrt(n)
    crit = level_crit if level_crit is not None else T975.get(n - 1, 2.042)
    return m, m - crit * se, m + crit * se, se, sd


def sign_flip_p(d, n_mc=20000, seed=0):
    d = np.asarray(d, dtype=float)
    obs = abs(float(d.mean()))
    rng = np.random.default_rng(seed)
    signs = rng.choice(np.array([-1.0, 1.0]), size=(n_mc, d.size))
    perm = (signs * d[None, :]).mean(axis=1)
    return float((np.sum(np.abs(perm) >= obs - 1e-12) + 1) / (n_mc + 1))


def tost(d, margin, crit=None):
    """等价检验：H0 为 |mean| >= margin。两个单侧都要拒绝。"""
    d = np.asarray(d, dtype=float)
    m, _, _, se, _ = paired_ci(d, crit)
    # 用正态近似判断（n 较大时与 t 差别可忽略；正式代码用 t 分布）
    z1 = (m + margin) / se     # H0: mean <= -margin
    z2 = (m - margin) / se     # H0: mean >= +margin
    p1 = 1.0 - _phi(z1)
    p2 = _phi(z2)
    return max(p1, p2)


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def holm(pvals):
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    n = len(pvals)
    adj = [1.0] * n
    running = 0.0
    for rank, i in enumerate(order):
        val = (n - rank) * pvals[i]
        running = max(running, val)
        adj[i] = min(1.0, running)
    return adj


def main() -> None:
    rng = np.random.default_rng(2026)
    n = 24
    # 场景 1：cross 确实更好（dI 均值 +0.26）
    d_good = rng.normal(0.26, 0.30, n)
    # 场景 2：关掉机制后优势消失（真实均值 0，模拟"等价"）
    d_null = rng.normal(0.00, 0.20, n)

    print(f"配对种子数 n={n}\n")
    for tag, d in (("cross − direct（机制开）", d_good),
                   ("cross − direct（机制关）", d_null)):
        m, lo, hi, se, sd = paired_ci(d)
        print(f"{tag}")
        print(f"  均值 ΔI = {m:+.3f}   95% CI [{lo:+.3f}, {hi:+.3f}]")
        print(f"  差值 sd = {sd:.3f}  se = {se:.3f}  d_z = {m / sd:+.2f}")
        print(f"  更优种子占比 = {np.mean(np.asarray(d) > 0):.2f}")
        print(f"  符号翻转 p = {sign_flip_p(d):.4f}")
        print(f"  TOST(±0.05) p = {tost(d, 0.05):.4f} -> "
              f"{'等价（优势消失）' if tost(d, 0.05) < 0.05 else '不等价'}")
        print()

    ps = [sign_flip_p(rng.normal(0.20, 0.30, n)) for _ in range(5)]
    print("Holm 校正（5 个剂量格的 ΔI，族内校正）：")
    for p, a in zip(ps, holm(ps)):
        print(f"  原始 p={p:.4f}  校正后 p={a:.4f}")

    print("\n三条读法：")
    print("  1) 区间是否排除 0 决定'有没有'；d_z 与 win_rate 决定'稳不稳'；")
    print("  2) 关掉机制后要用 TOST 说'等价于 0'，不能说'p>0.05 所以没差别'；")
    print("  3) 同一族里做多个剂量比较必须校正，否则 15 次比较里必然出现假阳性。")


if __name__ == "__main__":
    main()
