# -*- coding: utf-8 -*-
"""命令行入口：design / run / analyze / figures / report / all。

设计原则
--------
- `run` 只负责产数据；`analyze` 只负责从数据重建结论；两者可以分开重跑。
- `analyze` 会把表写进 `reports/tables/`、判定写进 `*_decisions.json`、图写进
  `reports/figures/`；`report` 只做装配（避免"报告里的数字无法追溯"）。
- **默认不做任何事**：必须显式给子命令，防止误跑长时间实验。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import config, design, plots, report
from .config import Params, ensure_dirs, rel
from .frames import load_rows

EXP_CHOICES = ("A", "A2", "B", "C", "D", "all")
SEEDSET_CHOICES = ("pilot", "discovery", "confirm", "scan", "scan_confirm", "all")

_ANALYZERS = {}


def _analyzer(exp: str):
    if not _ANALYZERS:
        from . import exp_a, exp_b, exp_c, exp_d

        _ANALYZERS.update({"A": exp_a, "A2": exp_a, "B": exp_b,
                           "C": exp_c, "D": exp_d})
    return _ANALYZERS[exp]


# ---------------------------------------------------------------- 数据装配


def _data_files(exp: str) -> list[Path]:
    parts = [f"{exp}_*.csv"] if exp != "A" else ["A_*.csv", "A2_*.csv"]
    out: list[Path] = []
    for pat in parts:
        for p in sorted(config.DATA.glob(pat)):
            if p.stem.endswith("_series"):
                continue
            if p.name.startswith("A2_") and exp != "A":
                continue
            out.append(p)
    return out


def _series_rows(exp: str) -> list[dict]:
    rows: list[dict] = []
    for p in sorted(config.DATA.glob(f"{exp}_*_series.csv")):
        rows.extend(load_rows(p))
    return rows


def load_exp(exp: str) -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    names: list[str] = []
    for p in _data_files(exp):
        rows.extend(load_rows(p))
        names.append(rel(p))
    return rows, names


# ---------------------------------------------------------------- 子命令


def cmd_design(args) -> int:
    exp = args.exp
    est = design.estimate_runs(exp)
    print(f"实验 {exp}：{est['n_cells']} 个 cell，约 {est['runs']} 次运行，"
          f"预计 {est['est_seconds'] / 60:.1f} 分钟（串行，N=500/T=150）")
    for k, v in sorted(est["by_exp"].items()):
        print(f"  {k:>3}: {v:5d} runs")
    print("\n种子集：")
    for name, (start, n) in design.SEED_SETS.items():
        print(f"  {name:<13} {start}–{start + n - 1}  (n={n})")
    ov = design.seed_overlap_report()
    bad = {k: v for k, v in ov.items() if v}
    print("与阶段 0 种子重叠：", "无" if not bad else bad)
    print("\n预算三账本（β=0.20, τ=60, T=150）：")
    print(f"  {'budget':<16}{'path':<8}{'steps':>6}{'beta_eff':>10}"
          f"{'msgs':>8}{'sens_steps':>12}")
    for budget in design.BUDGET_CODE:
        for path in ("direct", "cross"):
            pl = design.budget_plan(path, 0.20, budget)
            print(f"  {budget:<16}{path:<8}{pl['steps']:>6}{pl['beta_eff']:>10.4f}"
                  f"{pl['msg_units']:>8}{pl['sensitive_steps']:>12}")
    return 0


def cmd_run(args) -> int:
    from .runner import run_experiment

    ensure_dirs()
    exps = list(EXP_CHOICES[:-1]) if args.exp == "all" else [args.exp]
    sets = (["pilot", "discovery", "confirm", "scan", "scan_confirm"]
            if args.seedset == "all" else [args.seedset])
    base = Params()
    for exp in exps:
        for ss in sets:
            cs = design.cells_for(exp, ss)
            if not cs:
                continue
            print(f"[run] {exp}/{ss}: {len(cs)} cells x "
                  f"{len(design.seeds(ss))} seeds", flush=True)
            run_experiment(exp, ss, base=base,
                           record_series=not args.no_series)
    return 0


def _pick_confirm(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("seed_set") == "confirm"]


def cmd_analyze(args) -> int:
    ensure_dirs()
    exps = ["A", "B", "C", "D"] if args.exp == "all" else [args.exp]
    for exp in exps:
        rows, files = load_exp(exp)
        if not rows:
            print(f"[analyze] {exp}: 没有数据（先跑 run）", file=sys.stderr)
            continue
        mod = _analyzer(exp)
        res = mod.analyze(rows)
        conf = _pick_confirm(rows)
        if conf:
            try:
                res["decisions"]["_confirm"] = mod.analyze(conf)["decisions"]
            except Exception as e:                      # pragma: no cover
                res["decisions"]["_confirm"] = {"error": str(e)}
        report.write_tables(exp, res["tables"])
        dec_path = report.write_decisions(exp, res["decisions"])
        print(f"[analyze] {exp}: {len(rows)} 行 / {len(res['tables'])} 表 / "
              f"判定 -> {rel(dec_path)}")
        if args.figures:
            _figures_for(exp, res["tables"])
        if args.report:
            _write_report(exp, res, files)
    return 0


def _figures_for(exp: str, tables: dict) -> list[str]:
    made = []
    if exp == "A":
        series = _series_rows("A")
        for fn, args in (
            (plots.fig_a1, (tables.get("a1_dose_response", []),
                            config.FIGURES / "figA1_dose_response.png")),
            (plots.fig_a2, (tables.get("a2_paired_cross_vs_direct", []),
                            config.FIGURES / "figA2_paired_forest.png")),
            (plots.fig_a3, (series, config.FIGURES / "figA3_trajectory.png")),
            (plots.fig_a4, (tables.get("a3_budget_ledger", []),
                            config.FIGURES / "figA4_budget_ledger.png")),
            (plots.fig_a5, (tables.get("a4_tau_scan", []),
                            config.FIGURES / "figA5_tau_scan.png")),
        ):
            p = fn(*args)
            if p:
                made.append(rel(p))
    elif exp == "B":
        for fn, args in (
            (plots.fig_b1, (tables.get("b1_theta_curves", []),
                            config.FIGURES / "figB1_theta_curves.png")),
            (plots.fig_b2, (tables.get("b2_phase_improvement", []),
                            config.FIGURES / "figB2_phase_improvement.png")),
            (plots.fig_b3, (tables.get("b3_backfire_cells", []),
                            config.FIGURES / "figB3_phase_backfire.png")),
        ):
            p = fn(*args)
            if p:
                made.append(rel(p))
    elif exp == "C":
        for fn, args in (
            (plots.fig_c1, (tables.get("c1_groups", []),
                            config.FIGURES / "figC1_ablation.png")),
            (plots.fig_c2, (tables.get("c1_groups", []),
                            config.FIGURES / "figC2_mechanism_indices.png")),
            (plots.fig_c3, (tables.get("c3_decomposition", []),
                            config.FIGURES / "figC3_decomposition.png")),
            (plots.fig_c4, (tables.get("c4_interaction", []),
                            config.FIGURES / "figC4_interaction.png")),
        ):
            p = fn(*args)
            if p:
                made.append(rel(p))
    elif exp == "D":
        for fn, args in (
            (plots.fig_d1, (tables.get("d2_advantage", []),
                            config.FIGURES / "figD1_rho_kappa_map.png")),
            (plots.fig_d2, (tables.get("d2_advantage", []),
                            config.FIGURES / "figD2_kappa_slices.png")),
            (plots.fig_d3, (tables.get("d4_decomposition", []),
                            config.FIGURES / "figD3_decomposition.png")),
        ):
            p = fn(*args)
            if p:
                made.append(rel(p))
    if made:
        print(f"  figures: {len(made)} 张")
    return made


def _write_report(exp: str, res: dict, files: list[str]) -> Path:
    idx = "ABCD".find(exp)
    tag = f"S1-9{idx + 1}" if idx >= 0 else f"S1-9x_{exp}"
    out = config.REPORTS / f"{tag}_实测报告_{exp}.md"
    return report.build({exp: res}, out, data_files={exp: ", ".join(files)})


def cmd_report(args) -> int:
    ensure_dirs()
    exps = ["A", "B", "C", "D"] if args.exp == "all" else [args.exp]
    results = {}
    files = {}
    for exp in exps:
        rows, fs = load_exp(exp)
        if not rows:
            print(f"[report] {exp}: 没有数据", file=sys.stderr)
            continue
        mod = _analyzer(exp)
        results[exp] = mod.analyze(rows)
        files[exp] = ", ".join(fs)
    if not results:
        print("[report] 无可装配的数据", file=sys.stderr)
        return 1
    out = config.REPORTS / ("S1-90_实测报告_all.md" if args.exp == "all"
                            else f"S1-91_实测报告_{args.exp}.md")
    p = report.build(results, out, data_files=files)
    print(f"[report] -> {rel(p)}")
    return 0


def cmd_all(args) -> int:
    ns = argparse.Namespace(**vars(args))
    cmd_run(ns)
    ns.figures = True
    ns.report = True
    return cmd_analyze(ns)


# ---------------------------------------------------------------- 入口


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="stage1", description="G3 阶段 1：跨维桥接的机制与边界（未执行的代码）")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("design", help="打印设计规模、种子分配、预算账本")
    d.add_argument("--exp", default="all", choices=EXP_CHOICES)
    d.set_defaults(func=cmd_design)

    r = sub.add_parser("run", help="跑实验并落逐次数据")
    r.add_argument("--exp", default="A", choices=EXP_CHOICES)
    r.add_argument("--seedset", default="discovery", choices=SEEDSET_CHOICES)
    r.add_argument("--no-series", action="store_true", help="不落逐时刻序列")
    r.set_defaults(func=cmd_run)

    a = sub.add_parser("analyze", help="从数据重建表、判定与图")
    a.add_argument("--exp", default="all", choices=EXP_CHOICES)
    a.add_argument("--no-figures", dest="figures", action="store_false")
    a.add_argument("--no-report", dest="report", action="store_false")
    a.set_defaults(func=cmd_analyze, figures=True, report=False)

    f = sub.add_parser("figures", help="只重画图")
    f.add_argument("--exp", default="all", choices=EXP_CHOICES)
    f.set_defaults(func=lambda args: cmd_analyze(argparse.Namespace(
        exp=args.exp, figures=True, report=False)))

    rep = sub.add_parser("report", help="装配 Markdown 实测报告")
    rep.add_argument("--exp", default="all", choices=EXP_CHOICES)
    rep.set_defaults(func=cmd_report)

    al = sub.add_parser("all", help="run → analyze → figures → report")
    al.add_argument("--exp", default="A", choices=EXP_CHOICES)
    al.add_argument("--seedset", default="discovery", choices=SEEDSET_CHOICES)
    al.add_argument("--no-series", action="store_true")
    al.set_defaults(func=cmd_all)
    return p


def _utf8_streams() -> None:
    """Windows 控制台默认 cp936，打印 "−/Δ/≤" 会 UnicodeEncodeError。"""
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:            # pragma: no cover
                pass


def main(argv: list[str] | None = None) -> int:
    _utf8_streams()
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)
