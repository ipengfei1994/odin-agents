"""odin-foundation 的定位与统一导出。

本包通过包依赖（或 ``--foundation-src`` / ``ODIN_FOUNDATION_SRC``）使用底座，
不复制任何 Schema / I/O / 随机性实现。底座不可用时给出明确错误，不静默降级。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

_BOOTSTRAPPED = False
_FOUNDATION_ROOT: str | None = None


def ensure_foundation(explicit_src: str | None = None) -> Any:
    """把 odin-foundation 的 src 目录加入 sys.path 并返回该模块。"""
    global _BOOTSTRAPPED, _FOUNDATION_ROOT
    try:
        import odin_foundation  # noqa: F401
        _BOOTSTRAPPED = True
        return odin_foundation
    except ImportError:
        pass

    workspace = Path(__file__).resolve().parents[4]
    candidates = [
        Path(explicit_src) if explicit_src else None,
        Path(os.environ["ODIN_FOUNDATION_SRC"]) if os.environ.get("ODIN_FOUNDATION_SRC") else None,
        workspace / "odin-foundation" / "src",
    ]
    for candidate in candidates:
        if candidate is None:
            continue
        candidate = candidate.resolve()
        if (candidate / "odin_foundation" / "__init__.py").is_file():
            sys.path.insert(0, str(candidate))
            _FOUNDATION_ROOT = str(candidate)
            import importlib

            for name in list(sys.modules):
                if name == "odin_foundation" or name.startswith("odin_foundation."):
                    del sys.modules[name]
            module = importlib.import_module("odin_foundation")
            _BOOTSTRAPPED = True
            return module

    raise RuntimeError(
        "找不到 odin-foundation。请执行 pip install -e <workspace>/odin-foundation，"
        "或使用 --foundation-src <abs>/odin-foundation/src，或设置 ODIN_FOUNDATION_SRC。"
    )


def foundation_root() -> str | None:
    return _FOUNDATION_ROOT


# 模块级导入前完成定位，后续模块可直接 from .foundation import ...
ensure_foundation()

from odin_foundation import __version__ as FOUNDATION_VERSION  # noqa: E402
from odin_foundation.contracts import CanonicalBundle  # noqa: E402
from odin_foundation.experiments.config import config_hash, freeze_config  # noqa: E402
from odin_foundation.experiments.run import make_run_id, repeat_plan  # noqa: E402
from odin_foundation.io.codecs import (  # noqa: E402
    bundle_to_jsonl,
    read_bundle,
    write_bundle,
    write_bundle_jsonl,
)
from odin_foundation.io.jsonio import write_json, write_jsonl  # noqa: E402
from odin_foundation.io.tabular import write_csv  # noqa: E402
from odin_foundation.provenance.lineage import AuditTrail, record_transform  # noqa: E402
from odin_foundation.provenance.models import (  # noqa: E402
    Confidence,
    MissingReason,
    MissingValue,
    Provenance,
    TransformRecord,
)
from odin_foundation.random.seeds import (  # noqa: E402
    SamplingLog,
    SeedStream,
    derive_seed,
    spawn_seeds,
)
from odin_foundation.schemas import (  # noqa: E402
    SCHEMA_VERSION,
    AgentRecord,
    ClaimRecord,
    ContentRecord,
    IssueRecord,
    NetworkEdge,
    OpinionDimension,
    OpinionSpace,
    OpinionState,
    RoleCard,
    RunManifest,
    Snapshot,
)
from odin_foundation.storage.atomic import atomic_write_text  # noqa: E402
from odin_foundation.utilities.hashing import (  # noqa: E402
    canonical_json,
    content_hash,
    sha256_file,
    sha256_text,
)
from odin_foundation.validation.core import ValidationReport  # noqa: E402
from odin_foundation.validation.quality import dataset_quality_report  # noqa: E402
from odin_foundation.validation.rules import validate_bundle  # noqa: E402

__all__ = [
    "FOUNDATION_VERSION",
    "SCHEMA_VERSION",
    "AgentRecord",
    "AuditTrail",
    "CanonicalBundle",
    "ClaimRecord",
    "Confidence",
    "ContentRecord",
    "IssueRecord",
    "MissingReason",
    "MissingValue",
    "NetworkEdge",
    "OpinionDimension",
    "OpinionSpace",
    "OpinionState",
    "Provenance",
    "RoleCard",
    "RunManifest",
    "SamplingLog",
    "SeedStream",
    "Snapshot",
    "TransformRecord",
    "ValidationReport",
    "atomic_write_text",
    "bundle_to_jsonl",
    "canonical_json",
    "config_hash",
    "content_hash",
    "dataset_quality_report",
    "derive_seed",
    "ensure_foundation",
    "foundation_root",
    "freeze_config",
    "make_run_id",
    "read_bundle",
    "record_transform",
    "repeat_plan",
    "sha256_file",
    "sha256_text",
    "spawn_seeds",
    "validate_bundle",
    "write_bundle",
    "write_bundle_jsonl",
    "write_csv",
    "write_json",
    "write_jsonl",
]
