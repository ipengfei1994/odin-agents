"""M06：Feed 候选生成、排序与信息曝光。

典型用法::

    feed = build_feed("a1", contents=state.contents, follow_edges=snapshot.edges,
                      config=feed_config, seed=seed_bundle.feed_sampling, round=0)
    exposures = create_exposures(feed, experiment_id="exp", run_id="r1")
    report = verify_feed_exposure_alignment([feed], exposures)

``FeedView.items`` 的顺序即实际送达顺序；只有进入 items 的内容才会产生曝光。
"""

from .candidate_generator import FeedCandidate, generate_candidates
from .exposure_executor import ExposureRecord, create_exposures
from .exposure_log import (
    AlignmentReport,
    ExposureLog,
    collect_exposures,
    verify_feed_exposure_alignment,
)
from .feed_builder import FeedView, build_feed, build_round_feeds
from .ranking import (
    RANKING_POLICY_VERSION,
    SUPPORTED_POLICIES,
    rank_candidates,
    sample_candidates,
)

__all__ = [
    "FeedCandidate",
    "generate_candidates",
    "FeedView",
    "build_feed",
    "build_round_feeds",
    "sample_candidates",
    "rank_candidates",
    "RANKING_POLICY_VERSION",
    "SUPPORTED_POLICIES",
    "ExposureRecord",
    "create_exposures",
    "collect_exposures",
    "ExposureLog",
    "AlignmentReport",
    "verify_feed_exposure_alignment",
]
