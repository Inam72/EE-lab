"""Deterministic lint registry and structured LintReport runner."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping

from ..patterns import Pattern

Severity = str  # "info" | "warn" | "fail"
LintRuleFn = Callable[
    [Mapping[str, Any], Pattern | None, Mapping[str, Any], Mapping[str, Any]],
    list["LintFinding"],
]


@dataclass(frozen=True)
class LintFinding:
    """One structured lint diagnostic carrying an explicit equation or datasheet reference."""

    rule_id: str
    severity: Severity
    message: str
    reference: str
    value: float | None = None
    limit: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LintReport:
    """Structured JSON-serializable report returned by run_lint()."""

    findings: list[LintFinding] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(f.severity != "fail" for f in self.findings)

    @property
    def fail_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "fail")

    @property
    def warn_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "warn")

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "info")

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "counts": {
                "fail": self.fail_count,
                "warn": self.warn_count,
                "info": self.info_count,
            },
            "findings": [f.to_dict() for f in self.findings],
        }


_REGISTRY: dict[str, LintRuleFn] = {}


def register_rule(rule_id: str) -> Callable[[LintRuleFn], LintRuleFn]:
    """Decorator registering a deterministic lint rule function."""
    def _decorator(fn: LintRuleFn) -> LintRuleFn:
        _REGISTRY[rule_id] = fn
        return fn
    return _decorator


def list_rules() -> list[str]:
    """Return sorted IDs of all registered lint rules."""
    _ensure_rules_loaded()
    return sorted(_REGISTRY.keys())


def _ensure_rules_loaded() -> None:
    if not _REGISTRY:
        from . import rules as _rules  # noqa: F401 - triggers rule registration


def run_lint(
    sim_result: Mapping[str, Any],
    pattern: Pattern | None,
    params: Mapping[str, Any],
    datasheets: Mapping[str, Any],
) -> LintReport:
    """Execute all registered lint rules and return a structured LintReport."""
    _ensure_rules_loaded()
    findings: list[LintFinding] = []
    for rule_id in sorted(_REGISTRY.keys()):
        findings.extend(_REGISTRY[rule_id](sim_result, pattern, params, datasheets))
    return LintReport(findings=findings)


__all__ = [
    "LintFinding",
    "LintReport",
    "LintRuleFn",
    "list_rules",
    "register_rule",
    "run_lint",
]
