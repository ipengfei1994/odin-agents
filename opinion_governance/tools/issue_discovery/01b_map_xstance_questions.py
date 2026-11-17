#!/usr/bin/env python3
"""用本机 Ollama Qwen 4B 生成 x-stance 德/法问题映射（一次性、可复核）。

x-stance 的 ``id`` 是评论 ID，不是问题 ID；德文版和法文版没有共享的问题键。
本脚本把每个唯一问题翻译成英文（temperature=0），再用归一化文本相似度做一对一
匹配，输出 ``data/intermediate/issue_discovery/xstance_question_map.json``。

这是“翻译 + 相似度”的辅助映射，不是立场标注；映射结果必须人工抽查。
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linear_sum_assignment

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "issue_discovery"
INTERIM = ROOT / "data" / "intermediate" / "issue_discovery"
CACHE = INTERIM / "xstance_question_translations.json"
MAP_PATH = INTERIM / "xstance_question_map.json"

MODEL = "qwen3-4b-instruct-2507:latest"
BASE_URL = "http://127.0.0.1:11434"
BATCH = 8
THRESHOLD = 0.48

DE_FILES = ["xstance_train_de.csv", "xstance_valid_de.csv", "xstance_test_de.csv"]
FR_FILES = ["xstance_train_fr.csv"]


def load_questions(files: list[str]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for name in files:
        path = RAW / name
        if not path.exists():
            continue
        frame = pd.read_csv(path)
        for question in frame["question"].dropna().astype(str):
            question = re.sub(r"\s+", " ", question).strip()
            if question and question not in seen:
                seen.add(question)
                values.append(question)
    return values


def ollama_chat(prompt: str, timeout: int = 180) -> str:
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {"temperature": 0, "num_predict": 1200},
    }
    request = urllib.request.Request(
        f"{BASE_URL}/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    return str(data["message"]["content"])


def parse_array(text: str, expected: int) -> list[str] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(value, list) or len(value) != expected:
        return None
    return [str(item).strip() for item in value]


def translate_batch(questions: list[str]) -> list[str]:
    numbered = "\n".join(f"{index + 1}. {question}" for index, question in enumerate(questions))
    prompt = (
        "Translate each numbered political question into English. "
        "Keep numbers and proper nouns accurate. Output ONLY a JSON array of "
        f"{len(questions)} translated strings, in the same order. No explanation.\n\n{numbered}"
    )
    for attempt in range(3):
        try:
            raw = ollama_chat(prompt)
            parsed = parse_array(raw, len(questions))
            if parsed is not None:
                return parsed
        except Exception as exc:  # noqa: BLE001
            print(f"[retry] batch failed ({type(exc).__name__}: {exc})", flush=True)
        time.sleep(1 + attempt)
    # 批量失败时逐条翻译，仍失败则保留原文（不伪造翻译）。
    result: list[str] = []
    for question in questions:
        prompt = (
            "Translate this political question into English. Output only the translation.\n\n"
            + question
        )
        try:
            result.append(ollama_chat(prompt, timeout=90).strip())
        except Exception:  # noqa: BLE001
            result.append(question)
    return result


def normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def similarity(left: str, right: str) -> float:
    left_norm, right_norm = normalize(left), normalize(right)
    if not left_norm or not right_norm:
        return 0.0
    sequence = SequenceMatcher(None, left_norm, right_norm).ratio()
    left_tokens, right_tokens = set(left_norm.split()), set(right_norm.split())
    jaccard = len(left_tokens & right_tokens) / max(1, len(left_tokens | right_tokens))
    return max(sequence, jaccard)


def main() -> int:
    INTERIM.mkdir(parents=True, exist_ok=True)
    de_questions = load_questions(DE_FILES)
    fr_questions = load_questions(FR_FILES)
    print(f"[x-stance] de={len(de_questions)} fr={len(fr_questions)}", flush=True)

    cache: dict[str, str] = {}
    if CACHE.exists():
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    pending = [q for q in de_questions + fr_questions if q not in cache]
    print(f"[translate] cached={len(cache)} pending={len(pending)}", flush=True)

    for start in range(0, len(pending), BATCH):
        batch = pending[start:start + BATCH]
        translated = translate_batch(batch)
        for source, target in zip(batch, translated):
            cache[source] = target
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[translate] {min(start + BATCH, len(pending))}/{len(pending)}", flush=True)

    # 一对一最优分配，避免贪心造成同一法语问题被多个德语问题重复占用。
    scores = np.asarray([
        [similarity(cache.get(de, de), cache.get(fr, fr)) for fr in fr_questions]
        for de in de_questions
    ], dtype=float)
    rows, columns = linear_sum_assignment(-scores)
    pairs: list[dict] = []
    for row, column in zip(rows, columns):
        score = float(scores[row, column])
        if score < THRESHOLD:
            continue
        pairs.append({
            "de": de_questions[row],
            "fr": fr_questions[column],
            "score": round(score, 4),
            "de_en": cache.get(de_questions[row], de_questions[row]),
            "fr_en": cache.get(fr_questions[column], fr_questions[column]),
        })
    pairs.sort(key=lambda item: -item["score"])

    payload = {
        "generated_by": f"ollama:{MODEL}",
        "method": "translate_to_en_temperature0 + normalized_sequence_jaccard_max + hungarian_one_to_one",
        "threshold": THRESHOLD,
        "model_generated": True,
        "note": "翻译与相似度仅用于问题对齐，不是立场标注；映射需人工抽查。",
        "counts": {
            "de_questions": len(de_questions),
            "fr_questions": len(fr_questions),
            "pairs": len(pairs),
            "unmatched_de": len(de_questions) - len(pairs),
            "unmatched_fr": len(fr_questions) - len(pairs),
        },
        "pairs": pairs,
    }
    MAP_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload["counts"], ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
