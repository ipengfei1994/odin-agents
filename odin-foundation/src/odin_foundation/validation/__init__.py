"""字段、范围、引用、时序、完整性校验与数据质量报告。"""
from .core import ERROR, WARNING, ValidationIssue, ValidationReport
from .jsonschema_bridge import (
    list_schemas,
    load_schema,
    schema_index,
    schema_root,
    validate_instance,
)
from .quality import QualityReport, dataset_quality_report, report_from_validation
from .rules import (
    check_schema_version,
    check_unique_ids,
    check_vector,
    validate_all,
    validate_bundle,
    validate_record,
)

__all__ = [
    "ERROR",
    "WARNING",
    "QualityReport",
    "ValidationIssue",
    "ValidationReport",
    "check_schema_version",
    "check_unique_ids",
    "check_vector",
    "dataset_quality_report",
    "list_schemas",
    "load_schema",
    "report_from_validation",
    "schema_index",
    "schema_root",
    "validate_all",
    "validate_bundle",
    "validate_instance",
    "validate_record",
]
