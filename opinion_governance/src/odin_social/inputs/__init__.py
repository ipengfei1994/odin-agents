"""M01：输入与配置管理。

统一加载实验输入，校验字段与引用关系，并生成输入 manifest / config_hash。
"""

from .errors import (
    ConfigError,
    ConfigFileNotFoundError,
    ConfigParseError,
    ConfigReferenceError,
    ConfigValidationError,
)
from .loader import ConfigLoader
from .manifest import (
    InputFileRecord,
    InputManifest,
    canonical_json,
    sha256_file,
    sha256_text,
)
from .config_models import (
    ConfigRef,
    BaselineFeatureSpec,
    ExperimentConfigFile,
    FeedConfig,
    GovernanceArmRef,
    GovernanceConfigFile,
    GovernanceLoopConfig,
    GovernanceRefs,
    InitialOpinionConfig,
    MetricConfig,
    NetworkConfig,
    OpinionConfig,
    PersonaManifestFile,
    PlatformConfig,
    PolicyRef,
    RuleCondition,
    WarningConfig,
    WarningRule,
)
from .validator import validate_config, validate_dimension_consistency
from .resolver import (
    ConfigResolver,
    GovernanceArm,
    LoadedExperiment,
    ResolvedConfig,
    load_experiment,
)

__all__ = [
    "ConfigError",
    "ConfigFileNotFoundError",
    "ConfigParseError",
    "ConfigValidationError",
    "ConfigReferenceError",
    "ConfigLoader",
    "InputFileRecord",
    "InputManifest",
    "canonical_json",
    "sha256_file",
    "sha256_text",
    "ConfigRef",
    "GovernanceArmRef",
    "GovernanceRefs",
    "ExperimentConfigFile",
    "PersonaManifestFile",
    "InitialOpinionConfig",
    "NetworkConfig",
    "PlatformConfig",
    "FeedConfig",
    "OpinionConfig",
    "MetricConfig",
    "WarningRule",
    "RuleCondition",
    "BaselineFeatureSpec",
    "WarningConfig",
    "GovernanceConfigFile",
    "PolicyRef",
    "GovernanceLoopConfig",
    "validate_config",
    "validate_dimension_consistency",
    "ConfigResolver",
    "GovernanceArm",
    "LoadedExperiment",
    "ResolvedConfig",
    "load_experiment",
]
