"""校验结果容器：结构化问题列表，可分级、可序列化、可批量抛错。"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from ..utilities.errors import ValidationError

__all__ = ["ERROR", "WARNING", "ValidationIssue", "ValidationReport"]

ERROR = "error"
WARNING = "warning"


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    path: str = ""
    severity: str = ERROR

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "path": self.path,
            "severity": self.severity,
        }

    def __str__(self) -> str:
        prefix = f"{self.path}: " if self.path else ""
        return f"[{self.severity}/{self.code}] {prefix}{self.message}"


@dataclass
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)

    def add(
        self,
        code: str,
        message: str,
        *,
        path: str = "",
        severity: str = ERROR,
    ) -> ValidationIssue:
        issue = ValidationIssue(code=code, message=message, path=path, severity=severity)
        self.issues.append(issue)
        return issue

    def error(self, code: str, message: str, *, path: str = "") -> ValidationIssue:
        return self.add(code, message, path=path, severity=ERROR)

    def warn(self, code: str, message: str, *, path: str = "") -> ValidationIssue:
        return self.add(code, message, path=path, severity=WARNING)

    def extend(self, issues: Iterable[ValidationIssue]) -> None:
        self.issues.extend(issues)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == ERROR]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == WARNING]

    @property
    def ok(self) -> bool:
        return not self.errors

    def raise_for_errors(self) -> ValidationReport:
        if self.errors:
            preview = "; ".join(str(issue) for issue in self.errors[:5])
            more = f"（另有 {len(self.errors) - 5} 条）" if len(self.errors) > 5 else ""
            raise ValidationError(
                f"数据校验失败：{len(self.errors)} 条错误：{preview}{more}",
                issues=self.errors,
            )
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "n_errors": len(self.errors),
            "n_warnings": len(self.warnings),
            "issues": [issue.to_dict() for issue in self.issues],
        }

    def summary(self) -> str:
        return f"errors={len(self.errors)} warnings={len(self.warnings)}"
