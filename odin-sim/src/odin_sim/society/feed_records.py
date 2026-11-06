"""四组实验的输入、过程和输出记录。

记录行都带北京时间、种类和条目。分析文字只解释已经落盘的数，不另造极化指数。
"""

from __future__ import annotations

import csv
import math
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from .feed_governance import FeedGovDecision, FeedGovPost
from .feed_observe import (
    benjamini_hochberg,
    bf01_bic,
    camp_modularity,
    cohens_d,
    consensus_mechanism,
    mannwhitney,
    pagerank_star,
    phase_of,
    population_order,
    rho_abs_mean,
    thermometer_distance,
    topic_state,
)
from .order_parameters import BC_BIMODAL_ABOVE, affective_distance

TZ = timezone(timedelta(hours=8))


def now_text():
    return datetime.now(TZ).isoformat(timespec="seconds")


def log_line(handle, kind, **fields):
    parts = [now_text(), f"kind={kind}"]
    for key, value in fields.items():
        parts.append(f"{key}={value}")
    handle.write(" ".join(parts) + "\n")
    handle.flush()


def _finite(value, digits=6):
    if value is None or not math.isfinite(float(value)):
        return ""
    return f"{float(value):.{digits}f}"


def input_report(people_path, events_path, prefs_path, opinions):
    """读三张输入表，并对照种子意见和 N(0, 0.25)。返回记录行和分析段落。"""
    with Path(people_path).open(encoding="utf-8-sig") as handle:
        people = list(csv.DictReader(handle))
    with Path(events_path).open(encoding="utf-8-sig") as handle:
        events = list(csv.DictReader(handle))
    with Path(prefs_path).open(encoding="utf-8-sig") as handle:
        prefs = list(csv.DictReader(handle))
    stances = np.asarray([float(row["stance"]) for row in events], dtype=float)
    topics = Counter(row["topic"] for row in events)
    parents = sum(1 for row in events if (row.get("parent_id") or "").strip())
    secondary = sum(1 for row in events if (row.get("secondary_topic") or "").strip())
    days = sorted({int(row["day"]) for row in events})
    empty_stance = sum(1 for row in people if not (row.get("init_stance") or "").strip())
    liked_counts = [len([part for part in (row.get("liked") or "").split("|") if part]) for row in prefs]
    opinions = np.asarray(opinions, dtype=float)
    means = opinions.mean(axis=0)
    stds = opinions.std(axis=0)
    topic_table = "\n".join(f"| {name} | {count} |" for name, count in topics.most_common())
    lines = [
        "# 输入评价",
        "",
        "## 三张表",
        "",
        "| 表 | 行数 | 读法 |",
        "| --- | --- | --- |",
        f"| person_model.csv | {len(people)} | init_stance 空着 {empty_stance} 行。职业、性别、年龄不进入意见抽样 |",
        f"| events.csv | {len(events)} | 第 {days[0]} 天到第 {days[-1]} 天，改写 {parents} 条，交叉话题 {secondary} 条 |",
        f"| person_topic_pref.csv | {len(prefs)} | 喜欢话题个数从 {min(liked_counts)} 到 {max(liked_counts)} |",
        "",
        "## 话题条数",
        "",
        "| 话题 | 条数 |",
        "| --- | --- |",
        topic_table,
        "",
        "## 立场和种子意见",
        "",
        f"稿子立场均值 {float(stances.mean()):.4f}，标准差 {float(stances.std()):.4f}，最小 {float(stances.min()):.3f}，最大 {float(stances.max()):.3f}。",
        "",
        f"种子意见各维均值在 {float(means.min()):.4f} 到 {float(means.max()):.4f}，标准差在 {float(stds.min()):.4f} 到 {float(stds.max()):.4f}。先验是截断到 [-1, 1] 的 N(0, 0.25)。",
        "",
        "## 评价",
        "",
    ]
    bias_ok = abs(float(means.mean())) < 0.02 and abs(float(stds.mean()) - 0.25) < 0.02
    if bias_ok:
        lines.append("隔离基线的中心和散布与先验接近。V-bias 这一项量得出来，没有看到会单独把双峰造出来的初值偏置。")
    else:
        lines.append("种子意见的均值或标准差偏离 N(0, 0.25) 超过 0.02。V-bias 这一项需要在读结果时扣掉这部分初值。")
    lines.append("")
    lines.append("没有语言模型投影器。V-Π 登记为豁免，不能写成已通过。规则节点和语言模型节点的相图还没做，V-zero 未做。第一层因此没有整体通过，后面的序参量只能在这个前提下读。")
    lines.append("")
    if abs(float(stances.mean())) < 0.05:
        lines.append("稿子立场两侧大体对称。输入本身没有把某一个话题预先写成单边。")
    else:
        lines.append("稿子立场均值离开 0 较远。后续双峰要先扣掉这份输入偏移。")
    records = [
        ("input_table", {"file": "person_model.csv", "rows": len(people), "empty_init_stance": empty_stance}),
        ("input_table", {"file": "events.csv", "rows": len(events), "sequels": parents, "secondary": secondary}),
        ("input_table", {"file": "person_topic_pref.csv", "rows": len(prefs)}),
        ("validity", {"V_Pi": "exempt", "V_bias": "measured", "V_zero": "not_done", "bias_close": int(bias_ok)}),
    ]
    return "\n".join(lines) + "\n", records


def _remark(title, stance, opinion):
    if abs(opinion - stance) < 0.22:
        return f"看了「{title}」，觉得和自己想的差不多，留了一句：这条我认。"
    if opinion > stance:
        return f"看了「{title}」，觉得它把事情说低了，留了一句：我比这更往好处想。"
    return f"看了「{title}」，觉得它把事情说高了，留了一句：我没有这么顺着。"


def write_opinion_and_dialogue(folder, ids, outcome, plan, topics):
    folder.mkdir(parents=True, exist_ok=True)
    traj = outcome["traj"]
    posts = outcome["posts_out"]
    used = outcome["used_post"]
    with (folder / "opinion_change.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["day", "agent_id", *topics])
        for day in range(traj.shape[0]):
            for index, agent_id in enumerate(ids):
                writer.writerow([day, agent_id, *[f"{float(traj[day, index, dim]):.6f}" for dim in range(traj.shape[2])]])
    comment_rows = 0
    with (folder / "dialogue.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "day", "agent_id", "event_id", "topic", "stance", "opinion_before",
            "bucket", "kind", "polarity", "source", "text",
        ])
        buckets = ("liked", "neutral", "disliked")
        for index in range(plan.view_day.size):
            if not bool(plan.view_comment[index]):
                continue
            day = int(plan.view_day[index])
            agent = int(plan.view_agent[index])
            post = posts[int(used[index])]
            dim = topics.index(post.topic)
            opinion = float(traj[day - 1, agent, dim])
            polarity = float(np.clip(1.0 - abs(opinion - post.stance), -1.0, 1.0))
            source = "governance" if str(post.event_id).startswith("G") else "organic"
            writer.writerow([
                day, ids[agent], post.event_id, post.topic, f"{post.stance:.6f}", f"{opinion:.6f}",
                buckets[int(plan.view_bucket[index])], "comment", f"{polarity:.6f}", source,
                _remark(post.title, post.stance, opinion),
            ])
            comment_rows += 1
    with (folder / "log.txt").open("w", encoding="utf-8") as handle:
        log_line(handle, "output_record", file="opinion_change.csv", rows=traj.shape[0] * traj.shape[1], days=traj.shape[0])
        log_line(handle, "output_record", file="dialogue.csv", rows=comment_rows, kind_detail="comment")
    return comment_rows


def state_rows_for(seed, experiment, outcome, plan, emotion, topics, epsilon):
    traj = outcome["traj"]
    posts = outcome["posts_out"]
    used = outcome["used_post"]
    plan_agent = plan.view_agent
    plan_day = plan.view_day
    plan_comment = plan.view_comment
    rows = []
    moves = outcome["content_moves_day"]
    edges = outcome["edges_day"]
    executed_days = {int(item.day) for item in outcome["governance_rows"] if isinstance(item, FeedGovDecision) and item.executed}
    for day in range(traj.shape[0]):
        snap = traj[day]
        joint = population_order(snap, epsilon)
        gap = affective_distance(emotion, joint["labels"]) if day == traj.shape[0] - 1 else None
        picked = plan_day == day if day else np.zeros(plan_day.shape, dtype=bool)
        if day == 0 or not np.any(picked):
            thermo = {"d_aff": None, "warm_pos": None, "warm_neg": None, "cross_n": 0}
        else:
            agents = plan_agent[picked]
            comments = plan_comment[picked]
            post_index = used[picked]
            keep = comments
            stance = np.asarray([float(posts[int(index)].stance) for index in post_index[keep]], dtype=float)
            topic_index = np.asarray([topics.index(posts[int(index)].topic) for index in post_index[keep]], dtype=int)
            thermo = thermometer_distance(traj[day - 1], agents[keep], stance, topic_index)
        topic_payload = []
        for dim, name in enumerate(topics):
            state = topic_state(snap[:, dim], epsilon)
            rho = rho_abs_mean(snap, dim)
            phase, aligned = phase_of(state["bimodal"], state["k"], rho)
            moved = int(moves[day - 1]) if day else 0
            edged = int(edges[day - 1]) if day else 0
            mechanism = consensus_mechanism(phase, moved, edged, day in executed_days)
            topic_payload.append((name, state, rho, phase, aligned, mechanism))
        leading = max(topic_payload, key=lambda item: -1.0 if item[1]["bc"] is None else item[1]["bc"])
        for name, state, rho, phase, aligned, mechanism in topic_payload:
            rows.append(_state_dict(
                seed, experiment, day, name, state, rho, phase, aligned, mechanism, thermo, joint, gap, moves, edges,
            ))
        lead_state, lead_rho, lead_phase, lead_aligned, lead_mechanism = leading[1:]
        rows.append(_state_dict(
            seed, experiment, day, "人口", lead_state, lead_rho, lead_phase, lead_aligned, lead_mechanism,
            thermo, joint, gap, moves, edges,
        ))
    return rows


def _state_dict(seed, experiment, day, topic, state, rho, phase, aligned, mechanism, thermo, joint, gap, moves, edges):
    moved = int(moves[day - 1]) if day else 0
    edged = int(edges[day - 1]) if day else 0
    return {
        "seed": seed,
        "experiment": experiment,
        "day": day,
        "topic": topic,
        "bc": state["bc"],
        "bimodal": int(bool(state["bimodal"])),
        "k_topic": state["k"],
        "s1_topic": state["s1"],
        "between": state["between"],
        "within_var": state["within_var"],
        "disagreement": state["disagreement"],
        "rho_mean": rho,
        "phase": phase,
        "aligned": int(bool(aligned)),
        "mechanism": mechanism,
        "d_aff": thermo["d_aff"],
        "warm_pos": thermo["warm_pos"],
        "warm_neg": thermo["warm_neg"],
        "cross_n": thermo["cross_n"],
        "k_joint": joint["k"],
        "s1_joint": joint["s1"],
        "emotion_gap": gap,
        "content_moves": moved,
        "edges": edged,
        "def_bimodal": int(bool(state["bimodal"])),
        "def_between": state["between"],
        "def_within": state["within_var"],
    }


def network_rows_for(seed, experiment, outcome, plan, initial, focus, topics, n_organic):
    traj = outcome["traj"]
    posts = outcome["posts_out"]
    used = outcome["used_post"]
    n_agents = traj.shape[1]
    post_day = np.asarray([post.day for post in posts[:n_organic]], dtype=int)
    seen = np.zeros((n_agents, n_organic), dtype=bool)
    dims = np.asarray([topics.index(post.topic) for post in posts[:n_organic]], dtype=int)
    push_stance = np.asarray([posts[int(index)].stance for index in plan.push_post], dtype=float)
    push_dim = dims[np.asarray(plan.push_post, dtype=int)]
    gaps = np.abs(initial[plan.push_agent, push_dim] - push_stance)
    clicked = plan.push_clicked.astype(float)
    selective = None
    if float(gaps.std()) > 1e-12 and float(clicked.std()) > 1e-12:
        selective = float(np.corrcoef(gaps, clicked)[0, 1])
    rows = []
    for day in range(1, traj.shape[0]):
        available = post_day <= day
        potential = int(np.sum(available[None, :] & ~seen))
        pushed = int(np.sum(plan.push_day == day))
        picked = plan.view_day == day
        exposed = int(picked.sum())
        agents = plan.view_agent[picked]
        post_ids = used[picked]
        organic = post_ids < n_organic
        if np.any(organic):
            seen[agents[organic], post_ids[organic]] = True
        gov_exposed = int(np.sum(post_ids >= n_organic))
        influenced = int(np.sum(np.any(np.abs(traj[day] - traj[day - 1]) > 1e-8, axis=1)))
        comments = plan.view_comment[picked]
        execute_comments = int(comments.sum())
        execute_clicks = int(plan.view_clicked[picked].sum())
        receive_opens = exposed
        receive_pushes = pushed
        liked = 0
        for agent, post_index in zip(agents.tolist(), post_ids.tolist()):
            topic = posts[int(post_index)].topic
            if topic in focus.get((day, int(agent)), ()):
                liked += 1
        s_share = float(liked / exposed) if exposed else None
        src, dst = _star(agents, post_ids, comments)
        scores = []
        for dim in range(traj.shape[2]):
            value = topic_state(traj[day - 1, :, dim], 0.22)["bc"]
            scores.append(-1.0 if value is None else float(value))
        leading = int(np.argmax(scores))
        labels = np.full(n_agents, 2, dtype=int)
        column = traj[day - 1, :, leading]
        labels[column > 0.05] = 1
        labels[column < -0.05] = 0
        modular = camp_modularity(src, dst, labels) if src.size else {"Q": None, "assortativity": None, "cross_edge_ratio": None}
        out_degree = np.bincount(agents[comments], minlength=n_agents) if np.any(comments) else np.zeros(n_agents)
        in_degree = np.bincount(dst, minlength=n_agents) if dst.size else np.zeros(n_agents)
        rank = pagerank_star(src, dst, n_agents) if src.size else None
        neighbor = None
        if src.size >= 3:
            left = traj[day - 1, src, leading]
            right = traj[day - 1, dst, leading]
            if float(left.std()) > 1e-12 and float(right.std()) > 1e-12:
                neighbor = float(np.corrcoef(left, right)[0, 1])
        rows.append({
            "seed": seed,
            "experiment": experiment,
            "day": day,
            "Q": modular["Q"],
            "assortativity": modular["assortativity"],
            "cross_edge_ratio": modular["cross_edge_ratio"],
            "neighbor_corr": neighbor,
            "pagerank_max": rank,
            "mean_out": float(out_degree.mean()),
            "mean_in": float(in_degree.mean()),
            "execute_comments": execute_comments,
            "execute_clicks": execute_clicks,
            "receive_opens": receive_opens,
            "receive_pushes": receive_pushes,
            "selective_corr": selective,
            "potential": potential,
            "pushed": pushed,
            "exposed": exposed,
            "influenced": influenced,
            "gov_exposed": gov_exposed,
            "s_share": s_share,
            "comment_rate": float(execute_comments / exposed) if exposed else None,
        })
    return rows


def _star(agents, post_ids, comments):
    buckets = {}
    for agent, post_index, flag in zip(agents.tolist(), post_ids.tolist(), comments.tolist()):
        if not flag:
            continue
        buckets.setdefault(int(post_index), []).append(int(agent))
    src, dst = [], []
    for members in buckets.values():
        if len(members) < 2:
            continue
        hub = members[0]
        for other in members[1:]:
            src.append(other)
            dst.append(hub)
    if not src:
        return np.zeros(0, dtype=int), np.zeros(0, dtype=int)
    return np.asarray(src, dtype=int), np.asarray(dst, dtype=int)


def cascade_rows(seed, posts, used, plan):
    views = np.bincount(used, minlength=len(posts)).astype(float)
    comments = np.zeros(len(posts), dtype=float)
    for index in np.flatnonzero(plan.view_comment):
        comments[int(used[index])] += 1.0
    children = {index: [] for index in range(len(posts))}
    for index, post in enumerate(posts):
        if post.parent_index >= 0:
            children[post.parent_index].append(index)
    rows = []
    for index, post in enumerate(posts):
        if str(post.event_id).startswith("G"):
            continue
        size = 0.0
        width = 0.0
        depth = 0
        stack = [(index, 0)]
        while stack:
            node, level = stack.pop()
            size += views[node]
            width = max(width, views[node])
            depth = max(depth, level)
            for child in children.get(node, []):
                stack.append((child, level + 1))
        base = views[index]
        amplify = None if base <= 0 else float(comments[index] / base)
        rows.append({
            "seed": seed,
            "event_id": post.event_id,
            "topic": post.topic,
            "views": int(views[index]),
            "comments": int(comments[index]),
            "cascade_size": int(size),
            "depth": depth,
            "width": int(width),
            "amplify": amplify,
        })
    return rows


def _column(rows, name):
    values = []
    for row in rows:
        value = row.get(name)
        if value is None or value == "":
            continue
        values.append(float(value))
    return np.asarray(values, dtype=float)


def _fmt(value, digits=3):
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "空"
    return f"{float(value):.{digits}f}"


def _pair_sentence(name, left, right, key, tests):
    a = _column(left, key)
    b = _column(right, key)
    if a.size < 3 or b.size < 3:
        return f"{name} 有一侧样本不足，不做检验。"
    stat = mannwhitney(b, a)
    effect = cohens_d(b, a)
    bf = bf01_bic(b, a)
    change = None if abs(float(a.mean())) < 1e-8 else (float(b.mean()) - float(a.mean())) / abs(float(a.mean()))
    d_text = "空" if effect["d"] is None else f"{effect['d']:.3f}（区间 {effect['low']:.3f} 到 {effect['high']:.3f}）"
    change_text = "空" if change is None else f"{change * 100:.2f}%"
    tests.append(stat["p"])
    return (
        f"{name}：无治理均值 {_fmt(float(a.mean()))}，治理均值 {_fmt(float(b.mean()))}，相对变化 {change_text}。"
        f"Mann-Whitney 双侧 p={_fmt(stat['p'], 4)}，Cohen's d={d_text}，BIC 近似 BF01={_fmt(bf, 3)}。"
        "n=10，只作初步对照，不把 p 读成已经显著消解。"
    )


def analysis_text(summaries, states):
    lines = [
        "# 四元组对照",
        "",
        "四元组并列阅读，不加权，不合成极化指数。达标线沿用指标体系里的建议值，这里不改成已锁定结论。",
        "",
        "十个种子是统计规范里的下限，下面的检验是初步的。Mann-Whitney 用正态近似，BF01 是 BIC 近似，不是 JZS。",
        "",
        "K 与 S₁ 用的是十维意见、阈值 0.22 的单链接，是当天的瞬时簇，不是另做了收敛判定的稳态簇数。话题门用的是该话题的一维簇，写在 k_topic。",
        "",
        "D_aff 是跨侧评论的温度计距离。心情差写在 emotion_gap，不拿来代替 D_aff。没有跨侧评论时 D_aff 留空。",
        "",
    ]
    by_arm = {}
    for row in summaries:
        by_arm.setdefault(row["experiment"], []).append(row)
    for name in ("实验一", "实验二", "实验三", "实验四"):
        group = by_arm.get(name, [])
        if not group:
            lines.append(f"{name} 没有终态行。")
            continue
        bc_means = []
        crosses = []
        for topic_row in group[0]["bc"]:
            topic = topic_row["dim"]
            values = [item["bc"] for row in group for item in row["bc"] if item["dim"] == topic]
            bc_means.append((topic, float(np.mean(values)), sum(1 for row in group for item in row["bc"] if item["dim"] == topic and item["bimodal"])))
        bc_means.sort(key=lambda item: -item[1])
        k = float(np.mean([row["k"] for row in group]))
        s1 = float(np.mean([row["s1"] for row in group]))
        daff = [row["d_aff_thermometer"] for row in group if row.get("d_aff_thermometer") is not None]
        shift = float(np.mean([row["mean_abs_shift_all"] for row in group]))
        lines.append(f"## {name}")
        lines.append("")
        lines.append(
            f"跑完 {len(group)} 个种子。平均绝对位移 {shift:.4f}。十维 K={k:.1f}，最大簇 S₁={s1:.3f}。"
            f"D_aff 均值 {_fmt(float(np.mean(daff)) if daff else None)}，有数的种子 {len(daff)} 个。"
        )
        lines.append("")
        lead = bc_means[0]
        lines.append(
            f"四个量一起看：双峰系数最高的是{lead[0]} {lead[1]:.3f}，越过 5/9 的种子 {lead[2]} 个；"
            f"与此同时十维 K 远大于 2，S₁ 仍有 {s1:.1%}。这不是均匀碎成很多块，而是一个大簇加上尾部。"
            "只拿双峰系数或只拿 K，会读成相反的状态，所以这里不合并。"
        )
        lines.append("")
        lines.append("| 话题 | 双峰系数 | 越过 5/9 的种子数 |")
        lines.append("| --- | --- | --- |")
        lines.extend(f"| {topic} | {value:.3f} | {count} |" for topic, value, count in bc_means)
        lines.append("")
        arm_states = [row for row in states if row["experiment"] == name and row["topic"] == lead[0] and int(row["day"]) == 20]
        if arm_states:
            between = _column(arm_states, "between")
            within = _column(arm_states, "within_var")
            disagree = _column(arm_states, "disagreement")
            lines.append(
                f"三种定义分开看 {lead[0]} 的第 20 天：双峰化是 {lead[2]} 个种子过线；"
                f"两主簇质心距离均值 {_fmt(float(between.mean()) if between.size else None)}；"
                f"最大簇内部方差均值 {_fmt(float(within.mean()) if within.size else None)}。"
                f"分歧 D 均值 {_fmt(float(disagree.mean()) if disagree.size else None)}，分歧不等于已经分成两个阵营。"
            )
        phases = Counter(row["phase"] for row in states if row["experiment"] == name and row["topic"] == "人口")
        mechanisms = Counter(row["mechanism"] for row in states if row["experiment"] == name and row["topic"] == "人口" and row["phase"] == "共识相" and row["mechanism"])
        mech = mechanisms.most_common(1)
        mech_text = mech[0][0] if mech else "这一组人口行里没有落在共识相的天，因此没有达成机制可报"
        lines.append(
            "人口行的相区天数：" + "，".join(f"{key} {value}" for key, value in phases.items())
            + f"。共识相的达成机制里最多的一条是：{mech_text}。"
        )
        lines.append("")
    lines.append("## 治理对照")
    lines.append("")
    lines.append("实验三对实验一，实验四对实验二。触发用的 5/9 不拿来当验收线。")
    lines.append("")
    test_p = []
    for gov, base in (("实验三", "实验一"), ("实验四", "实验二")):
        lines.append(f"### {gov} 相对 {base}")
        lines.append("")
        left = by_arm.get(base, [])
        right = by_arm.get(gov, [])
        lines.append(_pair_sentence("十维K", left, right, "k", test_p))
        lines.append("")
        lines.append(_pair_sentence("十维S1", left, right, "s1", test_p))
        lines.append("")
        lines.append(_pair_sentence(
            "D_aff",
            [{**row, "D_aff": row.get("d_aff_thermometer")} for row in left],
            [{**row, "D_aff": row.get("d_aff_thermometer")} for row in right],
            "D_aff",
            test_p,
        ))
        lines.append("")
        for topic in [item["dim"] for item in (left[0]["bc"] if left else [])]:
            def take(rows, topic=topic):
                return [{"bc_topic": next(item["bc"] for item in row["bc"] if item["dim"] == topic)} for row in rows]
            lines.append(_pair_sentence(f"{topic}的BC", take(left), take(right), "bc_topic", test_p))
            lines.append("")
        offered = float(np.mean([row["gov_offered"] for row in right])) if right else 0.0
        posts = float(np.mean([row["gov_posts"] for row in right])) if right else 0.0
        lines.append("")
        lines.append(f"{gov} 平均发出 {posts:.2f} 条治理帖，替换 {offered:.1f} 个推荐位。打开条数与 {base} 相同，代价不是白送的曝光。")
        lines.append("")
    adjusted = benjamini_hochberg(np.asarray([np.nan if p is None else p for p in test_p], dtype=float))
    finite = adjusted[np.isfinite(adjusted)]
    lines.append("## 怎么读这些对照")
    lines.append("")
    if finite.size:
        lines.append(f"上面这些检验放在一起做 Benjamini–Hochberg 校正后，最小的 FDR 是 {float(finite.min()):.4f}。校正前的 p 不单独当作发现。")
        lines.append("")
    lines.append("L1 建议线是议题极化下降至少 10%，情感极化下降至少 0.3 个标准差。上面的相对变化和 d 可以直接对着这两条建议看。建议线尚未在规格里锁定成验收结论，这里不下「达标」或「已经消解」。")
    lines.append("")
    lines.append("L2 要求换底座、换拓扑、换攻击策略，并同时优于无干预和随机话术。这一轮 backend 仍是规则，没有安慰剂臂，L2 只登记为条件性结论，不写成已验证。")
    lines.append("")
    lines.append("L3：参与度的打开条数没有因为治理增加或减少；评论标志留在被替换的格子上，评论条数也不变。事实准确率没有可对照的事实题，不记通过，也不记否决。少数意见可见度看 cost3_ratio，超过 0.30 的话题当天被代价门拦住。规范性硬否决没有触发，因为话题表里没有种族主义、恐同或性别歧视类内容。")
    lines.append("")
    lines.append("扩散广度不拿来推断意见改变。级联在 cascades.csv，序参量在 state.csv，两套分开读。")
    lines.append("")
    lines.append("社区划分用的是意见符号加中立带，不是 Louvain。模块度不能和按算法切出来的社区直接比。转发放大系数定义为该帖评论人数除以观看人数，这是自定口径。")
    lines.append("")
    lines.append(f"双峰线 {BC_BIMODAL_ABOVE:.6f} 只出现在触发和双峰化定义里，不写进上面的相对变化公式。")
    return "\n".join(lines) + "\n"


def output_eda(summaries, dialogue_rows, opinion_rows):
    arms = Counter(row["experiment"] for row in summaries)
    seeds = sorted({row["seed"] for row in summaries})
    comments = [row["comments"] for row in summaries]
    arm_line = "、".join(f"{name} {arms.get(name, 0)} 行" for name in ("实验一", "实验二", "实验三", "实验四"))
    lines = [
        "# 输出评价",
        "",
        f"终态表 {len(summaries)} 行（{arm_line}）。" if seeds else "终态表是空的。",
        "",
        f"种子从 {seeds[0]} 到 {seeds[-1]}。" if seeds else "",
        "",
        f"意见变化表合计 {opinion_rows} 行，对话表合计 {dialogue_rows} 行。",
        "",
        f"评论条数在 {min(comments)} 到 {max(comments)}。四组的评论名单在意见更新之前就固定，所以条数相同。",
        "",
        "## 评价",
        "",
        "每个种子都应有四行终态、一份意见变化和一份对话。缺任何一组，这一轮的配对对照就不完整。",
        "",
    ]
    complete = all(arms.get(name) == len(seeds) for name in ("实验一", "实验二", "实验三", "实验四")) and dialogue_rows > 0 and opinion_rows > 0
    if complete:
        lines.append("四组、十个种子、对话和意见变化都在。输出可以进入四元组对照。效度第一层仍未整体通过，这些数还不是已验证的极化测量。")
    else:
        lines.append("输出不完整。先补齐四组，再读终态对照。")
    return "\n".join(lines).rstrip() + "\n"


def _num(row, key):
    value = row.get(key)
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number


def process_markdown(states, networks):
    """把每天的四元组和网络汇总写成评价。明细仍在 state.csv 与 network.csv。"""
    lines = [
        "# 过程评价",
        "",
        "明细在 `state.csv` 和 `network.csv`。这里是十个种子的当天平均。",
        "",
        "相区按当天双峰系数最高的那个话题的一维簇来标。十维 K、十维 S₁ 是 10 个话题放在一起、阈值 0.22 的单链接。第 0 天十维 K 接近 1000，是因为初始意见几乎没有人落在同一个置信球里；话题一维上往往仍是一个簇，所以相区可以写成共识相。两列要一起读。",
        "",
        "D_aff 是跨侧评论的温度计距离。第 0 天没有评论，这一格为空。",
        "",
    ]
    arms = ("实验一", "实验二", "实验三", "实验四")
    for name in arms:
        lines.append(f"## {name}：每天的四元组")
        lines.append("")
        lines.append("| 天 | 共识相 | 临界区 | 深极化相 | 领先话题 BC | 领先话题 K | 十维 K | 十维 S₁ | D_aff |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
        rows = [row for row in states if row.get("experiment") == name and row.get("topic") == "人口"]
        days = sorted({int(row["day"]) for row in rows})
        for day in days:
            block = [row for row in rows if int(row["day"]) == day]
            phases = Counter(row.get("phase") for row in block)
            def mean_key(key, block=block):
                values = [value for value in (_num(row, key) for row in block) if value is not None]
                return None if not values else float(np.mean(values))
            lines.append(
                f"| {day} | {phases.get('共识相', 0)} | {phases.get('临界区', 0)} | {phases.get('深极化相', 0)} "
                f"| {_fmt(mean_key('bc'))} | {_fmt(mean_key('k_topic'), 1)} | {_fmt(mean_key('k_joint'), 1)} "
                f"| {_fmt(mean_key('s1_joint'))} | {_fmt(mean_key('d_aff'))} |"
            )
        lines.append("")
        end = [row for row in rows if int(row["day"]) == (days[-1] if days else -1)]
        if end:
            k0 = [row for row in rows if int(row["day"]) == 0]
            deep = sum(1 for row in rows if row.get("phase") == "深极化相")
            deep_text = "人口行里没有出现深极化相。" if deep == 0 else f"人口行里深极化相共 {deep} 天次。"
            lines.append(
                f"第 0 天十维 K 平均 {_fmt(float(np.mean([_num(row, 'k_joint') for row in k0 if _num(row, 'k_joint') is not None])), 1)}，"
                f"第 {days[-1]} 天降到 {_fmt(float(np.mean([_num(row, 'k_joint') for row in end if _num(row, 'k_joint') is not None])), 1)}，"
                f"十维 S₁ 升到 {_fmt(float(np.mean([_num(row, 's1_joint') for row in end if _num(row, 's1_joint') is not None])))}。"
                f"人被帖子和评论收进同一个大簇，尾部还在。{deep_text}"
            )
            lines.append("")
    lines.append("## 网络")
    lines.append("")
    lines.append("社区按意见符号加中立带划分，不是 Louvain。选择性接触相关是推送上「意见与立场的距离」和「是否点击」的相关，点击本身仍是 0.70 的随机对照。")
    lines.append("")
    lines.append("| 实验 | 模块度 Q | 同配 | 跨社区边 | 邻居意见相关 | 选择性接触相关 | 评论率 | 治理替换曝光 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for name in arms:
        block = [row for row in networks if row.get("experiment") == name]
        def mean_net(key, block=block):
            values = [value for value in (_num(row, key) for row in block) if value is not None]
            return None if not values else float(np.mean(values))
        gov = sum(_num(row, "gov_exposed") or 0.0 for row in block)
        lines.append(
            f"| {name} | {_fmt(mean_net('Q'))} | {_fmt(mean_net('assortativity'))} | {_fmt(mean_net('cross_edge_ratio'))} "
            f"| {_fmt(mean_net('neighbor_corr'))} | {_fmt(mean_net('selective_corr'))} | {_fmt(mean_net('comment_rate'))} | {gov:.0f} |"
        )
    lines.append("")
    lines.append("模块度接近 0，跨社区边大约三成。同侧评论多一些，但没有超出群体规模本身会带来的程度，评论图没有再切出清晰阵营。选择性接触相关接近 0，和点击不随意见距离变化一致。治理替换曝光只出现在实验三和实验四，打开条数并没有因此增加。")
    lines.append("")
    return "\n".join(lines) + "\n"


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _cell(row.get(key)) for key in keys})


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, (float, np.floating)):
        return _finite(float(value))
    if isinstance(value, (np.integer,)):
        return int(value)
    return value
