# -*- coding: utf-8 -*-
"""阶段 0 报告生成：表 1-7 与图 1-5，全部从 data/ 下的逐次运行行重建。

输出目录：stage0/reports/（表在 tables/，图在 figures/）
"""
from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np

from . import plots
from .analysis import (by_config, contrasts, failure_cases, load_rows, mean_ci,
                       paired_effect, sample_size_paired, summarize_by_config,
                       variance_decomposition, wilson)
from .config import DATA, ROOT

STAGE0 = ROOT.parent / "stage0"
OUT = STAGE0 / "reports"
TAB = OUT / "tables"
FIG = OUT / "figures"

# 文档 appendix A 的实测记录（逐字转录，仅用于对齐核对，不参与任何计算）
DOC_REFERENCE = {
    "none_ba_b000_t00": {"extreme": 0.874, "joint": 0.851, "backfire": None},
    "direct_random_b050_t60": {"extreme": 0.849, "joint": 0.832, "backfire": 0.33},
    "direct_random_b100_t60": {"extreme": 0.831, "joint": 0.818, "backfire": 0.33},
    "direct_random_b200_t60": {"extreme": 0.755, "joint": 0.751, "backfire": 0.00},
    "cross_random_b050_t60": {"extreme": 0.842, "joint": 0.827, "backfire": 0.33},
    "cross_random_b100_t60": {"extreme": 0.819, "joint": 0.810, "backfire": 0.33},
    "cross_random_b200_t60": {"extreme": 0.707, "joint": 0.704, "backfire": 0.00},
    "direct_hub_b200_t60": {"extreme": 0.765, "joint": None, "backfire": None},
    "cross_hub_b200_t60": {"extreme": 0.719, "joint": None, "backfire": None},
    "cross_random_b200_t30": {"extreme": 0.714, "joint": None, "backfire": None},
    "cross_hub_b200_t30": {"extreme": 0.720, "joint": None, "backfire": None},
}


def _write_csv(rows: list[dict], path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return path
    keys = list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r[k] is None else
                            (f"{r[k]:.6g}" if isinstance(r[k], float) else r[k]))
                        for k in keys})
    return path


def _clip01(v):
    if v is None or (isinstance(v, float) and v != v):
        return v
    return max(0.0, min(1.0, v))


def table1_grid(summary):
    rows = []
    for s in summary:
        doc = DOC_REFERENCE.get(s["config_id"], {})
        rows.append({
            "config_id": s["config_id"], "mode": s["mode"], "placement": s["placement"],
            "beta_gov": s["beta_gov"], "tau": s["tau"], "n_seeds": s["n_seeds"],
            "extreme_v1": round(s["extreme_mean"], 4),
            "extreme_ci_lo": round(_clip01(s["extreme_lo"]), 4),
            "extreme_ci_hi": round(_clip01(s["extreme_hi"]), 4),
            "joint_v1": round(s["joint_mean"], 4),
            "extreme_all_v1": round(s["extreme_all_mean"], 4),
            "composition_gap": round(s["extreme_all_mean"] - s["extreme_mean"], 4),
            "delta_v1": round(s["delta_mean"], 4),
            # 文档口径：Δextreme 记为"改善量"（正=更好），与 v1 的 treat−ctrl 反号
            "delta_improve_docsign": round(-s["delta_mean"], 4),
            "delta_ci_lo": round(s["delta_lo"], 4),
            "delta_ci_hi": round(s["delta_hi"], 4),
            "backfire_rate_v1": round(s["backfire_rate"], 4) if s["backfire_rate"] == s["backfire_rate"] else "",
            "extreme_doc": doc.get("extreme", ""),
            "gap_vs_doc": (round(s["extreme_mean"] - doc["extreme"], 4)
                           if "extreme" in doc else ""),
        })
    return rows


def table2_contrasts(rows, pairs):
    cs = contrasts(rows, pairs)
    out = []
    for c in cs:
        out.append({"label": c["label"], "metric": c["metric"], "n_pairs": c["n"],
                    "diff": round(c["diff"], 4), "ci_lo": round(c["lo"], 4),
                    "ci_hi": round(c["hi"], 4), "dz": round(c["dz"], 3),
                    "win_rate": round(c["win_rate"], 3),
                    "sd_diff": round(c["sd_diff"], 4),
                    "treat": c["treat"], "ctrl": c["ctrl"]})
    return out


def table3_uncertainty(rows, contrasts_rows):
    vd = variance_decomposition(rows)
    base = [c for c in contrasts_rows if c["metric"] == "extreme_final_ord"]
    sds = [c["sd_diff"] for c in base if c["sd_diff"] == c["sd_diff"]]
    sd_pool = float(np.sqrt(np.mean(np.square(sds)))) if sds else float("nan")
    out = [{"item": "sd_within_config(seed)", "value": round(vd["sd_within_seed"], 4)},
           {"item": "sd_between_config", "value": round(vd["sd_between_config"], 4)},
           {"item": "icc_like(between/(between+within))", "value": round(vd["icc_like"], 3)},
           {"item": "sd_of_paired_diff(pooled)", "value": round(sd_pool, 4)}]
    for delta in (0.02, 0.05, 0.10):
        out.append({"item": f"seeds_needed_for_delta_{delta:.2f}",
                    "value": sample_size_paired(sd_pool, delta)})
    return out


def table4_failures(rows):
    fc = failure_cases(rows)
    fc.sort(key=lambda r: (r["config_id"], r["seed"]))
    return fc


def table5_alert(progress_rows):
    out = []
    for cid, rs in by_config(progress_rows).items():
        alert = mean_ci([r["alert_step"] for r in rs])
        leads = [r["lead_time"] for r in rs if r["lead_time"] is not None]
        cens = sum(1 for r in rs if r["censored"])
        # 观测到事件的运行太少时不给提前量（否则会给出毫无意义的区间）
        enough = len(leads) >= 5
        lead_ci = mean_ci(leads) if enough else {"mean": float("nan"), "lo": float("nan"), "hi": float("nan")}
        out.append({
            "config_id": cid, "n_seeds": len(rs),
            "alert_step_mean": None if alert["mean"] != alert["mean"] else round(alert["mean"], 2),
            "alert_step_sd": None if alert["sd"] != alert["sd"] else round(alert["sd"], 2),
            "event_observed": len(rs) - cens,
            "censored": cens,
            "lead_time_mean": None if lead_ci["mean"] != lead_ci["mean"] else round(lead_ci["mean"], 2),
            "lead_time_ci_lo": None if lead_ci["lo"] != lead_ci["lo"] else round(lead_ci["lo"], 2),
            "lead_time_ci_hi": None if lead_ci["hi"] != lead_ci["hi"] else round(lead_ci["hi"], 2),
            "extreme_final": round(float(np.mean([r["extreme_final_ord"] for r in rs])), 4),
            "lead_time_note": "" if enough else f"events_observed={len(leads)}<5, not estimable",
        })
    return out


def table6_recovery(recov_rows):
    out = []
    for cid, rs in by_config(recov_rows).items():
        reb = mean_ci([r["recovery_rebound"] for r in rs])
        out.append({"config_id": cid, "n_seeds": len(rs),
                    "extreme_at_stop": round(float(np.mean(
                        [r["recovery_E_at_stop"] for r in rs
                         if r["recovery_E_at_stop"] is not None] or [float("nan")])), 4),
                    "rebound_mean": round(reb["mean"], 4) if reb["mean"] == reb["mean"] else None,
                    "rebound_ci_lo": round(reb["lo"], 4) if reb["lo"] == reb["lo"] else None,
                    "rebound_ci_hi": round(reb["hi"], 4) if reb["hi"] == reb["hi"] else None,
                    "extreme_final": round(float(np.mean([r["extreme_final_ord"] for r in rs])), 4)})
    return out


def table9_preheat_scan(rows):
    """预热时长扫描：cross/random/beta=0.20 下 tau 的边际收益。"""
    out = []
    for cid, rs in by_config(rows).items():
        r0 = rs[0]
        if not (r0["mode"] == "cross" and r0["placement"] == "random"
                and abs(r0["beta_gov"] - 0.20) < 1e-9):
            continue
        d = mean_ci([r["delta_extreme"] for r in rs])
        out.append({"tau": r0["tau"], "n_seeds": len(rs),
                    "extreme_mean": round(float(np.mean([r["extreme_final_ord"] for r in rs])), 4),
                    "delta_mean": round(d["mean"], 4),
                    "delta_lo": round(d["lo"], 4), "delta_hi": round(d["hi"], 4)})
    out.sort(key=lambda r: r["tau"])
    for i in range(1, len(out)):
        out[i]["delta_vs_prev_tau"] = round(out[i]["delta_mean"] - out[i - 1]["delta_mean"], 4)
    if out:
        out[0]["delta_vs_prev_tau"] = None
    return out


def table10_metric_threshold(probe_rows):
    """阈值稳健性：tau_ext 扫描下的 extreme / joint。"""
    if not probe_rows:
        return []
    agg = {}
    for r in probe_rows:
        agg.setdefault((float(r["tau_ext"]), r["config_id"]), []).append(r)
    base = {tau: np.mean([float(x["extreme"]) for x in rs])
            for (tau, cid), rs in agg.items() if cid == "none_ba_b000_t00"}
    out = []
    for (tau, cid), rs in sorted(agg.items()):
        e = float(np.mean([float(x["extreme"]) for x in rs]))
        j = float(np.mean([float(x["joint"]) for x in rs]))
        out.append({"tau_ext": tau, "config_id": cid, "n_seeds": len(rs),
                    "extreme_mean": round(e, 4), "joint_mean": round(j, 4),
                    "delta_vs_none": round(e - base.get(tau, float("nan")), 4)
                    if cid != "none_ba_b000_t00" else 0.0})
    return out


def table11_holdout(hold_rows):
    """确认性复核：独立种子上的预注册判据结果（原样转出）。"""
    out = []
    for r in hold_rows:
        out.append({"criterion": r["criterion"],
                    "estimate": round(float(r["estimate"]), 4),
                    "ci_lo": round(float(r["ci_lo"]), 4),
                    "ci_hi": round(float(r["ci_hi"]), 4),
                    "threshold": r["threshold"], "verdict": r["verdict"]})
    return out


def table7_dose_response(summary):
    """剂量-反应表：只保留 random 布点、两个 tau，用于回答"阈值在哪里"。"""
    rows = []
    for s in summary:
        if s["placement"] != "random" or s["mode"] not in ("direct", "cross"):
            continue
        rows.append({"mode": s["mode"], "tau": s["tau"], "beta_gov": s["beta_gov"],
                     "extreme": round(s["extreme_mean"], 4),
                     "delta": round(s["delta_mean"], 4),
                     "backfire": round(s["backfire_rate"], 3) if s["backfire_rate"] == s["backfire_rate"] else ""})
    return rows


def build(data_dir: Path = DATA, out_dir: Path = OUT) -> dict:
    global OUT, TAB, FIG
    OUT, TAB, FIG = out_dir, out_dir / "tables", out_dir / "figures"
    TAB.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)

    grid = load_rows(data_dir / "g3_grid_runs.csv")
    rep = load_rows(data_dir / "g3_replicates_runs.csv")
    prog = load_rows(data_dir / "g3_progressive_runs.csv")
    recov = load_rows(data_dir / "g3_recovery_runs.csv")
    sens = load_rows(data_dir / "g3_sensitivity_runs.csv")

    s_grid = summarize_by_config(grid)
    s_rep = summarize_by_config(rep)
    base_extreme = [s["extreme_mean"] for s in s_grid if s["config_id"] == "none_ba_b000_t00"][0]

    pairs = [
        ("cross_b200 - none", "cross_random_b200_t60", "none_ba_b000_t00"),
        ("direct_b200 - none", "direct_random_b200_t60", "none_ba_b000_t00"),
        ("cross_b200 - direct_b200", "cross_random_b200_t60", "direct_random_b200_t60"),
        ("cross_b100 - none", "cross_random_b100_t60", "none_ba_b000_t00"),
        ("direct_b100 - none", "direct_random_b100_t60", "none_ba_b000_t00"),
        ("cross_b200_hub - none", "cross_hub_b200_t60", "none_ba_b000_t00"),
        ("direct_b200_hub - none", "direct_hub_b200_t60", "none_ba_b000_t00"),
        ("cross_b200_hub - cross_b200_random", "cross_hub_b200_t60", "cross_random_b200_t60"),
        ("cross_t30 - none", "cross_random_b200_t30", "none_ba_b000_t00"),
        ("cross_t60 - cross_t30", "cross_random_b200_t60", "cross_random_b200_t30"),
        ("placebo_b200 - none", "placebo_random_b200_t00", "none_ba_b000_t00"),
        ("cross_b050 - none", "cross_random_b050_t60", "none_ba_b000_t00"),
        ("direct_b050 - none", "direct_random_b050_t60", "none_ba_b000_t00"),
        ("cross_t90 - none", "cross_random_b200_t90", "none_ba_b000_t00"),
        ("cross_t120 - none", "cross_random_b200_t120", "none_ba_b000_t00"),
        ("cross_t90 - cross_t60", "cross_random_b200_t90", "cross_random_b200_t60"),
        ("cross_t120 - cross_t90", "cross_random_b200_t120", "cross_random_b200_t90"),
    ]
    c_rep = table2_contrasts(rep, pairs)
    t1 = table1_grid(s_grid)
    t3 = table3_uncertainty(rep, c_rep)
    t4 = table4_failures(rep)
    t5 = table5_alert(prog)
    t6 = table6_recovery(recov)
    t7 = table7_dose_response(s_grid)
    t9 = table9_preheat_scan(rep)
    probe_path = data_dir / "g3_metric_probe.csv"
    t10 = table10_metric_threshold(load_rows(probe_path) if probe_path.exists() else [])
    hold_path = data_dir / "g3_holdout_criteria.csv"
    t11 = table11_holdout(load_rows(hold_path) if hold_path.exists() else [])

    # 敏感性：按 (w_gov, lam_trust) 汇总
    sens_agg = {}
    for r in sens:
        k = (r["lam_trust"], r["w_gov"], r["mode"])
        sens_agg.setdefault(k, []).append(r)
    sens_rows = []
    for (lt, wg, mode), rs in sorted(sens_agg.items()):
        d = mean_ci([x["delta_extreme"] for x in rs])
        sens_rows.append({"lam_trust": lt, "w_gov": wg, "mode": mode, "n_seeds": len(rs),
                          "delta_mean": round(d["mean"], 4),
                          "extreme_mean": round(float(np.mean([x["extreme_final_ord"] for x in rs])), 4)})

    _write_csv(t1, TAB / "t1_grid_summary.csv")
    _write_csv(c_rep, TAB / "t2_contrasts.csv")
    _write_csv(t3, TAB / "t3_uncertainty.csv")
    _write_csv(t4, TAB / "t4_failure_cases.csv")
    _write_csv(t5, TAB / "t5_alert_leadtime.csv")
    _write_csv(t6, TAB / "t6_recovery.csv")
    _write_csv(t7, TAB / "t7_dose_response.csv")
    _write_csv(t9, TAB / "t9_preheat_scan.csv")
    _write_csv(t10, TAB / "t10_metric_threshold.csv")
    _write_csv(t11, TAB / "t11_confirm_holdout.csv")
    _write_csv(sens_rows, TAB / "t8_sensitivity.csv")

    plots.fig_phase(s_grid, base_extreme, FIG / "fig1_phase_grid.png")
    plots.fig_forest(c_rep, FIG / "fig2_paired_forest.png")
    rep_ids = [s["config_id"] for s in s_rep]
    plots.fig_seed_spread(rep, rep_ids, FIG / "fig3_seed_spread.png")
    series = load_rows(data_dir / "g3_progressive_series.csv")
    plots.fig_alert(series, FIG / "fig4_alert_leadtime.png")
    plots.fig_sensitivity(sens, FIG / "fig5_sensitivity.png")

    return {
        "baseline_extreme": base_extreme,
        "grid_summary": s_grid,
        "replicates_summary": s_rep,
        "contrasts": c_rep,
        "uncertainty": t3,
        "failures": t4,
        "alert": t5,
        "recovery": t6,
        "dose": t7,
        "preheat": t9,
        "threshold_probe": t10,
        "holdout": t11,
        "sensitivity": sens_rows,
        "tables_dir": str(TAB),
        "figures_dir": str(FIG),
    }


def print_summary(res: dict) -> None:
    print("\n=== 无治理基线 ===")
    print(f"extreme(ordinary) = {res['baseline_extreme']:.3f}   (文档记录 0.874)")

    print("\n=== 网格末态（3 seeds，普通节点口径）===")
    print(f"{'config':<26}{'E':>7}{'CI':>17}{'dE':>8}{'bf':>6}")
    for s in res["grid_summary"]:
        ci = f"[{s['extreme_lo']:.3f},{s['extreme_hi']:.3f}]"
        print(f"{s['config_id']:<26}{s['extreme_mean']:>7.3f}{ci:>17}"
              f"{s['delta_mean']:>8.3f}{s['backfire_rate']:>6.2f}")

    print("\n=== 配对效应（40 seeds）===")
    for c in res["contrasts"]:
        if c["metric"] != "extreme_final_ord":
            continue
        print(f"{c['label']:<40}{c['diff']:>+8.3f} "
              f"[{c['ci_lo']:+.3f},{c['ci_hi']:+.3f}]  dz={c['dz']:+.2f}  win={c['win_rate']:.2f}")

    print("\n=== 不确定性与样本量 ===")
    for r in res["uncertainty"]:
        print(f"  {r['item']:<44}{r['value']}")

    print("\n=== 预警与提前量（渐进极化场景）===")
    for r in res["alert"]:
        print(f"  {r['config_id']:<26} alert={r['alert_step_mean']} "
              f"lead={r['lead_time_mean']} censored={r['censored']}/{r['n_seeds']}")

    print("\n=== 确认性复核（独立种子 100–139，预注册判据）===")
    for r in res.get("holdout", []):
        print(f"  {r['verdict']:<5}{r['criterion']:<44}{r['estimate']:+.4f} "
              f"[{r['ci_lo']:+.4f}, {r['ci_hi']:+.4f}]  ({r['threshold']})")
    if not res.get("holdout"):
        print("  （未生成 g3_holdout_criteria.csv，跳过）")

    print("\n=== 失败案例 ===")
    print(f"  共 {len(res['failures'])} 条逐次运行被标记，详见 t4_failure_cases.csv")
    print(f"\n表目录: {res['tables_dir']}\n图目录: {res['figures_dir']}")
