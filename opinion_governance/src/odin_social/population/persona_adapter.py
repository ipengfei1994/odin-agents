"""M02：只读 Persona Library 适配器。

只读取上游导出的 Persona JSONL，计算与上游 ``persona_digest`` 一致的
SHA-256。不 import / 不修改上游 PersonaRecord，不把记忆或意见写回 Persona。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterator, Mapping

from odin_social.contracts import AgentRef
from odin_social.inputs.config_models import PersonaManifestFile
from odin_social.inputs.loader import ConfigLoader
from odin_social.inputs.manifest import sha256_file, sha256_text

PERSONA_SCHEMA_VERSION = "odin.persona.v1"


def iter_persona_records(path: str | Path) -> Iterator[dict[str, Any]]:
    """逐行读取 Persona JSONL。"""
    with Path(path).open("r", encoding="utf-8") as handle:
        for lineno, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno} 不是合法 JSON: {exc}") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"{path}:{lineno} 必须是 JSON 对象")
            yield obj


def _unfreeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _unfreeze(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_unfreeze(item) for item in value]
    return value


def persona_hash(record: Mapping[str, Any]) -> str:
    """与上游 persona_digest 逐字节一致的 SHA-256（保留默认分隔符）。"""
    canonical = json.dumps(_unfreeze(record), ensure_ascii=False, sort_keys=True)
    return sha256_text(canonical)


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


class PersonaAdapter:
    """Persona Library 的只读视图 + 哈希登记。"""

    def __init__(
        self,
        manifest: PersonaManifestFile,
        project_root: str | Path | None = None,
        *,
        verify_hashes: bool = True,
    ) -> None:
        loader = ConfigLoader(base_dir=project_root)
        self.library_path = loader.resolve_path(manifest.library_path)
        if not self.library_path.is_file():
            raise FileNotFoundError(f"Persona Library 不存在: {self.library_path}")

        records = list(iter_persona_records(self.library_path))
        if not records:
            raise ValueError("Persona Library 为空")

        self._records: dict[str, Mapping[str, Any]] = {}
        self._hashes: dict[str, str] = {}
        for record in records:
            agent_id = str(record.get("agent_id", ""))
            if not agent_id:
                raise ValueError("Persona 记录缺少 agent_id")
            if agent_id in self._records:
                raise ValueError(f"Persona Library 中 agent_id 重复: {agent_id}")
            if record.get("schema_version") != PERSONA_SCHEMA_VERSION:
                raise ValueError(
                    f"agent {agent_id} 的 schema_version 不是 {PERSONA_SCHEMA_VERSION}"
                )
            self._records[agent_id] = _freeze(record)
            self._hashes[agent_id] = persona_hash(record)

        self.library_sha256 = sha256_file(self.library_path)
        self._refs = self._build_refs(manifest)
        if verify_hashes:
            self.verify_manifest(manifest)

    def _build_refs(self, manifest: PersonaManifestFile) -> dict[str, AgentRef]:
        if manifest.agents:
            return {ref.agent_id: ref for ref in manifest.agents}
        return {
            agent_id: AgentRef(
                agent_id=agent_id,
                persona_hash=self._hashes[agent_id],
                persona_schema_version=PERSONA_SCHEMA_VERSION,
            )
            for agent_id in self.agent_ids()
        }

    def verify_manifest(self, manifest: PersonaManifestFile) -> None:
        """校验 manifest 登记的 Library 与每个 Persona 哈希。"""
        if manifest.library_sha256 and manifest.library_sha256.lower() != self.library_sha256:
            raise ValueError(
                f"Persona Library 哈希不匹配: manifest={manifest.library_sha256}, "
                f"实际={self.library_sha256}"
            )
        for ref in manifest.agents:
            if ref.agent_id not in self._hashes:
                raise ValueError(f"manifest 中的 agent 不在 Persona Library 中: {ref.agent_id}")
            actual = self._hashes[ref.agent_id]
            if ref.persona_hash.lower() != actual:
                raise ValueError(f"agent {ref.agent_id} 的 persona_hash 与 Library 不一致")
            declared_version = str(dict(self._records[ref.agent_id]).get("schema_version", ""))
            if ref.persona_schema_version != declared_version:
                raise ValueError(
                    f"agent {ref.agent_id} 的 persona_schema_version "
                    f"{ref.persona_schema_version} 与记录 {declared_version} 不一致"
                )

    def agent_ids(self) -> list[str]:
        return sorted(self._records)

    def agent_refs(self) -> list[AgentRef]:
        """返回引用的副本，避免运行期代码改动 manifest 中的哈希。"""
        return [self._refs[agent_id].model_copy(deep=True) for agent_id in self.agent_ids()]

    def load_persona(self, agent_id: str) -> Mapping[str, Any]:
        """返回只读 Persona 记录；调用方不能写回。"""
        try:
            return self._records[agent_id]
        except KeyError as exc:
            raise KeyError(f"未知 agent_id: {agent_id}") from exc

    def persona_hash(self, agent_id: str) -> str:
        try:
            return self._hashes[agent_id]
        except KeyError as exc:
            raise KeyError(f"未知 agent_id: {agent_id}") from exc

    def verify_unchanged(self) -> bool:
        """重新计算哈希，确认只读视图未被改写。"""
        return all(persona_hash(dict(record)) == self._hashes[agent_id]
                   for agent_id, record in self._records.items())


__all__ = ["PERSONA_SCHEMA_VERSION", "PersonaAdapter", "iter_persona_records", "persona_hash"]
