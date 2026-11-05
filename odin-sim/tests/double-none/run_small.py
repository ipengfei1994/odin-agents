"""少量 double-none：1000 人、1 个种子、40 步，参与轮次按份额卡死。

40% 的人参与 3–5 轮，20% 参与 1–2 轮，5% 参与 6–9 轮，其余 35% 为 0 轮。
低于 3 的那一档不含 0，0 单独占剩余份额。
"""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from odin_sim.society.experiment_export import export_run
from odin_sim.society.exposure import ROUND_MIX, load_and_run
from odin_sim.society.order_parameters import step_order_parameters

SPEC_PATH = Path(__file__).parent / "spec.json"
DATA_PATH = Path(__file__).resolve().parents[3] / "data" / "person_model.csv"
OUT_DIR = Path("/tmp/double-none-small/seed-1")


def _plain(value):
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if hasattr(value, "item"):
        return value.item()
    return value


def _bins(budgets):
    values = [int(item) for item in budgets]
    return {
        "3_5": sum(3 <= item <= 5 for item in values),
        "below_3": sum(item in (1, 2) for item in values),
        "6_9": sum(6 <= item <= 9 for item in values),
        "zero": sum(item == 0 for item in values),
        "other": sum(item > 9 or item < 0 for item in values),
        "n": len(values),
        "counts": {str(key): count for key, count in sorted(Counter(values).items())},
    }


def main():
    spec = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
    spec["round_mix"] = list(ROUND_MIX)
    started = time.perf_counter()
    result = load_and_run(spec, seed=1, data_path=DATA_PATH, gate=False)
    ran = time.perf_counter() - started
    export_run(result, OUT_DIR, threshold=spec["cluster_distance"])
    budgets = _bins(result.round_budgets)
    seen = {}
    for step, viewer, *_rest in result.exposure:
        seen.setdefault(viewer, set()).add(step)
    realized = _bins([len(seen.get(index, ())) for index in range(budgets["n"])])
    final = step_order_parameters(
        result.traj[-1],
        [resident.state.emotion for resident in result.residents],
        list(result.cfg["dynamics"]["dim_names"]),
        spec["cluster_distance"],
    )
    shift = abs(result.traj[-1] - result.traj[0]).mean()
    summary = {
        "seed": 1,
        "steps": spec["steps"],
        "n_agents": budgets["n"],
        "seconds": round(ran, 3),
        "assigned_rounds": budgets,
        "realized_rounds": realized,
        "exposure_rows": len(result.exposure),
        "care_edges": int(result.care_src.size),
        "mean_abs_opinion_shift": float(shift),
        "final_bc": final["bc"],
        "final_k": final["k"],
        "final_reading": final["reading"],
        "final_s1": final["s1"],
        "final_d_aff": final["d_aff"],
        "final_rho": final["rho"],
        "out_dir": str(OUT_DIR),
    }
    text = json.dumps(_plain(summary), ensure_ascii=False, indent=2)
    (OUT_DIR / "summary.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
