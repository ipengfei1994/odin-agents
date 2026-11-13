"""真实数据输入适配器：只读 ``data/heihe_structure_data``。

职责边界：
* 只做准入审计、加载与聚合统计，不做立场投影、不推断缺失、不运行仿真；
* JSONL 为权威格式；``null`` 保持缺失，收藏/盒电/分享不补 0；
* 评论者之间的真实回复边不存在（parent_id 全缺失），不得补造。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from odin_foundation.io import read_json, read_jsonl
from odin_foundation.random import derive_seed
from odin_foundation.utilities.hashing import sha256_file

REQUIRED_REPORTS = (
    "build_manifest.json", "source_data_audit.json", "validation_report.json",
    "verify_report.json", "source_inventory.json",
)


@dataclass
class RealDataset:
    root: Path
    build_manifest: dict[str, Any]
    audit: dict[str, Any]
    validation: dict[str, Any]
    verify: dict[str, Any]
    empirical_baseline: dict[str, Any]
    sampling_recipe: dict[str, Any]
    initial_state_report: dict[str, Any]
    posts: list[dict[str, Any]]
    comments: list[dict[str, Any]]
    users: list[dict[str, Any]]
    interaction_edges: list[dict[str, Any]]
    missing_masks: list[dict[str, Any]]
    daily_activity: list[dict[str, Any]]
    population: list[dict[str, Any]]
    population_opinions: list[dict[str, Any]]
    integrity: dict[str, Any] = field(default_factory=dict)

    @property
    def snapshot_sha256(self) -> str:
        return str(self.build_manifest["source"]["snapshot_sha256"])

    @property
    def data_fingerprint(self) -> str:
        return str(self.build_manifest["data_fingerprint"])

    def gate(self, name: str) -> dict[str, Any]:
        return dict(self.validation.get("gates", {}).get(name, {}))


def _load_json(root: Path, relative: str) -> dict[str, Any]:
    path = root / relative
    if not path.is_file():
        raise FileNotFoundError(f"真实数据输入缺少报告：{path}")
    data = read_json(path)
    if not isinstance(data, dict):
        raise ValueError(f"报告顶层必须是对象：{path}")
    return data


def _load_table(root: Path, name: str) -> list[dict[str, Any]]:
    path = root / "tables" / f"{name}.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"真实数据输入缺少表：{path}")
    return read_jsonl(path)


def verify_output_integrity(root: Path, build_manifest: Mapping[str, Any]) -> dict[str, Any]:
    """按 build_manifest 的输出清单重算 sha256，检测数据漂移。"""
    rows: list[dict[str, Any]] = []
    for entry in build_manifest.get("outputs", []):
        path = root / str(entry["path"])
        exists = path.is_file()
        actual = sha256_file(path) if exists else None
        expected = entry.get("sha256")
        rows.append({
            "path": str(entry["path"]),
            "exists": exists,
            "expected_sha256": expected,
            "actual_sha256": actual,
            "ok": bool(exists and actual == expected),
        })
    bad = [row for row in rows if not row["ok"]]
    return {
        "check_type": "output_integrity",
        "n_declared": len(rows),
        "n_ok": len(rows) - len(bad),
        "n_bad": len(bad),
        "ok": not bad,
        "bad_entries": [row["path"] for row in bad[:20]],
        "rows": rows,
    }


def load_real_dataset(root: str | Path, *, verify_hashes: bool = True) -> RealDataset:
    base = Path(root)
    if not base.is_dir():
        raise FileNotFoundError(f"真实结构化数据目录不存在：{base}")
    build = _load_json(base, "build_manifest.json")
    dataset = RealDataset(
        root=base,
        build_manifest=build,
        audit=_load_json(base, "source_data_audit.json"),
        validation=_load_json(base, "validation_report.json"),
        verify=_load_json(base, "verify_report.json"),
        empirical_baseline=_load_json(base, "baselines/empirical_baseline.json"),
        sampling_recipe=_load_json(base, "population/sampling_recipe.json"),
        initial_state_report=_load_json(base, "population/initial_state_report.json"),
        posts=_load_table(base, "posts"),
        comments=_load_table(base, "comments"),
        users=_load_table(base, "users"),
        interaction_edges=_load_table(base, "interaction_edges"),
        missing_masks=_load_table(base, "missing_masks"),
        daily_activity=_load_table(base, "daily_activity"),
        population=read_jsonl(base / "population" / "population_seed.jsonl"),
        population_opinions=read_jsonl(base / "population" / "population_opinion_states.jsonl"),
    )
    dataset.integrity = (
        verify_output_integrity(base, build) if verify_hashes
        else {"check_type": "output_integrity", "skipped": True, "ok": None}
    )
    return dataset


def gate_report(dataset: RealDataset, config: Mapping[str, Any], line: str) -> dict[str, Any]:
    """G1/G2/G4 与输出完整性；R 线在 G2 未通过时必须明确阻塞。"""
    gates = config["gates"]
    g1 = dataset.gate("G1_data_admission")
    g2 = dataset.gate("G2_projection_validity")
    g4 = dataset.gate("G4_initial_population_calibration")
    integrity = dataset.integrity
    checks = {
        "G1_data_admission": bool(g1.get("ok")),
        "output_integrity": integrity.get("ok") if integrity.get("skipped") is None or not integrity.get("skipped") else None,
        "G2_projection_validity": bool(g2.get("ok")),
        "G4_initial_population_calibration": g4.get("ok"),
    }
    reasons: list[str] = []
    if gates.get("require_G1_data_admission") and not checks["G1_data_admission"]:
        reasons.append("G1 数据准入未通过")
    if gates.get("require_output_integrity") and checks["output_integrity"] is False:
        reasons.append("输出文件哈希与 build_manifest 不一致")
    if line == "R" and gates.get("require_G2_projection_validity_for_R") \
            and not checks["G2_projection_validity"]:
        reasons.append(
            "G2 量化效度未通过：无人工标注与立场投影评测，OpinionState.values 全缺失；"
            "按设计禁止伪造意见后运行 R 线"
        )
    if line == "H":
        reasons.append(
            "H 线为半合成：行为参数来自经验聚合分布，意见初值与内容为显式声明的虚拟设定"
        )
    return {
        "report_type": "odin_experiment.real_gate_report.v1",
        "line": line,
        "track": config["track"],
        "checks": checks,
        "g1_detail": g1,
        "g2_detail": g2,
        "g4_detail": g4,
        "integrity": {
            key: integrity.get(key) for key in
            ("check_type", "n_declared", "n_ok", "n_bad", "ok", "skipped")
        },
        "blocking_reasons": reasons,
        "allow_simulation": line == "H" and checks["G1_data_admission"]
        and checks["output_integrity"] is not False,
        "data_fingerprint": dataset.data_fingerprint,
        "snapshot_sha256": dataset.snapshot_sha256,
        "notes": [
            "真实用户 ID、昵称、平台原始 ID、正文和 URL 不进入结构化输入",
            "收藏/盒电/分享为未观测，不补 0",
            "评论 parent_id 缺失，不补造评论者回复边",
            "模拟互动量标记为 simulated_*，不伪装成真实平台流量",
        ],
    }


def population_subset(dataset: RealDataset, n_agents: int) -> list[dict[str, Any]]:
    if n_agents > len(dataset.population):
        raise ValueError(
            f"请求的 Agent 数 {n_agents} 超过经验校准群体 {len(dataset.population)}"
        )
    return dataset.population[:n_agents]


def behavior_and_dynamics(agent: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    behavior = dict(agent.get("behavior_vector") or {})
    observed = dict(agent.get("behavior_vector_observed_mask") or {})
    for key in list(behavior):
        if observed.get(f"{key}_observed") is False:
            behavior[key] = None
    dynamics = dict(agent.get("dynamics_parameters") or {})
    return behavior, dynamics


def source_stratum_block(agent: Mapping[str, Any]) -> int:
    """群体标签来自可观测的 P2 抽样分层，不臆造社区身份。"""
    order = {"commenter_only": 0, "poster_and_commenter": 1, "poster_only": 2}
    return order.get(str(agent.get("source_stratum")), 0)


def empirical_hotness(
    dataset: RealDataset, n_contents: int, *, master_seed: int, scenario_id: str
) -> dict[int, int]:
    """H 线初始热度：只取可可靠观测的点赞/评论分位数作为校准输入。

    初值是模拟世界的热度参数，不是真实平台流量；来源与口径写入 run_manifest。
    """
    from odin_foundation.random import SeedStream

    dist = dataset.empirical_baseline.get("distributions", {})
    like = dist.get("post_like_count", {})
    quantiles = [float(like.get(key, 0.0)) for key in ("q25", "q50", "q75", "q95")]
    rng = SeedStream(
        derive_seed(master_seed, "empirical-hotness-calibration", scenario_id),
        label="empirical_hotness",
    )
    return {
        index: int(round(quantiles[rng.randrange(len(quantiles))]))
        for index in range(n_contents)
    }


def observed_field_coverage(dataset: RealDataset) -> dict[str, Any]:
    """字段级观测覆盖，供输入效度分析使用（不把缺失当作 0）。"""
    fields = (
        "like_count", "favorite_count", "coin_count", "share_count",
        "comment_count", "comments_collected", "published_at",
    )
    out: dict[str, Any] = {}
    for field_name in fields:
        observed = sum(1 for row in dataset.posts if row.get(field_name) is not None)
        out[field_name] = {
            "n_total": len(dataset.posts),
            "n_observed": observed,
            "coverage": round(observed / len(dataset.posts), 6) if dataset.posts else None,
        }
    return out
