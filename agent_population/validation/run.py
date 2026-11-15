"""Execute the six-dimension validation suite and persist inputs/outputs/evaluation.

    python -m validation.run
    python -m validation.run --library data/library/personas.real_preview.jsonl

Never uses LLM self-evaluation. No human blind rating is performed or required;
--blind-template only emits an OPTIONAL empty external-review sheet that is
never part of the acceptance chain. See evaluate.py for the conclusion boundary.

The LLM backend is selected by --backend or ODIN_LLM_BACKEND (default 'mock').
For a real model, set ODIN_LLM_BASE_URL / ODIN_LLM_API_KEY / ODIN_LLM_MODEL.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from odin_persona.dedup import jaccard, tokenize
from odin_persona.io import read_records, write_jsonl
from odin_persona.schema import PersonaRecord
from runtime.agent import AgentRuntime
from runtime.config import RuntimeConfig
from runtime.prompt import render_system_prompt

from validation.evaluate import evaluate, write_blind_rating_template
from validation.scenarios import MEMORY_FACT, SCENARIOS, all_test_inputs


def select_diverse(personas: list[PersonaRecord], count: int) -> list[PersonaRecord]:
    if len(personas) <= count:
        return personas
    sigs = [tokenize(p.social_profile.expression_style or "") for p in personas]
    chosen = [0]
    while len(chosen) < count:
        best_idx, best_score = None, float("inf")
        for idx in range(len(personas)):
            if idx in chosen:
                continue
            score = max(jaccard(sigs[idx], sigs[j]) for j in chosen)
            if score < best_score:
                best_idx, best_score = idx, score
        if best_idx is None:
            break
        chosen.append(best_idx)
    return [personas[i] for i in chosen]


def run_validation(library: str, out_dir: str, agent_count: int = 5,
                   blind_template: bool = False,
                   backend: str | None = None) -> dict[str, Any]:
    llm_backend = backend or os.environ.get("ODIN_LLM_BACKEND") or "mock"
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    db_path = out / "validation.db"
    if db_path.exists():
        db_path.unlink()

    personas = [PersonaRecord(**row) for row in read_records(library, fmt="jsonl")]
    selected = select_diverse(personas, agent_count)
    config = RuntimeConfig(db_path=str(db_path), llm_backend=llm_backend, memory_window=12)
    runtime = AgentRuntime({p.agent_id: p for p in selected}, config=config)

    inputs: list[dict[str, Any]] = []
    outputs: list[dict[str, Any]] = []
    for scenario in SCENARIOS:
        scenario_id = str(scenario["id"])
        dimension = str(scenario["dimension"])
        for turn_in_scenario, prompt in enumerate(scenario["prompts"], 1):
            for persona in selected:
                context: dict[str, Any] = {
                    "scenario_id": scenario_id,
                    "dimension": dimension,
                    "prompt": str(prompt),
                    "turn_in_scenario": turn_in_scenario,
                }
                if scenario_id == "T5_memory" and turn_in_scenario == 1:
                    context["memory_fact"] = MEMORY_FACT
                action = runtime.act(persona.agent_id, context)
                inputs.append({"agent_id": persona.agent_id, **context})
                outputs.append({
                    "agent_id": persona.agent_id,
                    "name": persona.identity.name,
                    "scenario_id": scenario_id,
                    "dimension": dimension,
                    "turn": action.turn,
                    "turn_in_scenario": turn_in_scenario,
                    "prompt": str(prompt),
                    "output": action.content,
                    "action_type": action.action_type,
                    "model_id": action.model_id,
                    "prompt_hash": action.prompt_hash,
                    "persona_sha256": action.persona_sha256,
                })
                if scenario_id == "T5_memory" and turn_in_scenario == 1:
                    # Record the moderator's fact as interaction history (memory),
                    # separate from the immutable Persona.
                    runtime.observe_interaction(persona.agent_id, "moderator", MEMORY_FACT)

    write_jsonl(out / "inputs.jsonl", inputs)
    write_jsonl(out / "outputs.jsonl", outputs)
    (out / "test_situations.json").write_text(
        json.dumps({"situations": SCENARIOS, "memory_fact": MEMORY_FACT}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    persona_dicts = {p.agent_id: p.model_dump(mode="json") for p in selected}
    evaluation = evaluate(outputs, persona_dicts, llm_backend=llm_backend)
    system_hashes = {p.agent_id: render_system_prompt(p, config) for p in selected}
    evaluation["runtime_checks"] = {
        "distinct_system_prompts": len(set(system_hashes.values())),
        "agents": len(selected),
        "all_system_prompts_distinct": len(set(system_hashes.values())) == len(selected),
        "persona_unchanged": all(runtime.assert_persona_unchanged(p.agent_id) for p in selected),
        "logged_actions": len(runtime.get_actions()),
        "llm_backend": llm_backend,
        "model_id": str(getattr(runtime.llm, "model_id", "unknown")),
    }
    if blind_template:
        blind_rows = write_blind_rating_template(outputs, out / "blind_rating_template.csv")
        evaluation["human_rating"]["template_generated"] = True
        evaluation["human_rating"]["optional_template"] = str(out / "blind_rating_template.csv")
        evaluation["human_rating"]["template_rows"] = blind_rows
    else:
        blind_rows = 0
        evaluation["human_rating"]["template_generated"] = False

    (out / "evaluation.json").write_text(
        json.dumps(evaluation, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    metrics = evaluation["metrics"]
    lines = [
        "# ODIN 行为一致性验证 — 运行摘要",
        "",
        f"- Library：`{library}`（{len(personas)} 条，实际测试 {len(selected)} 个 Agent）",
        f"- 固定情境：{len(SCENARIOS)} 组 / {len(inputs)} 次调用",
        f"- LLM 后端：`{llm_backend}`" + ("（离线确定性，无 API key）" if llm_backend == "mock" else "（真实模型或兼容端点，输出非逐轮确定）"),
        f"- 模型输出：`outputs.jsonl`（{len(outputs)} 条）",
        f"- 测试输入：`inputs.jsonl`（{len(inputs)} 条）+ `test_situations.json`",
        f"- 评价结果：`evaluation.json`",
        "- 人工盲评：**未执行，也不需要**；本模块不判定拟人化，无待填评分表。"
        + (f"（可选外部复核模板 `{out / 'blind_rating_template.csv'}`：{blind_rows} 行，不进入验收链）" if blind_template else ""),
        "",
        "## 运行时机制检查",
        "",
        "| 项 | 值 |",
        "|---|---|",
        f"| 独立 system prompt 数 | {evaluation['runtime_checks']['distinct_system_prompts']} / {len(selected)} |",
        f"| Persona 全程未变 | {evaluation['runtime_checks']['persona_unchanged']} |",
        f"| 已记录行动数 | {evaluation['runtime_checks']['logged_actions']} |",
        "",
        "## 六个维度（描述性统计，非达标判定）",
        "",
        "| 维度 | 关键指标 | 值 |",
        "|---|---|---|",
        f"| T1 身份一致性 | identity_recall_rate | {metrics['T1_identity']['identity_recall_rate']} |",
        f"| T2 人格一致性 | mean_repeat_style_distance | {metrics['T2_personality']['mean_repeat_style_distance']} |",
        f"| T3 风格稳定性 | mean_upper_ratio_cv | {metrics['T3_style']['mean_upper_ratio_cv']} |",
        f"| T4 背景一致性 | background_keyword_recall_rate | {metrics['T4_background']['background_keyword_recall_rate']} |",
        f"| T5 记忆连续性 | memory_recall_rate | {metrics['T5_memory']['memory_recall_rate']} |",
        f"| T6 Agent 差异 | pairwise_token_jaccard_mean | {metrics['T6_divergence']['pairwise_token_jaccard_mean']} |",
        "",
        "## 结论边界（必须保留）",
        "",
        f"- `conclusion_allowed = {evaluation['conclusion_allowed']}`",
        f"- 理由：{evaluation['conclusion_reason']}",
        "- T4 只测背景文本一致性；`values_interests` 全为 null，**不得表述为价值观一致性验证**。",
        "- 初始 Library 为 `INTERNAL_TECHNICAL_DEMO` 程序化夹具，不是真实数据集记录，不得用于实验。",
        "- 所有阈值均为描述值，未在规格中锁定，不构成验收线。",
        "- 「Agent 是否成功拟人化」不在本模块验收范围；结论通道结构性关闭，不因填写任何评分表而开启。",
    ]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    runtime.close()
    return {
        "library": library,
        "agents": len(selected),
        "calls": len(inputs),
        "outputs": len(outputs),
        "runtime_checks": evaluation["runtime_checks"],
        "conclusion_allowed": evaluation["conclusion_allowed"],
        "optional_blind_template_rows": blind_rows,
        "out_dir": str(out),
        "key_metrics": {
            "identity_recall_rate": metrics["T1_identity"]["identity_recall_rate"],
            "style_upper_ratio_cv": metrics["T3_style"]["mean_upper_ratio_cv"],
            "memory_recall_rate": metrics["T5_memory"]["memory_recall_rate"],
            "pairwise_jaccard_mean": metrics["T6_divergence"]["pairwise_token_jaccard_mean"],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--library", default="data/library/personas.jsonl")
    parser.add_argument("--out-dir", default="validation_runs")
    parser.add_argument("--agents", type=int, default=5)
    parser.add_argument("--backend", default=None,
                        help="mock | openai_compat | openai (overrides ODIN_LLM_BACKEND)")
    parser.add_argument("--blind-template", action="store_true",
                        help="OPTIONAL: emit an empty external-review sheet; never an acceptance gate")
    args = parser.parse_args()
    result = run_validation(args.library, args.out_dir, args.agents,
                            args.blind_template, args.backend)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
