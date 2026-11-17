#!/usr/bin/env python3
"""为「200 Agent / 全员 LLM 行动」实验生成 Persona manifest 与指标群体标签。

数据来源：上游 SPB-2508 完整官方文件（5,000 行）分层抽样 200 条，
由 ``data/raw/personas.spb200.source.json`` + ``odin_persona.pipeline`` 产出
``data/raw/personas.spb200.jsonl``（source_verified / 无生成字段）。
本脚本只做三件事：

1. 登记 200 条 Persona 的只读引用与哈希 -> ``data/raw/persona_manifest_spb200.json``
2. 按预注册规则（agent_id 排序后的奇偶位）生成群体标签 -> ``configs/metrics/metric_abc3d_200.yaml``
3. 打印人口规模与分组统计，供实验 manifest 复核

群体标签在实验开始前一次性确定，不读取任何意见值，符合「不得按当前意见事后划组」。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from odin_social.inputs.manifest import sha256_file  # noqa: E402
from odin_social.population.persona_adapter import (  # noqa: E402
    PERSONA_SCHEMA_VERSION,
    iter_persona_records,
    persona_hash,
)

LIBRARY = ROOT / "data" / "raw" / "personas.spb200.jsonl"
MANIFEST = ROOT / "data" / "raw" / "persona_manifest_spb200.json"
METRIC_CONFIG = ROOT / "configs" / "metrics" / "metric_abc3d_200.yaml"
TARGET_SIZE = 200

METRIC_BLOCK = """schema_version: "1.0"

# 200 Agent 实验的三维态度指标组；指标定义与 metric_abc3d_20.yaml 完全一致。
metrics:
  - "dimension_variance"
  - "opinion_std"
  - "group_between_variance"
  - "group_center_distance"
  - "cross_group_edge_ratio"
  - "edge_opinion_distance"
  - "modularity"
  - "distribution_shape"
  - "polarization_score"

missing_value_policy: "strict"

parameters:
  dimension_weights: [0.4, 0.3, 0.3]
  histogram_bins: 8
  group_label_source: "metric_abc3d_200.yaml: agent_id sorted parity (pre-registered before experiment)"
  # 群体标签在实验开始前按 agent_id 排序后的奇偶位确定，不读取当前意见，避免事后划组。
  group_labels:
"""


def main() -> int:
    if not LIBRARY.is_file():
        raise SystemExit(f"缺少 Persona 库: {LIBRARY}；先运行 odin_persona.pipeline --target-size 200")

    records = list(iter_persona_records(LIBRARY))
    if len(records) != TARGET_SIZE:
        raise SystemExit(f"Persona 库应为 {TARGET_SIZE} 条，实际 {len(records)} 条")

    agents = []
    for record in records:
        agent_id = str(record.get("agent_id", "")).strip()
        if not agent_id:
            raise SystemExit("Persona 记录缺少 agent_id")
        if record.get("schema_version") != PERSONA_SCHEMA_VERSION:
            raise SystemExit(f"agent {agent_id} schema_version 不符")
        agents.append(
            {
                "agent_id": agent_id,
                "persona_hash": persona_hash(record),
                "persona_schema_version": PERSONA_SCHEMA_VERSION,
            }
        )
    agents.sort(key=lambda item: item["agent_id"])
    if len({item["agent_id"] for item in agents}) != len(agents):
        raise SystemExit("agent_id 重复")

    manifest = {
        "schema_version": "1.0",
        "library_path": LIBRARY.relative_to(ROOT).as_posix(),
        "library_sha256": sha256_file(LIBRARY),
        "agents": agents,
    }
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    lines = [METRIC_BLOCK]
    group_counts: dict[str, int] = {}
    for index, item in enumerate(agents):
        label = "group_a" if index % 2 == 0 else "group_b"
        group_counts[label] = group_counts.get(label, 0) + 1
        lines.append(f'    {item["agent_id"]}: "{label}"\n')
    lines.append(
        """  composite:
    weights:
      variance_weighted: 0.5
      between_weighted: 0.5
    reference:
      variance_weighted:
        mean: 0.0
        std: 1.0
      between_weighted:
        mean: 0.0
        std: 1.0
"""
    )
    METRIC_CONFIG.write_text("".join(lines), encoding="utf-8")

    print(
        json.dumps(
            {
                "library": str(LIBRARY.relative_to(ROOT)),
                "library_sha256": manifest["library_sha256"],
                "agents": len(agents),
                "group_counts": group_counts,
                "manifest": str(MANIFEST.relative_to(ROOT)),
                "metric_config": str(METRIC_CONFIG.relative_to(ROOT)),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
