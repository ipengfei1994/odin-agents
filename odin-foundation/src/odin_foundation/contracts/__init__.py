"""跨平台数据协议：Canonical Bundle 与通用信封。"""
from .bundle import BUNDLE_ENTITIES, CanonicalBundle
from .envelope import ActionEnvelope, EventEnvelope, envelope_id

__all__ = [
    "BUNDLE_ENTITIES",
    "ActionEnvelope",
    "CanonicalBundle",
    "EventEnvelope",
    "envelope_id",
]
