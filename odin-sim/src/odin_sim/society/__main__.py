"""单次运行规则社会。

例：python -m odin_sim.society --seed 1 --set experiment.steps=5 network.kind=ba
"""

import argparse

from .config import parse_overrides
from .simulation import load_society_config, run_society


def main(argv=None):
    parser = argparse.ArgumentParser(description="1000 人规则社会（数值型默认为主，认知型与治理型默认关闭）")
    parser.add_argument("--config", default=None, help="JSON 配置，缺省为 configs/society/default.json")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--set", nargs="*", default=[], help="覆盖配置，如 dynamics.model=hk")
    args = parser.parse_args(argv)
    cfg = load_society_config(args.config, parse_overrides(args.set))
    result = run_society(cfg, args.seed)
    stats = result.graph.stats
    print(
        f"agents={result.n_agents} dims={result.n_dims} steps={result.traj.shape[0] - 1} "
        f"edges={stats['n_edges']} mean_degree={stats['mean_degree']:.2f} "
        f"extreme_final={result.series['extreme'][-1]:.3f} "
        f"joint_final={result.series['joint'][-1]:.3f} "
        f"cognitive_calls={result.n_cognitive_calls} "
        f"governance_steps={len(result.governance_log)}"
    )


if __name__ == "__main__":
    main()
