# -*- coding: utf-8 -*-
"""结果报告装配：把表 + 判定 + 图组装成一份 Markdown。

**注意**：这是"跑完之后自动生成的实测报告"，
不替代 `S1-03_预期报告_v1.md`（那份是预注册的预期与判定规则，跑之前冻结）。
两份报告同时在仓库里，正是为了事后能核对"有没有按事前说的做"。
"""
from __future__ import annotations

import csv
import json
import math
from datetime import datetime
from pathlib import Path

from . import config
from .frames import fmt

__all__ = ["write_tables", "write_decisions", "build"]

FIG_CAPTIONS = {
    "A": [
        ("figA1_dose_response.png", "剂量—反应：extreme 末态 vs 设计剂量（random / hub）"),
        ("figA2_paired_forest.png", "配对效应：三种预算账本下的 ΔI（>0 = cross 更优）"),
        ("figA3_trajectory.png", "轨迹：direct / cross / 无治理的 E(t) 均值与 10–90% 带"),
        ("figA4_budget_ledger.png", "预算账本：话术条数与效果"),
        ("figA5_tau_scan.png", "预热步 τ：效果与反噬率"),
    ],
    "B": [
        ("figB1_theta_curves.png", "I 随 θ 的曲线（线 = 剂量，两栏 = 两条路径）"),
        ("figB2_phase_improvement.png", "改善量相图：direct / cross / 差值"),
        ("figB3_phase_backfire.png", "反噬相图（0.5 等值线 = 观测到的边界，若无则不存在）"),
    ],
    "C": [
        ("figC1_ablation.png", "消融各组改善量"),
        ("figC2_mechanism_indices.png", "机制中介量 M1/M2/M3"),
        ("figC3_decomposition.png", "TE = NIE + CDE 分解"),
        ("figC4_interaction.png", "2×2 交互：闸门 × 耦合"),
    ],
    "D": [
        ("figD1_rho_kappa_map.png", "ΔI 在 ρ × κ 网格上的热力图"),
        ("figD2_kappa_slices.png", "κ 切片（线 = ρ）"),
        ("figD3_decomposition.png", "ρ 分解：初值相关 vs 耦合系数"),
    ],
}

SECTION_TITLES = {
    "A": "实验 A · direct 与 cross 的严格配对比较（H1/H4/H5）",
    "A2": "实验 A2 · 预热步长 τ 扫描",
    "B": "实验 B · 心理抗拒的机制识别（H2/H6）",
    "C": "实验 C · 跨维机制消融（H1m）",
    "D": "实验 D · ρ × κ 的跨维优势边界（H3）",
}


# ---------------------------------------------------------------- 落盘


def _csv_cell(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, float):
        if not math.isfinite(v):
            return ""
        return f"{v:.6g}"
    return v


def write_tables(exp: str, tables: dict[str, list[dict]], outdir: Path | None = None) -> list[Path]:
    outdir = outdir or config.TABLES
    outdir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, rows in tables.items():
        path = outdir / f"s1_{name}.csv"
        fields: list[str] = []
        for r in rows:
            for k in r:
                if k not in fields:
                    fields.append(k)
        with open(path, "w", encoding="utf-8", newline="") as f:
            if not fields:
                f.write("")
            else:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                for r in rows:
                    w.writerow({k: _csv_cell(r.get(k)) for k in fields})
        paths.append(path)
    return paths


def write_decisions(exp: str, decisions: dict, outdir: Path | None = None) -> Path:
    outdir = outdir or config.TABLES
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"s1_{exp}_decisions.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(_jsonable(decisions), f, ensure_ascii=False, indent=1)
    return path


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, (bool, int, float, str)) or obj is None:
        return obj
    try:
        import numpy as np
        if isinstance(obj, np.floating):
            v = float(obj)
            return v if math.isfinite(v) else None
        if isinstance(obj, np.integer):
            return int(obj)
        if isinstance(obj, np.bool_):
            return bool(obj)
        if isinstance(obj, np.ndarray):
            if obj.size <= 64:
                return [_jsonable(v) for v in obj.tolist()]
            return f"<array n={int(obj.size)}>"
    except Exception:                      # pragma: no cover
        pass
    return str(obj)


# ---------------------------------------------------------------- 渲染


def _decisions_md(decisions: dict) -> str:
    lines = []
    for key, val in decisions.items():
        if isinstance(val, dict):
            verdict = val.get("verdict")
            head = f"- **{key}**：{verdict}" if verdict else f"- **{key}**"
            lines.append(head)
            for k, v in val.items():
                if k == "verdict":
                    continue
                if isinstance(v, dict):
                    if "verdict" in v:
                        lines.append(f"  - {k}: {v['verdict']}")
                    else:
                        inner = "；".join(
                            f"{ik}={iv['verdict'] if isinstance(iv, dict) and 'verdict' in iv else fmt(iv)}"
                            for ik, iv in v.items())
                        lines.append(f"  - {k}: {inner}")
                elif isinstance(v, list):
                    if v and isinstance(v[0], dict):
                        lines.append(f"  - {k}: {len(v)} 条（见 CSV）")
                    else:
                        lines.append(f"  - {k}: {', '.join(fmt(x) for x in v[:8])}")
                else:
                    lines.append(f"  - {k}: {fmt(v)}")
        elif isinstance(val, list):
            lines.append(f"- **{key}**：{len(val)} 条")
        else:
            lines.append(f"- **{key}**：{fmt(val)}")
    return "\n".join(lines) + "\n"


def _table_md(rows: list[dict], cols: list[str], max_rows: int = 14) -> str:
    if not rows:
        return "_（无数据）_\n"
    head = "| " + " | ".join(cols) + " |"
    sep = "|" + "|".join(["---"] * len(cols)) + "|"
    body = []
    for r in rows[:max_rows]:
        body.append("| " + " | ".join(fmt(r.get(c)) for c in cols) + " |")
    tail = ""
    if len(rows) > max_rows:
        tail = f"\n\n> 仅显示前 {max_rows} 行（共 {len(rows)} 行），完整数据见同名 CSV。\n"
    return "\n".join([head, sep] + body) + tail


def build(results: dict, out_md: Path, data_files: dict[str, str] | None = None) -> Path:
    """results: {exp: {"tables":..., "decisions":...}}；返回写出的 md 路径。"""
    out_md.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# 阶段 1 实测结果报告（自动生成）",
        "",
        f"> 生成时间 {stamp} · 模型 `{config.MODEL_VERSION}` · 预注册 `{config.PREREG_ID}`",
        "> 本文件由 `report.py` 从 `data/*.csv` 重建，**不要手改**。",
        "> 事前冻结的判定规则与预期方向见 `S1-03_预期报告_v1.md`；两者不一致时必须写明原因。",
        "",
    ]
    if data_files:
        lines.append("## 0 数据来源")
        lines.append("")
        for k, v in data_files.items():
            lines.append(f"- `{k}` → `{v}`")
        lines.append("")

    lines.append("## 1 判定总表")
    lines.append("")
    for exp in ("A", "B", "C", "D"):
        if exp in results and results[exp].get("decisions"):
            lines.append(f"### {SECTION_TITLES.get(exp, exp)}")
            lines.append("")
            lines.append(_decisions_md(results[exp]["decisions"]))
    lines.append("")

    # 每个实验的明细表
    for exp in ("A", "B", "C", "D"):
        if exp not in results:
            continue
        res = results[exp]
        lines.append(f"## {SECTION_TITLES.get(exp, exp)}")
        lines.append("")
        if exp == "A":
            t = res["tables"]
            lines.append("### A1 剂量—反应")
            lines.append("")
            lines.append(_table_md(t.get("a1_dose_response", []),
                                   ["path", "placement", "budget", "dose", "n",
                                    "E_mean", "E_lo", "E_hi", "I_mean", "bf_rate"]))
            lines.append("### A2 配对对比（cross − direct）")
            lines.append("")
            lines.append(_table_md(t.get("a2_paired_cross_vs_direct", []),
                                   ["dose", "placement", "budget", "n", "dI", "dI_lo",
                                    "dI_hi", "dz", "win", "p_holm", "verdict"]))
            lines.append("### A3 预算账本")
            lines.append("")
            lines.append(_table_md(t.get("a3_budget_ledger", []),
                                   ["path", "budget", "dose", "steps", "msg_count",
                                    "sensitive_steps", "agent_steps", "I_mean"]))
            lines.append("### A4 预热步长")
            lines.append("")
            lines.append(_table_md(t.get("a4_tau_scan", []),
                                   ["tau", "n", "E_mean", "I_mean", "I_lo", "I_hi",
                                    "bf_rate"]))
        if exp == "B":
            t = res["tables"]
            lines.append("### B1 θ 曲线（λ_trust=0.75 摘要）")
            lines.append("")
            lines.append(_table_md(t.get("b1_theta_curves", []),
                                   ["path", "lam_trust", "dose", "theta", "n", "E_mean",
                                    "I_mean", "I_lo", "I_hi", "bf_rate",
                                    "reactance_exposure"]))
            lines.append("### B4 边界识别")
            lines.append("")
            lines.append(_table_md(t.get("b4_boundaries", []),
                                   ["path", "lam_trust", "axis", "fixed", "n",
                                    "bf_rate", "threshold", "th_lo", "th_hi", "verdict"]))
            lines.append("### B5 关抗拒后的 θ 效应（机制对照）")
            lines.append("")
            lines.append(_table_md(t.get("b5_reactance_off_control", []),
                                   ["path", "theta", "n", "I_mean", "I_lo", "I_hi",
                                    "bf_rate"]))
        if exp == "C":
            t = res["tables"]
            lines.append("### C1 各组水平")
            lines.append("")
            lines.append(_table_md(t.get("c1_groups", []),
                                   ["group", "dose", "placement", "n", "E_mean", "I_mean",
                                    "I_lo", "I_hi", "bf_rate", "aligned_switch",
                                    "pre_reduction", "reactance_exposure"]))
            lines.append("### C2 对比")
            lines.append("")
            lines.append(_table_md(t.get("c2_contrasts", []),
                                   ["contrast", "desc", "n", "diff", "lo", "hi", "dz"]))
            lines.append("### C3 分解（TE = NIE + CDE）")
            lines.append("")
            lines.append(_table_md(t.get("c3_decomposition", []),
                                   ["quantity", "value", "lo", "hi"]))
            lines.append("### C4 2×2 交互")
            lines.append("")
            lines.append(_table_md(t.get("c4_interaction", []),
                                   ["quantity", "value", "lo", "hi", "dz", "cells"]))
        if exp == "D":
            t = res["tables"]
            lines.append("### D2 优势面")
            lines.append("")
            lines.append(_table_md(t.get("d2_advantage", []),
                                   ["rho", "kappa", "n", "dI", "lo", "hi", "dz", "win"]))
            lines.append("### D3 κ 切片")
            lines.append("")
            lines.append(_table_md(t.get("d3_kappa_slices", []),
                                   ["rho", "dI_at_kappa0", "dI_at_kappa08",
                                    "slope_over_kappa", "p"]))
            lines.append("### D4 ρ 分解")
            lines.append("")
            lines.append(_table_md(t.get("d4_decomposition", []),
                                   ["rho_init", "rho_couple", "kappa", "n",
                                    "I_mean", "dI", "dI_lo", "dI_hi"]))
        lines.append("")

    # 图
    lines.append("## 2 图")
    lines.append("")
    for exp, figs in FIG_CAPTIONS.items():
        if exp not in results:
            continue
        lines.append(f"### {exp}")
        lines.append("")
        for fname, cap in figs:
            p = config.FIGURES / fname
            if p.is_file():
                lines.append(f"![{cap}](figures/{fname})")
                lines.append("")
                lines.append(f"*{cap}*")
                lines.append("")
    lines.append("## 3 复核清单")
    lines.append("")
    for item in ("分母为普通节点 N_ord；joint ≤ extreme；"
                 "backfire 用同种子对照；删失数已报；"
                 "阈值与协议一致；check 脚本全 PASS"):
        lines.append(f"- [ ] {item}")
    lines.append("")

    out_md.write_text("\n".join(lines), encoding="utf-8")
    return out_md
