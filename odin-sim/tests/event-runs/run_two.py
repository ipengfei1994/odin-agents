"""跑二十天、每天 30 条、十个话题的信息流。每个种子放进 test1、test2……"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from odin_sim.society.event_run import LAMBDA_FJ, TAU_LARGE
from odin_sim.society.feed_run import TOPICS, run_feed_seed
from odin_sim.society.order_parameters import BC_BIMODAL_ABOVE, step_order_parameters

DATA = Path(__file__).resolve().parents[3] / "data" / "person_model.csv"
EVENTS = Path(__file__).resolve().parents[3] / "data" / "events.csv"
PREFS = Path(__file__).resolve().parents[3] / "data" / "person_topic_pref.csv"
OUT = Path(__file__).resolve().parents[3] / "outputs" / "feed-30d"
SEEDS = list(range(1, 11))
BUCKETS = ("liked", "neutral", "disliked")


def _corr(left, right):
    if left.size < 3 or float(left.std()) < 1e-12 or float(right.std()) < 1e-12:
        return None
    value = float(np.corrcoef(left, right)[0, 1])
    return None if not np.isfinite(value) else value


def _topic_alignment(traj, plan, posts):
    start = traj[0]
    final = traj[-1]
    rows = []
    for dim, name in enumerate(TOPICS):
        sums = np.zeros(start.shape[0])
        counts = np.zeros(start.shape[0])
        for agent, post_index in zip(plan.view_agent.tolist(), plan.view_post.tolist()):
            post = posts[int(post_index)]
            if post.topic != name:
                continue
            sums[int(agent)] += post.stance
            counts[int(agent)] += 1.0
        seen = counts > 0
        delta = final[seen, dim] - start[seen, dim]
        rows.append({
            "dim": name,
            "viewers": int(seen.sum()),
            "mean_viewed_stance": float((sums[seen] / counts[seen]).mean()) if seen.any() else None,
            "mean_delta": float(delta.mean()) if seen.any() else None,
            "corr_stance_delta": _corr(sums[seen] / counts[seen], delta) if seen.any() else None,
        })
    return rows


def _metrics(traj, emotion, plan, posts):
    final = step_order_parameters(traj[-1], emotion, list(TOPICS), 0.22)
    shift = np.abs(traj[-1] - traj[0]).mean(axis=0)
    return {
        "k": final["k"],
        "reading": final["reading"],
        "s1": final["s1"],
        "d_aff": final["d_aff"],
        "bc": [
            {"dim": item["dim"], "bc": item["bc"], "bimodal": item["bimodal"]}
            for item in final["bc"]
        ],
        "rho": final["rho"],
        "mean_abs_shift": [float(value) for value in shift],
        "topic_mean_start": [float(value) for value in traj[0].mean(axis=0)],
        "topic_mean_end": [float(value) for value in traj[-1].mean(axis=0)],
        "alignment": _topic_alignment(traj, plan, posts),
    }


def _bucket_share(plan, picked):
    total = int(picked.sum()) or 1
    return {
        "liked": float((plan.push_bucket[picked] == 0).sum() / total),
        "neutral": float((plan.push_bucket[picked] == 1).sum() / total),
        "disliked": float((plan.push_bucket[picked] == 2).sum() / total),
    }


def _remark(title, stance, opinion):
    if abs(opinion - stance) < 0.22:
        return f"看了「{title}」，觉得和自己想的差不多，留了一句：这条我认。"
    if opinion > stance:
        return f"看了「{title}」，觉得它把事情说低了，留了一句：我比这更往好处想。"
    return f"看了「{title}」，觉得它把事情说高了，留了一句：我没有这么顺着。"


def _write_seed(folder, result, which, summary):
    folder.mkdir(parents=True, exist_ok=True)
    residents = result["residents"]
    ids = [resident.agent_id for resident in residents]
    outcome = result[which]
    traj = outcome["traj"]
    plan = result["plan"]
    posts = result["posts"]
    with (folder / "opinion_change.csv").open("w", encoding="utf-8") as handle:
        handle.write("day,agent_id," + ",".join(TOPICS) + "\n")
        for day in range(traj.shape[0]):
            for index, agent_id in enumerate(ids):
                values = ",".join(f"{float(traj[day, index, dim]):.6f}" for dim in range(traj.shape[2]))
                handle.write(f"{day},{agent_id},{values}\n")
    comments = []
    for index in range(plan.view_day.size):
        if not bool(plan.view_comment[index]):
            continue
        day = int(plan.view_day[index])
        agent = int(plan.view_agent[index])
        post = posts[int(plan.view_post[index])]
        dim = TOPICS.index(post.topic)
        opinion = float(traj[day - 1, agent, dim])
        comments.append((
            day,
            int(plan.view_order[index]),
            agent,
            post,
            opinion,
            BUCKETS[int(plan.view_bucket[index])],
        ))
    comments.sort(key=lambda item: (item[0], item[3].event_id, item[1], item[2]))
    with (folder / "dialogue.csv").open("w", encoding="utf-8") as handle:
        handle.write("day,event_id,topic,order,agent_id,bucket,post_stance,opinion_when_speaking,utterance\n")
        thread_order = {}
        for day, view_order, agent, post, opinion, bucket in comments:
            key = (day, post.event_id)
            thread_order[key] = thread_order.get(key, 0) + 1
            text = _remark(post.title, post.stance, opinion).replace(",", "，")
            if post.secondary_topic:
                text += f"这条把{post.topic}和{post.secondary_topic}放在一起。"
            handle.write(
                f"{day},{post.event_id},{post.topic},{thread_order[key]},{ids[agent]},{bucket},"
                f"{post.stance:.4f},{opinion:.6f},{text}\n"
            )
    with (folder / "judgments.csv").open("w", encoding="utf-8") as handle:
        handle.write("day,phase,round,agent_id,dim,delta_rule,delta_applied\n")
        for day, phase, rnd, agent, dim, rule, applied in outcome["judgment_rows"] or []:
            handle.write(f"{day},{phase},{rnd},{ids[agent]},{TOPICS[dim]},{rule},{applied}\n")
    with (folder / "affect.csv").open("w", encoding="utf-8") as handle:
        handle.write("agent_id,emotion_start,emotion_end\n")
        for index, agent_id in enumerate(ids):
            handle.write(f"{agent_id},{float(result['emotion0'][index]):.6f},{float(result['emotion1'][index]):.6f}\n")
    lines = [
        f"实验 {summary['experiment']}",
        f"种子 {summary['seed']}",
        f"天数 20，每天发出并推送 30 条，十个话题，每人每天打开上限 18 条",
        f"观看 {summary['views']}，最少 {summary['view_min']}，最多 {summary['view_max']}",
        f"评论 {summary['comments']}，打开的帖子里点击占 {summary['clicked_view_share']:.4f}",
        f"第1天推送 {summary['push_day1']}",
        f"之后推送 {summary['push_later']}",
        f"第1天喜欢 {summary.get('focus_day1', 6)} 个话题，之后喜欢 {summary.get('focus_later', 6)} 个话题",
        f"第2天到最后一天改过喜欢话题的人 {summary.get('focus_changed', 0)}",
        f"够得着的评论边 {summary['edges']}",
        f"认知判断 {summary['judgments']}",
        f"帖子拉动的人-话题-天 {summary['content_moves']}",
        f"每天争论轮次 {summary['debate_rounds']}",
        f"心情均值 {summary['emotion_mean_start']:.4f} -> {summary['emotion_mean_end']:.4f}",
        f"各话题平均绝对变化 {summary['mean_abs_shift']}",
        f"各话题结束时的平均意见 {summary['topic_mean_end']}",
        f"簇数 {summary['k']}，最大簇占比 {summary['s1']}，心情差 {summary['d_aff']}",
        "意见变化见 opinion_change.csv。评论对话见 dialogue.csv。认知日志见 judgments.csv。",
    ]
    (folder / "log.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _focus_note(plan):
    if not plan.focus_rows:
        return {}
    by_day = {}
    for day, agent, text in plan.focus_rows:
        by_day.setdefault(int(day), {})[int(agent)] = text
    later = plan.view_day > 1
    changed = sum(by_day[2][agent] != by_day[max(by_day)][agent] for agent in by_day[2])
    return {
        "focus_day1": by_day[1][0].count("|") + 1,
        "focus_later": by_day[2][0].count("|") + 1,
        "focus_changed": changed,
        "focus_people": len(by_day[2]),
        "view_liked_later": float((plan.view_bucket[later] == 0).mean()) if later.any() else None,
        "view_liked_later_by_quota": _liked_share_by_quota(plan),
    }


def _liked_share_by_quota(plan):
    shares = {}
    if plan.view_day.size == 0:
        return shares
    quota = plan.daily_views[plan.view_agent]
    later = plan.view_day > 1
    for count in (18, 8, 6, 4, 2):
        mask = later & (quota == count)
        if not mask.any():
            continue
        shares[str(count)] = float((plan.view_bucket[mask] == 0).mean())
    return shares


def _write_focus(folder, result):
    folder.mkdir(parents=True, exist_ok=True)
    ids = [resident.agent_id for resident in result["residents"]]
    with (folder / "focus.csv").open("w", encoding="utf-8") as handle:
        handle.write("day,agent_id,liked\n")
        for day, agent, liked in result["plan"].focus_rows:
            handle.write(f"{day},{ids[agent]},{liked}\n")


def run_batch(out, *, specialize=False, summary_name=None):
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for seed in SEEDS:
        result = run_feed_seed(DATA, EVENTS, PREFS, seed, detail=True, specialize=specialize)
        plan = result["plan"]
        view_counts = np.bincount(plan.view_agent, minlength=len(result["residents"]))
        focus = _focus_note(plan)
        if specialize:
            _write_focus(out / f"test{seed}", result)
        for name, which in (("实验一", "plain"), ("实验二", "gated")):
            outcome = result[which]
            summary = _metrics(outcome["traj"], result["emotion1"], plan, result["posts"])
            summary.update({
                "experiment": name,
                "seed": seed,
                "views": int(plan.view_day.size),
                "view_min": int(view_counts.min()),
                "view_max": int(view_counts.max()),
                "comments": int(plan.view_comment.sum()),
                "clicked_view_share": float(plan.view_clicked.mean()),
                "push_day1": _bucket_share(plan, plan.push_day == 1),
                "push_later": _bucket_share(plan, plan.push_day > 1),
                "edges": outcome["edges"],
                "judgments": outcome["judgments"],
                "content_moves": outcome["content_moves"],
                "debate_rounds": outcome["debate_rounds"],
                "emotion_mean_start": float(result["emotion0"].mean()),
                "emotion_mean_end": float(result["emotion1"].mean()),
                "lambda": None if name == "实验一" else LAMBDA_FJ,
                "tau_large": TAU_LARGE,
                "bimodal_line": BC_BIMODAL_ABOVE,
                "specialize": specialize,
                **focus,
            })
            rows.append(summary)
            _write_seed(out / f"test{seed}" / name, result, which, summary)
        gap = np.abs(result["plain"]["traj"][-1] - result["gated"]["traj"][-1]).mean()
        print(
            f"seed {seed} views {plan.view_day.size} "
            f"judgments {result['plain']['judgments']}/{result['gated']['judgments']} "
            f"mean_abs_gap {float(gap):.4f}",
            flush=True,
        )
    text = json.dumps(rows, ensure_ascii=False, indent=2)
    (out / "summary.json").write_text(text, encoding="utf-8")
    if summary_name:
        copy_path = Path(__file__).resolve().parents[3] / "data" / summary_name
        copy_path.write_text(text, encoding="utf-8")
    print(text)
    return rows


def main():
    run_batch(OUT, specialize=False, summary_name="processed_feed_30_summary.json")


if __name__ == "__main__":
    main()
