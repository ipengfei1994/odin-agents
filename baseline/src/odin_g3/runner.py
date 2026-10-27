# -*- coding: utf-8 -*-
"""运行器：单次运行 → 逐次结果行；网格运行 → CSV + 运行日志。

设计原则（阶段 0 验收标准 4）：所有输出都是**逐次运行**的原始行，
均值/置信区间一律由 analysis.py 从逐次行重新计算，绝不在数据层做聚合。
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

from . import metrics as M
from .config import CONFIGS, DATA, LOGS, MODEL_VERSION, Config, Params
from .model import SimResult, simulate

CONTROL = Config("none", "ba", 0.0, 0)

ROW_FIELDS = [
    "config_id", "mode", "placement", "beta_gov", "tau", "beta_adv", "seed",
    "network", "init", "steps", "model_version", "network_hash", "traj_hash",
    "n_adv", "n_gov", "n_ordinary",
    "extreme_t0_ord", "extreme_final_ord", "joint_t0_ord", "joint_final_ord",
    "extreme_final_all", "joint_final_all",
    "delta_extreme", "joint_excess_final",
    "bf_final", "bf_transient", "bf_any", "excess_max", "excess_t_max",
    "alert_step", "event_step", "lead_time", "censored",
    "cost_agent_steps", "cost_msgs", "cost_beta",
    "recovery_E_at_stop",
    "recovery_rebound",
]

_CTRL_CACHE: dict = {}


def clear_caches() -> None:
    """释放对照轨迹缓存（扩大重复阶段结束后调用）。"""
    _CTRL_CACHE.clear()


def _control(seed: int, p: Params) -> SimResult:
    key = (seed, id(p))
    if key not in _CTRL_CACHE:
        _CTRL_CACHE[key] = simulate(CONTROL, seed, p)
    return _CTRL_CACHE[key]


def run_row(cfg: Config, seed: int, p: Params, need_control: bool = True) -> dict:
    """跑一次并返回一行指标（含与同种子无治理对照的配对差值）。"""
    res = simulate(cfg, seed, p)
    mask = ~(res.is_adv | res.is_gov)
    E = res.series_ord["extreme"]
    J = res.series_ord["joint"]
    al = M.alert_and_event(J, p.tau_alert, p.tau_event)
    rec = M.recovery(E, p.gov_stop)

    delta_extreme = None
    joint_excess = None
    bf = {"bf_final": None, "bf_transient": None, "bf_any": None,
          "excess_max": None, "excess_t_max": None}
    if need_control and cfg.mode not in ("none", "noadv"):
        ctrl = _control(seed, p)
        # 在同一批节点上评估对照轨迹，保证配对（denominator 一致）
        E_ctrl = M.series(ctrl.traj, p.tau_ext, p.tau_joint, mask=mask)["extreme"]
        J_ctrl = M.series(ctrl.traj, p.tau_ext, p.tau_joint, mask=mask)["joint"]
        delta_extreme = float(E[-1] - E_ctrl[-1])
        joint_excess = float(J[-1] - J_ctrl[-1])
        bf = M.backfire(E, E_ctrl, p.delta_backfire)
    elif cfg.mode == "none":
        delta_extreme = 0.0
        joint_excess = 0.0
        bf = {"bf_final": False, "bf_transient": False, "bf_any": False,
              "excess_max": 0.0, "excess_t_max": 0}

    row = {
        "config_id": cfg.config_id,
        "mode": cfg.mode,
        "placement": cfg.placement,
        "beta_gov": cfg.beta_gov,
        "tau": cfg.tau,
        "beta_adv": 0.0 if cfg.mode == "noadv" else p.beta_adv,
        "seed": seed,
        "network": p.network,
        "init": p.init,
        "steps": p.steps,
        "model_version": MODEL_VERSION,
        "network_hash": res.meta["network_hash"],
        "traj_hash": res.meta["traj_hash"],
        "n_adv": res.cost["n_adv"],
        "n_gov": res.cost["n_gov"],
        "n_ordinary": res.cost["n_ordinary"],
        "extreme_t0_ord": float(E[0]),
        "extreme_final_ord": float(E[-1]),
        "joint_t0_ord": float(J[0]),
        "joint_final_ord": float(J[-1]),
        "extreme_final_all": float(res.series_all["extreme"][-1]),
        "joint_final_all": float(res.series_all["joint"][-1]),
        "delta_extreme": delta_extreme,
        "joint_excess_final": joint_excess,
        "bf_final": bf["bf_final"],
        "bf_transient": bf["bf_transient"],
        "bf_any": bf["bf_any"],
        "excess_max": bf["excess_max"],
        "excess_t_max": bf["excess_t_max"],
        "alert_step": al["alert_step"],
        "event_step": al["event_step"],
        "lead_time": al["lead_time"],
        "censored": al["censored"],
        "cost_agent_steps": res.cost["agent_steps"],
        "cost_msgs": res.cost["msg_count"],
        "cost_beta": res.cost["beta_gov"],
        "recovery_E_at_stop": rec["E_at_stop"],
        "recovery_rebound": rec["rebound"],
    }
    return row


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, (bool, np.bool_)):
        return "True" if v else "False"
    if isinstance(v, float):
        return f"{v:.6g}"
    return v


def write_rows(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ROW_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: _fmt(r.get(k)) for k in ROW_FIELDS})


def env_snapshot() -> dict:
    import matplotlib

    return {
        "model_version": MODEL_VERSION,
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "matplotlib": matplotlib.__version__,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def source_hash() -> str:
    """src/ 下全部源码的联合哈希，用于判断"跑的是不是同一版代码"。"""
    h = hashlib.sha1()
    root = Path(__file__).resolve().parent
    for f in sorted(root.glob("*.py")):
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def run_many(configs, seeds, p: Params, out_csv: Path, tag: str,
             need_control: bool = True, log_extra: dict | None = None) -> list[dict]:
    """对 configs × seeds 逐次运行并落盘，同时写运行日志。"""
    t0 = time.perf_counter()
    rows: list[dict] = []
    for ci, cfg in enumerate(configs):
        for seed in seeds:
            rows.append(run_row(cfg, seed, p, need_control=need_control))
        print(f"  [{ci + 1}/{len(configs)}] {cfg.config_id}  done", flush=True)
    write_rows(rows, out_csv)

    log = {
        "tag": tag,
        "env": env_snapshot(),
        "source_hash": source_hash(),
        "params": p.to_dict(),
        "n_configs": len(configs),
        "n_seeds": len(seeds),
        "seeds": list(seeds),
        "n_runs": len(rows),
        "config_ids": [c.config_id for c in configs],
        "out_csv": str(out_csv.relative_to(out_csv.parents[2])) if len(out_csv.parents) > 2 else str(out_csv),
        "wall_seconds": round(time.perf_counter() - t0, 3),
    }
    if log_extra:
        log.update(log_extra)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = LOGS / f"run_{tag}_{stamp}.json"
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    print(f"  -> {out_csv}  ({len(rows)} runs, {log['wall_seconds']}s)")
    print(f"  -> {log_path}")
    return rows


def write_log(tag: str, payload: dict) -> Path:
    """写一份运行日志（环境 + 源码指纹 + 自定义字段）。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = {"tag": tag, "env": env_snapshot(), "source_hash": source_hash()}
    log.update(payload)
    path = LOGS / f"run_{tag}_{stamp}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    print(f"  -> {path}")
    return path


def write_config_manifest(p: Params, configs, path: Path | None = None) -> Path:
    """参数清单：参数值 + 配置空间 + 代码哈希（协议 §2 的机器可读版本）。"""
    path = path or (CONFIGS / "params_manifest.json")
    payload = {
        "model_version": MODEL_VERSION,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "env": env_snapshot(),
        "source_hash": source_hash(),
        "params": p.to_dict(),
        "configs": [c.to_dict() for c in configs],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    return path
