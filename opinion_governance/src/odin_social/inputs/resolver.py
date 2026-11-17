"""配置解析器：把多份配置装配为 :class:`LoadedExperiment`。

对应实施文档 3.3 节的输出结构与 3.5 节的溯源 / 哈希要求。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from odin_social.contracts import (
    DimensionSchema,
    ExperimentConfig,
    IssueSpec,
)

from .config_models import (
    ConfigRef,
    ExperimentConfigFile,
    FeedConfig,
    GovernanceArmRef,
    GovernanceConfigFile,
    InitialOpinionConfig,
    MetricConfig,
    NetworkConfig,
    OpinionConfig,
    PersonaManifestFile,
    PlatformConfig,
    WarningConfig,
)
from .errors import ConfigReferenceError
from .loader import ConfigLoader
from .manifest import (
    InputFileRecord,
    InputManifest,
    canonical_json,
    sha256_file,
    sha256_text,
)
from .validator import validate_config, validate_dimension_consistency


class GovernanceArm(BaseModel):
    """已解析的治理臂：引用信息 + 策略配置。"""

    model_config = ConfigDict(extra="forbid")

    arm_id: str = Field(min_length=1)
    strategy_id: str = Field(min_length=1)
    config: GovernanceConfigFile


class LoadedExperiment(BaseModel):
    """一次实验加载后的结构化对象（实施文档 3.3 节）。"""

    model_config = ConfigDict(extra="forbid")

    experiment_config: ExperimentConfig
    issue_spec: IssueSpec
    dimension_schema: DimensionSchema
    persona_manifest: PersonaManifestFile
    initial_opinion: InitialOpinionConfig
    network_config: NetworkConfig
    platform_config: PlatformConfig
    feed_config: FeedConfig
    opinion_config: OpinionConfig
    metric_config: MetricConfig
    warning_config: WarningConfig
    governance_arms: list[GovernanceArm] = Field(min_length=1)


class ResolvedConfig(BaseModel):
    """解析结果：结构化对象 + 输入 manifest。"""

    model_config = ConfigDict(extra="forbid")

    loaded_experiment: LoadedExperiment
    manifest: InputManifest


class ConfigResolver:
    """从根实验配置出发，解析全部输入并生成 manifest。

    ``project_root`` 用于解析配置中的相对路径；默认取根配置的
    ``configs/experiments/`` 之上两级（即工程根）。
    """

    def __init__(
        self,
        root_config_path: str | Path,
        project_root: str | Path | None = None,
    ) -> None:
        self.root_path = Path(root_config_path).resolve()
        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else self.root_path.parents[2]
        )
        self.loader = ConfigLoader(base_dir=self.project_root)

    def _relative_path(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.project_root)).replace("\\", "/")
        except ValueError:
            return str(path).replace("\\", "/")

    def _record(
        self,
        logical_name: str,
        path: str | Path,
        ref: ConfigRef | None = None,
        version: str | None = None,
    ) -> InputFileRecord:
        resolved = self.loader.resolve_path(path)
        return InputFileRecord(
            logical_name=logical_name,
            path=self._relative_path(resolved),
            version=version if version is not None else (ref.version if ref else None),
            sha256=sha256_file(resolved),
            size_bytes=resolved.stat().st_size,
            source=ref.source if ref else "local_file",
        )

    def _load(
        self,
        logical_name: str,
        ref: ConfigRef,
        model: type[BaseModel],
    ) -> tuple[dict[str, Any], Any, InputFileRecord]:
        """加载、校验一份配置，并返回原始数据、对象与溯源记录。"""
        data = self.loader.load_file(ref.path)
        obj = validate_config(model, data, logical_name=logical_name)  # type: ignore[arg-type]
        version = getattr(obj, "schema_version", None)
        record = self._record(logical_name, ref.path, ref, version)
        return data, obj, record

    def resolve(self) -> ResolvedConfig:
        """执行完整解析。"""
        root_data = self.loader.load_file(self.root_path)
        root_cfg = validate_config(
            ExperimentConfigFile, root_data, logical_name="experiment_config"
        )
        files: list[InputFileRecord] = [
            self._record("experiment_config", self.root_path, version=root_cfg.schema_version)
        ]
        hash_payload: dict[str, Any] = {"experiment_config": root_data}

        dimension_data, dimension_schema, rec = self._load(
            "dimension_schema", root_cfg.dimension_schema, DimensionSchema
        )
        files.append(rec)
        hash_payload["dimension_schema"] = dimension_data

        issue_data, issue_spec, rec = self._load(
            "issue_spec", root_cfg.issue_spec, IssueSpec
        )
        files.append(rec)
        hash_payload["issue_spec"] = issue_data

        persona_data, persona_manifest, rec = self._load(
            "persona_manifest", root_cfg.persona_library, PersonaManifestFile
        )
        files.append(rec)
        hash_payload["persona_manifest"] = persona_data

        initial_data, initial_config, rec = self._load(
            "initial_opinion", root_cfg.initial_opinion, InitialOpinionConfig
        )
        files.append(rec)
        hash_payload["initial_opinion"] = initial_data

        network_data, network_config, rec = self._load(
            "network_config", root_cfg.network, NetworkConfig
        )
        files.append(rec)
        hash_payload["network_config"] = network_data

        platform_data, platform_config, rec = self._load(
            "platform_config", root_cfg.platform, PlatformConfig
        )
        files.append(rec)
        hash_payload["platform_config"] = platform_data

        feed_data, feed_config, rec = self._load("feed_config", root_cfg.feed, FeedConfig)
        files.append(rec)
        hash_payload["feed_config"] = feed_data

        opinion_data, opinion_config, rec = self._load(
            "opinion_config", root_cfg.opinion, OpinionConfig
        )
        files.append(rec)
        hash_payload["opinion_config"] = opinion_data

        metric_data, metric_config, rec = self._load(
            "metric_config", root_cfg.metrics, MetricConfig
        )
        files.append(rec)
        hash_payload["metric_config"] = metric_data

        warning_data, warning_config, rec = self._load(
            "warning_config", root_cfg.warning, WarningConfig
        )
        files.append(rec)
        hash_payload["warning_config"] = warning_data

        governance_arms: list[GovernanceArm] = []
        governance_payload: dict[str, Any] = {}
        for arm_ref in root_cfg.governance.arms:
            arm_data, strategy_config, rec = self._load_governance_arm(arm_ref)
            files.append(rec)
            governance_payload[arm_ref.arm_id] = arm_data
            governance_arms.append(
                GovernanceArm(
                    arm_id=arm_ref.arm_id,
                    strategy_id=arm_ref.strategy_id,
                    config=strategy_config,
                )
            )
        hash_payload["governance_arms"] = governance_payload

        validate_dimension_consistency(
            dimension_schema, issue_spec, opinion_config, initial_config
        )

        experiment_fields = set(ExperimentConfig.model_fields)
        experiment_config = ExperimentConfig.model_validate(
            {key: value for key, value in root_data.items() if key in experiment_fields}
        )

        loaded = LoadedExperiment(
            experiment_config=experiment_config,
            issue_spec=issue_spec,
            dimension_schema=dimension_schema,
            persona_manifest=persona_manifest,
            initial_opinion=initial_config,
            network_config=network_config,
            platform_config=platform_config,
            feed_config=feed_config,
            opinion_config=opinion_config,
            metric_config=metric_config,
            warning_config=warning_config,
            governance_arms=governance_arms,
        )

        manifest = InputManifest(
            experiment_id=root_cfg.experiment_id,
            project_root=str(self.project_root).replace("\\", "/"),
            files=files,
            config_hash=sha256_text(canonical_json(hash_payload)),
        )
        return ResolvedConfig(loaded_experiment=loaded, manifest=manifest)

    def _load_governance_arm(
        self, arm_ref: GovernanceArmRef
    ) -> tuple[dict[str, Any], GovernanceConfigFile, InputFileRecord]:
        data = self.loader.load_file(arm_ref.path)
        strategy_config = validate_config(
            GovernanceConfigFile, data, logical_name=f"governance[{arm_ref.arm_id}]"
        )
        if arm_ref.strategy_id != strategy_config.strategy_id:
            raise ConfigReferenceError(
                f"治理臂 {arm_ref.arm_id} 声明 strategy_id='{arm_ref.strategy_id}'，"
                f"但配置文件中为 '{strategy_config.strategy_id}'"
            )
        record = self._record(
            f"governance[{arm_ref.arm_id}]",
            arm_ref.path,
            arm_ref,
            getattr(strategy_config, "schema_version", None),
        )
        return data, strategy_config, record


def load_experiment(
    root_config_path: str | Path,
    project_root: str | Path | None = None,
) -> ResolvedConfig:
    """便捷入口：加载一套实验配置。"""
    return ConfigResolver(root_config_path, project_root).resolve()
