# -*- coding: utf-8 -*-
"""原理演示：三种"同等预算"口径到底各自等于什么（纯算术，无仿真）。

为什么必须做这件事
------------------
cross 前 τ 步只治理关联维。若直接与 direct 比较末态，二者的
"敏感维投放步数"其实不同（T vs T−τ），"话术条数"却相同。
于是"cross 更好"可能被解释为：
    (a) 路径优势；(b) 敏感维收得晚所以躲过了反抗；(c) 总投入不同。

本演示把三个账本摊开，明确每种口径下**哪些量相等、哪些量不相等**，
从而规定：任何结论必须在 ≥2 种账本下同向（S1-00 §5.3）。

运行：python stage1/demo/demo_budget_ledger.py
"""
from __future__ import annotations

import sys

# Windows 控制台 cp936 下打印 "−/≥" 会崩，统一切 UTF-8
for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8", errors="replace")

N = 500
T = 150
TAU = 60
DOSES = (0.05, 0.10, 0.20)


def plan(path: str, beta: float, budget: str) -> dict:
    switchy = path == "cross"
    if budget == "equal_window":
        steps, beta_eff = T, beta
    elif budget == "equal_sensitive":
        steps, beta_eff = (T + TAU if switchy else T), beta
    elif budget == "equal_messages":
        steps = T + TAU if switchy else T
        beta_eff = beta * T / (T + TAU) if switchy else beta
    else:
        raise ValueError(budget)
    n_gov = round(beta_eff * N)
    return {"steps": steps, "beta_eff": beta_eff, "n_gov": n_gov,
            "msgs": n_gov * steps,
            "sens_steps": steps - (TAU if switchy else 0)}


def main() -> None:
    print(f"N={N}, T={T}, tau={TAU}\n")
    for beta in DOSES:
        print(f"--- 设计剂量 beta={beta:g} ---")
        print(f"{'budget':<16}{'path':<8}{'steps':>6}{'beta_eff':>10}"
              f"{'n_gov':>7}{'msgs':>9}{'sens_steps':>11}")
        rows = {}
        for budget in ("equal_window", "equal_sensitive", "equal_messages"):
            for path in ("direct", "cross"):
                p = plan(path, beta, budget)
                rows[(budget, path)] = p
                print(f"{budget:<16}{path:<8}{p['steps']:>6}{p['beta_eff']:>10.4f}"
                      f"{p['n_gov']:>7}{p['msgs']:>9}{p['sens_steps']:>11}")
        print("  校验：")
        for budget in ("equal_window", "equal_sensitive", "equal_messages"):
            d, c = rows[(budget, "direct")], rows[(budget, "cross")]
            eq_msgs = abs(d["msgs"] - c["msgs"]) <= max(2, 0.02 * d["msgs"])
            eq_sens = d["sens_steps"] == c["sens_steps"]
            print(f"    {budget:<16} 话术相等={eq_msgs!s:<5} 敏感维暴露相等={eq_sens!s:<5}")
        print()

    print("读法：")
    print("  equal_window   : 话术相等、敏感维暴露**不**相等（cross 少 τ 步）")
    print("  equal_sensitive: 敏感维暴露相等、话术**不**相等（cross 多 τ 步）")
    print("  equal_messages : 两者都相等，但 cross 的部署比例被折算（不再是同剂量）")
    print("结论口径：若 cross 在 equal_window 下仍更好，则优势不可能来自"
          "'敏感维投放更多'；\n"
          "         若在 equal_messages 下仍更好，则优势也不可能来自'总投入更多'。")


if __name__ == "__main__":
    main()
