"""M05：由业务字段生成确定性 ID，不依赖时间戳或 UUID。"""

from __future__ import annotations

from odin_social.inputs.manifest import canonical_json, sha256_text


def stable_id(prefix: str, *parts: object) -> str:
    """按 canonical JSON 计算稳定 ID（与 M03 的 ID 规则保持一致）。"""
    digest = sha256_text(canonical_json(list(parts)))
    return f"{prefix}_{digest[:16]}"


__all__ = ["stable_id"]
