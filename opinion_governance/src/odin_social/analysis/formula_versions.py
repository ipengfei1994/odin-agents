"""M08：指标公式版本记录（Sprint 4 专文 §5）。

公式、归一化、缺失值处理、群体定义或默认参数发生不兼容变化时，
必须追加一个新的语义化版本，而不是覆盖既有记录。
历史指标结果保存当时的 ``formula_ref`` / ``version`` 与版本清单快照。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

FORMULA_SPECS: dict[str, dict[str, str]] = {
    "dimension_variance": {
        "version": "1.0.0",
        "formula_ref": "formula/dimension_variance/v1",
        "formula": "mu_k = mean_i x_ik; V_k = mean_i (x_ik - mu_k)^2 (ddof=0); "
                   "V_multi = sum_k omega_k V_k",
        "normalization": "无重缩放；范围与量纲来自 DimensionSchema",
        "change_note": "Sprint 4 初始版本：固定总体方差（ddof=0）口径",
    },
    "opinion_std": {
        "version": "1.0.0",
        "formula_ref": "formula/opinion_std/v1",
        "formula": "SD_k = sqrt(V_k); SD_multi = sum_k omega_k SD_k",
        "normalization": "无重缩放；基于 ddof=0 的总体方差",
        "change_note": "Sprint 4 初始版本",
    },
    "group_between_variance": {
        "version": "1.0.0",
        "formula_ref": "formula/group_between_variance/v1",
        "formula": "B_k = sum_g (N_g/N)(mu_gk - mu_k)^2; "
                   "W_k = sum_g (N_g/N) V_gk; ratio_k = B_k/(B_k+W_k)",
        "normalization": "群体标签必须来自实验设定；无事后按意见划组",
        "change_note": "Sprint 4 初始版本：组间/组内方差并列输出",
    },
    "group_center_distance": {
        "version": "1.0.0",
        "formula_ref": "formula/group_center_distance/v1",
        "formula": "d_ab = sqrt(sum_k omega_k (mu_ak - mu_bk)^2); "
                   "输出 max/mean 组间中心距离与逐维最大差",
        "normalization": "维度权重归一化 sum_k omega_k = 1",
        "change_note": "Sprint 4 初始版本",
    },
    "cross_group_edge_ratio": {
        "version": "1.0.0",
        "formula_ref": "formula/cross_group_edge_ratio/v1",
        "formula": "R_cross = |{(i,j) in E: g_i != g_j}| / |E|; "
                   "R_cross^w = sum w_ij 1[g_i != g_j] / sum w_ij",
        "normalization": "仅使用 follow 边的 active 记录，不合并其它关系",
        "change_note": "Sprint 4 初始版本：网络分隔与意见差异分开记录",
    },
    "edge_opinion_distance": {
        "version": "1.0.0",
        "formula_ref": "formula/edge_opinion_distance/v1",
        "formula": "D_edge,k = mean_{(i,j) in E} |x_ik - x_jk|; "
                   "D_edge = sum_k omega_k D_edge,k",
        "normalization": "按边数平均；分维度输出",
        "change_note": "Sprint 4 初始版本",
    },
    "modularity": {
        "version": "1.0.0",
        "formula_ref": "formula/modularity/v1",
        "formula": "Q = (1/2m) sum_ij (A_ij - k_i k_j / 2m) 1[g_i = g_j]",
        "normalization": "把 follow 边投影为无向加权图；社区来自实验群体标签",
        "change_note": "Sprint 4 初始版本：模块度属于网络分隔，不等同意见极化",
    },
    "distribution_shape": {
        "version": "1.0.0",
        "formula_ref": "formula/distribution_shape/v1",
        "formula": "skew = m3/m2^(3/2); excess kurtosis = m4/m2^2 - 3; "
                   "BC = (skew^2+1)/(kurtosis_excess+3(N-1)^2/((N-2)(N-3))); "
                   "peak_count 为平滑直方图局部极大数（启发式诊断）",
        "normalization": "偏度/峰度/BC 逐维计算；小样本与边界截断需谨慎解释",
        "change_note": "Sprint 4 初始版本：分布形态诊断，不是双峰显著性检验",
    },
    "polarization_score": {
        "version": "1.0.0",
        "formula_ref": "formula/polarization_score/v1",
        "formula": "z_m = (M_m - mu_m,ref)/sigma_m,ref; "
                   "P_composite = sum_m alpha_m z_m, sum alpha_m = 1",
        "normalization": "参考均值/标准差与权重必须来自配置中的固定基线，禁止每轮重算",
        "change_note": "Sprint 4 初始版本：谨慎使用的综合对照分数，非唯一极化结论",
    },
}


class FormulaVersionConflict(ValueError):
    """试图覆盖已有公式版本。"""


class FormulaVersion(BaseModel):
    """一条指标公式版本记录。"""

    model_config = ConfigDict(extra="forbid")

    metric_id: str = Field(min_length=1)
    version: str = Field(min_length=1, pattern=r"^\d+\.\d+\.\d+$")
    formula_ref: str = Field(min_length=1)
    formula: str = Field(min_length=1)
    normalization: str = ""
    parameters: dict[str, Any] = Field(default_factory=dict)
    implementation_commit: str | None = None
    effective_from: str = Field(min_length=1)
    change_note: str = ""


def version_key(version: str) -> tuple[int, int, int]:
    """语义化版本排序键，避免 1.10.0 被字符串排序排在 1.2.0 之前。"""
    parts = version.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return (0, 0, 0)
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def formula_version(metric_id: str) -> str:
    return FORMULA_SPECS[metric_id]["version"]


def formula_reference(metric_id: str) -> str:
    return FORMULA_SPECS[metric_id]["formula_ref"]


def default_formula_records(
    *,
    effective_from: str | None = None,
    implementation_commit: str | None = None,
) -> list[FormulaVersion]:
    """构造 Sprint 4 内置指标的 1.0.0 版本记录。"""
    day = effective_from or date.today().isoformat()
    return [
        FormulaVersion(
            metric_id=metric_id,
            version=spec["version"],
            formula_ref=spec["formula_ref"],
            formula=spec["formula"],
            normalization=spec["normalization"],
            implementation_commit=implementation_commit,
            effective_from=day,
            change_note=spec["change_note"],
        )
        for metric_id, spec in FORMULA_SPECS.items()
    ]


class FormulaVersionRegistry:
    """append-only 的公式版本库：同版本不可改写，只允许追加新版本。"""

    def __init__(self, records: list[FormulaVersion] | None = None) -> None:
        self._records: dict[tuple[str, str], FormulaVersion] = {}
        for record in records or []:
            self.register(record)

    @classmethod
    def with_defaults(cls, **kwargs: Any) -> "FormulaVersionRegistry":
        return cls(default_formula_records(**kwargs))

    def register(self, record: FormulaVersion) -> FormulaVersion:
        key = (record.metric_id, record.version)
        existing = self._records.get(key)
        if existing is not None:
            if existing.model_dump() == record.model_dump():
                return existing
            raise FormulaVersionConflict(
                f"公式版本 {record.metric_id}@{record.version} 已存在且内容不同；"
                "历史版本不可覆盖，请追加新版本"
            )
        self._records[key] = record
        return record

    def get(self, metric_id: str, version: str) -> FormulaVersion:
        record = self._records.get((metric_id, version))
        if record is None:
            raise KeyError(f"未登记的公式版本: {metric_id}@{version}")
        return record

    def versions(self, metric_id: str) -> list[str]:
        return sorted(
            (version for mid, version in self._records if mid == metric_id),
            key=version_key,
        )

    def latest(self, metric_id: str) -> FormulaVersion:
        versions = self.versions(metric_id)
        if not versions:
            raise KeyError(f"指标 {metric_id} 没有公式版本记录")
        return self.get(metric_id, versions[-1])

    def history(self, metric_id: str) -> list[FormulaVersion]:
        return [self.get(metric_id, version) for version in self.versions(metric_id)]

    def records_for(self, metric_ids: list[str]) -> list[FormulaVersion]:
        wanted = set(metric_ids)
        return [
            self._records[key]
            for key in sorted(self._records)
            if key[0] in wanted
        ]

    def all_records(self) -> list[FormulaVersion]:
        return [self._records[key] for key in sorted(self._records)]

    def to_dict(self) -> list[dict[str, Any]]:
        return [record.model_dump(mode="json") for record in self.all_records()]

    def save_json(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load_json(cls, path: str | Path) -> "FormulaVersionRegistry":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls([FormulaVersion.model_validate(item) for item in data])


__all__ = [
    "FORMULA_SPECS",
    "FormulaVersion",
    "FormulaVersionConflict",
    "FormulaVersionRegistry",
    "default_formula_records",
    "formula_version",
    "formula_reference",
]
