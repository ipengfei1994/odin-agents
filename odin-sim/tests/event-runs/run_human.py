"""四组实验：同一份打开记录上比较计算层、认知层和组合门治理。

输入、过程和输出都落在 outputs/feed-human/。十个种子，不报显著性。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np

from odin_sim.society.event_run import LAMBDA_FJ, TAU_LARGE
from odin_sim.society.feed_governance import FeedGovDecision, FeedGovPost
from odin_sim.society.feed_records import (
    analysis_text,
    cascade_rows,
    input_report,
    log_line,
    network_rows_for,
    now_text,
    output_eda,
    process_markdown,
    state_rows_for,
    write_csv,
    write_opinion_and_dialogue,
)
from odin_sim.society.feed_run import TOPICS, load_feed_world, run_feed_opinions
from odin_sim.society.order_parameters import BC_BIMODAL_ABOVE
from run_two import DATA, EVENTS, PREFS, SEEDS, _bucket_share, _focus_note, _metrics

OUT = Path(__file__).resolve().parents[3] / "outputs" / "feed-human"
ARMS = (
    ("实验一", False, False),
    ("实验二", True, False),
    ("实验三", False, True),
    ("实验四", True, True),
)


def _gov_counts(rows):
    decisions = [row for row in rows if isinstance(row, FeedGovDecision)]
    posts = [row for row in rows if isinstance(row, FeedGovPost)]
    holds = [row for row in decisions if row.stage == "hold"]
    reverses = 0
    return {
        "gov_executed": int(sum(1 for row in decisions if row.executed)),
        "gov_posts": int(sum(row.posts for row in decisions)),
        "gov_offered": int(sum(row.offered for row in decisions)),
        "gov_holds": len(holds),
        "gov_topics": sorted({post.topic for post in posts}),
        "gov_days": sorted({int(post.day) for post in posts}),
        "cost3_max": max((row.cost3_ratio or 0.0) for row in decisions) if decisions else 0.0,
        "reverses_placeholder": reverses,
    }


def _daily(traj):
    from odin_sim.society.metrics import bimodality_coefficient
    bc = []
    mean = []
    for day in range(traj.shape[0]):
        bc.append([float(bimodality_coefficient(traj[day, :, dim])) for dim in range(traj.shape[2])])
        mean.append([float(value) for value in traj[day].mean(axis=0)])
    return bc, mean


def _decision_dict(seed, experiment, item):
    return {
        "seed": seed,
        "experiment": experiment,
        "day": item.day,
        "topic": item.topic,
        "stage": item.stage,
        "level": item.level,
        "executed": int(item.executed),
        "reason": item.reason,
        "bc": item.bc,
        "k_topic": item.k,
        "s1_topic": item.s1,
        "s1_prev": item.s1_prev,
        "rho_mean": item.rho,
        "aligned": int(item.aligned),
        "posts": item.posts,
        "offered": item.offered,
        "omega": item.omega,
        "tau": item.tau,
        "kappa": item.kappa,
        "cost1_opens": item.cost1_opens,
        "cost1_comments": item.cost1_comments,
        "cost1_rate": item.cost1_rate,
        "cost2_measurable": int(item.cost2_measurable),
        "cost3_ratio": item.cost3_ratio,
        "normative_veto": int(item.normative_veto),
    }


def _post_dict(seed, experiment, item):
    return {
        "seed": seed,
        "experiment": experiment,
        "day": item.day,
        "topic": item.topic,
        "publisher": item.publisher,
        "stance": item.stance,
        "offered": int(item.viewers.size),
        "omega": item.omega,
        "tau": item.tau,
        "kappa": item.kappa,
        "stage": item.stage,
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    previous = OUT / "summary.json"
    archive = OUT / "preexperiment_summary.json"
    if previous.exists() and not archive.exists():
        shutil.copyfile(previous, archive)
    for name in ("input", "process", "output"):
        (OUT / name).mkdir(parents=True, exist_ok=True)
    process_log = (OUT / "process" / "log.txt").open("w", encoding="utf-8")
    input_log = (OUT / "input" / "log.txt").open("w", encoding="utf-8")
    log_line(process_log, "run_start", at=now_text(), seeds="1-10", arms=4, pi="omega=1,tau=随机,kappa=舆情中和")
    summaries = []
    states = []
    networks = []
    decisions = []
    posts_out = []
    judgments = []
    cascades = []
    chase_dump = []
    dialogue_rows = 0
    opinion_rows = 0
    curves = {name: {"bc": np.zeros((21, len(TOPICS))), "mean": np.zeros((21, len(TOPICS)))} for name, _, _ in ARMS}
    first = load_feed_world(DATA, EVENTS, PREFS, 1, specialize=True, human=True)
    report, records = input_report(DATA, EVENTS, PREFS, first["opinions"])
    (OUT / "input" / "分析.md").write_text(report, encoding="utf-8")
    for kind, fields in records:
        log_line(input_log, kind, **fields)
    log_line(input_log, "input_analysis", file="input/分析.md", bytes=len(report.encode("utf-8")))
    worlds = {1: first}
    for seed in SEEDS:
        world = worlds.get(seed) or load_feed_world(DATA, EVENTS, PREFS, seed, specialize=True, human=True)
        plan = world["plan"]
        ids = [resident.agent_id for resident in world["residents"]]
        view_counts = np.bincount(plan.view_agent, minlength=len(world["residents"]))
        focus_note = _focus_note(plan)
        focus = {(day, agent): set(text.split("|")) if text else set() for day, agent, text in plan.focus_rows}
        chase = plan.chase_rows or []
        for item in chase:
            chase_dump.append({"seed": seed, **item})
        cascades.extend(cascade_rows(seed, world["posts"], plan.view_post, plan))
        comments = int(plan.view_comment.sum())
        log_line(process_log, "plan", seed=seed, views=int(plan.view_day.size), comments=comments, chase=len(chase))
        for name, cognitive, governance in ARMS:
            outcome = run_feed_opinions(
                world["opinions"], world["initial"], plan, world["posts"],
                cognitive=cognitive, governance=governance, reception=world["reception"],
                trust=world["trust"], gov_seed=50_000 + seed, detail=True, days=20,
            )
            folder = OUT / f"test{seed}" / name
            written = write_opinion_and_dialogue(folder, ids, outcome, plan, TOPICS)
            dialogue_rows += written
            opinion_rows += int(outcome["traj"].shape[0] * outcome["traj"].shape[1])
            state = state_rows_for(seed, name, outcome, plan, world["emotion1"], TOPICS, 0.22)
            network = network_rows_for(
                seed, name, outcome, plan, world["initial"], focus, TOPICS, len(world["posts"]),
            )
            states.extend(state)
            networks.extend(network)
            for item in outcome["governance_rows"]:
                if isinstance(item, FeedGovDecision):
                    decisions.append(_decision_dict(seed, name, item))
                    if item.executed or item.stage == "hold":
                        log_line(
                            process_log, "gate", seed=seed, arm=name, day=item.day, topic=item.topic,
                            stage=item.stage, bc=item.bc, k_topic=item.k, s1=item.s1, rho=item.rho,
                        )
                elif isinstance(item, FeedGovPost):
                    posts_out.append(_post_dict(seed, name, item))
            for row in outcome["gov_judgments"]:
                judgments.append({"seed": seed, "experiment": name, "layer": "governance", **row})
            if outcome["judgment_rows"]:
                for day, _kind, _round, agent, dim, rule, applied in outcome["judgment_rows"]:
                    judgments.append({
                        "seed": seed, "experiment": name, "layer": "cognitive", "day": day,
                        "agent": agent, "dim": dim, "decision": "friedkin", "reason": "abs_step_above_0.15",
                        "delta_rule": rule, "delta_applied": applied, "trust": "", "event_id": "",
                    })
            end = next(row for row in reversed(state) if row["topic"] == "人口")
            log_line(
                process_log, "day_end", seed=seed, arm=name, day=20, phase=end["phase"],
                bc=end["bc"], k_joint=end["k_joint"], s1_joint=end["s1_joint"], d_aff=end["d_aff"],
                mechanism=end["mechanism"] or "-",
            )
            summary = _metrics(outcome["traj"], world["emotion1"], plan, world["posts"])
            shift = summary["mean_abs_shift"]
            daily_bc, daily_mean = _daily(outcome["traj"])
            curves[name]["bc"] += np.asarray(daily_bc)
            curves[name]["mean"] += np.asarray(daily_mean)
            counts = _gov_counts(outcome["governance_rows"])
            accept = sum(1 for row in outcome["gov_judgments"] if row["decision"] == "accept")
            reject = sum(1 for row in outcome["gov_judgments"] if row["decision"] == "reject")
            reverse = sum(1 for row in outcome["gov_judgments"] if row["decision"] == "reverse")
            summary.update({
                "experiment": name,
                "seed": seed,
                "views": int(plan.view_day.size),
                "view_min": int(view_counts.min()),
                "view_max": int(view_counts.max()),
                "comments": comments,
                "extra_comments": int(plan.extra_comments),
                "comment_rate": float(plan.view_comment.mean()),
                "clicked_view_share": float(plan.view_clicked.mean()),
                "push_day1": _bucket_share(plan, plan.push_day == 1),
                "push_later": _bucket_share(plan, plan.push_day > 1),
                "edges": outcome["edges"],
                "judgments": outcome["judgments"],
                "content_moves": outcome["content_moves"],
                "debate_rounds": outcome["debate_rounds"],
                "debate_mean": float(np.mean(outcome["debate_rounds"])),
                "debate_max": int(max(outcome["debate_rounds"])),
                "emotion_mean_start": float(world["emotion0"].mean()),
                "emotion_mean_end": float(world["emotion1"].mean()),
                "emotion_gap": summary["d_aff"],
                "d_aff_thermometer": end["d_aff"],
                "lambda": None if not cognitive else LAMBDA_FJ,
                "tau_large": TAU_LARGE,
                "bimodal_line": BC_BIMODAL_ABOVE,
                "specialize": True,
                "human": True,
                "comment_cap_bonus": 6,
                "reception_mean": float(world["reception"].mean()),
                "chase_posts": len(chase),
                "chase_retargeted": int(sum(1 for item in chase if item["retargeted"])),
                "mean_abs_shift_all": float(np.mean(shift)),
                "governance": governance,
                "cognitive": cognitive,
                "gov_accept": accept,
                "gov_reject": reject,
                "gov_reverse": reverse,
                "phase_end": end["phase"],
                "k_joint": end["k_joint"],
                "s1_joint": end["s1_joint"],
                **focus_note,
                **{key: value for key, value in counts.items() if key != "reverses_placeholder"},
            })
            summaries.append(summary)
            print(
                f"seed {seed} {name} shift {summary['mean_abs_shift_all']:.4f} "
                f"k {summary['k']} gov {summary['gov_posts']} phase {end['phase']}",
                flush=True,
            )
    text = json.dumps(summaries, ensure_ascii=False, indent=2)
    (OUT / "summary.json").write_text(text, encoding="utf-8")
    (OUT / "output" / "summary.json").write_text(text, encoding="utf-8")
    (OUT / "chase.json").write_text(json.dumps(chase_dump, ensure_ascii=False), encoding="utf-8")
    scale = float(len(SEEDS))
    curve_payload = {}
    for name, payload in curves.items():
        curve_payload[name] = {
            "bc": (payload["bc"] / scale).round(6).tolist(),
            "mean_opinion": (payload["mean"] / scale).round(6).tolist(),
            "topics": list(TOPICS),
        }
    (OUT / "daily.json").write_text(json.dumps(curve_payload, ensure_ascii=False), encoding="utf-8")
    write_csv(OUT / "process" / "state.csv", states)
    write_csv(OUT / "process" / "network.csv", networks)
    write_csv(OUT / "process" / "governance.csv", decisions)
    write_csv(OUT / "process" / "governance_posts.csv", posts_out)
    write_csv(OUT / "process" / "judgments.csv", judgments)
    write_csv(OUT / "process" / "cascades.csv", cascades)
    eda = output_eda(summaries, dialogue_rows, opinion_rows)
    (OUT / "output" / "eda.md").write_text(eda, encoding="utf-8")
    analysis = analysis_text(summaries, states)
    (OUT / "output" / "分析.md").write_text(analysis, encoding="utf-8")
    (OUT / "process" / "评价.md").write_text(process_markdown(states, networks), encoding="utf-8")
    note = "\n".join([
        "# feed-human 这一轮的记录",
        "",
        "| 路径 | 内容 |",
        "| --- | --- |",
        "| input/log.txt | 输入记录：时间、种类、行数 |",
        "| input/分析.md | 输入评价和效度登记 |",
        "| process/log.txt | 过程记录：时间、种类、种子、实验、门和终态四元组 |",
        "| process/state.csv | 每天的 BC、话题簇、十维 K、S₁、D_aff、三种定义、相区和达成机制 |",
        "| process/评价.md | 上述每天四元组和网络的评价 |",
        "| process/network.csv | 3A 到 3D 的当日汇总 |",
        "| process/governance.csv | π、三道门和 Cost |",
        "| process/judgments.csv | 治理帖的接受、拒收、反向，以及认知层大步 |",
        "| process/cascades.csv | 级联规模、深度、宽度，放大系数=评论/观看 |",
        "| testN/实验名/opinion_change.csv、dialogue.csv | 意见变化和对话 |",
        "| output/eda.md | 输出评价 |",
        "| output/分析.md | 四元组对照 |",
        "| summary.json、daily.json、chase.json | 终态和追逐 |",
        "| preexperiment_summary.json | 改门之前那一轮的终态，不进入这一轮的 L1 |",
        "",
    ])
    (OUT / "output" / "记录说明.md").write_text(note, encoding="utf-8")
    log_line(process_log, "run_end", summaries=len(summaries), dialogue_rows=dialogue_rows, opinion_rows=opinion_rows)
    process_log.close()
    input_log.close()
    print(eda)
    print(analysis)


if __name__ == "__main__":
    main()
