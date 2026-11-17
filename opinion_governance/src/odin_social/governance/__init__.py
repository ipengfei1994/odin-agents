"""M10：多策略治理与执行（Sprint 5）。

典型用法::

    setup = load_governance_setup("configs/governance/loop_config.yaml", project_root=root)
    policy = setup.policy("exposure_diversification")
    result = run_governance_loop(
        simulation.timeseries,
        warning_config=loaded.warning_config,
        policy=policy,
        fallback_policy=setup.policy(setup.loop.fallback_policy_id),
        effective_offset=setup.loop.effective_offset,
        feed_inputs=feed_inputs,
    )
    assert result.completion_flag   # 环境变量变化并影响后续 Feed / 曝光

治理动作与普通 Agent 的 ``action_space`` 分离，不写回 Persona 或意见数值。
"""

from .config import (
    DEFAULT_LOOP_CONFIG,
    GovernanceSetup,
    load_governance_setup,
)
from .environment import (
    EnvironmentPatch,
    FeedEnvironment,
    GovernanceEnvironment,
    NetworkEnvironment,
    apply_patch,
    restore_patch,
)
from .executor import GovernanceExecutor
from .feedback import (
    FeedbackObservation,
    FeedbackRecord,
    compute_feedback,
    cross_group_exposure_rate,
)
from .loop import (
    EnvironmentSnapshot,
    FeedInputs,
    FeedRoundSummary,
    GovernanceRunResult,
    build_demo_contents,
    run_governance_from_experiment,
    run_governance_loop,
)
from .models import (
    ACTION_STATUSES,
    ActionExecutionRecord,
    GovernanceActionLog,
    GovernancePlan,
    StatusTransition,
)
from .policies import (
    POLICY_CLASSES,
    BridgeContactPolicy,
    ExposureDiversificationPolicy,
    GovernanceObservation,
    GovernancePolicy,
    NoOpPolicy,
    PlanValidation,
    PolicyConfigError,
    PolicyPlanPayload,
    UnknownPolicyError,
    build_policies,
    create_policy,
)

__all__ = [
    "DEFAULT_LOOP_CONFIG",
    "GovernanceSetup",
    "load_governance_setup",
    "GovernanceEnvironment",
    "FeedEnvironment",
    "NetworkEnvironment",
    "EnvironmentPatch",
    "apply_patch",
    "restore_patch",
    "GovernancePlan",
    "ActionExecutionRecord",
    "StatusTransition",
    "GovernanceActionLog",
    "ACTION_STATUSES",
    "GovernanceObservation",
    "PlanValidation",
    "PolicyPlanPayload",
    "GovernancePolicy",
    "NoOpPolicy",
    "ExposureDiversificationPolicy",
    "BridgeContactPolicy",
    "POLICY_CLASSES",
    "PolicyConfigError",
    "UnknownPolicyError",
    "create_policy",
    "build_policies",
    "GovernanceExecutor",
    "FeedbackObservation",
    "FeedbackRecord",
    "compute_feedback",
    "cross_group_exposure_rate",
    "FeedInputs",
    "FeedRoundSummary",
    "EnvironmentSnapshot",
    "GovernanceRunResult",
    "build_demo_contents",
    "run_governance_loop",
    "run_governance_from_experiment",
]
