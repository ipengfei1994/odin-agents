# -*- coding: utf-8 -*-
"""运行器：cell × seed → 逐次运行一行；一切聚合都留给分析层。

数据纪律（继承 stage0）
-----------------------
- 一行 = 一次运行，不落聚合值；
- 配对的对照轨迹在**同一 seed、同一参数、同一观测窗**下现算（带缓存），
  且在同一批节点（普通节点）上评估，避免分母漂移；
- 每行写 `traj_hash` / `network_hash`，可跨机器逐位比对；
- 逐时刻序列只对 `design.series_cells()` 指定的 cell 落盘（控制体积）。

符号约定（全阶段统一）
----------------------
`I_*` 是**改善量**：I = 对照 − 处理，**正 = 更好**。
`E_*` 是极端占比，**小 = 更好**。报告里不再出现"负改善"这种写法。
"""
from __future__ import annotations

import csv
import hashlib
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import config as pkg          # 用模块属性而不是 from-import：便于测试改路径
from . import metrics as M
from .config import MODEL_VERSION, PREREG_ID, Config, Params
from .design import Cell, cells_for, seeds, series_cells
from .model import simulate

__all__ = ["ROW_FIELDS", "SERIES_FIELDS", "run_cells", "run_row", "env_snapshot",
           "source_hash"]

ROW_FIELDS = [
    # --- 标识
    "exp", "cell_id", "group", "role", "seed_set", "seed",
    "path", "placement", "dose", "beta_gov", "tau", "steps", "budget",
    "order", "reactance_on", "gate",
    "theta", "kappa", "rho_init", "rho_couple", "lam_trust", "w_gov", "reactance_amp",
    # --- 规模
    "n_adv", "n_gov", "n_ordinary",
    # --- 结局（E 越小越好）
    "E0", "E_final", "J0", "J_final", "E_all_final", "J_all_final",
    "E_ctrl_final", "J_ctrl_final",
    # --- 改善量（I 越大越好）
    "I_final", "I_joint", "aucE", "aucE_ctrl", "I_auc",
    # --- 反噬
    "bf_final", "bf_transient", "bf_any", "excess_max", "excess_t_max",
    # --- 时间（右删失 = 空）
    "t_fall", "t_half", "censored_fall",
    # --- 机制中介量
    "aligned_t0", "aligned_switch", "pre_reduction", "reactance_exposure", "gov_cov_mean",
    # --- 成本账
    "sensitive_steps", "related_steps", "msg_count", "agent_steps",
    # --- 指纹
    "traj_hash", "network_hash", "model_version",
]

SERIES_FIELDS = ["cell_id", "seed", "t", "E", "J", "E_ctrl", "aligned", "repel"]

# 这些参数只影响"有治理"的分支，不影响无治理对照轨迹（缓存键里排除）
_CTRL_EXCLUDE = ("w_gov", "lam_trust", "lam_social", "theta", "reactance",
                 "steps", "model_version", "tau_joint")


# ---------------------------------------------------------------- 对照

_NO_GOV = Config("none", "ba", 0.0, 0)


def _control(p: Params, seed: int, steps: int, cache: dict):
    key = (p.key_tuple(exclude=_CTRL_EXCLUDE), int(steps), int(seed))
    if key not in cache:
        cache[key] = simulate(_NO_GOV, seed, p.with_steps(steps))
        if len(cache) > 64:                     # 兜底：极多参数组合时防内存爆
            cache.pop(next(iter(cache)))
    return cache[key]


# ---------------------------------------------------------------- 单次


def run_row(cell: Cell, seed: int, p: Params, ctrl_cache: dict,
            seed_set: str = "") -> tuple[dict, list[dict]]:
    """跑一个 cell 的一个种子，返回 (行, 逐时刻序列或空列表)。"""
    cfg = cell.cfg
    res = simulate(cfg, seed, p)
    steps = res.meta["steps"]
    mask = ~(res.is_adv | res.is_gov)

    E = res.series_ord["extreme"]
    J = res.series_ord["joint"]
    if cfg.mode == "none":
        E_c, J_c = E.copy(), J.copy()
    else:
        ctrl = _control(p, seed, steps, ctrl_cache)
        E_c = M.path_series(ctrl.flags_E, mask)
        J_c = M.path_series(ctrl.flags_J, mask)

    bf = M.backfire(E, E_c, p.delta_backfire) if cfg.mode != "none" else {
        "bf_final": False, "bf_transient": False, "bf_any": False,
        "excess_max": 0.0, "excess_t_max": 0}
    t_fall = M.first_below(E, p.tau_target)
    t_half = M.first_below(E, 0.5 * float(E[0]))

    d = res.diag
    row = {
        "exp": cell.exp, "cell_id": cell.cid, "group": cell.group,
        "role": cell.role, "seed_set": seed_set, "seed": int(seed),
        "path": cfg.mode, "placement": cfg.placement, "dose": round(float(cell.dose), 4),
        "beta_gov": round(float(cfg.beta_gov), 4), "tau": int(cfg.tau),
        "steps": int(steps), "budget": cfg.budget,
        "order": cfg.order_resolved, "reactance_on": cfg.reactance_on,
        "gate": cfg.gate,
        "theta": round(float(p.theta), 4), "kappa": round(float(p.kappa), 4),
        "rho_init": round(float(p.rho_init), 4),
        "rho_couple": round(float(p.rho_couple), 4),
        "lam_trust": round(float(p.lam_trust), 4),
        "w_gov": round(float(p.w_gov), 4),
        "reactance_amp": round(float(p.reactance), 4),
        "n_adv": res.cost["n_adv"], "n_gov": res.cost["n_gov"],
        "n_ordinary": res.cost["n_ordinary"],
        "E0": float(E[0]), "E_final": float(E[-1]),
        "J0": float(J[0]), "J_final": float(J[-1]),
        "E_all_final": float(res.series_all["extreme"][-1]),
        "J_all_final": float(res.series_all["joint"][-1]),
        "E_ctrl_final": float(E_c[-1]), "J_ctrl_final": float(J_c[-1]),
        "I_final": float(E_c[-1] - E[-1]),
        "I_joint": float(J_c[-1] - J[-1]),
        "aucE": M.auc(E), "aucE_ctrl": M.auc(E_c),
        "I_auc": float(M.auc(E_c) - M.auc(E)),
        "bf_final": bf["bf_final"], "bf_transient": bf["bf_transient"],
        "bf_any": bf["bf_any"], "excess_max": bf["excess_max"],
        "excess_t_max": bf["excess_t_max"],
        "t_fall": t_fall, "t_half": t_half, "censored_fall": t_fall is None,
        "aligned_t0": d["aligned_t0"], "aligned_switch": d["aligned_at_switch"],
        "pre_reduction": d["pre_reduction"],
        "reactance_exposure": d["reactance_exposure"],
        "gov_cov_mean": (float(np.nanmean(d["gov_cov"]))
                         if np.isfinite(d["gov_cov"]).any() else None),
        "sensitive_steps": res.cost["sensitive_steps"],
        "related_steps": res.cost["related_steps"],
        "msg_count": res.cost["msg_count"],
        "agent_steps": res.cost["agent_steps"],
        "traj_hash": res.meta["traj_hash"],
        "network_hash": res.meta["network_hash"],
        "model_version": MODEL_VERSION,
    }

    series: list[dict] = []
    if cell.cid in _SERIES_IDS:
        for t in range(steps + 1):
            series.append({
                "cell_id": cell.cid, "seed": int(seed), "t": t,
                "E": float(E[t]), "J": float(J[t]), "E_ctrl": float(E_c[t]),
                "aligned": float(d["aligned"][t]) if np.isfinite(d["aligned"][t]) else "",
                "repel": float(d["repel"][t]) if np.isfinite(d["repel"][t]) else "",
            })
    return row, series


_SERIES_IDS = series_cells()


# ---------------------------------------------------------------- 落盘


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, (bool, np.bool_)):
        return "True" if v else "False"
    if isinstance(v, float):
        if not np.isfinite(v):
            return ""
        return f"{v:.6g}"
    return v


def _write(rows: list[dict], path: Path, fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r.get(k)) for k in fields})


def env_snapshot() -> dict:
    try:
        import matplotlib
        mpl = matplotlib.__version__
    except Exception:                       # pragma: no cover
        mpl = "absent"
    return {
        "model_version": MODEL_VERSION,
        "prereg_id": PREREG_ID,
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "matplotlib": mpl,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def source_hash() -> str:
    """stage1 自身源码的联合哈希（判断"跑的是不是同一版代码"）。"""
    h = hashlib.sha1()
    for f in sorted(Path(__file__).resolve().parent.glob("*.py")):
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def write_log(tag: str, payload: dict, log_dir: Path | None = None) -> Path:
    pkg.ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = {"tag": tag, "env": env_snapshot(), "source_hash": source_hash(),
           "baseline_src": str(_baseline_src())}
    log.update(payload)
    path = (log_dir or pkg.LOGS) / f"run_{tag}_{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    return path


def _baseline_src() -> str:
    from ._baseline import BASE_SRC
    return BASE_SRC


def run_cells(cells: list[Cell], base: Params, seed_set: str, out_csv: Path,
              tag: str, record_series: bool = True,
              progress: bool = True, log_dir: Path | None = None) -> list[dict]:
    """cells × seeds(seed_set) 逐次运行并落盘（含运行日志）。"""
    pkg.ensure_dirs()
    t0 = time.perf_counter()
    seed_list = seeds(seed_set)
    rows: list[dict] = []
    series: list[dict] = []
    ctrl_cache: dict = {}

    for si, seed in enumerate(seed_list):
        ctrl_cache.clear()                 # 每个种子复用其对照，跨 cell 共享
        for cell in cells:
            row, ser = run_row(cell, seed, cell.params(base), ctrl_cache, seed_set)
            rows.append(row)
            if record_series and ser:
                series.extend(ser)
        if progress:
            print(f"    seed {seed} done ({si + 1}/{len(seed_list)})", flush=True)

    rows.sort(key=lambda r: (r["cell_id"], r["seed"]))
    _write(rows, out_csv, ROW_FIELDS)

    out_series = None
    if series:
        out_series = out_csv.with_name(out_csv.stem + "_series.csv")
        _write(series, out_series, SERIES_FIELDS)

    log = write_log(tag, {
        "seed_set": seed_set,
        "seeds": seed_list,
        "n_cells": len(cells),
        "cell_ids": [c.cid for c in cells],
        "n_runs": len(rows),
        "out_csv": pkg.rel(out_csv),
        "out_series": pkg.rel(out_series) if out_series else None,
        "wall_seconds": round(time.perf_counter() - t0, 2),
    }, log_dir=log_dir)
    if progress:
        print(f"  -> {pkg.rel(out_csv)}  ({len(rows)} runs, "
              f"{log['wall_seconds']}s)")
        if out_series:
            print(f"  -> {pkg.rel(out_series)}  ({len(series)} series rows)")
        print(f"  -> {pkg.rel(log)}")
    return rows


def run_experiment(exp: str, seed_set: str, base: Params | None = None,
                   record_series: bool = True, progress: bool = True) -> Path:
    """按实验名跑一个种子集，返回数据文件路径。"""
    pkg.ensure_dirs()
    base = base or Params()
    cs = cells_for(exp, seed_set)
    if not cs:
        raise ValueError(f"no cells for exp={exp} seed_set={seed_set}")
    out = pkg.DATA / f"{exp}_{seed_set}.csv"
    run_cells(cs, base, seed_set, out, tag=f"{exp}_{seed_set}",
              record_series=record_series, progress=progress)
    return out
