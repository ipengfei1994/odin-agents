"""M09 滚动统计：均值、OLS 趋势斜率、固定口径方差与一阶自相关 AC1。

公式口径（``设计/sptin4--.md`` §6）：

    mean_t = sum(P_r) / W
    Var_t  = sum((P_r - mean_t)^2) / (W - ddof)
    AC1_t  = sum(y_r * y_{r-1}) / sum(y_r^2),  y_r = P_r - mean_t
    beta_t = sum((s - s_bar)(P_s - P_bar)) / sum((s - s_bar)^2)

窗口不足返回 ``insufficient_history``，不填充 0；常数序列的 AC1 分母为 0，
返回 ``None`` 并列入 ``undefined_features``，不把未定义量静默当成 0。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

INSUFFICIENT_HISTORY = "insufficient_history"
VALID = "valid"


@dataclass(frozen=True)
class RollingStats:
    """一个窗口的全部可解释特征；缺失特征以 ``None`` 表示而非补 0。"""

    status: str
    window_size: int
    ddof: int
    valid_observations: int
    mean: float | None = None
    variance: float | None = None
    ac1: float | None = None
    trend_slope: float | None = None
    slope_stderr: float | None = None
    slope_ci95: tuple[float, float] | None = None
    r_squared: float | None = None
    level: float | None = None
    change: float | None = None
    undefined_features: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_values(self) -> dict[str, float]:
        """只导出有限数值特征，便于规则引擎统一取值。"""
        candidates = {
            "level": self.level,
            "mean": self.mean,
            "variance": self.variance,
            "ac1": self.ac1,
            "trend_slope": self.trend_slope,
            "slope_stderr": self.slope_stderr,
            "r_squared": self.r_squared,
            "change": self.change,
        }
        return {
            name: float(value)
            for name, value in candidates.items()
            if value is not None and math.isfinite(float(value))
        }


def _clean_window(
    values: Sequence[float | None], window_size: int
) -> tuple[np.ndarray, int, list[str]]:
    """从序列尾部取最多 W 个有效观测；缺失与非有限值只计数，不补 0。"""
    notes: list[str] = []
    missing = 0
    non_finite = 0
    valid: list[float] = []
    for value in values:
        if value is None:
            missing += 1
            continue
        numeric = float(value)
        if not math.isfinite(numeric):
            non_finite += 1
            continue
        valid.append(numeric)
    if missing:
        notes.append(f"窗口内缺失观测 {missing} 个，未填充为 0")
    if non_finite:
        notes.append(f"窗口内非有限观测 {non_finite} 个，已排除")
    window = np.asarray(valid[-window_size:], dtype=float)
    return window, len(valid), notes


def rolling_mean(values: Sequence[float | None], window_size: int) -> float | None:
    """最近窗口的算术均值；窗口不足返回 ``None``。"""
    stats = compute_rolling(values, window_size=window_size)
    return stats.mean


def rolling_variance(
    values: Sequence[float | None], window_size: int, *, ddof: int = 1
) -> float | None:
    """固定 ``ddof`` 口径的滚动方差；窗口不足返回 ``None``。"""
    stats = compute_rolling(values, window_size=window_size, ddof=ddof)
    return stats.variance


def autocorrelation_lag1(window: np.ndarray) -> float | None:
    """去均值后的滞后一阶自相关；分母为 0 时返回 ``None``。"""
    y = np.asarray(window, dtype=float) - float(np.mean(window))
    denominator = float(np.dot(y, y))
    if denominator <= 0.0 or not math.isfinite(denominator):
        return None
    numerator = float(np.dot(y[1:], y[:-1]))
    return numerator / denominator


def ols_slope(window: np.ndarray) -> tuple[float, float | None, tuple[float, float] | None, float | None]:
    """对窗口内 ``s = 1..W`` 做 OLS，返回斜率、标准误、95% CI 与 R²。

    CI 使用正态近似 ``beta ± 1.96 * stderr``，仅作为拟合误差记录，
    不是对「风险上升」的显著性检验。
    """
    s = np.arange(1, len(window) + 1, dtype=float)
    s_bar = float(np.mean(s))
    s_centered = s - s_bar
    sxx = float(np.dot(s_centered, s_centered))
    if sxx <= 0.0:
        return 0.0, None, None, None
    p_bar = float(np.mean(window))
    beta = float(np.dot(s_centered, window - p_bar) / sxx)
    residuals = window - (p_bar + beta * s_centered)
    sse = float(np.dot(residuals, residuals))
    sst = float(np.dot(window - p_bar, window - p_bar))

    stderr: float | None = None
    ci: tuple[float, float] | None = None
    dof = len(window) - 2
    if dof > 0:
        stderr = math.sqrt(sse / dof / sxx)
        ci = (beta - 1.96 * stderr, beta + 1.96 * stderr)
    r_squared = None if sst <= 0.0 else 1.0 - sse / sst
    return beta, stderr, ci, r_squared


def compute_rolling(
    values: Sequence[float | None], *, window_size: int, ddof: int = 1
) -> RollingStats:
    """计算最近 ``window_size`` 个有效观测的滚动特征向量。"""
    if window_size < 2:
        raise ValueError("window_size 至少为 2")
    if ddof < 0 or ddof >= window_size:
        raise ValueError("ddof 必须满足 0 <= ddof < window_size")

    window, valid_count, notes = _clean_window(values, window_size)
    if len(window) < window_size:
        return RollingStats(
            status=INSUFFICIENT_HISTORY,
            window_size=window_size,
            ddof=ddof,
            valid_observations=len(window),
            notes=notes
            + [
                f"有效观测 {len(window)}/{window_size}，窗口不足；"
                f"返回 insufficient_history，不填充 0（累计有效观测 {valid_count}）"
            ],
        )

    mean = float(np.mean(window))
    variance = float(np.var(window, ddof=ddof))
    ac1 = autocorrelation_lag1(window)
    beta, stderr, ci, r_squared = ols_slope(window)
    undefined: list[str] = []
    if ac1 is None:
        undefined.append("ac1")
        notes.append("窗口序列为常数，AC1 分母为 0，记为未定义而非 0")

    return RollingStats(
        status=VALID,
        window_size=window_size,
        ddof=ddof,
        valid_observations=len(window),
        mean=mean,
        variance=variance,
        ac1=ac1,
        trend_slope=beta,
        slope_stderr=stderr,
        slope_ci95=ci,
        r_squared=r_squared,
        level=float(window[-1]),
        change=float(window[-1] - window[-2]),
        undefined_features=undefined,
        notes=notes,
    )


__all__ = [
    "INSUFFICIENT_HISTORY",
    "VALID",
    "RollingStats",
    "compute_rolling",
    "rolling_mean",
    "rolling_variance",
    "autocorrelation_lag1",
    "ols_slope",
]
