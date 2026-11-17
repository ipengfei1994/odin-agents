#!/usr/bin/env python3
"""
ODIN 议题自动发现流水线 / Step 02: 抽取 -> 标准化 -> 语义去重 -> 立场统计 -> 硬准入 -> ODIN-IEM 评分

核心纪律:
  * 所有立场计数来自落盘数据的真实标注列, 不做模型推断, 不编造比例
  * 标准化文本(core_question / issue_description)为确定性规则生成, 显式标注 generated=True 与 rule_id
  * 六维评分的每一级 r 均由可复算的数据指标按固定阈值映射, 不依赖 LLM 主观判断
  * 缺乏证据的指标一律 NA(不计分), 并在 evidence 中写明缺失信息
  * 人工抽样核验不代填, 显式标记 performed=false
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "issue_discovery"
INTERIM = ROOT / "data" / "intermediate" / "issue_discovery"
OUT = ROOT / "data" / "output" / "issue_discovery" / "v2"
LOGS = ROOT / "data" / "logs" / "issue_discovery"
for d in (INTERIM, OUT, LOGS):
    d.mkdir(parents=True, exist_ok=True)

PIPELINE_VERSION = "2.0.0"
GEN_TS = datetime.now(timezone.utc).isoformat()

# ---------------------------------------------------------------- 数据集元信息
DS = {}


def load_manifest():
    m = json.loads((RAW / "source_manifest.json").read_text(encoding="utf-8"))
    for s in m["sources"]:
        hashes = {}
        for f in s["files"]:
            if f.get("sha256"):
                hashes[f["local"]] = f["sha256"]
        DS[s["dataset_id"]] = {
            "name": s["name"], "homepage": s["homepage"], "paper": s["paper"],
            "license": s["license"], "license_status": s["license_status"],
            "license_note": s["license_note"], "hashes": hashes,
        }
    # ProCon20 由 00 阶段独立下载, 补登记
    p = RAW / "procon_procon20.tsv"
    DS["PROCON20"] = {
        "name": "ProCon20 (Stance Prediction for Contemporary Issues)",
        "homepage": "https://github.com/marjanhs/procon20",
        "paper": "Hosseinia, Dragut & Mukherjee, 2020, Stance Prediction for Contemporary Issues: Data and Experiments (SocialNLP@ACL 2020), ACL Anthology 2020.socialnlp-1.5",
        "license": "MIT (verified: GitHub API license.spdx_id=MIT; LICENSE file downloaded)",
        "license_status": "verified",
        "license_note": "procon_LICENSE 内容为 MIT License, Copyright (c) 2020 Marjan Hosseinia",
        "hashes": {"procon_procon20.tsv": sha(p)} if p.exists() else {},
    }


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


# ---------------------------------------------------------------- 工具
STOP = set("""a an the of to in on for and or is are be should would could will can do does did
this that these those it its as at by with from about into over under we you they i he she
not no if than then there here what which who when where why how all any some more most very
der die das den dem ein eine einer eines und oder ist sind zu von mit auf für im am als auch
le la les un une des de du et ou est sont pour dans sur avec par ne pas ce cette ces il elle""".split())

PREFIXES = [
    "this house believes that ", "this house would ", "this house should ",
    "this house believes ", "thw ", "thr ", "thbt ", "th ", "thb ",
]

TIME_SENSITIVE = re.compile(
    r"\b(19\d{2}|20\d{2}|today|current(ly)?|nowadays|recent(ly)?|this year|"
    r"covid|pandemic|lockdown|brexit|trump|biden|obama|election 20\d{2})\b", re.I)
LEADING_WORDS = re.compile(
    r"\b(obviously|clearly|undoubtedly|of course|everyone knows|it is evident|"
    r"absurd|ridiculous|evil|corrupt|disastrous|undeniably|unquestionably|"
    r"without question|any fool|only an idiot)\b", re.I)
DISCRIMINATION = re.compile(
    r"\b(racial slur|inferior race|subhuman|genetically inferior|"
    r"should be exterminated|should be deported en masse)\b", re.I)
MULTI_OBJ = re.compile(r"(\?.*\?)|(\bvs\.?\b)|(\bversus\b)|;|\s&\s|\b(and also|as well as)\b", re.I)

DOMAIN_RULES = [
    ("Technology & AI", r"\b(ai|artificial intelligence|algorithm|software|internet|tech|robot|automation|data|privacy|encryption|social media|platform|cyber|computer|machine learning|generative|chatgpt|digital)\b"),
    ("Education", r"\b(school|education|student|teacher|university|college|homework|curriculum|classroom|learning|tuition|academic|k-12|grade)\b"),
    ("Economy & Employment", r"\b(economy|economic|job|employment|wage|minimum wage|labor|labour|union|tax|trade|market|business|corporation|corporate|income|poverty|welfare|inflation|salary)\b"),
    ("Environment & Climate", r"\b(climate|environment|carbon|emission|green|energy|nuclear|pollution|recycl|sustainab|fossil|renewable|global warming|ecolog|nature|wildlife)\b"),
    ("Healthcare & Public Health", r"\b(health|medical|medicine|vaccin|hospital|doctor|disease|drug|abortion|suicide|mental health|obesity|smoking|cancer|pandemic|covid|care|patient|contracept)\b"),
    ("Social Policy", r"\b(welfare|housing|immigration|marriage|family|child|adoption|pension|social security|homeless|crime|prison|police|gun|death penalty|drug policy|affirmative action)\b"),
    ("Ethics & Human Rights", r"\b(ethic|moral|human right|freedom|liberty|equality|discriminat|racism|sexism|torture|euthanasia|rights|dignity|justice|censorship)\b"),
    ("Science & Innovation", r"\b(science|scientific|research|space|genetic|gmo|stem cell|experiment|physics|biology|vaccine trial|innovation|technolog)\b"),
    ("Media & Information", r"\b(media|news|journalis|press|fake news|advertis|broadcast|censorship|information|speech|internet|comment section|newspaper)\b"),
    ("Governance & Public Affairs", r"\b(government|governance|elect|democra|parliament|congress|president|policy|law|legal|court|constitution|referendum|vote|voting|party|public|state|regulation)\b"),
    ("Culture & Society", r"\b(culture|cultural|religion|religious|church|god|atheis|marriage|art|music|sport|film|gender|femin|tradition|society|community|language|food|vegan|vegetarian)\b"),
]


def norm_text(s: str) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    s = re.sub(r"\s+([?.!,;:])", r"\1", s)
    return s


def dedup_key(s: str) -> str:
    s = re.sub(r"[^\w\s]", " ", str(s or "").lower(), flags=re.UNICODE)
    toks = [t for t in s.split() if t and t not in STOP and not t.isdigit()]
    return " ".join(toks)


def text_hash(s: str) -> str:
    return hashlib.sha256(str(s).encode("utf-8", "replace")).hexdigest()[:16]


def classify_form(raw: str) -> str:
    s = str(raw or "").strip()
    if s.endswith("?"):
        return "question"
    low = s.lower()
    if re.match(r"^(we should|we must|should|this house|thw|thr|thbt|ban|abolish|allow|prohibit|require|legalize|legalise)", low):
        return "proposition"
    if re.search(r"\b(should|must|ought|is|are|has|have|will|would)\b", low) and len(s.split()) >= 5:
        return "proposition"
    return "noun_phrase"


def clean_title(raw: str) -> str:
    s = norm_text(raw)
    low = s.lower()
    for p in PREFIXES:
        if low.startswith(p):
            s = s[len(p):].strip()
            break
    s = s.rstrip(" .;:")
    return norm_text(s)


def make_core_question(raw: str, clean: str, form: str, lang: str):
    """返回 (core_question, rule_id). 均为确定性模板, 非原始数据."""
    if lang == "en":
        if form == "question":
            return norm_text(raw), "R-Q1-keep-native-question"
        if form == "proposition":
            return f"Should the following proposition be accepted: \"{clean}\"?", "R-Q2-proposition-to-polar-question"
        return f"What position (favor / against / neutral) is taken toward: \"{clean}\"?", "R-Q3-nounphrase-to-polar-question"
    # 德/法: 保留原文, 仅标注需要翻译核验
    return norm_text(raw), "R-Q4-non-english-keep-original"


def domain_of(text: str):
    t = str(text or "").lower()
    hits = []
    for name, pat in DOMAIN_RULES:
        n = len(re.findall(pat, t))
        if n:
            hits.append((n, name))
    if not hits:
        return "Unclassified (no keyword hit)", "keyword-rule-v1-no-match", 0
    hits.sort(reverse=True)
    return hits[0][1], "keyword-rule-v1", hits[0][0]


def entropy_of(counts: dict, classes=("favor", "against", "neutral")) -> float | None:
    vals = [counts.get(c, 0) for c in classes]
    tot = sum(vals)
    if tot <= 0:
        return None
    return float(-sum((v / tot) * math.log(v / tot) for v in vals if v > 0))


def shape_of(counts: dict) -> str:
    """离散三分类标签无法判定连续意见分布形态 -> 一律返回不可判定."""
    return "NOT_IDENTIFIABLE_from_discrete_labels"


# ---------------------------------------------------------------- 抽取器
def _evidence(series, stances=None):
    """返回 (唯一文本 hash, 唯一文本, [(文本, 真实立场标签)]).

    v2 起按 ``(text_sha256, stance)`` 去重：同一段文本若在源数据中同时被标为
    favor 与 against（或重复出现在不同 key point 下），会保留为两条标注对，
    从而保证 ``evidence_count == favor+against+neutral+unknown``。
    ``hs`` / ``ts`` 仍保持“唯一文本”口径，供语料抽样与 average length 使用。
    """
    seen_pairs: set[tuple[str, object]] = set()
    seen_texts: set[str] = set()
    hs, ts, pairs = [], [], []
    st_iter = list(stances) if stances is not None else [None] * len(series)
    for x, st in zip(series, st_iter):
        t = norm_text(x)
        if not t or t.lower() == "nan":
            continue
        h = text_hash(t)
        key = (h, st)
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        if h not in seen_texts:
            seen_texts.add(h)
            hs.append(h)
            ts.append(t)
        pairs.append((t, st))
    return hs, ts, pairs


def extract_vast():
    frames = []
    for fn in ("vast_train.csv", "vast_dev.csv", "vast_test.csv"):
        d = pd.read_csv(RAW / fn, low_memory=False, dtype={"label": str, "type_idx": str})
        d["srcfile"] = fn
        d["srcrow"] = np.arange(len(d))
        frames.append(d)
    v = pd.concat(frames, ignore_index=True)
    v = v[v["type_idx"].astype(str) != "4"].copy()   # 排除合成中性对
    v["__stance"] = v["label"].map({"0": "against", "1": "favor", "2": "neutral"})
    v = v[v["__stance"].notna()]
    out = []
    for topic, g in v.groupby("new_topic", sort=False):
        hs, ts, pairs = _evidence(g["post"], g["__stance"])
        cnt = Counter(g["__stance"])
        out.append(dict(
            original_topic=str(topic), original_target=str(topic), raw_text=str(topic),
            source_dataset="VAST", stance_labels=sorted(set(g["__stance"])),
            stance_counts=cnt, evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=[f"{r.srcfile}::{r.srcrow}" for r in g.itertuples()][:400],
            lang="en", annotation_type="human_crowdsourced",
            annotation_note="VAST 众包标注(label 0=con/1=pro/2=neutral); 已排除 type_idx=4 合成中性对",
            stance_semantics="favor_against_neutral", has_argument_text=True,
            agreement_reported=True,
            agreement_source="LOGIC (PMC11623219) 描述 VAST 由 3 名 MTurk 工作者标注、多数投票与 MACE 分析",
            extraction_rule="VAST: groupby new_topic, exclude type_idx=4, map label 0/1/2",
        ))
    return out


def extract_procon():
    p = pd.read_csv(RAW / "procon_procon20.tsv", sep="\t", dtype=str)
    p["__stance"] = p["label"].str.strip().map({"01": "favor", "10": "against"})
    p = p[p["__stance"].notna()]
    p["srcrow"] = np.arange(len(p))
    out = []
    for q, g in p.groupby("question", sort=False):
        hs, ts, pairs = _evidence(g["opinion"], g["__stance"])
        cnt = Counter(g["__stance"])
        out.append(dict(
            original_topic=str(q), original_target=str(q), raw_text=str(q),
            source_dataset="PROCON20", stance_labels=sorted(set(g["__stance"])),
            stance_counts=cnt, evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=[f"procon_procon20.tsv::{i}" for i in g["srcrow"]][:400],
            lang="en", annotation_type="editorial_procon",
            annotation_note="ProCon20 由 procon.org 非党派格式整理, 每条 (question, argument) 标 pro(01)/con(10)",
            stance_semantics="favor_against", has_argument_text=True,
            agreement_reported=False, agreement_source="",
            extraction_rule="ProCon20: groupby question, map label 01/10",
        ))
    return out


def extract_ibm_claim():
    frames = []
    for fn in ("ibm_claim_train.csv", "ibm_claim_test.csv"):
        d = pd.read_csv(RAW / fn, low_memory=False)
        d["srcfile"] = fn
        d["srcrow"] = np.arange(len(d))
        frames.append(d)
    a = pd.concat(frames, ignore_index=True)
    a["__stance"] = a["claims.stance"].astype(str).str.upper().map({"PRO": "favor", "CON": "against"})
    a = a[a["__stance"].notna()]
    a["__text"] = a["claims.claimCorrectedText"].fillna(a["claims.claimOriginalText"])
    out = []
    for t, g in a.groupby("topicText", sort=False):
        hs, ts, pairs = _evidence(g["__text"], g["__stance"])
        out.append(dict(
            original_topic=str(t), original_target=str(g["topicTarget"].iloc[0]), raw_text=str(t),
            source_dataset="IBM_CLAIM_STANCE", stance_labels=sorted(set(g["__stance"])),
            stance_counts=Counter(g["__stance"]), evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=[f"{r.srcfile}::{r.srcrow}" for r in g.itertuples()][:400],
            lang="en", annotation_type="dataset_native",
            annotation_note="IBM Claim Stance: claim 相对 topic 的 PRO/CON 标注",
            stance_semantics="favor_against", has_argument_text=True,
            agreement_reported=False, agreement_source="",
            extraction_rule="IBM Claim Stance: groupby topicText, map claims.stance PRO/CON",
        ))
    return out


def extract_semeval():
    frames = []
    for fn in ("semeval_train.csv", "semeval_val.csv", "semeval_test.csv"):
        d = pd.read_csv(RAW / fn)
        d["srcfile"] = fn
        d["srcrow"] = np.arange(len(d))
        frames.append(d)
    s = pd.concat(frames, ignore_index=True)
    s["__stance"] = s["Stance"].astype(str).str.upper().map(
        {"FAVOR": "favor", "AGAINST": "against", "NONE": "neutral", "NEUTRAL": "neutral"})
    out = []
    for t, g in s.groupby("Target", sort=False):
        hs, ts, pairs = _evidence(g["Tweet"], g["__stance"])
        out.append(dict(
            original_topic=str(t), original_target=str(t), raw_text=str(t),
            source_dataset="SEMEVAL2016T6", stance_labels=sorted(set(g["__stance"].dropna())),
            stance_counts=Counter(g["__stance"].dropna()), evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=[f"{r.srcfile}::{r.srcrow}" for r in g.itertuples()][:400],
            lang="en", annotation_type="human_crowdsourced",
            annotation_note="SemEval-2016 Task 6 官方标注 FAVOR/AGAINST/NONE; 本再发布版本仅含 4 个 target",
            stance_semantics="favor_against_neutral", has_argument_text=True,
            agreement_reported=False, agreement_source="",
            extraction_rule="SemEval2016T6: groupby Target, map Stance",
        ))
    return out


def load_xstance_question_map():
    """读取 01b 生成的德/法问题映射；缺失时返回空映射，不伪造跨语言对齐。"""
    candidates = [
        INTERIM / "xstance_question_map.json",
        ROOT / "data" / "issue_content" / "mappings" / "xstance_question_map.json",
    ]
    path = next((candidate for candidate in candidates if candidate.exists()), None)
    if path is None:
        return {}, {}, {"status": "missing_map"}
    payload = json.loads(path.read_text(encoding="utf-8"))
    de_to_fr: dict[str, str] = {}
    fr_to_de: dict[str, str] = {}
    for pair in payload.get("pairs", []):
        de = norm_text(pair["de"])
        fr = norm_text(pair["fr"])
        de_to_fr[de] = fr
        fr_to_de[fr] = de
    return de_to_fr, fr_to_de, {
        "status": "loaded",
        "generated_by": payload.get("generated_by"),
        "method": payload.get("method"),
        "pair_count": len(de_to_fr),
        "model_generated": payload.get("model_generated", True),
    }


def extract_xstance():
    """按问题文本归并德/法版本。

    x-stance 的 ``id`` 是评论 ID，不能用于问题归并。v2 先用 01b 的翻译映射
    把同一投票议题的德/法问题对齐；没有映射的问题保持单语言议题，并在
    ``cross_language_status`` 中显式标注，不强行合并。
    """
    spec = [("xstance_train_de.csv", "de"), ("xstance_valid_de.csv", "de"),
            ("xstance_test_de.csv", "de"), ("xstance_train_fr.csv", "fr")]
    frames = []
    for fn, lang in spec:
        p = RAW / fn
        if not p.exists():
            continue
        d = pd.read_csv(p)
        d["srcfile"] = fn
        d["__lang"] = lang
        d["srcrow"] = np.arange(len(d))
        frames.append(d)
    x = pd.concat(frames, ignore_index=True)
    x["__stance"] = x["label"].astype(str).str.upper().map({"FAVOR": "favor", "AGAINST": "against"})
    de_to_fr, fr_to_de, map_info = load_xstance_question_map()

    def corpus_samples(g, limit_per_stance: int = 10):
        seen: set[tuple[str, str]] = set()
        counts: Counter = Counter()
        rows = []
        for text, stance, srcfile, srcrow, lang in zip(
            g["comment"], g["__stance"], g["srcfile"], g["srcrow"], g["__lang"]
        ):
            if stance not in ("favor", "against"):
                continue
            normalized = norm_text(text)
            if not normalized or normalized.lower() == "nan":
                continue
            key = (text_hash(normalized), stance)
            if key in seen or counts[stance] >= limit_per_stance:
                continue
            seen.add(key)
            counts[stance] += 1
            rows.append({
                "stance": stance,
                "text": normalized,
                "text_sha256": key[0],
                "source_row": f"{srcfile}::{srcrow}",
                "language": lang,
            })
        return rows

    grouped: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for (question, lang), g in x.groupby(["question", "__lang"], sort=False):
        q = norm_text(question)
        if lang == "de" and q in de_to_fr:
            key = f"PAIR::{q}"
        elif lang == "fr" and q in fr_to_de:
            key = f"PAIR::{fr_to_de[q]}"
        else:
            key = f"{lang}::{q}"
        grouped[key][lang].append(g)

    out = []
    for key, by_language in grouped.items():
        variants: dict[str, dict] = {}
        frames_for_primary: dict[str, object] = {}
        for lang, chunks in by_language.items():
            frame = pd.concat(chunks, ignore_index=True)
            frames_for_primary[lang] = frame
            hs, ts, pairs = _evidence(frame["comment"], frame["__stance"])
            counts = Counter(
                "unknown" if st not in ("favor", "against", "neutral") else st
                for _, st in pairs
            )
            variants[lang] = {
                "question": norm_text(frame["question"].iloc[0]),
                "evidence_count": len(pairs),
                "unique_text_count": len(hs),
                "stance_counts": {k: counts.get(k, 0) for k in ("favor", "against", "neutral", "unknown")},
                "source_rows": [f"{r.srcfile}::{r.srcrow}" for r in frame.itertuples()][:50],
                "samples": corpus_samples(frame),
            }
        if not variants:
            continue
        primary = "de" if "de" in variants else max(
            variants, key=lambda lang: variants[lang]["evidence_count"]
        )
        rep = variants[primary]
        q = rep["question"]
        primary_frame = frames_for_primary[primary]
        hs, ts, pairs = _evidence(primary_frame["comment"], primary_frame["__stance"])
        status = (
            "matched_de_fr" if len(variants) > 1
            else ("unmatched_no_map" if map_info.get("status") == "missing_map" else "single_language")
        )
        out.append(dict(
            original_topic=str(q), original_target=str(q), raw_text=str(q),
            source_dataset="XSTANCE",
            stance_labels=sorted({s for s in primary_frame["__stance"].dropna()}),
            stance_counts=Counter(primary_frame["__stance"].dropna()),
            evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=rep["source_rows"],
            lang=primary,
            language_variants=variants,
            available_languages=sorted(variants),
            cross_language_status=status,
            cross_language_map=map_info,
            source_topic_id="XSTANCE::" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12],
            annotation_type="dataset_native",
            annotation_note=(
                "x-stance 瑞士投票议题的 FAVOR/AGAINST 标注；"
                f"跨语言状态 {status}，主语言 {primary}，可用语言 {sorted(variants)}"
            ),
            stance_semantics="favor_against", has_argument_text=True,
            agreement_reported=False, agreement_source="",
            extraction_rule="x-stance: groupby question, optional de/fr translation map, map label FAVOR/AGAINST",
        ))
    return out


def extract_createdebate():
    c = pd.read_parquet(RAW / "createdebate_train.parquet")
    out = []
    for title, g in c.groupby("debateTitle", sort=False):
        sides = Counter(str(x) for x in g["argumentSide"].dropna() if str(x).strip())
        top2 = [s for s, _ in sides.most_common(2)]
        mapping = {}
        if len(top2) == 2:
            mapping = {top2[0]: "favor", top2[1]: "against"}
        st = [mapping.get(str(x), "unknown") for x in g["argumentSide"]]
        hs, ts, pairs = _evidence(g["argumentBody"], st)
        out.append(dict(
            original_topic=str(title), original_target=str(g["debateUrl"].iloc[0]), raw_text=str(title),
            source_dataset="CREATEDEBATE", stance_labels=["favor", "against"] if mapping else [],
            stance_counts=Counter(st), evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=[f"createdebate_train.parquet::{i}" for i in g.index][:400],
            lang="en", annotation_type="platform_side",
            annotation_note="CreateDebate 为两个对立 side 的辩论; favor/against 是相对于 side#1 的极性, 非议题本身的支持/反对",
            stance_semantics="two_opposing_sides_relative", has_argument_text=True,
            agreement_reported=False, agreement_source="",
            extraction_rule="CreateDebate: groupby debateTitle, top-2 argumentSide -> relative polarity",
            side_names=top2,
        ))
    return out


def extract_argkp():
    frames = []
    for fn in ("argkp_combined.csv", "argkp_stance_balanced.csv"):
        d = pd.read_csv(RAW / fn)
        d["srcfile"] = fn
        d["srcrow"] = np.arange(len(d))
        frames.append(d)
    a = pd.concat(frames, ignore_index=True).drop_duplicates(["topic", "argument", "key_point", "stance"])
    a["__stance"] = a["stance"].astype(str).str.strip().map({"1": "favor", "-1": "against", "1.0": "favor", "-1.0": "against"})
    out = []
    for t, g in a.groupby("topic", sort=False):
        hs, ts, pairs = _evidence(g["argument"], g["__stance"])
        out.append(dict(
            original_topic=str(t), original_target=str(t), raw_text=str(t),
            source_dataset="IBM_ARGKP", stance_labels=sorted(set(g["__stance"].dropna())),
            stance_counts=Counter(g["__stance"].dropna()), evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=[f"{r.srcfile}::{r.srcrow}" for r in g.itertuples()][:400],
            lang="en", annotation_type="dataset_native",
            annotation_note="IBM ArgKP: argument 相对 topic 的 stance=1(支持)/-1(反对), 附 key_point",
            stance_semantics="favor_against", has_argument_text=True,
            agreement_reported=False, agreement_source="",
            extraction_rule="IBM ArgKP: groupby topic after dedup, map stance 1/-1",
        ))
    return out


CLAIM_RE = re.compile(
    r"Now complete the following example\s*-\s*Input:\s*claim:\s*(.*?)\s*\n\s*perspective:\s*(.*?)\s*\nOutput:",
    re.S)


def extract_perspectrum():
    frames = []
    for fn in ("perspectrum_train.parquet", "perspectrum_valid.parquet"):
        d = pd.read_parquet(RAW / fn)
        d["srcfile"] = fn
        d["srcrow"] = np.arange(len(d))
        frames.append(d)
    p = pd.concat(frames, ignore_index=True)
    rows = []
    for r in p.itertuples():
        m = CLAIM_RE.search(str(r.input))
        if not m:
            continue
        claim, perspective = norm_text(m.group(1)), norm_text(m.group(2))
        o = str(r.output).lower()
        stance = "favor" if "support" in o else ("against" if ("undermine" in o or "weaken" in o) else "unknown")
        rows.append((claim, perspective, stance, f"{r.srcfile}::{r.srcrow}"))
    tmp = defaultdict(lambda: {"texts": [], "st": [], "rows": []})
    for claim, persp, st, row in rows:
        tmp[claim]["texts"].append(persp)
        tmp[claim]["st"].append(st)
        tmp[claim]["rows"].append(row)
    out = []
    for claim, d in tmp.items():
        hs, ts, pairs = _evidence(d["texts"], d["st"])
        out.append(dict(
            original_topic=claim, original_target=claim, raw_text=claim,
            source_dataset="PERSPECTRUM", stance_labels=sorted(set(d["st"])),
            stance_counts=Counter(d["st"]), evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=d["rows"][:400], lang="en", annotation_type="dataset_native",
            annotation_note="Perspectrum: perspective 相对 claim 的 SUPPORT/UNDERMINE 标注 (由 instruction 文本正则还原)",
            stance_semantics="favor_against", has_argument_text=True,
            agreement_reported=False, agreement_source="",
            extraction_rule="Perspectrum: regex claim/perspective from instruction input, map output support/undermine",
        ))
    return out


def extract_utds():
    u = pd.read_csv(RAW / "utds_train.csv")
    out = []
    for m, g in u.groupby("motion", sort=False):
        hs, ts, pairs = _evidence(g["motion"])
        out.append(dict(
            original_topic=str(m), original_target=str(m), raw_text=str(m),
            source_dataset="UTDS_MOTIONS", stance_labels=[],
            stance_counts=Counter({"unknown": len(ts)}), evidence_hashes=hs, evidence_texts=ts, evidence_pairs=pairs,
            source_rows=[f"utds_train.csv::{i}" for i in g.index][:50],
            lang="en", annotation_type="unlabeled",
            annotation_note="英文辩论动议列表, 无立场标注; 且数据集无许可标签",
            stance_semantics="unlabeled", has_argument_text=False,
            agreement_reported=False, agreement_source="",
            extraction_rule="UTDs: groupby motion (no stance labels)",
        ))
    return out


# ---------------------------------------------------------------- 标准化 + 准入
def build_raw(cands):
    rows = []
    for i, c in enumerate(cands, 1):
        dsid = c["source_dataset"]
        meta = DS.get(dsid, {})
        raw = c["raw_text"]
        clean = clean_title(raw)
        form = classify_form(raw)
        cq, rule = make_core_question(raw, clean, form, c["lang"])
        dom, dom_method, dom_hits = domain_of(raw)
        pairs = list(c.get("evidence_pairs", []))

        def _stance(value: object) -> str:
            return value if value in ("favor", "against", "neutral") else "unknown"

        # 计数口径 = 去重后的 (text, stance) 标注对；与 evidence_count 同粒度。
        counts = Counter(_stance(st) for _, st in pairs)
        counts = {k: int(counts.get(k, 0)) for k in ("favor", "against", "neutral", "unknown")}
        fav, ag, neu, unk = (counts[k] for k in ("favor", "against", "neutral", "unknown"))
        ev = len(pairs)
        unique_texts = len(c["evidence_hashes"])
        H = entropy_of(counts)

        variants = c.get("language_variants")
        if not variants:
            variants = {
                c["lang"]: {
                    "question": c["original_topic"],
                    "evidence_count": ev,
                    "unique_text_count": unique_texts,
                    "stance_counts": counts,
                    "source_rows": c["source_rows"][:5],
                }
            }

        corpus = c.get("corpus_samples")
        if corpus is None:
            corpus = []
            per_stance: Counter = Counter()
            for text, stance in pairs:
                selected = _stance(stance)
                if selected not in ("favor", "against") or per_stance[selected] >= 10:
                    continue
                per_stance[selected] += 1
                corpus.append({
                    "stance": selected,
                    "text": text,
                    "text_sha256": text_hash(text),
                    "source_row": None,
                    "language": c["lang"],
                })

        rows.append(dict(
            issue_id=f"ODIN-RAW-{i:06d}",
            source_topic_id=c.get("source_topic_id"),
            original_topic=c["original_topic"], original_target=c["original_target"],
            standardized_title=clean, core_question=cq,
            issue_description=(f"来源: {meta.get('name', dsid)} 的真实标注语料. "
                               f"原始议题表述: \"{raw[:300]}\". 该数据集内共 {ev} 条去重后的 "
                               f"(文本, 立场) 标注对（{unique_texts} 条唯一文本）, "
                               f"标注分布 favor={fav}, against={ag}, neutral={neu}, unknown={unk}. "
                               f"本描述由规则生成(generated=True), 不是原始语料中的背景陈述."),
            domain=dom, domain_method=dom_method, domain_keyword_hits=dom_hits,
            source_dataset=dsid, source_url=meta.get("homepage", ""),
            source_paper=meta.get("paper", ""),
            stance_labels="|".join(c["stance_labels"]),
            evidence_count=ev,
            unique_text_count=unique_texts,
            favor_count=fav, against_count=ag, neutral_count=neu, unknown_count=unk,
            total_valid_samples=fav + ag + neu,
            stance_proportion_favor=round(fav / (fav + ag + neu), 4) if (fav + ag + neu) else None,
            stance_proportion_against=round(ag / (fav + ag + neu), 4) if (fav + ag + neu) else None,
            stance_proportion_neutral=round(neu / (fav + ag + neu), 4) if (fav + ag + neu) else None,
            stance_entropy=round(H, 6) if H is not None else None,
            stance_distribution_shape=shape_of(counts),
            language=c["lang"],
            available_languages=sorted(variants),
            language_variants=variants,
            cross_language_status=c.get("cross_language_status"),
            cross_language_map=c.get("cross_language_map"),
            license=meta.get("license", ""),
            license_status=meta.get("license_status", "unverified"),
            core_question_generated=True, core_question_rule_id=rule,
            issue_form=form, extraction_rule=c["extraction_rule"],
            annotation_type=c["annotation_type"], annotation_note=c["annotation_note"],
            agreement_reported=c["agreement_reported"], agreement_source=c["agreement_source"],
            stance_semantics=c["stance_semantics"], has_argument_text=c["has_argument_text"],
            source_rows=c["source_rows"], source_file_hashes=meta.get("hashes", {}),
            evidence_hashes=c["evidence_hashes"], evidence_texts=c["evidence_texts"],
            stance_pairs=pairs,
            corpus_samples=corpus,
        ))
    return rows


def semantic_clusters(rows, threshold=0.90, block=400):
    """字符 n-gram TF-IDF 余弦相似 + 并查集合并; 返回 cluster_id 列表."""
    keys = [dedup_key(r["standardized_title"]) or r["standardized_title"].lower() for r in rows]
    # 阶段 1: 规范化后完全相同
    parent = list(range(len(rows)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    exact = defaultdict(list)
    for i, k in enumerate(keys):
        exact[k].append(i)
    for idxs in exact.values():
        for j in idxs[1:]:
            union(idxs[0], j)

    # 阶段 2: 字符 3-5 gram 语义近似(仅同语言内, 避免跨语言误合并)
    try:
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2,
                              max_features=60000, sublinear_tf=True, lowercase=True)
        X = vec.fit_transform(keys)
        by_lang = defaultdict(list)
        for i, r in enumerate(rows):
            by_lang[r["language"]].append(i)
        for lang, idxs in by_lang.items():
            if len(idxs) < 2:
                continue
            for s in range(0, len(idxs), block):
                part = idxs[s:s + block]
                sim = cosine_similarity(X[part], X[idxs])
                for pi, i in enumerate(part):
                    for pj, j in enumerate(idxs):
                        if j <= i or sim[pi, pj] < threshold:
                            continue
                        union(i, j)
    except Exception as e:
        return [find(i) for i in range(len(rows))], f"semantic_stage_failed: {type(e).__name__}: {e}"
    return [find(i) for i in range(len(rows))], "char_wb_3-5gram_tfidf_cosine>=0.90_same_language"


def hard_gates(r, merged_sources):
    g = {}
    # G1 明确核心争议问题
    wc = len(str(r["standardized_title"]).split())
    g["G1_core_question_clear"] = bool(r["core_question"]) and wc >= 2 and r["issue_form"] != "unknown"
    # G2 支持/反对可区分(真实标注)
    g["G2_stance_distinguishable"] = r["favor_count"] >= 2 and r["against_count"] >= 2
    # G3 原始数据可追溯
    g["G3_traceable"] = bool(r["source_url"]) and bool(r["source_rows"]) and bool(r["source_file_hashes"])
    # G4 单一判断对象
    g["G4_single_object"] = not bool(MULTI_OBJ.search(str(r["original_topic"])))
    # G5 无立场诱导
    lead = LEADING_WORDS.findall(str(r["original_topic"]))
    g["G5_no_leading_wording"] = len(lead) == 0
    # G6 许可
    g["G6_license_verified"] = r["license_status"] == "verified"
    g["G6_license_conditional"] = r["license_status"] == "upstream_only"
    # G7 证据充分
    g["G7_sufficient_evidence"] = r["evidence_count"] >= 8 and r["total_valid_samples"] >= 8
    # 许可证单独分派: verified -> 通过; upstream_only -> conditional; 其余 -> fail
    fails = [k for k, v in g.items()
             if v is False and k not in ("G6_license_conditional", "G6_license_verified")]
    cond = (not g["G6_license_verified"]) and g["G6_license_conditional"]
    if fails or (not g["G6_license_verified"] and not cond):
        status = "fail"
        if not g["G6_license_verified"] and not cond:
            fails.append("G6_license_verified")
    elif cond:
        status = "conditional"
    else:
        status = "pass"
    return g, status, fails, lead


# ---------------------------------------------------------------- ODIN-IEM
WEIGHTS = {"A1": 10, "A2": 10, "B1": 10, "B2": 10, "B3": 5,
           "C1": 10, "C2": 10, "D1": 8, "D2": 7, "E1": 8, "E2": 7, "F1": 5}
IND_NAMES = {
    "A1": "议题明确性", "A2": "立场可操作性", "B1": "立场多样性", "B2": "分歧可识别性",
    "B3": "意见空间连续性", "C1": "数据充分性", "C2": "数据标注可靠性",
    "D1": "交互与论证空间", "D2": "语义与时间稳定性", "E1": "干扰因素可控性",
    "E2": "实验可重复性", "F1": "语义中立与伦理适用性",
}


def clamp(x):
    return int(max(0, min(5, round(x))))


def evaluate(r, gate, lead_hits):
    """返回 (indicators dict, score_100, normalized_score, grade, max_available_weight)."""
    ev = r["evidence_count"]
    fav, ag, neu = r["favor_count"], r["against_count"], r["neutral_count"]
    tot = fav + ag + neu
    H = r["stance_entropy"]
    Hn = (H / math.log(3)) if H is not None else None
    balance = (2 * min(fav, ag) / (fav + ag)) if (fav + ag) > 0 else 0.0
    wc = len(str(r["standardized_title"]).split())
    timesens = bool(TIME_SENSITIVE.search(str(r["original_topic"])))
    discrim = bool(DISCRIMINATION.search(str(r["original_topic"])))
    multi = bool(MULTI_OBJ.search(str(r["original_topic"])))
    texts = r.get("evidence_texts", [])
    avg_len = float(np.mean([len(t) for t in texts])) if texts else 0.0
    dup_ratio = 0.0  # 抽取阶段已按完整文本 SHA-256 去重; 原始重复计数未单独保留

    I = {}

    def put(code, level, reason, evidence, source, conf, missing=""):
        I[code] = {
            "indicator": f"{code} {IND_NAMES[code]}", "weight": WEIGHTS[code],
            "level_0_5": level,
            "weighted_points": round(WEIGHTS[code] * level / 5, 3) if level is not None else 0.0,
            "reason": reason, "data_evidence": evidence, "evidence_source": source,
            "confidence": conf, "missing_info": missing,
        }

    # A1
    base = {"question": 4, "proposition": 5, "noun_phrase": 2}.get(r["issue_form"], 2)
    lvl = base + (1 if wc >= 6 else (-1 if wc <= 2 else 0)) - (2 if multi else 0)
    put("A1", clamp(lvl),
        f"议题形式为 {r['issue_form']}(基础 {base}); 标题词数 {wc}; 多对象风险={multi}; 按固定阈值映射",
        f"standardized_title='{r['standardized_title'][:120]}'; issue_form={r['issue_form']}; word_count={wc}",
        f"{r['source_dataset']} 原始议题字段; rule=classify_form/A1 阈值表", "high",
        "无外部语义判断; 议题形式由规则判定")

    # A2
    lvl = (3 if gate["G2_stance_distinguishable"] else 1) + (1 if neu > 0 else 0)
    lvl += 1 if r["stance_semantics"] in ("favor_against", "favor_against_neutral") else -1
    put("A2", clamp(lvl),
        f"真实标注 favor={fav}, against={ag}, neutral={neu}; 立场语义={r['stance_semantics']}",
        f"favor_count={fav}, against_count={ag}, neutral_count={neu}, G2={gate['G2_stance_distinguishable']}",
        f"{r['source_dataset']} 立场标注列(真实标签, 非模型推断)", "high",
        "无人工判定'立场空间是否自然'的证据, 故仅按可标注性评分")

    # B1
    k_obs = sum(1 for x in (fav, ag, neu) if x > 0)
    lvl = (round(4 * Hn) if Hn is not None else 0) + (1 if k_obs >= 3 else 0)
    put("B1", clamp(lvl),
        f"立场分布熵 H={H}, 归一化 H/ln3={Hn if Hn is None else round(Hn,4)}; 观测类别数={k_obs}. "
        f"注意: 熵不等于极化程度",
        f"counts=(favor={fav}, against={ag}, neutral={neu}); H=-Σ p ln p (三类, 排除 unknown)",
        f"{r['source_dataset']} 真实标注; 计算口径见报告 §立场统计", "high",
        "仅三分类离散标签, 不含连续意见值")

    # B2
    lvl = round(5 * balance) - (1 if ev < 20 else 0)
    put("B2", clamp(lvl),
        f"少数立场平衡度 balance=2*min(favor,against)/(favor+against)={round(balance,4)}; 证据数 {ev} (<20 扣 1 级)",
        f"favor={fav}, against={ag}, balance={round(balance,4)}, evidence_count={ev}",
        f"{r['source_dataset']} 真实标注", "high",
        "无连续意见分布, 分歧强度仅以离散平衡度近似")

    # B3 -> NA
    put("B3", None,
        "本流水线仅有离散 Favor/Against/Neutral 标签, 没有连续意见值或意见分布测量, "
        "无法判定单峰/双峰/多峰/均匀/偏态; 按规则标记 NA 且不计分",
        "stance_distribution_shape=NOT_IDENTIFIABLE_from_discrete_labels",
        "方法限制说明; 非数据缺失可补", "NA",
        "缺少连续意见空间测量(需作者对意见值分布采样或问卷量表); 不得据离散标签臆断分布形态")

    # C1
    c1 = 5 if ev >= 100 else 4 if ev >= 50 else 3 if ev >= 20 else 2 if ev >= 10 else 1 if ev >= 5 else 0
    put("C1", c1, f"去重后有效证据文本数={ev}; 按 [>=100:5, >=50:4, >=20:3, >=10:2, >=5:1, <5:0] 映射",
        f"evidence_count={ev} (按完整文本 SHA-256 去重)", f"{r['source_dataset']} 落盘数据 + source_manifest.json", "high",
        "重复文本已排除; 无关文本无法逐条人工判定")

    # C2
    c2 = {"human_crowdsourced": 4, "editorial_procon": 4, "dataset_native": 4,
          "platform_side": 2, "unlabeled": 0}.get(r["annotation_type"], 2)
    c2 += 1 if r["agreement_reported"] else 0
    if ev < 5:
        c2 -= 1
    put("C2", clamp(c2),
        f"标注类型={r['annotation_type']}(基础 {c2 if not r['agreement_reported'] else c2-1}); "
        f"文献是否报告标注一致性/多标注者={r['agreement_reported']}",
        f"annotation_note={r['annotation_note']}; agreement_source={r['agreement_source'] or '未取得'}; "
        f"证据文本已在抽取阶段按 SHA-256 去重",
        f"{r['source_dataset']} README / 已下载文献; source_access_log.json", "medium",
        "绝大多数数据集未在可下载文件中提供标注者一致度(Kappa/alpha); 原始重复文本计数未单独留存; 不按高分处理")

    # D1
    d1 = 4 if avg_len >= 200 else 3 if avg_len >= 100 else 2 if avg_len >= 50 else 1 if avg_len > 0 else 0
    d1 += 1 if r["source_dataset"] in ("IBM_ARGKP", "IBM_CLAIM_STANCE") else 0
    put("D1", clamp(d1),
        f"证据文本平均长度={round(avg_len,1)} 字符; 是否含结构化论点/keypoint="
        f"{r['source_dataset'] in ('IBM_ARGKP','IBM_CLAIM_STANCE')}",
        f"mean_evidence_chars={round(avg_len,1)}; n_texts={len(texts)}",
        f"{r['source_dataset']} 文本列", "high",
        "未测量论证质量、往返交互轮数(社交平台语料不含对话树)")

    # D2
    d2 = 4 - (2 if timesens else 0) + (1 if wc >= 8 else 0)
    put("D2", clamp(d2),
        f"时间/事件敏感词命中={timesens}; 标题词数={wc}; 按词典规则映射",
        f"TIME_SENSITIVE_regex_hit={timesens}; original_topic='{r['original_topic'][:100]}'",
        "规则词典 TIME_SENSITIVE(代码内固定)", "medium",
        "未做真实跨时间语义稳定性检验(无多时点语料)")

    # E1
    proper = len(re.findall(r"\b[A-Z][a-z]{2,}\b", str(r["original_topic"])))
    e1 = 4 - (2 if multi else 0) - (1 if proper >= 2 else 0) - (1 if timesens else 0)
    put("E1", clamp(e1),
        f"多对象风险={multi}; 专有名词数={proper}; 时间敏感={timesens}; 基础 4 分按规则扣减",
        f"multi_object={multi}; proper_noun_count={proper}; time_sensitive={timesens}",
        "规则 MULTI_OBJ / 大写词计数 / TIME_SENSITIVE", "medium",
        "未做真实混杂因素因果分析")

    # E2
    e2 = 3 + (1 if r["license_status"] == "verified" else 0) + (1 if r["source_file_hashes"] else 0)
    e2 -= 1 if r["license_status"] == "upstream_only" else 0
    put("E2", clamp(e2),
        f"稳定 URL={bool(r['source_url'])}; 文件 SHA-256 已记录={bool(r['source_file_hashes'])}; "
        f"许可状态={r['license_status']}",
        f"source_url={r['source_url']}; n_hashed_files={len(r['source_file_hashes'])}; license={r['license']}",
        "source_manifest.json / source_access_log.json", "high",
        "未固定外部 LLM/嵌入模型版本(本流水线未调用外部模型)")

    # F1
    f1 = 5 - (3 if lead_hits else 0) - (2 if discrim else 0)
    if not gate["G5_no_leading_wording"]:
        f1 = 0
    put("F1", clamp(f1),
        f"诱导性词命中={len(lead_hits)}; 歧视性表述命中={discrim}; G5={gate['G5_no_leading_wording']}",
        f"leading_hits={lead_hits[:5]}; discrimination_hit={discrim}",
        "规则词典 LEADING_WORDS / DISCRIMINATION + 硬性准入 G5", "medium",
        "未做人工伦理审查; 敏感议题仅按词典初筛")

    score = sum(v["weighted_points"] for v in I.values())
    avail = sum(WEIGHTS[k] for k, v in I.items() if v["level_0_5"] is not None)
    norm = round(score / avail * 100, 2) if avail else 0.0
    grade = "A" if score >= 85 else "B" if score >= 75 else "C" if score >= 60 else "D"
    return I, round(score, 2), norm, grade, avail


def macro_f1_for(r, compute=True):
    """真实计算的立场分类基线 Macro-F1; 仅用于衡量标签可辨识性, 不产生议题标签.

    使用落盘数据的真实标注 (text, stance) 对, 不是模型推断标签.
    """
    import sklearn
    pairs = [(t, s) for t, s in r.get("stance_pairs", []) if s in ("favor", "against")]
    texts = [t for t, s in pairs]
    labels = [s for t, s in pairs]
    cnt = Counter(labels)
    if len(texts) < 20 or len(cnt) < 2 or min(cnt.values()) < 5:
        return None, (f"NOT_COMPUTED: 样本不足 (n={len(texts)}, class_counts={dict(cnt)}); "
                      f"需 n>=20 且每类>=5; 不虚构数值")
    if not compute:
        return None, "NOT_COMPUTED: 超出本轮 400 个议题的计算配额(按证据量降序), 未虚构数值"
    try:
        clf = make_pipeline(
            TfidfVectorizer(max_features=3000, ngram_range=(1, 2), min_df=1, sublinear_tf=True),
            LogisticRegression(max_iter=200, class_weight="balanced"))
        k = min(3, min(cnt.values()))
        cv = StratifiedKFold(n_splits=k, shuffle=True, random_state=42)
        pred = cross_val_predict(clf, texts, labels, cv=cv)
        mf1 = float(f1_score(labels, pred, average="macro", zero_division=0))
        return round(mf1, 4), (
            f"model=TF-IDF(word 1-2gram, max_features=3000)+LogisticRegression(class_weight=balanced), "
            f"sklearn={sklearn.__version__}; {k}-fold StratifiedKFold(random_state=42); "
            f"n={len(texts)}; class_counts={dict(cnt)}; language={r['language']}; "
            f"用途=立场标签可辨识性技术基线, 不产生任何议题立场标签")
    except Exception as e:
        return None, f"NOT_COMPUTED: {type(e).__name__}: {e}"


def main():
    load_manifest()
    extractors = [extract_vast, extract_procon, extract_ibm_claim, extract_semeval,
                  extract_xstance, extract_createdebate, extract_argkp,
                  extract_perspectrum, extract_utds]
    cands = []
    for fn in extractors:
        try:
            got = fn()
            cands.extend(got)
            print(f"[extract] {fn.__name__:<24} {len(got):>6} 原始候选", flush=True)
        except Exception as e:
            print(f"[extract] {fn.__name__} FAILED: {type(e).__name__}: {e}", flush=True)
            traceback.print_exc()
    print(f"[extract] 合计原始候选 {len(cands)}", flush=True)

    rows = build_raw(cands)
    print(f"[standardize] {len(rows)} 条完成标准化", flush=True)

    cids, method = semantic_clusters(rows)
    print(f"[dedup] 方法={method}", flush=True)
    groups = defaultdict(list)
    for i, c in enumerate(cids):
        groups[c].append(i)
    print(f"[dedup] 聚类后 {len(groups)} 个议题 (合并 {len(rows) - len(groups)} 条重复表达)", flush=True)

    # 合并为议题库: 选取每个 cluster 的代表(证据数最大者), 保留全部原始来源
    db = []
    for n, (cid, idxs) in enumerate(sorted(groups.items(), key=lambda kv: -max(rows[i]["evidence_count"] for i in kv[1])), 1):
        rep = max(idxs, key=lambda i: rows[i]["evidence_count"])
        r = dict(rows[rep])
        merged = [rows[i] for i in idxs]
        r["issue_id"] = f"ODIN-IS-{n:06d}"
        r["legacy_issue_id"] = r["issue_id"]
        key_title = dedup_key(r["standardized_title"]) or str(r["standardized_title"]).strip().lower()
        if not key_title:
            key_title = text_hash(r["original_topic"])
        key_basis = (
            r.get("source_topic_id")
            or f"{r['source_dataset']}|{r['language']}|{key_title}"
        )
        r["issue_key"] = "ODIN-IS-" + hashlib.sha1(key_basis.encode("utf-8")).hexdigest()[:10].upper()
        r["cluster_id"] = f"CL-{cid:06d}"
        r["cluster_size"] = len(idxs)
        r["merged_raw_ids"] = [m["issue_id"] for m in merged]
        r["merged_source_datasets"] = sorted({m["source_dataset"] for m in merged})
        r["merged_original_topics"] = [m["original_topic"] for m in merged][:30]
        r["available_languages"] = sorted({
            lang for m in merged for lang in m.get("available_languages", [m["language"]])
        })
        merged_variants: dict[str, dict] = {}
        for member in merged:
            merged_variants.update(member.get("language_variants", {}))
        r["language_variants"] = merged_variants
        # 跨源合并时, 立场计数取代表(不做跨数据集求和, 避免口径混淆), 并显式说明
        r["stance_aggregation_note"] = (
            "同一语义簇保留证据量最大的代表行的立场统计; 跨数据集立场标签口径不同, 未做数值合并")
        r["dedup_method"] = method
        sources = sorted({m["source_dataset"] for m in merged})
        # 簇内含未验证许可来源时, 许可状态取最严格(避免通过合并绕过许可门禁)
        statuses = [m["license_status"] for m in merged]
        if "unverified" in statuses:
            r["license_status"] = "unverified"
        elif "upstream_only" in statuses:
            r["license_status"] = "upstream_only"
        gate, status, fails, lead = hard_gates(r, sources)
        r["gate_results"] = gate
        r["admission_status"] = status
        r["gate_failures"] = fails
        r["leading_hits"] = lead
        r["strict_pass"] = status == "pass"
        db.append(r)

    print("[gate] 准入分布:", dict(Counter(x["admission_status"] for x in db)), flush=True)

    # 评分: 对所有议题计算(便于报告分布), 但标记 evaluation_eligible
    f1_budget = 400
    f1_computed = 0
    for i, r in enumerate(db, 1):
        r["evaluation_eligible"] = r["admission_status"] in ("pass", "conditional")
        I, score, norm, grade, avail = evaluate(r, r["gate_results"], r["leading_hits"])
        r["indicators"] = I
        r["score_100"] = score
        r["score_normalized_by_available_weight"] = norm
        r["grade"] = grade
        r["max_available_weight"] = avail
        r["recommend"] = bool(r["strict_pass"] and score >= 75)
        do_f1 = r["evaluation_eligible"] and f1_budget > 0
        mf1, mf1note = macro_f1_for(r, compute=do_f1)
        if do_f1:
            f1_budget -= 1
            if mf1 is not None:
                f1_computed += 1
        r["stance_classification_macro_f1"] = mf1
        r["macro_f1_note"] = mf1note
        r["stance_label_origin"] = "true_annotation" if r["annotation_type"] != "unlabeled" else "none"
        r["model_inferred_labels"] = False
        r["manual_sample_verification"] = {
            "performed": False,
            "reason": "人工抽样核验需由研究者执行; 工程侧不代填, 不得表述为已完成",
            "required_action": "由 ≥2 名评分者对每个推荐议题抽样 ≥20 条文本核验立场标签与议题相关性",
        }
        if i % 500 == 0:
            print(f"[score] {i}/{len(db)}", flush=True)

    # ---------------- 输出
    def flat(r):
        return {k: v for k, v in r.items() if k not in
                ("evidence_hashes", "evidence_texts", "stance_pairs", "source_rows", "source_file_hashes",
                 "indicators", "gate_results", "merged_original_topics", "merged_raw_ids",
                 "leading_hits", "manual_sample_verification", "corpus_samples")}

    raw_df = pd.DataFrame([
        {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
         for k, v in flat(r).items()}
        for r in rows
    ])
    raw_df["stance_labels"] = raw_df["stance_labels"].astype(str)
    raw_df.to_csv(OUT / "issue_candidates_raw.csv", index=False, encoding="utf-8-sig")

    db_cols = [c for c in flat(db[0]).keys()]
    db_df = pd.DataFrame([{k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
                           for k, v in flat(r).items()} for r in db])
    db_df.to_csv(OUT / "issue_database.csv", index=False, encoding="utf-8-sig")

    excluded = [r for r in db if r["admission_status"] == "fail"]
    exc_df = pd.DataFrame([{
        "issue_id": r["issue_id"], "standardized_title": r["standardized_title"],
        "original_topic": r["original_topic"], "source_dataset": r["source_dataset"],
        "source_url": r["source_url"],
        "exclusion_reasons": "|".join(r["gate_failures"]) or "G6_license_unverified",
        "exclusion_detail": json.dumps(r["gate_results"], ensure_ascii=False),
        "evidence_count": r["evidence_count"], "license_status": r["license_status"],
        "merged_source_datasets": "|".join(r["merged_source_datasets"]),
    } for r in excluded])
    exc_df.to_csv(OUT / "issue_excluded.csv", index=False, encoding="utf-8-sig")

    with (OUT / "issue_evidence.jsonl").open("w", encoding="utf-8") as f:
        for r in db:
            rec = {
                "issue_id": r["issue_id"], "issue_key": r["issue_key"],
                "legacy_issue_id": r["legacy_issue_id"],
                "source_topic_id": r.get("source_topic_id"),
                "cluster_id": r["cluster_id"],
                "original_topic": r["original_topic"], "original_target": r["original_target"],
                "standardized_title": r["standardized_title"], "core_question": r["core_question"],
                "core_question_generated": True, "core_question_rule_id": r["core_question_rule_id"],
                "source_dataset": r["source_dataset"], "source_url": r["source_url"],
                "source_paper": r["source_paper"], "license": r["license"],
                "license_status": r["license_status"], "source_file_sha256": r["source_file_hashes"],
                "source_row_locators": r["source_rows"][:20],
                "stance_labels_original": r["stance_labels"],
                "stance_label_origin": r["stance_label_origin"],
                "model_inferred_labels": False,
                "stance_counts": {"favor": r["favor_count"], "against": r["against_count"],
                                  "neutral": r["neutral_count"], "unknown": r["unknown_count"]},
                "total_valid_samples": r["total_valid_samples"],
                "stance_proportions": {"favor": r["stance_proportion_favor"],
                                       "against": r["stance_proportion_against"],
                                       "neutral": r["stance_proportion_neutral"]},
                "stance_entropy": r["stance_entropy"],
                "stance_entropy_definition": "H=-Σ p(k) ln p(k), k∈{favor,against,neutral}, 排除 unknown; 立场熵不等于极化程度",
                "stance_distribution_shape": r["stance_distribution_shape"],
                "stance_classification_macro_f1": r["stance_classification_macro_f1"],
                "macro_f1_note": r["macro_f1_note"],
                "manual_sample_verification": r["manual_sample_verification"],
                "evidence_count": r["evidence_count"],
                "unique_text_count": r["unique_text_count"],
                "evidence_grain": "dedup_text_stance_pair",
                "available_languages": r["available_languages"],
                "language_variants": r["language_variants"],
                "evidence_text_sha256_prefix16": r["evidence_hashes"][:20],
                "evidence_text_samples_truncated_300": [t[:300] for t in r["evidence_texts"][:2]],
                "evidence_note": "完整证据文本见落盘原始数据文件 + source_row_locators; 此处仅存哈希与截断样例",
                "annotation_type": r["annotation_type"], "annotation_note": r["annotation_note"],
                "agreement_reported": r["agreement_reported"], "agreement_source": r["agreement_source"],
                "gate_results": r["gate_results"], "admission_status": r["admission_status"],
                "score_100": r["score_100"], "grade": r["grade"],
                "indicators": (r["indicators"] if r["evaluation_eligible"] else
                               {"note": "未通过基础准入, 不生成六维评分证据; 见 issue_evaluation.xlsx 总评表"}),
                "merged_raw_ids": r["merged_raw_ids"][:20],
                "merged_original_topics": r["merged_original_topics"][:10],
                "dedup_method": r["dedup_method"],
                "generated_at_utc": GEN_TS, "pipeline_version": PIPELINE_VERSION,
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    with (OUT / "issue_corpus.jsonl").open("w", encoding="utf-8") as f:
        for r in db:
            for rank, sample in enumerate(r.get("corpus_samples", []), 1):
                rec = {
                    "issue_id": r["issue_id"],
                    "issue_key": r["issue_key"],
                    "source_dataset": r["source_dataset"],
                    "license": r["license"],
                    "license_status": r["license_status"],
                    "language": sample.get("language") or r["language"],
                    "stance": sample["stance"],
                    "text": sample["text"],
                    "text_sha256": sample["text_sha256"],
                    "source_row": sample.get("source_row"),
                    "stance_semantics": r["stance_semantics"],
                    "annotation_type": r["annotation_type"],
                    "sample_rank": rank,
                }
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    BIG = ("stance_pairs", "evidence_texts", "evidence_hashes", "source_rows",
           "source_file_hashes", "corpus_samples")

    def slim(r):
        return {k: v for k, v in r.items() if k not in BIG}

    (INTERIM / "issues_full.json").write_text(
        json.dumps({"version": PIPELINE_VERSION, "generated_at_utc": GEN_TS,
                    "dedup_method": method,
                    "note": "为控制体积, 已剥离逐条证据文本/哈希/行定位; 完整证据见 output/issue_evidence.jsonl 与 data/raw/",
                    "rows": [slim(r) for r in rows], "db": [slim(r) for r in db]}, ensure_ascii=False),
        encoding="utf-8")

    stats = {
        "raw_candidates": len(rows), "after_dedup": len(db),
        "admission": dict(Counter(r["admission_status"] for r in db)),
        "strict_pass": sum(1 for r in db if r["strict_pass"]),
        "grades_all": dict(Counter(r["grade"] for r in db)),
        "grades_eligible": dict(Counter(r["grade"] for r in db if r["evaluation_eligible"])),
        "recommended": sum(1 for r in db if r["recommend"]),
        "domains": dict(Counter(r["domain"] for r in db)),
        "domains_strict": dict(Counter(r["domain"] for r in db if r["strict_pass"])),
        "by_dataset_raw": dict(Counter(r["source_dataset"] for r in rows)),
        "by_dataset_strict": dict(Counter(r["source_dataset"] for r in db if r["strict_pass"])),
        "excluded": len(excluded),
        "exclusion_reason_counts": dict(Counter(x for r in excluded for x in (r["gate_failures"] or ["G6_license_unverified"]))),
        "macro_f1_computed_count": f1_computed,
        "dedup_method": method,
        "language_counts": dict(Counter(r["language"] for r in db)),
        "language_counts_strict": dict(Counter(r["language"] for r in db if r["strict_pass"])),
        "multi_language_issue_count": sum(1 for r in db if len(r["available_languages"]) > 1),
        "xstance_family_count": sum(1 for r in db if r["source_dataset"] == "XSTANCE"),
        "corpus_sample_count": sum(len(r.get("corpus_samples", [])) for r in db),
        "counts_match_evidence": all(
            r["evidence_count"] == r["favor_count"] + r["against_count"]
            + r["neutral_count"] + r["unknown_count"]
            for r in db
        ),
        "unique_text_le_evidence": all(r["unique_text_count"] <= r["evidence_count"] for r in db),
        "source_manifest_sha256": sha(RAW / "source_manifest.json"),
        "pipeline_version": PIPELINE_VERSION,
    }
    (INTERIM / "run_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    (LOGS / "processing_log.json").write_text(json.dumps({
        "pipeline_version": PIPELINE_VERSION, "generated_at_utc": GEN_TS,
        "steps": ["01_fetch_sources", "02_build_issues(抽取/标准化/语义去重/硬准入/六维评分)"],
        "data_versions": {"source_manifest": sha(RAW / "source_manifest.json")},
        "python": sys.version, "pandas": pd.__version__, "numpy": np.__version__,
        "stats": stats,
        "limitations": ["B3 意见空间连续性全部 NA", "人工抽样核验未执行",
                        "Macro-F1 仅对配额内议题计算, 其余标 NA", 
                        "x-stance 已按 id 归并德/法版本; 其他数据集未做跨语言语义合并",
                        "评级总分上限 95(B3 NA 计 0)", "多维立场为实验构念, 不由 favor/against 标签推导"],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n[stats]", json.dumps(stats, ensure_ascii=False)[:1200], flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(1)
