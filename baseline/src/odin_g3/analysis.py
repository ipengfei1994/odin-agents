# -*- coding: utf-8 -*-
"""统计与不确定性分析（第二阶段：从逐次运行行到可判读的结论）。

原则
----
1. 一切都从逐次运行行计算，禁止把均值当成输入。
2. 配对结构必须保住：同种子内的处理-对照差先算差，再对差值做区间估计
   （paired design），这比两组均值相减的区间窄得多，也是唯一能回答
   "同一初始条件下干预是否真的更好"的口径。
3. 率类指标用 Wilson 区间（小样本、接近 0/1 时比正态近似稳）。
"""
from __future__ import annotations

import csv
import math
from collections import defaultdict

import numpy as np

__all__ = [
    "load_rows", "mean_ci", "wilson", "paired_effect", "sample_size_paired",
    "summarize_by_config", "contrasts", "variance_decomposition",
    "failure_cases", "T_CRIT_975",
]

Z975 = 1.959963984540054

# t 分布 0.975 分位数（df 1..30），df>30 用 Cornish-Fisher 展开
T_CRIT_975 = {
    1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
    8: 2.306, 9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145,
    15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
    21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060, 26: 2.056,
    27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042,
}


def t_crit(df: int) -> float:
    if df <= 0:
        return float("nan")
    if df in T_CRIT_975:
        return T_CRIT_975[df]
    z = Z975
    return z + (z ** 3 + z) / (4 * df) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * df ** 2)


def _clean(vals):
    return np.asarray([v for v in vals if v is not None and not (isinstance(v, float) and math.isnan(v))],
                      dtype=float)


def mean_ci(vals, level: float = 0.95) -> dict:
    """均值 + t 区间。n<2 时区间记为 NaN（而不是假装精确）。"""
    v = _clean(vals)
    n = len(v)
    if n == 0:
        return {"n": 0, "mean": float("nan"), "sd": float("nan"),
                "lo": float("nan"), "hi": float("nan")}
    m = float(v.mean())
    sd = float(v.std(ddof=1)) if n > 1 else float("nan")
    if n < 2:
        return {"n": n, "mean": m, "sd": sd, "lo": float("nan"), "hi": float("nan")}
    h = t_crit(n - 1) * sd / math.sqrt(n)
    return {"n": n, "mean": m, "sd": sd, "lo": m - h, "hi": m + h}


def wilson(k: int, n: int, z: float = Z975) -> dict:
    """率的 Wilson 区间（比正态近似更适合小样本/极端比例）。"""
    if n == 0:
        return {"n": 0, "p": float("nan"), "lo": float("nan"), "hi": float("nan")}
    p = k / n
    den = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return {"n": n, "p": p, "lo": max(0.0, centre - half), "hi": min(1.0, centre + half)}


def paired_effect(treat, ctrl) -> dict:
    """配对效应：先算同种子差值，再给区间与效应量。

    d_z = 均值差 / 差值标准差（配对 Cohen's d）
    win_rate = 处理组严格更优的种子占比（非参数、对离群稳健）
    """
    t = _clean(treat)
    c = _clean(ctrl)
    n = min(len(t), len(c))
    if n < 2:
        return {"n": n, "diff": float("nan"), "lo": float("nan"), "hi": float("nan"),
                "dz": float("nan"), "win_rate": float("nan"), "sd_diff": float("nan")}
    d = t[:n] - c[:n]
    m = float(d.mean())
    sd = float(d.std(ddof=1))
    h = t_crit(n - 1) * sd / math.sqrt(n)
    return {
        "n": n,
        "diff": m,
        "sd_diff": sd,
        "lo": m - h,
        "hi": m + h,
        "dz": (m / sd) if sd > 0 else float("nan"),
        "win_rate": float((d < 0).mean()),   # 对"越低越好"的指标：处理组更优
    }


def sample_size_paired(sd_diff: float, delta: float, alpha: float = 0.05,
                       power: float = 0.80) -> int:
    """配对设计所需种子数：n = ((z_{1-a/2}+z_{power}) * sd / delta)^2。"""
    if delta <= 0 or not math.isfinite(sd_diff):
        return -1
    z_a = Z975 if abs(alpha - 0.05) < 1e-9 else 1.959963984540054
    z_b = 0.8416212335729143 if abs(power - 0.80) < 1e-9 else 1.2815515655446004
    n = ((z_a + z_b) * sd_diff / delta) ** 2
    return int(math.ceil(n))


# ---------------------------------------------------------------- 数据读取


def _cast(v: str):
    if v == "":
        return None
    if v in ("True", "False"):
        return v == "True"
    try:
        return float(v)
    except ValueError:
        return v


def load_rows(path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [{k: _cast(v) for k, v in r.items()} for r in csv.DictReader(f)]


def by_config(rows) -> dict:
    out = defaultdict(list)
    for r in rows:
        out[r["config_id"]].append(r)
    return dict(out)


# ---------------------------------------------------------------- 汇总


def summarize_by_config(rows) -> list[dict]:
    """每个配置一行的汇总（均值 / 区间 / backfire 率 / 成本）。"""
    out = []
    for cid, rs in by_config(rows).items():
        rs = sorted(rs, key=lambda r: r["seed"])
        E = mean_ci([r["extreme_final_ord"] for r in rs])
        J = mean_ci([r["joint_final_ord"] for r in rs])
        Eall = mean_ci([r["extreme_final_all"] for r in rs])
        dE = mean_ci([r["delta_extreme"] for r in rs])
        bf = [r["bf_any"] for r in rs if r["bf_any"] is not None]
        bfw = wilson(sum(1 for b in bf if b), len(bf)) if bf else {"p": float("nan"), "lo": float("nan"), "hi": float("nan"), "n": 0}
        bff = [r["bf_final"] for r in rs if r["bf_final"] is not None]
        bft = [r["bf_transient"] for r in rs if r["bf_transient"] is not None]
        out.append({
            "config_id": cid,
            "mode": rs[0]["mode"], "placement": rs[0]["placement"],
            "beta_gov": rs[0]["beta_gov"], "tau": rs[0]["tau"],
            "n_seeds": len(rs),
            "extreme_mean": E["mean"], "extreme_sd": E["sd"],
            "extreme_lo": E["lo"], "extreme_hi": E["hi"],
            "joint_mean": J["mean"], "joint_lo": J["lo"], "joint_hi": J["hi"],
            "extreme_all_mean": Eall["mean"],
            "delta_mean": dE["mean"], "delta_lo": dE["lo"], "delta_hi": dE["hi"],
            "backfire_rate": bfw["p"], "backfire_lo": bfw["lo"], "backfire_hi": bfw["hi"],
            "backfire_final_rate": (sum(1 for b in bff if b) / len(bff)) if bff else float("nan"),
            "backfire_transient_rate": (sum(1 for b in bft if b) / len(bft)) if bft else float("nan"),
            "cost_agent_steps": rs[0]["cost_agent_steps"],
        })
    return out


def contrasts(rows, pairs) -> list[dict]:
    """按 (处理, 对照) 配置对做同种子配对比较。

    pairs: [(label, treat_id, ctrl_id), ...]
    """
    idx = {cid: {r["seed"]: r for r in rs} for cid, rs in by_config(rows).items()}
    out = []
    for label, t_id, c_id in pairs:
        if t_id not in idx or c_id not in idx:
            continue
        seeds = sorted(set(idx[t_id]) & set(idx[c_id]))
        if len(seeds) < 2:
            continue
        for metric in ("extreme_final_ord", "joint_final_ord"):
            eff = paired_effect([idx[t_id][s][metric] for s in seeds],
                                [idx[c_id][s][metric] for s in seeds])
            out.append({"label": label, "treat": t_id, "ctrl": c_id,
                        "metric": metric, **eff})
    return out


def variance_decomposition(rows) -> dict:
    """把末态指标的变异拆成"配置间"与"种子内"两部分。

    用于说明 "3 个种子够不够"：种子内标准差决定了配对差值的噪声水平。
    """
    groups = by_config(rows)
    within = []
    means = []
    for cid, rs in groups.items():
        v = _clean([r["extreme_final_ord"] for r in rs])
        if len(v) > 1:
            within.append(v.std(ddof=1))
            means.append(v.mean())
    sd_within = float(np.mean(within)) if within else float("nan")
    sd_between = float(np.std(means, ddof=1)) if len(means) > 1 else float("nan")
    return {"sd_within_seed": sd_within, "sd_between_config": sd_between,
            "n_configs": len(groups),
            "icc_like": (sd_between ** 2 / (sd_between ** 2 + sd_within ** 2))
            if sd_within and sd_between and sd_within > 0 else float("nan")}


def failure_cases(rows, z_thresh: float = 2.0) -> list[dict]:
    """失败案例清单：逐次运行级别，任何一条都应能被人工复核。

    判定：backfire / 末态高于对照 / 预警在 t=0 / 事件未发生（右删失）。
    """
    out = []
    for cid, rs in by_config(rows).items():
        for r in rs:
            reasons = []
            if r["bf_any"]:
                reasons.append("backfire")
            if r["delta_extreme"] is not None and r["delta_extreme"] > 0:
                reasons.append("worse_than_control")
            if r["alert_step"] == 0:
                reasons.append("alert_at_t0")
            if r["censored"]:
                reasons.append("no_polarization_event")
            if reasons:
                out.append({"config_id": cid, "seed": r["seed"],
                            "extreme_final_ord": r["extreme_final_ord"],
                            "delta_extreme": r["delta_extreme"],
                            "excess_max": r["excess_max"],
                            "alert_step": r["alert_step"],
                            "event_step": r["event_step"],
                            "lead_time": r["lead_time"],
                            "reasons": ";".join(reasons)})
    return out
