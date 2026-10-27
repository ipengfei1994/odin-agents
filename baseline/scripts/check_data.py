# -*- coding: utf-8 -*-
"""数据集体检：结构、完整性、取值范围、重复键、文件指纹。

输出一份可直接贴进 data/README.md 的检查报告；任何一项 FAIL 都说明
这份 CSV 不能作为后续阶段的输入。
"""
import csv
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from odin_g3.config import DATA
from odin_g3.runner import ROW_FIELDS

RUN_KEY = ("config_id", "seed")
FILES = {
    "g3_grid_runs.csv": {"min_seeds": 3, "fields": ROW_FIELDS, "key": RUN_KEY},
    "g3_replicates_runs.csv": {"min_seeds": 40, "fields": ROW_FIELDS, "key": RUN_KEY},
    "g3_progressive_runs.csv": {"min_seeds": 20, "fields": ROW_FIELDS, "key": RUN_KEY},
    "g3_recovery_runs.csv": {"min_seeds": 20, "fields": ROW_FIELDS, "key": RUN_KEY},
    "g3_sensitivity_runs.csv": {"min_seeds": 10,
                                "fields": ["lam_trust", "w_gov", "mode", "placement",
                                           "beta_gov", "tau", "seed", "extreme_final_ord",
                                           "joint_final_ord", "delta_extreme", "bf_any"],
                                "key": ("lam_trust", "w_gov", "mode", "seed")},
    "g3_confirm_runs.csv": {"min_seeds": 40, "fields": ROW_FIELDS, "key": RUN_KEY},
    "g3_confirm_lam0_runs.csv": {"min_seeds": 40, "fields": ROW_FIELDS, "key": RUN_KEY},
    "g3_confirm_progressive_runs.csv": {"min_seeds": 20, "fields": ROW_FIELDS, "key": RUN_KEY},
    "g3_holdout_criteria.csv": {"min_seeds": 1,
                                "fields": ["criterion", "estimate", "ci_lo", "ci_hi",
                                           "threshold", "verdict"],
                                "key": ("criterion",),
                                "prob_fields": []},
    "g3_metric_probe.csv": {"min_seeds": 10,
                            "fields": ["config_id", "tau_ext", "tau_joint", "seed",
                                       "extreme", "joint"],
                            "key": ("config_id", "tau_ext", "seed"),
                            "prob_fields": ["extreme", "joint"]},
    "g3_progressive_series.csv": {"min_seeds": 20, "min_steps": 250, "series": True,
                                  "fields": ["config_id", "seed", "t", "joint", "extreme"],
                                  "key": ("config_id", "seed", "t")},
}

# 只检查"比例型"字段（差值型字段可为负，如 delta/excess）
PROB_FIELDS = ["extreme_t0_ord", "extreme_final_ord", "joint_t0_ord", "joint_final_ord",
               "extreme_final_all", "joint", "extreme"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def check_file(path: Path, spec: dict) -> list[str]:
    lines = []
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    ok = True
    missing = [f for f in spec["fields"] if f not in (rows[0] if rows else {})]
    if missing:
        lines.append(f"FAIL 缺字段: {missing}")
        ok = False
    key_cols = spec.get("key", RUN_KEY)
    keys = Counter(tuple(r.get(c) for c in key_cols) for r in rows)
    dup = [k for k, v in keys.items() if v > 1]
    if dup:
        lines.append(f"FAIL 重复主键 {key_cols}: {dup[:5]} 共 {len(dup)} 个")
        ok = False
    if spec.get("series"):
        steps = defaultdict(set)
        for r in rows:
            steps[(r["config_id"], r["seed"])].add(int(r["t"]))
        thin = {k: len(v) for k, v in steps.items() if len(v) < spec["min_steps"]}
        if thin:
            lines.append(f"FAIL 序列长度不足 {spec['min_steps']}: {thin}")
            ok = False
        n_cfg = len({k[0] for k in steps})
        n_seed = min(len({k[1] for k in steps if k[0] == c}) for c in {k[0] for k in steps})
        lines.append(f"{'PASS' if ok else 'FAIL'} {path.name}: {len(rows)} 行, {n_cfg} 个配置, "
                     f"每配置 {n_seed} 种子, 每序列 {min(len(v) for v in steps.values())} 步, "
                     f"sha256={sha256(path)}")
        return lines

    per_cfg = defaultdict(set)
    if "seed" in spec["fields"]:
        for r in rows:
            group = tuple(r.get(c) for c in key_cols[:-1])
            per_cfg[group if group else ("all",)].add(int(r["seed"]))
        thin = {c: len(s) for c, s in per_cfg.items() if len(s) < spec["min_seeds"]}
        if thin:
            lines.append(f"WARN 种子数不足 {spec['min_seeds']}: {thin}")
    else:
        per_cfg = {("all",): {0}}
    bad_range = []
    for r in rows:
        for f in spec.get("prob_fields", PROB_FIELDS):
            v = r.get(f, "")
            if v in ("", "nan"):
                continue
            x = float(v)
            if not (-1e-9 <= x <= 1 + 1e-9):
                bad_range.append((r.get("config_id"), r.get("seed"), f, x))
    if bad_range:
        lines.append(f"FAIL 比率越界 {len(bad_range)} 处，例: {bad_range[:3]}")
        ok = False
    neg_lead = [r for r in rows if r.get("lead_time") not in ("", None) and float(r["lead_time"]) < 0]
    if neg_lead:
        lines.append(f"FAIL lead_time 为负 {len(neg_lead)} 处（应为 None 表示右删失）")
        ok = False
    lines.append(f"{'PASS' if ok else 'FAIL'} {path.name}: {len(rows)} 行, "
                 f"{len(per_cfg)} 个配置, 每配置 {min(len(s) for s in per_cfg.values())}-"
                 f"{max(len(s) for s in per_cfg.values())} 种子, sha256={sha256(path)}")
    return lines


def main():
    print("== 数据集体检 ==")
    total_fail = 0
    for name, spec in FILES.items():
        path = DATA / name
        if not path.exists():
            print(f"MISS {name}（尚未生成）")
            total_fail += 1
            continue
        for line in check_file(path, spec):
            print(line)
            if line.startswith("FAIL"):
                total_fail += 1
    print("== 结论:", "全部通过" if total_fail == 0 else f"{total_fail} 项未通过", "==")
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
