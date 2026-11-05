# -*- coding: utf-8 -*-
"""统计推断工具箱（不依赖 scipy，只用 numpy + math）。

设计原则（与 `S1-02_统计推断规范_v1.md` 一一对应）
----------------------------------------------------
1. **配对优先**：所有处理效应都先算同种子差值 d_i，再对 d_i 做区间估计。
   同种子下网络、初值、恶意源布点、治理节点集合完全相同（`test_pairing_identity`
   钉死），因此配对差值的方差远小于两组均值相减。
2. **两个区间**：t 区间（主口径）与 bootstrap 百分位区间（稳健性），
   两者都报；不一致时在报告里标注（通常是重尾/离群）。
3. **不做 p 值崇拜**：同时报 d_z、win_rate、区间。等价性主张（"没有差别"）
   必须用 TOST，不能用"p>0.05"冒充。
4. **率类用 Wilson**；时间类用 RMST（右删失下唯一可估的"平均时间"）。
5. **多重比较**：族内 Holm；族在跑之前登记（`S1-01` §5）。

记号：本文件里 `I` 一律指**改善量**（越大越好），`E` 指极端占比（越小越好）。
"""
from __future__ import annotations

import math

import numpy as np

from ._baseline import analysis as _A

__all__ = [
    "t_crit", "t_sf", "t_sf2", "mean_ci", "wilson",
    "paired_effect", "sign_flip_p", "bootstrap_ci", "tost", "holm", "bh",
    "pava", "isotonic_r2", "jt_trend", "logit_fit", "logit_threshold",
    "piecewise_fit", "knot_bootstrap", "rmst_pair", "lincomb", "grade_evidence",
    "Z975",
]

Z975 = 1.959963984540054
t_crit = _A.t_crit
mean_ci = _A.mean_ci
wilson = _A.wilson


# ---------------------------------------------------------------- t 分布


def _betacf(a: float, b: float, x: float, itmax: int = 200,
            eps: float = 3e-12) -> float:
    """连分式（Numerical Recipes betacf），用于正则化不完全 Beta。"""
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, itmax + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < 1e-30:
            d = 1e-30
        c = 1.0 + aa / c
        if abs(c) < 1e-30:
            c = 1e-30
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betai(a: float, b: float, x: float) -> float:
    """正则化不完全 Beta 函数 I_x(a,b)。"""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    bt = math.exp(lbeta + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_sf2(t: float, df: float) -> float:
    """双侧 p 值 P(|T_df| >= |t|)。"""
    if df <= 0 or not math.isfinite(t):
        return float("nan")
    x = df / (df + t * t)
    return float(_betai(df / 2.0, 0.5, x))


def t_sf(t: float, df: float) -> float:
    """单侧 p 值 P(T_df > t)。"""
    p2 = t_sf2(t, df)
    if not math.isfinite(p2):
        return float("nan")
    return p2 / 2.0 if t >= 0 else 1.0 - p2 / 2.0


# ---------------------------------------------------------------- 基础工具


def _clean_pair(x, y) -> tuple[np.ndarray, np.ndarray]:
    a = np.asarray(x, dtype=float)
    b = np.asarray(y, dtype=float)
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    ok = np.isfinite(a) & np.isfinite(b)
    return a[ok], b[ok]


def bootstrap_ci(d: np.ndarray, n_boot: int = 4000, seed: int = 0,
                 level: float = 0.95) -> tuple[float, float]:
    """配对差值的 bootstrap 百分位区间（对重尾/离群更稳）。"""
    d = np.asarray(d, dtype=float)
    d = d[np.isfinite(d)]
    if d.size < 2:
        return float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, d.size, size=(n_boot, d.size))
    means = d[idx].mean(axis=1)
    lo = float(np.quantile(means, (1 - level) / 2))
    hi = float(np.quantile(means, 1 - (1 - level) / 2))
    return lo, hi


def sign_flip_p(d: np.ndarray, n_mc: int = 20000, seed: int = 0,
                exact_max: int = 16) -> float:
    """配对差值的符号翻转置换检验（H0：差值分布关于 0 对称）。

    n ≤ exact_max 时穷举 2^n 个符号组合（精确），否则蒙特卡洛。
    """
    d = np.asarray(d, dtype=float)
    d = d[np.isfinite(d)]
    n = d.size
    if n == 0:
        return float("nan")
    obs = abs(float(d.mean()))
    if n <= exact_max:
        k = np.arange(1 << n, dtype=np.int64)
        signs = ((k[:, None] >> np.arange(n, dtype=np.int64)) & 1) * 2.0 - 1.0
        perm = (signs * d[None, :]).mean(axis=1)
        return float(np.mean(np.abs(perm) >= obs - 1e-12))
    rng = np.random.default_rng(seed)
    signs = rng.choice(np.array([-1.0, 1.0]), size=(n_mc, n))
    perm = (signs * d[None, :]).mean(axis=1)
    return float((np.sum(np.abs(perm) >= obs - 1e-12) + 1) / (n_mc + 1))


def paired_effect(treat, ctrl, n_boot: int = 4000, seed: int = 0) -> dict:
    """同种子配对效应。`I` 口径：越大越好（正 = 处理更优）。

    返回
    ----
    n, diff, sd_diff, se, lo, hi, dz, win_rate, p_t, p_sign, boot_lo, boot_hi
    """
    t, c = _clean_pair(treat, ctrl)
    n = len(t)
    if n < 2:
        return {"n": int(n), "diff": float("nan"), "sd_diff": float("nan"),
                "se": float("nan"), "lo": float("nan"), "hi": float("nan"),
                "dz": float("nan"), "win_rate": float("nan"),
                "p_t": float("nan"), "p_sign": float("nan"),
                "boot_lo": float("nan"), "boot_hi": float("nan")}
    d = t - c
    m = float(d.mean())
    sd = float(d.std(ddof=1))
    se = sd / math.sqrt(n) if sd > 0 else float("nan")
    h = t_crit(n - 1) * se if math.isfinite(se) else float("nan")
    tstat = m / se if (math.isfinite(se) and se > 0) else float("nan")
    b_lo, b_hi = bootstrap_ci(d, n_boot=n_boot, seed=seed)
    return {
        "n": int(n), "diff": m, "sd_diff": sd, "se": se,
        "lo": m - h if math.isfinite(h) else float("nan"),
        "hi": m + h if math.isfinite(h) else float("nan"),
        "dz": (m / sd) if sd > 0 else float("nan"),
        "win_rate": float(np.mean(d > 0)),
        "p_t": t_sf2(tstat, n - 1),
        "p_sign": sign_flip_p(d, seed=seed),
        "boot_lo": b_lo, "boot_hi": b_hi,
    }


def tost(treat, ctrl, margin: float, alpha: float = 0.05) -> dict:
    """双单侧等价检验（TOST）。用于"某机制关掉后优势消失"这类主张。

    等价区间 (−margin, +margin)；只有两个单侧检验都显著才判定"等价"。
    注意：等价 ≠ 没差别，而是"差别小到业务上可忽略"，margin 必须事先定。
    """
    t, c = _clean_pair(treat, ctrl)
    n = len(t)
    if n < 3:
        return {"n": int(n), "diff": float("nan"), "p_tost": float("nan"),
                "equivalent": None}
    d = t - c
    m, sd = float(d.mean()), float(d.std(ddof=1))
    se = sd / math.sqrt(n) if sd > 0 else float("nan")
    if not math.isfinite(se) or se <= 0:
        return {"n": int(n), "diff": m, "p_tost": float("nan"), "equivalent": None}
    df = n - 1
    p1 = t_sf((m + margin) / se, df)      # H0: diff <= -margin
    p2 = t_sf(-(m - margin) / se, df)     # H0: diff >= +margin
    p = max(p1, p2)
    return {"n": int(n), "diff": m, "se": se, "margin": margin,
            "p_lower": p1, "p_upper": p2, "p_tost": p,
            "equivalent": bool(p < alpha)}


def holm(pvals: list[float], alpha: float = 0.05) -> list[float]:
    """Holm 逐步法校正（返回调整后 p，顺序与输入一致）。"""
    p = np.asarray(pvals, dtype=float)
    n = p.size
    order = np.argsort(p)
    adj = np.empty(n)
    running = 0.0
    for i, idx in enumerate(order):
        val = (n - i) * p[idx]
        running = max(running, val)
        adj[idx] = min(1.0, running)
    return [float(v) for v in adj]


def bh(pvals: list[float]) -> list[float]:
    """Benjamini–Hochberg FDR（探索性分析用，确认性分析不用）。"""
    p = np.asarray(pvals, dtype=float)
    n = p.size
    order = np.argsort(p)[::-1]
    adj = np.empty(n)
    running = 1.0
    for i, idx in enumerate(order):
        rank = n - i
        running = min(running, n / rank * p[idx])
        adj[idx] = min(1.0, running)
    return [float(v) for v in adj]


# ---------------------------------------------------------------- 形状 / 趋势


def pava(y, w=None) -> np.ndarray:
    """保序回归（Pool Adjacent Violators）：最小二乘意义下的单调非降拟合。"""
    y = np.asarray(y, dtype=float)
    n = y.size
    if n == 0:
        return y
    w = np.ones(n) if w is None else np.asarray(w, dtype=float)
    val = list(y)
    wt = list(w)
    cnt = [1] * n
    i = 0
    while i < len(val) - 1:
        if val[i] <= val[i + 1] + 1e-15:
            i += 1
            continue
        nw = wt[i] + wt[i + 1]
        nv = (val[i] * wt[i] + val[i + 1] * wt[i + 1]) / nw
        val[i:i + 2] = [nv]
        wt[i:i + 2] = [nw]
        cnt[i:i + 2] = [cnt[i] + cnt[i + 1]]
        if i > 0:
            i -= 1
    return np.repeat(np.asarray(val, dtype=float), cnt)


def isotonic_r2(x, y, increasing: bool = True) -> dict:
    """单调形状的解释力：R2_iso = 1 − SSE(fit)/SSE(常数模型)。

    R2_iso 接近 1 ⇒ 数据几乎就是单调的；接近 0 ⇒ 没有单调结构。
    与线性 R2 的差别：不预设线性，只假设方向。
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    order = np.argsort(x)
    yy = y[order] if increasing else -y[order]
    fit = pava(yy)
    if not increasing:
        fit = -fit
    sse = float(np.sum((y[order] - fit) ** 2))
    sst = float(np.sum((y - y.mean()) ** 2))
    return {"r2_iso": (1.0 - sse / sst) if sst > 0 else float("nan"),
            "sse": sse, "sst": sst, "n": int(len(y))}


def jt_trend(groups: list) -> dict:
    """Jonckheere–Terpstra 趋势检验（组按预先指定的顺序排列）。

    H1：存在单调趋势（不是"任两组有差"）。相比 KW 检验，它直接对"越…越…"下结论。
    连续型结局下几乎无并列，未做并列校正（在 docstring 里声明）。
    """
    gs = [np.asarray(g, dtype=float) for g in groups if len(g)]
    if len(gs) < 2:
        return {"z": float("nan"), "p": float("nan"), "U": float("nan")}
    U = 0.0
    for i in range(len(gs)):
        for j in range(i + 1, len(gs)):
            U += float(np.sum(gs[j][None, :] > gs[i][:, None]))
    ns = np.array([len(g) for g in gs], dtype=float)
    N = ns.sum()
    mean_u = (N ** 2 - float(np.sum(ns ** 2))) / 4.0
    var_u = (N ** 2 * (2 * N + 3) - float(np.sum(ns ** 2 * (2 * ns + 3)))) / 72.0
    if var_u <= 0:
        return {"z": float("nan"), "p": float("nan"), "U": U}
    z = (U - mean_u) / math.sqrt(var_u)
    # JT 的零分布在大样本下为正态；用 erfc 直接算双侧 p，比对超大 df 的 t 更稳
    p = math.erfc(abs(z) / math.sqrt(2.0))
    return {"z": float(z), "p": float(p), "U": U,
            "n_groups": len(gs), "n": int(N)}


# ---------------------------------------------------------------- 阈值识别


def logit_fit(x, y, max_iter: int = 200, tol: float = 1e-10) -> dict:
    """两参数 logistic（截距 + 斜率），IRLS。返回阈值 x* = −a/b。"""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.size < 4 or len(np.unique(y)) < 2:
        return {"a": float("nan"), "b": float("nan"), "se_b": float("nan"),
                "p_slope": float("nan"), "threshold": float("nan"),
                "converged": False}
    X = np.column_stack([np.ones_like(x), x])
    beta = np.zeros(2)
    ok = False
    H = None
    for _ in range(max_iter):
        eta = np.clip(X @ beta, -30, 30)
        mu = 1.0 / (1.0 + np.exp(-eta))
        w = np.clip(mu * (1 - mu), 1e-9, None)
        z = eta + (y - mu) / w
        xtw = X.T * w
        H = xtw @ X
        try:
            new = np.linalg.solve(H, xtw @ z)
        except np.linalg.LinAlgError:
            new = np.linalg.pinv(H) @ (xtw @ z)
        if not np.all(np.isfinite(new)):
            break
        if np.max(np.abs(new - beta)) < tol:
            beta = new
            ok = True
            break
        beta = new
    se_b = float("nan")
    if H is not None:
        try:
            cov = np.linalg.pinv(H)          # (X'WX)^{-1}，不是 (X'X)^{-1}
            se_b = float(math.sqrt(max(cov[1, 1], 0.0)))
        except np.linalg.LinAlgError:
            se_b = float("nan")
    b = float(beta[1])
    th = float(-beta[0] / b) if abs(b) > 1e-12 else float("nan")
    df = max(x.size - 2, 1)
    return {"a": float(beta[0]), "b": b, "se_b": se_b,
            "p_slope": t_sf2(b / se_b, df) if se_b and np.isfinite(se_b) else float("nan"),
            "threshold": th, "converged": ok}


def logit_threshold(x, y, n_boot: int = 600, seed: int = 0,
                    span: float | None = None) -> dict:
    """logistic 阈值 + bootstrap 区间 + "是否存在稳定阈值"的判定。

    判定规则（预注册，见 S1-01 §5.6）：
    - `b` 的方向与显著性：斜率不显著 ⇒ 无阈值证据
    - 阈值 CI 的宽度 < 0.5·span 且落在观测范围内 ⇒ "可识别"
    - 否则 ⇒ "未发现稳定临界阈值"（不得人为造一个点）
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    base = logit_fit(x, y)
    span = float(span if span is not None else (np.nanmax(x) - np.nanmin(x)))
    rng = np.random.default_rng(seed)
    ths = []
    n = x.size
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        if len(np.unique(y[idx])) < 2:
            continue
        f = logit_fit(x[idx], y[idx])
        if np.isfinite(f["threshold"]):
            ths.append(f["threshold"])
    if ths:
        lo, hi = float(np.quantile(ths, 0.025)), float(np.quantile(ths, 0.975))
    else:
        lo = hi = float("nan")
    slope_ok = bool(np.isfinite(base["p_slope"]) and base["p_slope"] < 0.05)
    width_ok = bool(np.isfinite(hi - lo) and (hi - lo) < 0.5 * span)
    in_range = bool(np.isfinite(base["threshold"]) and
                    np.nanmin(x) <= base["threshold"] <= np.nanmax(x))
    identified = bool(slope_ok and width_ok and in_range)
    return {**base, "th_lo": lo, "th_hi": hi, "span": span,
            "slope_significant": slope_ok, "in_range": in_range,
            "identified": identified,
            "verdict": ("阈值可识别" if identified
                        else "未发现稳定临界阈值")}


def piecewise_fit(x, y, min_frac: float = 0.15) -> dict:
    """单拐点分段线性（连续型：y = a + b1(x−k) + b2(x−k)+）。

    返回拐点 k、左右斜率、与"无拐点线性模型"的 SSE 改善。
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.size < 6 or len(np.unique(x)) < 4:
        return {"knot": float("nan"), "slope_left": float("nan"),
                "slope_right": float("nan"), "sse": float("nan"),
                "sse_linear": float("nan"), "improvement": float("nan")}
    order = np.argsort(x)
    xs, ys = x[order], y[order]
    lo, hi = np.quantile(xs, [min_frac, 1 - min_frac])
    knots = np.unique(xs[(xs >= lo) & (xs <= hi)])
    best = None
    for k in knots:
        X = np.column_stack([np.ones_like(xs), xs - k, np.maximum(xs - k, 0.0)])
        beta, *_ = np.linalg.lstsq(X, ys, rcond=None)
        resid = ys - X @ beta
        sse = float(resid @ resid)
        if best is None or sse < best["sse"]:
            best = {"knot": float(k), "sse": sse,
                    "slope_left": float(beta[1]),
                    "slope_right": float(beta[1] + beta[2])}
    X0 = np.column_stack([np.ones_like(xs), xs])
    b0, *_ = np.linalg.lstsq(X0, ys, rcond=None)
    sse0 = float(np.sum((ys - X0 @ b0) ** 2))
    best["sse_linear"] = sse0
    best["improvement"] = (1.0 - best["sse"] / sse0) if sse0 > 0 else float("nan")
    return best


def knot_bootstrap(x, y, n_boot: int = 400, seed: int = 0,
                   min_frac: float = 0.15) -> dict:
    """拐点的 bootstrap 区间 + 可识别性判定（同 logit_threshold 的规则）。"""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    base = piecewise_fit(x, y, min_frac=min_frac)
    span = float(np.nanmax(x) - np.nanmin(x))
    rng = np.random.default_rng(seed)
    ks = []
    n = x.size
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        f = piecewise_fit(x[idx], y[idx], min_frac=min_frac)
        if np.isfinite(f["knot"]):
            ks.append(f["knot"])
    if ks:
        lo, hi = float(np.quantile(ks, 0.025)), float(np.quantile(ks, 0.975))
    else:
        lo = hi = float("nan")
    identified = bool(np.isfinite(hi - lo) and (hi - lo) < 0.5 * span)
    return {**base, "k_lo": lo, "k_hi": hi, "span": span,
            "identified": identified,
            "verdict": "拐点可识别" if identified else "未发现稳定拐点"}


# ---------------------------------------------------------------- 时间 / 组合


def rmst_pair(t_treat, t_ctrl, horizon: int) -> dict:
    """配对的时间改善：d_i = min(t_ctrl,T) − min(t_treat,T)（正 = 处理更快达标）。

    右删失用 None → T 处理（受限平均时间），删失比例单独报。
    为什么不能先删掉删失样本：治理有效的运行恰恰"永远达不到阈值"，
    删掉它们会系统性低估处理组的时间。
    """
    def _cap(ts):
        return np.asarray([float(horizon) if t is None else float(min(int(t), horizon))
                           for t in ts], dtype=float)

    a = _cap(t_treat)
    b = _cap(t_ctrl)
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    out = paired_effect(b, a) if n >= 2 else {
        "n": int(n), "diff": float("nan"), "lo": float("nan"),
        "hi": float("nan"), "dz": float("nan"), "win_rate": float("nan")}
    out["censored_treat"] = (float(np.mean(np.isclose(a, horizon))) if n else float("nan"))
    out["censored_ctrl"] = (float(np.mean(np.isclose(b, horizon))) if n else float("nan"))
    return out


def lincomb(idx: dict, terms: list[tuple[str, float]], field: str) -> tuple[list[int], np.ndarray]:
    """按种子构造线性组合 Σ w·x（用于消融的可加分解与交互项）。

    idx  : {cell_id: {seed: row}}
    terms: [(cell_id, weight), ...]
    """
    cids = [c for c, _ in terms]
    if not cids or any(c not in idx for c in cids):
        return [], np.asarray([], dtype=float)
    common = sorted(set.intersection(*[set(idx[c].keys()) for c in cids]))
    vals = np.array([
        sum(w * float(idx[c][s][field]) for c, w in terms) for s in common
    ], dtype=float)
    return common, vals


def grade_evidence(effect: float, lo: float, hi: float, dz: float | None = None,
                   reproduced: bool = False, n_ledgers: int = 1,
                   margin: float = 0.0) -> dict:
    """证据强度分级（报告里的"证据强度"列）。

    强：区间排除 0（或完全落入 ±margin 的等价带）且确认集复现 且 ≥2 种预算账本同向
    中：区间排除 0，但未复现或只有 1 种账本
    弱：方向一致但区间跨 0
    不判定：区间缺失（样本不足/全删失）
    这一分级是**报告口径**，不替代统计量本身。
    """
    if not (np.isfinite(effect) and np.isfinite(lo) and np.isfinite(hi)):
        return {"grade": "不判定", "reason": "区间缺失"}
    if margin > 0:
        decisive = (lo > -margin) and (hi < margin)
        reason = f"落入 ±{margin:g} 等价带" if decisive else "未落入等价带"
    else:
        decisive = (lo > 0.0) or (hi < 0.0)
        reason = "区间排除 0" if decisive else "区间跨 0"
    if not decisive:
        return {"grade": "弱", "reason": reason}
    if reproduced and n_ledgers >= 2:
        return {"grade": "强", "reason": reason + "；复现且账本稳健"}
    if reproduced or n_ledgers >= 2:
        return {"grade": "中", "reason": reason + ("；已复现" if reproduced else "；单账本")}
    return {"grade": "中", "reason": reason + "；未复现"}
