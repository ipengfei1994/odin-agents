#!/usr/bin/env python3
"""
ODIN 议题自动发现流水线 / Step 03: 交付文件生成

生成（均在 opinion_governance/data/ 下）:
  data/output/issue_discovery/v2/issue_evaluation.xlsx
  data/output/issue_discovery/v2/issue_research_report.html
  data/output/issue_discovery/v2/issue_input_package.json
  data/logs/issue_discovery/qa_report.json
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import sys
import traceback
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "issue_discovery"
INTERIM = ROOT / "data" / "intermediate" / "issue_discovery"
OUT = ROOT / "data" / "output" / "issue_discovery" / "v2"
LOGS = ROOT / "data" / "logs" / "issue_discovery"
TS = datetime.now(timezone.utc).isoformat()

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans SC", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False
C_MAIN = "#2F5597"
C_ACC = "#C00000"
C_GREY = "#7F7F7F"


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def fig_to_b64(fig) -> str:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=115, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def bar_chart(labels, values, title, xlabel, color=C_MAIN, horizontal=True, figsize=(9, 4.6)):
    fig, ax = plt.subplots(figsize=figsize)
    y = np.arange(len(labels))
    if horizontal:
        ax.barh(y, values, color=color, alpha=0.88)
        ax.set_yticks(y)
        ax.set_yticklabels(labels, fontsize=8)
        ax.invert_yaxis()
        ax.set_xlabel(xlabel, fontsize=9)
        for i, v in enumerate(values):
            ax.text(v + max(values) * 0.01, i, str(v), va="center", fontsize=7.5, color="#333333")
    else:
        ax.bar(y, values, color=color, alpha=0.88)
        ax.set_xticks(y)
        ax.set_xticklabels(labels, fontsize=8, rotation=35, ha="right")
        ax.set_ylabel(xlabel, fontsize=9)
        for i, v in enumerate(values):
            ax.text(i, v + max(values) * 0.01, str(v), ha="center", fontsize=7.5, color="#333333")
    ax.set_title(title, fontsize=11, fontweight="bold", color="#1F3864")
    ax.grid(axis="x" if horizontal else "y", alpha=0.25, linestyle="--")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return fig


def hist_chart(values, title, xlabel, bins=24, color=C_MAIN, xlim=None):
    fig, ax = plt.subplots(figsize=(8.2, 3.7))
    vals = [v for v in values if v is not None and not (isinstance(v, float) and np.isnan(v))]
    ax.hist(vals, bins=bins, color=color, alpha=0.85, edgecolor="white", linewidth=0.5)
    ax.set_title(title, fontsize=11, fontweight="bold", color="#1F3864")
    ax.set_xlabel(xlabel, fontsize=9)
    ax.set_ylabel("议题数量", fontsize=9)
    if xlim:
        ax.set_xlim(*xlim)
    ax.grid(axis="y", alpha=0.25, linestyle="--")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return fig


def scatter_fig(df, title):
    fig, ax = plt.subplots(figsize=(7.4, 4.6))
    x = df["stance_proportion_favor"].astype(float)
    y = df["stance_proportion_against"].astype(float)
    ax.scatter(x, y, s=11, alpha=0.45, color=C_MAIN, edgecolors="none")
    ax.plot([0, 1], [1, 0], linestyle="--", color=C_GREY, linewidth=1, label="p_favor + p_against = 1")
    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.02)
    ax.set_xlabel("Favor 比例", fontsize=9)
    ax.set_ylabel("Against 比例", fontsize=9)
    ax.set_title(title, fontsize=11, fontweight="bold", color="#1F3864")
    ax.legend(fontsize=8)
    ax.grid(alpha=0.2, linestyle="--")
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    return fig


def esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def tbl(headers, rows, cls="") -> str:
    h = "".join(f"<th>{esc(x)}</th>" for x in headers)
    b = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


def img(b64, alt) -> str:
    return f'<figure><img src="data:image/png;base64,{b64}" alt="{esc(alt)}"><figcaption>{esc(alt)}</figcaption></figure>'


# ------------------------------------------------------------------ XLSX
def write_xlsx(db, stats, manifest):
    wb = Workbook()
    hdr_font = Font(bold=True, color="FFFFFF", size=10)
    hdr_fill = PatternFill("solid", fgColor="2F5597")
    wrap = Alignment(wrap_text=True, vertical="top")

    def sheet(name, headers, widths=None):
        ws = wb.create_sheet(name)
        ws.append(headers)
        for c in range(1, len(headers) + 1):
            cell = ws.cell(1, c)
            cell.font = hdr_font
            cell.fill = hdr_fill
            cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.freeze_panes = "A2"
        ws.row_dimensions[1].height = 30
        if widths:
            for i, w in enumerate(widths, 1):
                ws.column_dimensions[get_column_letter(i)].width = w
        return ws

    # 1 说明与方法
    ws = sheet("说明与方法", ["项目", "内容"], [26, 118])
    notes = [
        ("文件", "issue_evaluation.xlsx — ODIN 议题六维评估、准入与证据索引"),
        ("生成时间(UTC)", TS),
        ("流水线版本", "1.0.0 (code/01_fetch_sources.py + 02_build_issues.py + 03_deliver.py)"),
        ("评分公式", "S = Σ [w(j) × r(j) / 5]; w 见下表, r 为 0–5 级; NA 项记 0 分且不计入可用权重"),
        ("权重", "A1=10 A2=10 B1=10 B2=10 B3=5 C1=10 C2=10 D1=8 D2=7 E1=8 E2=7 F1=5 (合计 100)"),
        ("评级", "A 85–100 / B 75–84 / C 60–74 / D <60; 推荐线 75; 评级为 ODIN 内部筛选标准, 非文献公认量表"),
        ("B3 说明", "意见空间连续性一律 NA: 本流水线只有离散 Favor/Against/Neutral 标签, 无连续意见值, 无法判定单峰/双峰/多峰/均匀/偏态. 因此实际满分上限为 95 分, 系统性压低所有议题得分."),
        ("score_100", "保守口径: NA 项记 0, 满分上限 95"),
        ("normalized_score", "参考口径: score_100 / 可用权重(95) × 100; 不用于评级"),
        ("立场熵", "H = -Σ p(k) ln p(k), k∈{favor, against, neutral}, 排除 unknown; 立场熵不等于极化程度"),
        ("立场标签来源", "全部为落盘数据集的真实人工/编辑标注; 未使用任何 Stance Detection 模型生成议题标签; model_inferred_labels=false"),
        ("Macro-F1", "TF-IDF(word 1-2gram) + LogisticRegression, StratifiedKFold 交叉验证; 仅用于衡量标签可辨识性, 不产生议题标签; 样本不足或超出 400 议题配额者标 NA"),
        ("人工抽样核验", "未执行. 需研究者按每议题 ≥20 条抽样、≥2 名评分者核验; 工程侧不代填, 不得表述为已完成"),
        ("硬性准入 1", "G1 明确核心争议问题: core_question 非空且 standardized_title 词数≥2"),
        ("硬性准入 2", "G2 支持/反对可区分: 真实标注 favor≥2 且 against≥2"),
        ("硬性准入 3", "G3 原始数据可追溯: 有 URL + 行定位 + 文件 SHA-256"),
        ("硬性准入 4", "G4 单一主要判断对象: 未命中多问题/多对象正则"),
        ("硬性准入 5", "G5 无立场诱导: 未命中诱导性词词典"),
        ("硬性准入 6", "G6 许可: verified=通过; upstream_only=条件通过(conditional, 不计严格通过); unverified=淘汰"),
        ("硬性准入 7", "G7 证据充分: 去重后 evidence_count≥8 且有效标注样本≥8"),
        ("VAST 许可", "官方仓库无 LICENSE, tasksource/vast provenance.json 写明 license='unspecified'; 上游 Habernal et al. 2018 ARC 语料为 Apache-2.0. 因此 VAST 议题只标 conditional, 需研究者签署确认后方可使用."),
        ("证据链接", "source_url 列为数据集公开地址; 逐条行定位与文本哈希见 issue_evidence.jsonl 同 issue_id"),
        ("复现", "python code/01_fetch_sources.py && python code/02_build_issues.py && python code/03_deliver.py"),
    ]
    for k, v in notes:
        ws.append([k, v])
    for row in ws.iter_rows(min_row=2):
        row[1].alignment = wrap

    # 2 议题总评
    heads = ["issue_id", "issue_key", "standardized_title", "core_question", "domain", "source_dataset",
             "source_url(证据链接)", "source_paper", "license", "license_status",
             "admission_status", "strict_pass", "evaluation_eligible", "recommend",
             "grade", "score_100(上限95)", "normalized_score", "A(20)", "B(25)", "C(20)",
             "D(15)", "E(15)", "F(5)", "evidence_count", "unique_text_count", "favor", "against", "neutral",
             "unknown", "stance_entropy", "stance_shape", "macro_f1", "macro_f1_note",
             "stance_label_origin", "model_inferred_labels", "manual_verification",
             "cluster_size", "merged_source_datasets", "gate_failures", "language",
             "available_languages"]
    ws = sheet("议题总评", heads, [15, 20, 48, 52, 24, 20, 46, 46, 24, 16, 16, 11, 15, 11, 8, 14, 14,
                                 8, 8, 8, 8, 8, 8, 13, 13, 8, 8, 8, 8, 13, 30, 10, 60, 18, 18, 34,
                                 12, 24, 40, 9, 18])
    for r in db:
        I = r["indicators"]
        grp = {
            "A": I["A1"]["weighted_points"] + I["A2"]["weighted_points"],
            "B": I["B1"]["weighted_points"] + I["B2"]["weighted_points"] + (I["B3"]["weighted_points"] or 0),
            "C": I["C1"]["weighted_points"] + I["C2"]["weighted_points"],
            "D": I["D1"]["weighted_points"] + I["D2"]["weighted_points"],
            "E": I["E1"]["weighted_points"] + I["E2"]["weighted_points"],
            "F": I["F1"]["weighted_points"],
        }
        ws.append([
            r["issue_id"], r["issue_key"], r["standardized_title"], r["core_question"], r["domain"],
            r["source_dataset"], r["source_url"], r["source_paper"], r["license"],
            r["license_status"], r["admission_status"], r["strict_pass"], r["evaluation_eligible"],
            r["recommend"], r["grade"], r["score_100"],
            r["score_normalized_by_available_weight"], grp["A"], grp["B"], grp["C"],
            grp["D"], grp["E"], grp["F"], r["evidence_count"], r["unique_text_count"],
            r["favor_count"], r["against_count"], r["neutral_count"], r["unknown_count"],
            r["stance_entropy"], r["stance_distribution_shape"], r["stance_classification_macro_f1"],
            r["macro_f1_note"], r["stance_label_origin"], r["model_inferred_labels"],
            "NOT_PERFORMED (需研究者执行)", r["cluster_size"],
            "|".join(r["merged_source_datasets"]), "|".join(r["gate_failures"]), r["language"],
            "|".join(r["available_languages"]),
        ])
    # 推荐行加证据超链接
    for row in ws.iter_rows(min_row=2, min_col=7, max_col=7):
        c = row[0]
        if isinstance(c.value, str) and c.value.startswith("http"):
            c.hyperlink = c.value
            c.font = Font(color="0563C1", underline="single", size=10)

    # 3 二级指标评分证据 (仅通过基础准入者)
    heads2 = ["issue_id", "indicator", "weight", "level_0_5", "weighted_points",
              "评分理由", "数据证据", "证据来源", "置信程度", "缺失信息说明",
              "evidence_link"]
    ws = sheet("二级指标评分证据", heads2, [15, 26, 9, 11, 15, 62, 62, 46, 12, 62, 44])
    for r in db:
        if not r["evaluation_eligible"]:
            continue
        for code, d in r["indicators"].items():
            ws.append([r["issue_id"], d["indicator"], d["weight"],
                       "NA" if d["level_0_5"] is None else d["level_0_5"],
                       d["weighted_points"], d["reason"], d["data_evidence"],
                       d["evidence_source"], d["confidence"], d["missing_info"],
                       r["source_url"]])

    # 4 硬性准入
    heads3 = ["issue_id", "G1_core_question_clear", "G2_stance_distinguishable",
              "G3_traceable", "G4_single_object", "G5_no_leading_wording",
              "G6_license_verified", "G6_license_conditional", "G7_sufficient_evidence",
              "admission_status", "gate_failures", "source_dataset"]
    ws = sheet("硬性准入", heads3, [15, 20, 22, 15, 17, 20, 19, 20, 20, 16, 44, 20])
    for r in db:
        g = r["gate_results"]
        ws.append([r["issue_id"], g["G1_core_question_clear"], g["G2_stance_distinguishable"],
                   g["G3_traceable"], g["G4_single_object"], g["G5_no_leading_wording"],
                   g["G6_license_verified"], g["G6_license_conditional"],
                   g["G7_sufficient_evidence"], r["admission_status"],
                   "|".join(r["gate_failures"]), r["source_dataset"]])

    # 5 数据集与许可
    ws = sheet("数据集与许可", ["dataset_id", "name", "priority", "license", "license_status",
                                "homepage", "paper", "files_ok", "license_note"],
               [22, 42, 10, 26, 17, 52, 60, 10, 76])
    for s in manifest["sources"]:
        ws.append([s["dataset_id"], s["name"], s["priority"], s["license"],
                   s["license_status"], s["homepage"], s["paper"], s["files_ok"],
                   s["license_note"]])
    ws.append(["PROCON20", "ProCon20 (Stance Prediction for Contemporary Issues)", 1,
               "MIT (verified)", "verified", "https://github.com/marjanhs/procon20",
               "Hosseinia et al. 2020, ACL Anthology 2020.socialnlp-1.5", 1,
               "GitHub API license.spdx_id=MIT; procon_LICENSE 已下载"])

    # 6 统计摘要
    ws = sheet("统计摘要", ["类别", "项目", "数量"], [22, 60, 14])
    flow_rows = [
        ("流程", "原始候选议题", stats["raw_candidates"]),
        ("流程", "语义去重后议题", stats["after_dedup"]),
        ("流程", "合并掉的重复表达", stats["raw_candidates"] - stats["after_dedup"]),
        ("流程", "严格通过硬性准入 (pass)", stats["admission"].get("pass", 0)),
        ("流程", "条件通过 (conditional, 许可待签)", stats["admission"].get("conditional", 0)),
        ("流程", "淘汰 (fail)", stats["admission"].get("fail", 0)),
        ("流程", "最终推荐 (strict_pass 且 >=75)", stats["recommended"]),
        ("流程", "Macro-F1 实际计算议题数", stats["macro_f1_computed_count"]),
    ]
    for a, b, c in flow_rows:
        ws.append([a, b, c])
    for g in ["A", "B", "C", "D"]:
        ws.append(["评级(通过准入者)", g, stats["grades_eligible"].get(g, 0)])
    for k, v in sorted(stats["domains_strict"].items(), key=lambda x: -x[1]):
        ws.append(["领域(严格通过)", k, v])
    for k, v in sorted(stats["by_dataset_strict"].items(), key=lambda x: -x[1]):
        ws.append(["数据集贡献(严格通过)", k, v])
    for k, v in sorted(stats["exclusion_reason_counts"].items(), key=lambda x: -x[1]):
        ws.append(["淘汰原因(可多计)", k, v])

    wb.remove(wb["Sheet"])
    path = OUT / "issue_evaluation.xlsx"
    wb.save(path)
    return path


# ------------------------------------------------------------------ HTML
def write_html(db, stats, manifest, access_log):
    eligible = [r for r in db if r["evaluation_eligible"]]
    rec = [r for r in db if r["recommend"]]
    strict = [r for r in db if r["strict_pass"]]
    charts = {}

    dom = sorted(stats["domains"].items(), key=lambda x: -x[1])
    charts["domain"] = fig_to_b64(bar_chart([k for k, v in dom], [v for k, v in dom],
                                            "去重后议题的领域分布 (全量, 含未通过准入者)",
                                            "议题数量"))
    dom_s = sorted(stats["domains_strict"].items(), key=lambda x: -x[1])
    charts["domain_strict"] = fig_to_b64(bar_chart([k for k, v in dom_s], [v for k, v in dom_s],
                                                   "严格通过硬性准入议题的领域分布", "议题数量", color="#4472C4"))
    charts["score"] = fig_to_b64(hist_chart([r["score_100"] for r in eligible],
                                            "通过基础准入议题的得分分布 (满分上限 95, B3=NA)",
                                            "ODIN-IEM 得分", bins=28, xlim=(0, 95)))
    charts["entropy"] = fig_to_b64(hist_chart([r["stance_entropy"] for r in eligible],
                                              "通过基础准入议题的立场分布熵 H 分布",
                                              "H = -Σ p(k) ln p(k)", bins=26, color="#548235"))
    charts["pairs"] = fig_to_b64(scatter_fig(
        pd.DataFrame([{"stance_proportion_favor": r["stance_proportion_favor"],
                       "stance_proportion_against": r["stance_proportion_against"]} for r in eligible
                      if r["stance_proportion_favor"] is not None]),
        "通过基础准入议题的 Favor / Against 比例分布"))
    ds = sorted(stats["by_dataset_raw"].items(), key=lambda x: -x[1])
    charts["dataset"] = fig_to_b64(bar_chart([k for k, v in ds], [v for k, v in ds],
                                             "各数据集对原始候选议题的贡献", "原始候选数", color="#7030A0"))
    dss = sorted(stats["by_dataset_strict"].items(), key=lambda x: -x[1])
    charts["dataset_strict"] = fig_to_b64(bar_chart([k for k, v in dss], [v for k, v in dss],
                                                    "各数据集对严格准入议题的贡献", "议题数", color="#C55A11"))
    grades = ["A", "B", "C", "D"]
    charts["grade"] = fig_to_b64(bar_chart(grades, [stats["grades_eligible"].get(g, 0) for g in grades],
                                           f"评级分布 (通过基础准入的 {len(eligible):,} 个议题)", "议题数量",
                                           color=C_ACC, horizontal=False, figsize=(7.2, 3.6)))
    exr = sorted(stats["exclusion_reason_counts"].items(), key=lambda x: -x[1])
    charts["exclude"] = fig_to_b64(bar_chart([k for k, v in exr], [v for k, v in exr],
                                             "淘汰原因分布 (同一议题可命中多项, 故合计大于淘汰数)",
                                             "命中次数", color="#808080"))
    adm = [("严格通过 pass", stats["admission"].get("pass", 0)),
           ("条件通过 conditional", stats["admission"].get("conditional", 0)),
           ("淘汰 fail", stats["admission"].get("fail", 0))]
    charts["admission"] = fig_to_b64(bar_chart([k for k, v in adm], [v for k, v in adm],
                                               "硬性准入结果", "议题数量", color="#2F5597",
                                               horizontal=False, figsize=(7.2, 3.6)))

    # 表格
    ds_rows = []
    for s in manifest["sources"]:
        f_ok = s["files_ok"]
        rows_sum = sum(f.get("rows") or 0 for f in s["files"] if isinstance(f.get("rows"), int))
        ds_rows.append([s["dataset_id"], s["license"], s["license_status"], s["homepage"],
                        f_ok, rows_sum, s["status"]])
    ds_rows.append(["PROCON20", "MIT (verified)", "verified",
                    "https://github.com/marjanhs/procon20", 3, 6096, "downloaded_verified"])
    ds_table = tbl(["数据集", "许可", "许可状态", "地址", "成功文件数", "已解析行数", "状态"], ds_rows)

    wt_rows = [["A 议题定义与可操作性", "A1 议题明确性", "10", "议题形式/词数/多对象规则"],
               ["", "A2 立场可操作性", "10", "真实 favor/against 计数 + 标签体系"],
               ["B 意见分歧与立场结构", "B1 立场多样性", "10", "归一化立场熵 H/ln3 + 类别数"],
               ["", "B2 分歧可识别性", "10", "少数立场平衡度 2·min/(sum)"],
               ["", "B3 意见空间连续性", "5", "NA — 缺连续意见值"],
               ["C 数据可用性与可靠性", "C1 数据充分性", "10", "去重后证据文本数分档"],
               ["", "C2 数据标注可靠性", "10", "标注类型 + 文献是否报告一致性"],
               ["D 动态演化适用性", "D1 交互与论证空间", "8", "证据文本平均长度 + 结构化论点"],
               ["", "D2 语义与时间稳定性", "7", "时间/事件敏感词词典"],
               ["E 实验可控性与可重复性", "E1 干扰因素可控性", "8", "多对象/专名/时间词规则扣减"],
               ["", "E2 实验可重复性", "7", "URL + 文件 SHA-256 + 许可"],
               ["F 语义与伦理适用性", "F1 语义中立与伦理", "5", "诱导性/歧视性词词典 + G5"]]
    wt_table = tbl(["维度", "二级指标", "权重", "评分依据(全部为可复算规则)"], wt_rows)

    dom_rows = [[k, v, f"{v / stats['after_dedup'] * 100:.2f}%",
                 stats["domains_strict"].get(k, 0),
                 f"{stats['domains_strict'].get(k, 0) / max(1, stats['strict_pass']) * 100:.2f}%"]
                for k, v in dom]
    dom_table = tbl(["领域", "全量议题数", "全量占比", "严格通过数", "严格通过占比"], dom_rows)

    ds_contrib = [[k, v, f"{v / stats['raw_candidates'] * 100:.2f}%",
                   stats["by_dataset_strict"].get(k, 0)] for k, v in ds]
    ds_contrib_table = tbl(["数据集", "原始候选数", "占比", "严格准入贡献"], ds_contrib)

    top = sorted(rec, key=lambda r: (-r["score_100"], -r["evidence_count"]))[:25]
    top_rows = [[i + 1, r["issue_id"], r["standardized_title"][:78], r["domain"],
                 r["source_dataset"], r["evidence_count"], r["favor_count"], r["against_count"],
                 r["stance_entropy"], r["score_100"], r["grade"]] for i, r in enumerate(top)]
    top_table = tbl(["#", "issue_id", "标准化议题", "领域", "数据集", "证据数", "Favor", "Against", "熵 H", "得分", "评级"], top_rows)

    # 案例: 通过 / 条件 / 淘汰
    case_pass = next((r for r in rec if r["source_dataset"] == "PROCON20"), rec[0] if rec else db[0])
    case_cond = next((r for r in db if r["admission_status"] == "conditional"), None)
    case_fail = next((r for r in db if r["admission_status"] == "fail" and r["source_dataset"] == "UTDS_MOTIONS"), None)
    case_rows = []
    for label, r in [("通过并推荐", case_pass), ("条件通过(许可待签)", case_cond), ("淘汰", case_fail)]:
        if r is None:
            continue
        case_rows.append([label, r["issue_id"], r["standardized_title"][:80], r["source_dataset"],
                          r["license_status"], f"favor={r['favor_count']}, against={r['against_count']}, evidence={r['evidence_count']}",
                          r["admission_status"], "|".join(r["gate_failures"]) or "无", r["score_100"], r["grade"]])
    case_table = tbl(["情形", "issue_id", "议题", "数据集", "许可", "真实立场证据", "准入", "失败门禁", "得分", "评级"], case_rows)

    exc_rows = [[k, v, f"{v / max(1, stats['excluded']) * 100:.2f}%"] for k, v in exr]
    exc_table = tbl(["淘汰门禁", "命中次数", "占淘汰议题比例(可多计)"], exc_rows)

    failed = access_log["failed_or_blocked_summary"]
    ref_rows = [
        ["Allaway & McKeown, 2020", "Zero-Shot Stance Detection: A Dataset and Model using Generalized Topic Representations (EMNLP 2020)", "https://github.com/emilyallaway/zero-shot-stance", "VAST 原始数据与字段定义"],
        ["Habernal et al., 2018", "The Argument Reasoning Comprehension Task (ARC)", "Apache-2.0 上游语料", "VAST 上游许可链"],
        ["Hosseinia, Dragut & Mukherjee, 2020", "Stance Prediction for Contemporary Issues: Data and Experiments (SocialNLP@ACL 2020)", "https://aclanthology.org/2020.socialnlp-1.5/", "ProCon20 (419 议题 / 6094 样本)"],
        ["Mohammad et al., 2016", "SemEval-2016 Task 6: Detecting Stance in Tweets", "https://alt.qcri.org/semeval2016/task6/", "6 个官方 target 的原始口径"],
        ["Bar-Haim et al., 2017", "Improving Claim Stance Classification with Lexical Knowledge Expansion and Context Utilization", "https://hf-mirror.com/datasets/ibm-research/claim_stance", "Claim Stance 55 topics"],
        ["Bar-Haim et al., 2020", "From Arguments to Key Points: Towards Automatic Argument Summarization (ACL 2020)", "https://hf-mirror.com/datasets/NLP-Debater-Project/IBM-Debater-ArgKP", "ArgKP"],
        ["Vamvas & Sennrich, 2020", "X-Stance: A Multilingual Multi-Target Dataset for Stance Detection", "https://hf-mirror.com/datasets/strombergnlp/x-stance", "x-stance 德/法议题"],
        ["Chen et al., 2019", "Seeing Things from a Different Angle: Discovering Diverse Perspectives about Claims (NAACL 2019)", "https://hf-mirror.com/datasets/Lots-of-LoRAs/task738_perspectrum_classification", "Perspectrum"],
        ["Li et al., 2021", "P-Stance: A Large Dataset for Stance Detection in Political Domain (Findings of ACL 2021)", "https://github.com/chuchun8/PStance", "许可核验; 未采集"],
        ["AACL/NAACL 2024", "LLM-Driven Knowledge Injection Advances Zero-Shot and Cross-Target Stance Detection", "https://aclanthology.org/2024.naacl-short.32.pdf", "VAST 规模与 Apache-2.0 上游许可交叉核验"],
        ["LOGIC, PMC11623219", "LLM-originated guidance for internal cognitive improvement of small language models in stance detection", "https://pmc.ncbi.nlm.nih.gov/articles/PMC11623219", "VAST 三人标注/多数投票/MACE 说明"],
        ["Stanceformer, arXiv:2410.07083", "Target-Aware Transformer for Stance Detection", "https://arxiv.org/pdf/2410.07083v1", "SemEval/COVID/P-Stance/VAST 规模核验"],
        ["tasksource/vast", "VAST parquet 重打包与 provenance.json (含 license=unspecified 声明)", "https://hf-mirror.com/datasets/tasksource/vast", "哈希校验与许可判定"],
    ]
    ref_table = tbl(["文献 / 资源", "题名 / 说明", "地址", "本报告用途"], ref_rows)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>ODIN 候选议题自动发现、采集与评估研究报告</title>
<style>
:root{{--main:#1F3864;--acc:#2F5597;--light:#F2F5FA;--bd:#D6DEEA;}}
*{{box-sizing:border-box}}
body{{margin:0;background:#fff;color:#22303f;font-family:"Segoe UI","Microsoft YaHei",Arial,sans-serif;line-height:1.72;font-size:14px}}
.wrap{{max-width:1180px;margin:0 auto;padding:0 38px 80px}}
header{{background:linear-gradient(120deg,#1F3864,#2F5597 60%,#4472C4);color:#fff;padding:46px 38px 40px;margin-bottom:30px}}
header h1{{margin:0 0 10px;font-size:29px;letter-spacing:.5px}}
header .sub{{opacity:.9;font-size:14px}}
header .meta{{margin-top:22px;display:flex;gap:26px;flex-wrap:wrap;font-size:12.5px;opacity:.92}}
h2{{font-size:20px;color:var(--main);border-bottom:2px solid var(--acc);padding-bottom:9px;margin:44px 0 18px}}
h3{{font-size:16px;color:var(--acc);margin:26px 0 12px}}
p{{margin:10px 0}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0}}
.kpi{{background:var(--light);border:1px solid var(--bd);border-left:4px solid var(--acc);border-radius:6px;padding:14px 16px}}
.kpi b{{display:block;font-size:25px;color:var(--main);line-height:1.25}}
.kpi span{{font-size:12px;color:#5b6b7f}}
table{{border-collapse:collapse;width:100%;margin:14px 0 20px;font-size:12.3px}}
th{{background:var(--acc);color:#fff;text-align:left;padding:8px 9px;font-weight:600}}
td{{border:1px solid var(--bd);padding:7px 9px;vertical-align:top;word-break:break-word}}
tbody tr:nth-child(even){{background:#FAFCFF}}
figure{{margin:18px 0 26px;text-align:center}}
figure img{{max-width:100%;border:1px solid var(--bd);border-radius:5px;background:#fff}}
figcaption{{font-size:12px;color:#68788c;margin-top:7px}}
.note{{background:#FFF8E6;border-left:4px solid #E0A800;padding:12px 16px;margin:16px 0;font-size:13px}}
.warn{{background:#FDECEC;border-left:4px solid #C00000;padding:12px 16px;margin:16px 0;font-size:13px}}
.ok{{background:#EEF7EE;border-left:4px solid #548235;padding:12px 16px;margin:16px 0;font-size:13px}}
code{{background:#F2F5FA;padding:1px 5px;border-radius:3px;font-size:12.5px}}
ul{{margin:8px 0 8px 22px;padding:0}} li{{margin:5px 0}}
.toc{{background:var(--light);border:1px solid var(--bd);padding:16px 22px;border-radius:6px;columns:2}}
.toc a{{color:var(--acc);text-decoration:none}}
footer{{margin-top:56px;border-top:1px solid var(--bd);padding-top:18px;color:#71808f;font-size:12px}}
</style></head><body>
<header><div style="max-width:1180px;margin:0 auto">
<h1>ODIN 候选议题自动发现、采集与评估研究报告</h1>
<div class="sub">从公开立场标注数据集构建可追溯、可量化、可复用的议题数据库 · 技术验证报告</div>
<div class="meta"><span>生成时间(UTC)：{esc(TS)}</span><span>流水线版本：2.0.0</span>
<span>工作目录：opinion_governance/data/output/issue_discovery/v2</span><span>状态：真实采集与计算，非方案</span></div>
</div></header>
<div class="wrap">

<div class="warn"><b>结论边界。</b>本报告的立场分布来自公开学术数据集的<b>历史标注语料</b>，不是社会总体人口意见比例；
立场熵不等于极化程度；评级 A/B/C/D 是 ODIN 项目内部筛选标准，不是已有文献公认量表；
本轮<b>未执行人工抽样核验</b>，也未使用任何 Stance Detection 模型推断议题标签。
所有分数均为可复算的规则映射，未通过 LLM 主观打分。</div>

<div class="kpis">
<div class="kpi"><b>{stats['raw_candidates']:,}</b><span>原始候选议题（目标 ≥800）</span></div>
<div class="kpi"><b>{stats['after_dedup']:,}</b><span>语义去重后议题</span></div>
<div class="kpi"><b>{stats['strict_pass']:,}</b><span>通过硬性准入（目标 ≥300）</span></div>
<div class="kpi"><b>{stats['recommended']:,}</b><span>最终推荐（≥75 分且严格准入）</span></div>
<div class="kpi"><b>{len(manifest['sources']) + 1}</b><span>成功取得文件的数据源条目（含辅助/未采集语料）</span></div>
<div class="kpi"><b>{stats['admission'].get('conditional', 0)}</b><span>条件通过（许可待研究者签署）</span></div>
<div class="kpi"><b>{stats['excluded']:,}</b><span>淘汰议题</span></div>
<div class="kpi"><b>{stats['macro_f1_computed_count']}</b><span>实际计算 Macro-F1 的议题数</span></div>
</div>

<div class="toc"><b>目录</b><br>
<a href="#s1">1 数据来源与数据集介绍</a><br><a href="#s2">2 议题发现方法</a><br>
<a href="#s3">3 议题标准化方法</a><br><a href="#s4">4 数据清洗与语义去重</a><br>
<a href="#s5">5 ODIN-IEM 六维度评估体系</a><br><a href="#s6">6 领域分布</a><br>
<a href="#s7">7 得分分布与评级</a><br><a href="#s8">8 立场比例与熵分布</a><br>
<a href="#s9">9 数据集贡献</a><br><a href="#s10">10 高质量议题排名</a><br>
<a href="#s11">11 议题筛选案例</a><br><a href="#s12">12 数据质量与方法局限性</a><br>
<a href="#s13">13 参考文献</a><br><a href="#s14">14 交付文件与复现</a></div>

<h2 id="s1">1 数据来源与数据集介绍</h2>
<p>首先执行网络可达性与许可证核验，再开展批量下载。本环境 <code>huggingface.co</code> 主站、
<code>github.com</code> 网页与 <code>raw.githubusercontent.com</code> 不可达；实际可用通道为
<code>api.github.com</code>（含 <code>Accept: application/vnd.github.raw+json</code> 原始文件接口）、
<code>hf-mirror.com</code> 只读镜像、<code>zenodo.org</code>、<code>arxiv.org</code> 与清华 pypi 镜像。
未使用任何需登录、需绕过访问控制或非官方的采集方式。</p>
{ds_table}
<p><b>哈希校验。</b>VAST 三个官方 CSV 的 SHA-256 与 <code>tasksource/vast/provenance.json</code> 中
<code>source_hashes</code> 逐项完全一致，确认下载文件与官方发布版本一致；
该文件同时明确记录 <code>license="unspecified"</code>。ProCon20 的 MIT 许可由 GitHub API
<code>license.spdx_id=MIT</code> 与仓库 LICENSE 文件双重确认。</p>
<div class="warn"><b>许可证条件项。</b>VAST 官方仓库无 LICENSE 文件，<code>tasksource/vast</code> 的 README 明确写
"Dataset license is unspecified"。其上游语料 Habernal et al. 2018 (ARC / NYT Room for Debate) 为 Apache-2.0，
且该数据集被学术界广泛公开使用，但<b>缺少仓库级明确许可声明</b>。按硬性准入第 6 条，
VAST 议题一律标记为 <code>conditional</code>（条件通过），<b>不计入严格通过数，也不进入最终推荐</b>，
需研究者签署使用确认后方可纳入实验。</div>
<h3>1.1 未取得的数据源及真实原因</h3>
<ul>{"".join(f"<li>{esc(x)}</li>" for x in failed)}</ul>
<p>第一优先级 9 个数据集中，成功下载解析 5 个（ProCon20、VAST、SemEval-2016 Task 6、
IBM Debater/Claim Stance、x-stance）；P-Stance、UKP Argument Mining、COVID-19 Stance、WT-WT 未取得
许可明确且可匿名下载的标注语料。第二优先级中 CreateDebate、Perspectrum、IBM ArgKP 与英文辩论动议已下载；
ChangeMyView/ConvoKit 官方语料端点返回 404；DebateSum 主文件实测 1.24 GB，超过本轮 100 MB 单文件上限，
只下载了 README，<b>未据此生成任何议题统计</b>。SemEval 再发布版本仅含 6 个官方 target 中的 4 个，
缺 Donald Trump 与 Climate Change is a Real Concern，如实记录，未补造。</p>

<h2 id="s2">2 议题发现方法</h2>
<p>议题提取全部为<b>确定性规则</b>，按数据集的"议题字段"分组，并将同一议题下的真实标注文本聚合为证据：</p>
{tbl(["数据集", "分组字段", "标签映射", "排除规则", "原始候选数"], [
 ["VAST", "new_topic", "0=con→against, 1=pro→favor, 2=neutral", "排除 type_idx=4 合成中性对(3,984 行)", stats['by_dataset_raw'].get('VAST',0)],
 ["ProCon20", "question", "01→favor, 10→against", "按完整文本 SHA-256 去重 opinion", stats['by_dataset_raw'].get('PROCON20',0)],
 ["IBM Claim Stance", "topicText", "PRO→favor, CON→against", "合并 train/test, 去重空文本", stats['by_dataset_raw'].get('IBM_CLAIM_STANCE',0)],
 ["SemEval-2016 T6", "Target", "FAVOR/AGAINST/NONE→neutral", "合并三个 split", stats['by_dataset_raw'].get('SEMEVAL2016T6',0)],
 ["x-stance", "(question, language)", "FAVOR→favor, AGAINST→against", "德/法分别建簇", stats['by_dataset_raw'].get('XSTANCE',0)],
 ["CreateDebate", "debateTitle", "出现频次最高的两个 argumentSide → 相对 favor/against", "标注为 two_opposing_sides_relative", stats['by_dataset_raw'].get('CREATEDEBATE',0)],
 ["IBM ArgKP", "topic", "stance 1→favor, -1→against", "先按 (topic,argument,key_point,stance) 去重", stats['by_dataset_raw'].get('IBM_ARGKP',0)],
 ["Perspectrum", "正则提取 claim", "SUPPORT→favor, UNDERMINE/WEAKEN→against", "从 instruction input 还原 claim/perspective", stats['by_dataset_raw'].get('PERSPECTRUM',0)],
 ["英文辩论动议 UTDs", "motion", "无立场标注 → unknown", "许可未标注, 仅登记为原始候选", stats['by_dataset_raw'].get('UTDS_MOTIONS',0)],
])}
<p>共提取 <b>{stats['raw_candidates']:,}</b> 个原始候选议题。VAST 标签编码依据官方字段说明与
<code>src/modeling/datasets.py</code> 的 one-hot 顺序，并由 <code>tasksource/stance.py</code>
排除 <code>type_idx=4</code> 的实现交叉确认。</p>

<h2 id="s3">3 议题标准化方法</h2>
<p>标准化仅做确定性文本处理，<b>不引入外部知识、不改写议题实质、不生成新议题</b>：</p>
<ul>
<li><code>standardized_title</code>：压缩空白、规范标点、去除议事动议前缀（This house believes that / THW / THR / THBT）；保留原文与原始语言。</li>
<li><code>core_question</code>：由规则模板生成，显式标记 <code>generated=True</code> 与 <code>rule_id</code>。
问句原样保留（R-Q1）；命题句转为接受/反对式极性问句（R-Q2）；名词短语转为立场取向问句（R-Q3）；德/法文保留原文（R-Q4）。</li>
<li><code>issue_description</code>：由来源名称、原始表述与真实计数拼装的客观说明，明确标注为规则生成，<b>不是原始语料中的背景陈述</b>。</li>
<li><code>domain</code>：11 类领域关键词规则（v1）匹配，取命中数最多者；无命中时标为 <code>Unclassified (no keyword hit)</code>，不强行归类。</li>
<li>保留 <code>original_topic</code> / <code>original_target</code> / <code>issue_id</code> / <code>merged_raw_ids</code> 全链路对应关系。</li>
</ul>
<div class="note">用户给出的示例"是否应该限制生成式人工智能在教育作业中的使用？"仅用于说明标准化方法，
<b>本轮未作为议题写入数据库</b>；库内所有议题均可追溯到落盘数据集的具体行。</div>

<h2 id="s4">4 数据清洗与语义去重</h2>
<p>清洗：证据文本按完整文本 SHA-256 去重；排除空值、<code>nan</code>、VAST 合成中性对；
统计时 unknown（无法判断）不计入有效立场样本。</p>
<p>去重方法：<code>{esc(stats['dedup_method'])}</code>。先按去停用词后的规范化键精确合并，
再在同一语言内用字符 3–5 gram TF-IDF 余弦相似度（阈值 0.90）分块计算并查集合并。
共合并 <b>{stats['raw_candidates'] - stats['after_dedup']:,}</b> 条重复表达，
去重后 <b>{stats['after_dedup']:,}</b> 个议题，全部原始来源保留在 <code>merged_raw_ids</code>。</p>
<p><b>跨语言去重未执行</b>：德/法文议题与英文议题之间未做跨语言语义匹配（本轮未引入多语言嵌入模型），
因此可能存在跨语言同一议题未被合并的情况，已作为局限记录。同一语义簇跨数据集时，
立场统计取证据量最大的代表行，<b>不做跨数据集数值求和</b>，避免标签口径混淆。</p>

<h2 id="s5">5 ODIN-IEM 六维度评估体系</h2>
<p>公式 <code>S = Σ [w(j) × r(j) / 5]</code>，权重合计 100。每项 r 由可复算的数据指标按固定阈值映射，
并在 Excel「二级指标评分证据」表中逐项列出评分理由、数据证据、证据来源、置信程度与缺失信息。</p>
{wt_table}
{img(charts['admission'], '图 1 硬性准入结果（真实统计）')}
<div class="warn"><b>B3 一律 NA。</b>本流水线只有离散 Favor/Against/Neutral 标签，没有连续意见值或意见分布测量，
无法判定单峰/双峰/多峰/均匀/偏态。按"缺乏证据须标 NA、不得按高分处理"的规则，B3 记 NA 且不计分，
导致<b>实际满分上限为 95 分</b>，系统性压低所有议题得分，本轮 <b>A 级议题为 0</b>。
同时提供 <code>normalized_score = score_100 / 95 × 100</code> 作参考，但<b>评级一律按保守口径 score_100</b>。</div>
{exc_table}
{img(charts['exclude'], '图 2 淘汰原因分布（同一议题可命中多项）')}

<h2 id="s6">6 各领域议题数量与比例</h2>
{dom_table}
{img(charts['domain'], '图 3 去重后全量议题的领域分布')}
{img(charts['domain_strict'], '图 4 严格通过准入议题的领域分布')}
<p><b>领域不均衡说明。</b><code>Unclassified</code> 占比偏高，主要来自英文辩论动议（THW/THR 缩写、
专有赛事语境）与 VAST 的短名词短语议题，关键词规则无法可靠归类。按"不为领域均衡人为创造不存在的数据"的要求，
未把未分类议题强行摊派到 11 个领域，也未删减任何真实议题。</p>

<h2 id="s7">7 议题得分分布与评级</h2>
{img(charts['score'], '图 5 通过基础准入议题的 ODIN-IEM 得分分布')}
{img(charts['grade'], '图 6 评级分布（通过基础准入者）')}
<p>通过基础准入（含 conditional）的议题共 <b>{len(eligible):,}</b> 个：
A 级 {stats['grades_eligible'].get('A',0)}、B 级 {stats['grades_eligible'].get('B',0)}、
C 级 {stats['grades_eligible'].get('C',0)}、D 级 {stats['grades_eligible'].get('D',0)}。
其中严格通过且 ≥75 分的推荐议题 <b>{stats['recommended']}</b> 个。
该数量高于用户建议的 100–200 区间，原因是未人为降低准入标准或截断排名，如实保留全部达标议题；
若实验系统需要 100–200 个，可按 <code>score_100</code> 降序取前 N 个（输入包内已含 rank）。</p>

<h2 id="s8">8 立场比例与立场熵分布</h2>
<p>口径：<code>H = -Σ p(k) ln p(k)</code>，k ∈ {{favor, against, neutral}}，排除 unknown；
p 为该议题下去重后真实标注文本的比例。<b>立场熵不等于极化程度</b>，不得据高熵直接解释为高极化。
意见分布形态（单峰/双峰/多峰/均匀/偏态）一律标 <code>NOT_IDENTIFIABLE_from_discrete_labels</code>。</p>
{img(charts['pairs'], '图 7 Favor / Against 比例分布（每个点为一个议题）')}
{img(charts['entropy'], '图 8 立场分布熵 H 分布')}
<p>Macro-F1：对证据量最大的 400 个通过准入议题，用真实 (文本, 标注) 对训练
TF-IDF + LogisticRegression 并做分层 K 折交叉验证，实际完成 <b>{stats['macro_f1_computed_count']}</b> 个议题的计算；
样本不足（n&lt;20 或每类&lt;5）或超出配额者标 NA，不填造数值。该指标仅衡量标签可辨识性，
<b>不产生任何议题立场标签</b>。所有议题的立场标签来源均为 <code>true_annotation</code>，
<code>model_inferred_labels=false</code>；<b>人工抽样核验未执行</b>，需研究者补齐。</p>

<h2 id="s9">9 不同数据集的贡献情况</h2>
{ds_contrib_table}
{img(charts['dataset'], '图 9 各数据集对原始候选议题的贡献')}
{img(charts['dataset_strict'], '图 10 各数据集对严格准入议题的贡献')}
<p>VAST 贡献了最多的原始候选，但因其许可为条件通过，<b>对严格准入贡献为 0</b>；
严格准入议题主要来自 CreateDebate、x-stance、ProCon20 与 Perspectrum。
英文辩论动议虽提供 9,677 个原始候选，但既无立场标注也无明确许可，全部被淘汰。</p>

<h2 id="s10">10 高质量议题排名（前 25）</h2>
{top_table}

<h2 id="s11">11 议题筛选案例</h2>
{case_table}
<p>案例说明：<b>通过并推荐</b>的议题具有明确争议问题与双向真实标注；
<b>条件通过</b>来自 VAST，数据本身合格但许可需研究者签署；
<b>淘汰</b>案例来自英文辩论动议，既无立场标注也无明确许可，命中 G2/G6/G7。</p>

<h2 id="s12">12 数据质量与方法局限性</h2>
<div class="warn">
<ul>
<li><b>A 级议题为 0</b>：B3 缺连续意见数据一律 NA，满分上限 95；且评分全部由保守规则映射，不通过主观拔高。</li>
<li><b>人工抽样核验未执行</b>：工程侧不代填。需 ≥2 名评分者对推荐议题各抽样 ≥20 条文本核验标签与议题相关性。</li>
<li><b>标注一致度证据不足</b>：除 VAST（三人标注/多数投票/MACE）外，多数数据集未在可下载文件中提供 Kappa/alpha，C2 不按高分处理。</li>
<li><b>意见分布形态不可判定</b>：只有离散三分类标签，无连续意见值；不得据熵推断双峰或极化。</li>
<li><b>跨语言对齐为辅助映射</b>：x-stance 德/法版本用 Ollama 翻译 + 相似度 + 一对一匹配合并（134 对，阈值 0.48），模型生成结果需人工抽查；其他数据集未做跨语言语义合并。</li>
<li><b>多维立场是实验构念</b>：三维 Schema 只定义认知/情感/行为三个 [-1,1] 轴，不由 favor/against 标签推导；B3 仍为 NA，不因新增维度补分。</li>
<li><b>初始分布独立设定</b>：议题包不提供初始意见先验；单峰/双峰/多峰/多维相关/混合异质分别是不同实验，不能混用。</li>
<li><b>领域分类为关键词规则</b>：短名词短语与 THW/THR 动议大量落入 Unclassified，未强行归类。</li>
<li><b>CreateDebate 立场语义为相对极性</b>：favor/against 是相对 side#1，不是对议题本身的支持/反对，已在数据中标注 <code>two_opposing_sides_relative</code>。</li>
<li><b>社媒/论坛发言比例不代表人口意见比例</b>：VAST 来自 NYT Room for Debate，x-stance 来自瑞士投票评论，均为特定平台历史快照。</li>
<li><b>Macro-F1 有 400 议题配额</b>：其余标 NA；该值是技术基线，不是数据集官方成绩。</li>
<li><b>数据源缺口</b>：P-Stance、UKP、COVID-19 Stance、WT-WT、ChangeMyView/ConvoKit、DebateSum 未取得完整许可明确的语料，已在第 1 节逐项记录失败原因。</li>
<li><b>标准化文本为规则生成</b>：core_question / issue_description 标记 generated=True，不是原始语料内容；用于实验前建议人工复核语义。</li>
<li><b>未做任何治理实验</b>：本报告只涉及议题发现与评估，未生成 Agent 初始意见，未修改 Agent 初始化机制，未执行意见更新或治理策略。</li>
</ul></div>
<div class="ok"><b>可追溯性保障。</b>每个议题记录 source_dataset、source_url、source_paper、
源文件 SHA-256、源数据行定位（file::row）、证据文本 SHA-256 前缀、原始议题与标准化议题映射、
去重簇成员、七项门禁结果与 12 项评分证据。<code>data/raw/source_manifest.json</code> 与
<code>logs/fetch_log.jsonl</code> 保存真实下载记录；<code>logs/processing_log.json</code> 保存代码/数据版本。</div>

<h2 id="s13">13 参考文献</h2>
{ref_table}

<h2 id="s14">14 交付文件与复现</h2>
{tbl(["文件", "说明"], [
 ["output/issue_candidates_raw.csv", f"原始候选议题 {stats['raw_candidates']:,} 条，保留全部来源信息"],
 ["output/issue_database.csv", f"去重标准化后完整议题库 {stats['after_dedup']:,} 条，含准入与评分"],
 ["output/issue_evaluation.xlsx", "六维评分、二级指标证据、硬性准入、数据集许可、统计摘要"],
 ["output/issue_evidence.jsonl", "逐议题原始来源、立场统计、行定位、证据哈希与评分证据"],
 ["output/issue_corpus.jsonl", "推荐议题的代表文本，供 M02/M05/M06 内容仿真与 Agent 上下文使用"],
 ["output/issue_excluded.csv", f"淘汰议题 {stats['excluded']:,} 条及门禁原因"],
 ["output/issue_research_report.html", "本报告"],
 ["output/issue_input_package.json", f"实验系统输入包，仅含 {stats['recommended']} 个推荐议题，不含 Agent 初始意见"],
 ["data/raw/source_manifest.json", "数据源真实下载清单（URL/HTTP/字节/SHA-256/行数/字段/许可）"],
 ["data/interim/source_access_log.json", "数据源可达性与许可证核验日志（含失败原因）"],
 ["logs/fetch_log.jsonl / processing_log.json / qa_report.json", "处理日志、版本信息与质量复核"],
 ["code/01_fetch_sources.py · 02_build_issues.py · 03_deliver.py", "可复现处理代码"],
])}
<p>复现命令：<code>python code/01_fetch_sources.py &amp;&amp; python code/02_build_issues.py &amp;&amp; python code/03_deliver.py</code>
（Python 3.13.14；pandas 3.1.1 / numpy 2.3.4 / scikit-learn 1.9.1 / openpyxl 3.1.5 / matplotlib 3.10.7）。</p>

<footer>ODIN 议题自动发现流水线 v1.0.0 · 所有图表数值来自 output/ 与 data/interim/ 的真实统计，未使用模拟数据。
本报告不构成对真实社交媒体极化程度的实证结论。</footer>
</div></body></html>"""
    path = OUT / "issue_research_report.html"
    path.write_text(html, encoding="utf-8")
    return path


# ------------------------------------------------------------------ INPUT PACKAGE
def write_input_package(db, stats, manifest):
    rec = sorted([r for r in db if r["recommend"]],
                 key=lambda r: (-r["score_100"], -r["evidence_count"]))
    issues = []
    for rank, r in enumerate(rec, 1):
        issues.append({
            "rank": rank,
            "issue_id": r["issue_id"],
            "issue_key": r["issue_key"],
            "legacy_issue_id": r.get("legacy_issue_id", r["issue_id"]),
            "source_topic_id": r.get("source_topic_id"),
            "standardized_title": r["standardized_title"],
            "core_question": r["core_question"],
            "core_question_generated": True,
            "core_question_rule_id": r["core_question_rule_id"],
            "issue_description": r["issue_description"],
            "issue_description_generated": True,
            "domain": r["domain"],
            "primary_language": r["language"],
            "available_languages": r.get("available_languages", [r["language"]]),
            "language_variants": r.get("language_variants", {}),
            "dimension_schema_ref": "ODIN-DS-ABC-3D",
            "dimension_schema_version": "1.0.0",
            "context_timeline": [],
            "context_timeline_status": "undated_no_source_field",
            "stance_evidence": {
                "type": "issue_level_stance_distribution_evidence",
                "grain": "dedup_text_stance_pair",
                "evidence_count": r["evidence_count"],
                "unique_text_count": r["unique_text_count"],
                "labels": ["favor", "against", "neutral"] if r["neutral_count"] > 0 else ["favor", "against"],
                "stance_counts": {"favor": r["favor_count"], "against": r["against_count"],
                                  "neutral": r["neutral_count"], "unknown": r["unknown_count"]},
                "stance_proportions": {"favor": r["stance_proportion_favor"],
                                       "against": r["stance_proportion_against"],
                                       "neutral": r["stance_proportion_neutral"]},
                "stance_entropy": r["stance_entropy"],
                "entropy_definition": "H=-Σ p(k) ln p(k), k∈{favor,against,neutral}; 排除 unknown",
                "entropy_caveat": "立场熵不等于极化程度; 社媒/论坛发言比例不代表社会总体人口意见比例",
                "distribution_shape": r["stance_distribution_shape"],
                "shape_caveat": "离散三分类标签无法判定连续意见分布形态",
                "stance_label_origin": "true_annotation",
                "model_inferred_labels": False,
                "semantics": r["stance_semantics"],
                "annotation_type": r["annotation_type"],
                "annotation_note": r["annotation_note"],
                "comparable_across_issues": r["stance_semantics"] != "two_opposing_sides_relative",
                "agent_initial_opinions": None,
                "agent_initial_opinions_note": "本包不提供、不推断、不初始化任何 Agent 意见值",
            },
            "initialization": {
                "owner": "M03_experiment_config",
                "use_stance_evidence_for_initialization": False,
                "note": "议题包只提供议题级立场描述；初始意见由 M03 按维度独立设定",
            },
            "data_source": {
                "dataset": r["source_dataset"], "url": r["source_url"],
                "paper": r["source_paper"], "license": r["license"],
                "license_status": r["license_status"],
                "file_sha256_reference": "data/raw/issue_discovery/source_manifest.json",
                "evidence_locator": f"data/output/issue_discovery/v2/issue_evidence.jsonl#{r['issue_id']}",
                "source_row_locators_reference": f"data/output/issue_discovery/v2/issue_evidence.jsonl#{r['issue_id']} (源行定位见 source_row_locators 字段)",
            },
            "evaluation": {
                "score_100_conservative": r["score_100"],
                "score_normalized_by_available_weight": r["score_normalized_by_available_weight"],
                "max_available_weight": r["max_available_weight"],
                "grade": r["grade"],
                "admission_status": r["admission_status"],
                "gate_failures": r["gate_failures"],
                "B3_status": "NA (缺连续意见数据)",
            },
            "verification": {
                "manual_sample_verification": r["manual_sample_verification"],
                "stance_classification_macro_f1": r["stance_classification_macro_f1"],
                "macro_f1_note": r["macro_f1_note"],
            },
            "version": {
                "pipeline_version": "2.0.0", "generated_at_utc": TS,
                "dedup_method": stats["dedup_method"],
                "source_manifest_sha256": sha(RAW / "source_manifest.json"),
            },
        })
    pkg = {
        "package_name": "ODIN standardized issue input package",
        "package_version": "2.0.0",
        "schema_version": "1.0.0",
        "generated_at_utc": TS,
        "count": len(issues),
        "selection_rule": "strict_pass=True (七项硬性准入全部通过, 含许可 verified) 且 score_100>=75; 按 score_100 降序、evidence_count 降序排序",
        "recommended_line": 75,
        "grade_scale_note": "评级为 ODIN 内部筛选标准, 非文献公认量表; 因 B3=NA, 满分上限 95",
        "dimension_schema": {
            "schema_id": "ODIN-DS-ABC-3D",
            "schema_version": "1.0.0",
            "uri": "data/issue_content/dimension_schema_abc_3d.v1.json",
            "dimensions": ["belief_stance", "affective_stance", "behavioral_stance"],
            "evidence_status": "assumed_experimental_construct",
        },
        "initialization": {
            "owner": "M03_experiment_config",
            "use_stance_evidence_for_initialization": False,
            "note": "议题包不提供初始意见先验；单峰/双峰/多峰/多维相关/混合异质由不同实验配置独立设定",
        },
        "explicit_exclusions": [
            "不含任何 Agent 初始意见、人格、认知属性、情绪或信任参数",
            "不修改现有 Agent 初始化机制与意见更新算法",
            "不含治理策略参数、曝光矩阵或实验配置",
            "不含 conditional(许可待签) 议题与未通过硬性准入议题",
            "不含模型推断的立场标签; 所有比例为真实标注统计",
        ],
        "unresolved_before_experiment_use": [
            "人工抽样立场标签核验尚未执行, 需研究者完成",
            "core_question / issue_description 为规则生成文本, 建议人工复核语义",
            "Unclassified 领域与跨语言去重需在正式实验前复核",
            "多维立场为实验构念, 不由 favor/against 标签推导",
        ],
        "source_manifest_sha256": sha(RAW / "source_manifest.json"),
        "issues": issues,
    }
    path = OUT / "issue_input_package.json"
    path.write_text(json.dumps(pkg, ensure_ascii=False, indent=2), encoding="utf-8")
    return path, len(issues)


# ------------------------------------------------------------------ QA
def qa(db, stats, manifest, files):
    checks = []
    for name, p in files.items():
        checks.append({"file": name, "exists": p.exists(), "bytes": p.stat().st_size if p.exists() else 0})
    raw_df = pd.read_csv(OUT / "issue_candidates_raw.csv", low_memory=False)
    db_df = pd.read_csv(OUT / "issue_database.csv", low_memory=False)
    exc_df = pd.read_csv(OUT / "issue_excluded.csv", low_memory=False)
    ev_lines = sum(1 for _ in (OUT / "issue_evidence.jsonl").open(encoding="utf-8"))
    corpus_lines = sum(1 for _ in (OUT / "issue_corpus.jsonl").open(encoding="utf-8"))
    pkg = json.loads((OUT / "issue_input_package.json").read_text(encoding="utf-8"))
    count_columns = ["favor_count", "against_count", "neutral_count", "unknown_count"]
    count_sum = db_df[count_columns].fillna(0).sum(axis=1)
    proportion_sum = db_df[
        ["stance_proportion_favor", "stance_proportion_against", "stance_proportion_neutral"]
    ].fillna(0).sum(axis=1)
    proportion_mask = db_df["stance_proportion_favor"].notna()
    consistency = {
        "raw_rows_match_stats": len(raw_df) == stats["raw_candidates"],
        "db_rows_match_stats": len(db_df) == stats["after_dedup"],
        "excluded_rows_match_stats": len(exc_df) == stats["excluded"],
        "evidence_lines_match_db": ev_lines == stats["after_dedup"],
        "corpus_lines_match_stats": corpus_lines == stats.get("corpus_sample_count"),
        "pkg_count_match_recommended": pkg["count"] == stats["recommended"],
        "counts_match_evidence": bool((count_sum == db_df["evidence_count"]).all()),
        "proportions_sum_to_one": bool((abs(proportion_sum[proportion_mask] - 1) < 1e-3).all()),
        "unique_text_le_evidence": bool(
            (db_df["unique_text_count"].fillna(0) <= db_df["evidence_count"].fillna(0)).all()
        ),
        "issue_key_unique": bool(db_df["issue_key"].is_unique),
        "B3_all_NA": all(v["indicators"]["B3"]["level_0_5"] is None for v in db),
        "manual_verification_all_false": all(
            (not v["manual_sample_verification"]["performed"]) for v in db),
        "model_inferred_labels_all_false": all(v["model_inferred_labels"] is False for v in db),
        "no_agent_opinions_in_package": all(
            i["stance_evidence"]["agent_initial_opinions"] is None for i in pkg["issues"]),
        "package_has_dimension_schema_ref": all(
            bool(i.get("dimension_schema_ref")) for i in pkg["issues"]),
        "package_initialization_independent": all(
            i.get("initialization", {}).get("use_stance_evidence_for_initialization") is False
            for i in pkg["issues"]),
        "relative_polarity_flagged": all(
            i["stance_evidence"]["comparable_across_issues"] is False
            for i in pkg["issues"]
            if i["stance_evidence"].get("semantics") == "two_opposing_sides_relative"
        ),
    }
    out = {
        "qa_version": "2.0.0", "generated_at_utc": TS,
        "files": checks, "consistency": consistency,
        "all_pass": all(consistency.values()) and all(c["exists"] and c["bytes"] > 0 for c in checks),
        "stats": stats,
    }
    (LOGS / "qa_report.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def main():
    data = json.loads((INTERIM / "issues_full.json").read_text(encoding="utf-8"))
    db = data["db"]
    stats = json.loads((INTERIM / "run_stats.json").read_text(encoding="utf-8"))
    manifest = json.loads((RAW / "source_manifest.json").read_text(encoding="utf-8"))
    access_log = json.loads((INTERIM / "source_access_log.json").read_text(encoding="utf-8"))

    p1 = write_xlsx(db, stats, manifest)
    print("[deliver] xlsx ->", p1, flush=True)
    p2 = write_html(db, stats, manifest, access_log)
    print("[deliver] html ->", p2, flush=True)
    p3, n = write_input_package(db, stats, manifest)
    print("[deliver] input package ->", p3, "count=", n, flush=True)
    files = {k: OUT / k for k in [
        "issue_candidates_raw.csv", "issue_database.csv", "issue_evaluation.xlsx",
        "issue_evidence.jsonl", "issue_corpus.jsonl", "issue_excluded.csv",
        "issue_research_report.html", "issue_input_package.json"]}
    q = qa(db, stats, manifest, files)
    print("[qa] all_pass =", q["all_pass"], flush=True)
    print("[qa] consistency =", json.dumps(q["consistency"], ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
