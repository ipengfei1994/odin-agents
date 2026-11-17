"""M05：社媒内容与行动执行。

典型用法::

    state = PlatformState()
    log = PlatformEventStore()
    executor = PlatformActionExecutor(
        config, experiment_id="exp", known_agent_ids=["a1", "a2"],
        state=state, event_store=log,
    )
    result = executor.execute(PlatformAction(...), round=0, issue_id="issue-1")

原始动作可通过 ``log.original_action(result.event.source_action_id)`` 取回；
follow / unfollow 的结果在 ``result.event.follow_event`` 中，需由 M04 应用。
"""

from .action_executor import PlatformActionExecutor
from .action_models import ActionExecution, EventStatus, PlatformEvent
from .action_validator import ValidationResult, current_follow_targets, validate_action
from .content_models import (
    Comment,
    ContentObject,
    ContentRecord,
    LikeEvent,
    Post,
    QuotePost,
    Repost,
)
from .event_store import PlatformEventStore
from .ids import stable_id
from .platform_state import PlatformState

__all__ = [
    "ContentObject",
    "ContentRecord",
    "Post",
    "Comment",
    "Repost",
    "QuotePost",
    "LikeEvent",
    "EventStatus",
    "PlatformEvent",
    "ActionExecution",
    "ValidationResult",
    "PlatformState",
    "PlatformEventStore",
    "PlatformActionExecutor",
    "stable_id",
    "current_follow_targets",
    "validate_action",
]
