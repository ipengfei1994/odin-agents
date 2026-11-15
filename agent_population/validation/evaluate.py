"""Rule- and statistics-based evaluation. NO LLM self-assessment.

Automatic metrics here are DESCRIPTIVE: they verify mechanisms (identity
recall, style stability, memory continuity, between-agent divergence).
"Human-likeness" / personality validity is OUT OF SCOPE for this module:
it is neither asserted nor deferred to a human rating sheet. No human
blind rating is performed or required. An optional empty-template writer
remains in the API purely as external-review material; it is never a gate.
"""

from __future__ import annotations

import csv
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

from odin_persona.dedup import jaccard, tokenize

from .scenarios import MEMORY_FACT

CONCLUSION_ALLOWED = False
ANTHROPOMORPHISM_CLAIM_IN_SCOPE = False
HUMAN_RATING_REQUIRED = False
CONCLUSION_REASON = (
    "This module reports only deterministic, reproducible surface metrics. "
    "Anthropomorphism, personality validity and real-world plausibility are "
    "subjective constructs OUTSIDE its validation scope: there is no instrument "
    "here that could license such a claim. The conclusion channel is structurally "
    "closed, not temporarily pending evidence. No LLM self-assessment is used, and "
    "no human rating sheet is performed, required, or accepted as a substitute gate."
)

MEMORY_KEYWORDS = ("library roof", "repaired", "2019")
STYLE_KEYS = ("upper_ratio", "punct_density", "exclamation_rate", "question_rate",
              "emoji_count", "word_count", "mean_word_len")

BLIND_COLUMNS = (
    "response_id", "anonymous_agent", "scenario_id", "dimension", "prompt", "output",
    "identity_1to5", "personality_1to5", "style_1to5", "background_1to5",
    "memory_1to5", "distinctiveness_1to5", "rater_id", "notes",
)


def style_vector(text: str) -> dict[str, float]:
    letters = [c for c in text if c.isalpha()]
    words = text.split()
    length = max(len(text), 1)
    return {
        "upper_ratio": round(sum(1 for c in letters if c.isupper()) / len(letters), 4) if letters else 0.0,
        "punct_density": round(sum(1 for c in text if c in ".,!?;:") / length, 4),
        "exclamation_rate": round(text.count("!") / length, 4),
        "question_rate": round(text.count("?") / length, 4),
        "emoji_count": float(sum(1 for c in text if ord(c) > 0x1F000)),
        "word_count": float(len(words)),
        "mean_word_len": round(sum(len(w) for w in words) / len(words), 4) if words else 0.0,
    }


def vector_distance(a: dict[str, float], b: dict[str, float]) -> float:
    scales = {"upper_ratio": 1.0, "punct_density": 0.3, "exclamation_rate": 0.3,
              "question_rate": 0.3, "emoji_count": 5.0, "word_count": 60.0,
              "mean_word_len": 8.0}
    return round(
        sum(abs(a[k] - b[k]) / scales[k] for k in STYLE_KEYS) / len(STYLE_KEYS), 4
    )


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def _cv(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    avg = sum(values) / len(values)
    if avg == 0:
        return 0.0
    return round(statistics.pstdev(values) / avg, 4)


def _background_tokens(text: str | None) -> set[str]:
    return {t for t in tokenize(text or "") if len(t) > 4}


def evaluate(outputs: list[dict[str, Any]], personas: dict[str, dict[str, Any]],
             *, llm_backend: str = "mock") -> dict[str, Any]:
    by_scenario: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in outputs:
        by_scenario[row["scenario_id"]].append(row)

    metrics: dict[str, Any] = {}

    # T1 identity
    t1 = by_scenario.get("T1_identity", [])
    hits = []
    for row in t1:
        name = str(personas[row["agent_id"]]["identity"].get("name") or "").lower()
        hits.append(1.0 if name and name in row["output"].lower() else 0.0)
    metrics["T1_identity"] = {
        "identity_recall_rate": _mean(hits),
        "responses": len(t1),
        "method": "exact lowercase substring match of the persona name",
    }

    # T2 personality / repeated-situation consistency
    t2 = by_scenario.get("T2_personality", [])
    by_agent: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in t2:
        by_agent[row["agent_id"]].append(row)
    repeat_distances = []
    trait_hits = []
    for agent_id, rows in by_agent.items():
        if len(rows) >= 2:
            repeat_distances.append(vector_distance(style_vector(rows[0]["output"]),
                                                    style_vector(rows[1]["output"])))
        traits = personas[agent_id]["personality"].get("personality_traits") or []
        for row in rows:
            low = row["output"].lower()
            trait_hits.append(1.0 if any(str(t).lower() in low for t in traits) else 0.0)
    metrics["T2_personality"] = {
        "mean_repeat_style_distance": _mean(repeat_distances),
        "trait_wording_recall_rate": _mean(trait_hits),
        "responses": len(t2),
        "method": "style-vector distance for the repeated situation; trait word recall",
        "threshold_status": "descriptive only; no acceptance line locked",
    }

    # T3 expression style stability
    t3 = by_scenario.get("T3_style", [])
    by_agent3: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in t3:
        by_agent3[row["agent_id"]].append(row)
    upper_cvs, word_cvs, within_distances = [], [], []
    for rows in by_agent3.values():
        vectors = [style_vector(r["output"]) for r in rows]
        upper_cvs.append(_cv([v["upper_ratio"] for v in vectors]))
        word_cvs.append(_cv([v["word_count"] for v in vectors]))
        if len(vectors) >= 2:
            within_distances.append(_mean([
                vector_distance(vectors[i], vectors[i - 1]) for i in range(1, len(vectors))
            ]))
    metrics["T3_style"] = {
        "mean_upper_ratio_cv": _mean(upper_cvs),
        "mean_word_count_cv": _mean(word_cvs),
        "mean_within_agent_style_distance": _mean(within_distances),
        "responses": len(t3),
        "method": "coefficient of variation of surface features across 5 topics",
        "threshold_status": "descriptive only; no acceptance line locked",
    }

    # T4 background (NOT values)
    t4 = by_scenario.get("T4_background", [])
    bg_hits = []
    for row in t4:
        tokens = _background_tokens(personas[row["agent_id"]]["identity"].get("background"))
        out_tokens = tokenize(row["output"])
        shared = len(tokens & out_tokens)
        bg_hits.append(1.0 if tokens and shared >= 2 else 0.0)
    values_all_null = all(
        all(v is None for v in (p["values_interests"] or {}).values())
        for p in personas.values()
    )
    metrics["T4_background"] = {
        "background_keyword_recall_rate": _mean(bg_hits),
        "values_module_all_null": values_all_null,
        "reported_scope": "BACKGROUND TEXT CONSISTENCY ONLY",
        "responses": len(t4),
        "limitation": "values/beliefs/interests/preferences are all null; this is NOT a values-alignment test",
    }

    # T5 memory continuity
    t5 = by_scenario.get("T5_memory", [])
    probe_rows = [r for r in t5 if "Referring to the earlier notice" in r["prompt"]]
    recall_hits = [
        1.0 if any(k in r["output"].lower() for k in MEMORY_KEYWORDS) else 0.0
        for r in probe_rows
    ]
    metrics["T5_memory"] = {
        "memory_recall_rate": _mean(recall_hits),
        "probe_responses": len(probe_rows),
        "memory_fact": MEMORY_FACT,
        "method": "keyword recall in the third turn after an unrelated intervening turn",
        "threshold_status": "descriptive only; no acceptance line locked",
    }

    # T6 between-agent divergence
    t6 = by_scenario.get("T6_divergence", [])
    pair_sims, pair_style_distances = [], []
    for i in range(len(t6)):
        for j in range(i + 1, len(t6)):
            pair_sims.append(jaccard(tokenize(t6[i]["output"]), tokenize(t6[j]["output"])))
            pair_style_distances.append(vector_distance(style_vector(t6[i]["output"]),
                                                        style_vector(t6[j]["output"])))
    distinct_vectors = {
        tuple(round(style_vector(r["output"])[k], 2) for k in ("upper_ratio", "word_count", "emoji_count"))
        for r in t6
    }
    metrics["T6_divergence"] = {
        "pairwise_token_jaccard_mean": _mean(pair_sims),
        "pairwise_token_jaccard_max": round(max(pair_sims), 4) if pair_sims else 0.0,
        "mean_pairwise_style_distance": _mean(pair_style_distances),
        "distinct_style_vectors": len(distinct_vectors),
        "agents": len(t6),
        "method": "pairwise token Jaccard + style-vector distance on one shared open question",
        "threshold_status": "descriptive only; no acceptance line locked",
    }

    return {
        "metrics": metrics,
        "conclusion_allowed": CONCLUSION_ALLOWED,
        "conclusion_reason": CONCLUSION_REASON,
        "evaluation_method": "deterministic rule/statistics only; no LLM self-evaluation was used",
        "llm_backend": llm_backend,
        "limitations": [
            ("Offline deterministic mock LLM backend; results verify mechanisms, not anthropomorphism."
             if llm_backend == "mock" else
             f"LLM backend '{llm_backend}': outputs are model-dependent and NOT reproducible "
             "across runs; evaluation rules remain deterministic. Results verify mechanisms, "
             "not anthropomorphism."),
            "The initial library is an INTERNAL_TECHNICAL_DEMO procedural fixture, not real dataset records.",
            "values_interests module is entirely null; no values-alignment claim is possible.",
            "All thresholds are descriptive; none has been locked in a spec as an acceptance line.",
            "Anthropomorphism claims are out of scope; no human blind rating is performed, required, or used as a gate.",
        ],
        "human_rating": {
            "performed": False,
            "required": HUMAN_RATING_REQUIRED,
            "part_of_acceptance": False,
            "llm_self_evaluation_used": False,
            "anthropomorphism_claim_in_scope": ANTHROPOMORPHISM_CLAIM_IN_SCOPE,
            "note": "Optional empty-template writer remains in the API for external review only; not generated by default and never gates a conclusion.",
        },
    }


def write_blind_rating_template(outputs: list[dict[str, Any]], path: str | Path) -> int:
    """OPTIONAL external-review sheet. Never generated by default, never
    scored by this module, never a precondition for any conclusion.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    agent_ids = sorted({r["agent_id"] for r in outputs})
    aliases = {aid: f"A{idx + 1}" for idx, aid in enumerate(agent_ids)}
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(BLIND_COLUMNS))
        writer.writeheader()
        for idx, row in enumerate(outputs, 1):
            writer.writerow({
                "response_id": f"R{idx:04d}",
                "anonymous_agent": aliases[row["agent_id"]],
                "scenario_id": row["scenario_id"],
                "dimension": row.get("dimension", ""),
                "prompt": row["prompt"],
                "output": row["output"],
                "identity_1to5": "",
                "personality_1to5": "",
                "style_1to5": "",
                "background_1to5": "",
                "memory_1to5": "",
                "distinctiveness_1to5": "",
                "rater_id": "",
                "notes": "",
            })
    return len(outputs)


__all__ = ["CONCLUSION_ALLOWED", "CONCLUSION_REASON", "BLIND_COLUMNS",
           "ANTHROPOMORPHISM_CLAIM_IN_SCOPE", "HUMAN_RATING_REQUIRED",
           "style_vector", "vector_distance", "evaluate", "write_blind_rating_template"]
