"""把一次数值运行写成原始文件和处理后的序参量文件。

原始量和处理后的量只靠文件名前缀分开：``raw_`` 与 ``processed_``。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .order_parameters import CLUSTER_DISTANCE, step_order_parameters

RAW_FILES = (
    "raw_persona.csv",
    "raw_affect.csv",
    "raw_opinions.csv",
    "raw_care_edges.csv",
    "raw_exposure.csv",
    "raw_judgments.csv",
    "raw_config.json",
)
PROCESSED_FILES = (
    "processed_M1_bc.csv",
    "processed_M2_k.csv",
    "processed_M3_s1.csv",
    "processed_M4_d_aff.csv",
    "processed_M5_rho_obs.csv",
)


def _blank(value):
    if value is None:
        return ""
    return value


def export_run(result, out_dir, threshold=CLUSTER_DISTANCE):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    dim_names = list(result.cfg["dynamics"]["dim_names"])
    emotion = [resident.state.emotion for resident in result.residents]
    trust = [resident.state.trust for resident in result.residents]
    ids = [resident.agent_id for resident in result.residents]

    _write_persona(out / "raw_persona.csv", result.residents)
    _write_affect(out / "raw_affect.csv", ids, emotion, trust)
    _write_opinions(out / "raw_opinions.csv", result.traj, ids, dim_names)
    _write_care(out / "raw_care_edges.csv", result, ids)
    _write_exposure(out / "raw_exposure.csv", result, ids)
    _write_judgments(out / "raw_judgments.csv", result, ids, dim_names)
    payload = {
        "seed": result.seed,
        "n_cognitive_calls": result.n_cognitive_calls,
        "config": result.cfg,
    }
    # 这两组实验不跑治理。只有结果对象自己带了治理日志时才记下条数。
    governance_log = getattr(result, "governance_log", None)
    if governance_log is not None:
        payload["governance_log"] = len(governance_log)
    (out / "raw_config.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    _write_processed(out, result.traj, emotion, dim_names, threshold)
    return out


def _write_persona(path, residents):
    fields = [
        "agent_id", "age", "gender", "education", "occupation", "region", "identity_tag",
        "big5_O", "big5_C", "big5_E", "big5_A", "big5_N",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for resident in residents:
            persona = resident.persona
            row = {
                "agent_id": persona.agent_id,
                "age": persona.age,
                "gender": persona.gender,
                "education": persona.education,
                "occupation": persona.occupation,
                "region": persona.region,
                "identity_tag": persona.identity_tag,
            }
            for key in ("O", "C", "E", "A", "N"):
                row[f"big5_{key}"] = persona.big5[key]
            writer.writerow(row)


def _write_affect(path, ids, emotion, trust):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["agent_id", "emotion", "trust"])
        writer.writeheader()
        for agent_id, emo, level in zip(ids, emotion, trust):
            writer.writerow({"agent_id": agent_id, "emotion": emo, "trust": level})


def _write_opinions(path, traj, ids, dim_names):
    fields = ["step", "agent_id", *dim_names]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for step in range(traj.shape[0]):
            for index, agent_id in enumerate(ids):
                row = {"step": step, "agent_id": agent_id}
                for dim, name in enumerate(dim_names):
                    row[name] = traj[step, index, dim]
                writer.writerow(row)


def _write_care(path, result, ids):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["src_id", "dst_id", "concern"])
        writer.writeheader()
        concerns = getattr(result, "care_concern", [])
        for index, (src, dst) in enumerate(zip(result.care_src, result.care_dst)):
            writer.writerow({
                "src_id": ids[int(src)],
                "dst_id": ids[int(dst)],
                "concern": concerns[index],
            })


def _write_exposure(path, result, ids):
    fields = ["step", "viewer_id", "source_id", "draw", "participated", "concern"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for step, viewer, source, draw, participated, concern in result.exposure:
            writer.writerow({
                "step": step,
                "viewer_id": ids[int(viewer)],
                "source_id": ids[int(source)],
                "draw": draw,
                "participated": participated,
                "concern": concern,
            })


def _write_judgments(path, result, ids, dim_names):
    fields = ["step", "agent_id", "dim", "delta_rule", "delta_applied", "decision", "reason"]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in result.judgments:
            writer.writerow({
                "step": item.step,
                "agent_id": ids[item.agent_index],
                "dim": dim_names[item.dim],
                "delta_rule": item.delta_rule,
                "delta_applied": item.delta_applied,
                "decision": item.decision,
                "reason": item.reason,
            })


def _write_processed(out, traj, emotion, dim_names, threshold):
    bc_rows = []
    k_rows = []
    s1_rows = []
    aff_rows = []
    rho_rows = []
    for step in range(traj.shape[0]):
        summary = step_order_parameters(traj[step], emotion, dim_names, threshold)
        for item in summary["bc"]:
            bc_rows.append({
                "step": step,
                "dim": item["dim"],
                "bc": _blank(item["bc"]),
                "bimodal": int(item["bimodal"]),
            })
        k_rows.append({"step": step, "k": summary["k"], "reading": summary["reading"]})
        s1_rows.append({"step": step, "s1": _blank(summary["s1"])})
        aff_rows.append({"step": step, "d_aff": _blank(summary["d_aff"])})
        for left, right, rho in summary["rho"]:
            rho_rows.append({
                "step": step,
                "dim_i": left,
                "dim_j": right,
                "rho": _blank(rho),
            })
    _write_rows(out / "processed_M1_bc.csv", ["step", "dim", "bc", "bimodal"], bc_rows)
    _write_rows(out / "processed_M2_k.csv", ["step", "k", "reading"], k_rows)
    _write_rows(out / "processed_M3_s1.csv", ["step", "s1"], s1_rows)
    _write_rows(out / "processed_M4_d_aff.csv", ["step", "d_aff"], aff_rows)
    _write_rows(out / "processed_M5_rho_obs.csv", ["step", "dim_i", "dim_j", "rho"], rho_rows)


def _write_rows(path, fields, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def overrides_from_spec(spec, **extra):
    """规格里锁定的运行参数。数据路径和步数可由测试覆盖。"""
    trait_on = bool(spec["trait_influence_enabled"])
    values = {
        "experiment.steps": int(spec["steps"]),
        "opinion_init.profile": spec["opinion_profile"],
        "network.kind": spec["network_kind"],
        "network.m": int(spec["network_m"]),
        "network.ws_beta": float(spec["ws_beta"]),
        "dynamics.model": spec["dynamics_model"],
        "dynamics.alpha": float(spec["alpha"]),
        "dynamics.epsilon": float(spec["epsilon"]),
        "dynamics.noise": float(spec["noise"]),
        "dynamics.max_delta": float(spec["max_delta"]),
        "dynamics.trait_influence.enabled": trait_on,
        "dynamics.trait_influence.base_stubbornness": float(spec["base_stubbornness"]),
        "dynamics.trait_influence.epsilon_openness": float(spec["epsilon_openness"]),
        "dynamics.trait_influence.stubbornness_conscientiousness": float(
            spec["stubbornness_conscientiousness"]
        ),
        "dynamics.trait_influence.stubbornness_tradition": float(spec["stubbornness_tradition"]),
        "cognitive.backend": spec["cognitive_backend"],
        "governance.enabled": bool(spec["governance_enabled"]),
        "information.items": list(spec["events"]),
    }
    values.update(extra)
    return values
