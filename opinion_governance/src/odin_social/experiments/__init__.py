"""M11：实验调度、状态复制、实验组工厂、种子管理与组间比较。"""

from .arm_comparator import compare_arms, summarize_run
from .arm_factory import Arm, arm_manifest, build_arms, run_id_for
from .config import ArmDesign, ExperimentDesign, load_experiment_design
from .experiment_runner import (
    DEFAULT_DESIGN,
    ExperimentResult,
    dependency_versions,
    resolve_code_commit,
    run_experiment,
    run_experiment_from_workspace,
)
from .scheduler import ArmRunResult, run_arm
from .seed_manager import DERIVATION_RULE, STREAMS, SeedManager, SeedPlan, derive_seed
from .state_forker import (
    ExperimentState,
    StateIsolationError,
    assert_same_baseline,
    clone_state,
    verify_isolation,
)

__all__ = [
    "ExperimentDesign",
    "ArmDesign",
    "load_experiment_design",
    "ExperimentState",
    "clone_state",
    "verify_isolation",
    "assert_same_baseline",
    "StateIsolationError",
    "SeedManager",
    "SeedPlan",
    "derive_seed",
    "STREAMS",
    "DERIVATION_RULE",
    "Arm",
    "build_arms",
    "arm_manifest",
    "run_id_for",
    "ArmRunResult",
    "run_arm",
    "compare_arms",
    "summarize_run",
    "ExperimentResult",
    "run_experiment",
    "run_experiment_from_workspace",
    "resolve_code_commit",
    "dependency_versions",
    "DEFAULT_DESIGN",
]
