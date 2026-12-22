"""Schema validation, secret linting, and sanitized .env.example generation."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .parser import ParsedEnv

VALID_TYPES: frozenset[str] = frozenset({"str", "int", "float", "bool", "url", "email", "port"})
BOOL_VALUES: frozenset[str] = frozenset({"true", "false", "1", "0", "yes", "no", "on", "off"})

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_SECRET_KEY_TOKENS: tuple[str, ...] = (
    "SECRET",
    "TOKEN",
    "PASSWORD",
    "PASSWD",
    "PWD",
    "API_KEY",
    "APIKEY",
    "ACCESS_KEY",
    "PRIVATE_KEY",
    "CLIENT_SECRET",
    "AUTH",
    "CREDENTIAL",
    "SIGNING_KEY",
)

_WEAK_SECRET_VALUES: frozenset[str] = frozenset(
    {
        "secret",
        "password",
        "changeme",
        "change_me",
        "change-me",
        "replace_me",
        "replace-me",
        "placeholder",
        "example",
        "dummy",
        "test",
        "testing",
        "default",
        "todo",
        "fixme",
        "admin",
        "root",
        "1234",
        "12345",
        "123456",
        "12345678",
        "qwerty",
        "abc123",
        "xxxx",
        "xxxxxxxx",
    }
)

_PLACEHOLDER_RE = re.compile(
    r"^(<.+>|\[.+\]|your[_-].+|change[_-]?me.*|replace[_-]?me.*|xxx+|todo.*)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ValidationIssue:
    """Single error or warning produced during validation."""

    severity: str  # "error" | "warning"
    code: str
    message: str
    key: str | None = None
    line: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ValidationReport:
    """Full validation report for a parsed .env file."""

    issues: list[ValidationIssue] = field(default_factory=list)
    checked_keys: int = 0

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def is_valid(self) -> bool:
        return len(self.errors) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.is_valid,
            "checked_keys": self.checked_keys,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [i.to_dict() for i in self.issues],
        }


def load_schema(path: str | Path) -> dict[str, dict[str, Any]]:
    """Load a JSON schema dictionary mapping env variable names to rules."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Schema root must be a JSON object mapping variable names to rule objects")
    for key, rules in data.items():
        if not isinstance(rules, dict):
            raise ValueError(f"Schema entry for '{key}' must be a JSON object")
        var_type = rules.get("type", "str")
        if var_type not in VALID_TYPES:
            raise ValueError(
                f"Invalid type '{var_type}' for '{key}'. Expected one of: {', '.join(sorted(VALID_TYPES))}"
            )
    return data


def _looks_like_secret_key(key: str) -> bool:
    upper = key.upper()
    return any(tok in upper for tok in _SECRET_KEY_TOKENS)


def _is_weak_or_placeholder(value: str) -> str | None:
    stripped = value.strip()
    if not stripped:
        return None
    lower = stripped.lower()
    if lower in _WEAK_SECRET_VALUES or _PLACEHOLDER_RE.match(stripped):
        return "uses a weak or placeholder secret value"
    if len(stripped) < 8:
        return f"secret value is shorter than 8 characters (length {len(stripped)})"
    return None


def _validate_type(key: str, value: str, var_type: str, rules: dict[str, Any], line: int | None) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    numeric_val: float | None = None

    if var_type == "int":
        try:
            numeric_val = float(int(value))
        except ValueError:
            issues.append(
                ValidationIssue("error", "INVALID_INT", f"{key}: expected integer, got {value!r}", key, line)
            )
            return issues
    elif var_type == "float":
        try:
            numeric_val = float(value)
        except ValueError:
            issues.append(
                ValidationIssue("error", "INVALID_FLOAT", f"{key}: expected float, got {value!r}", key, line)
            )
            return issues
    elif var_type == "bool":
        if value.lower() not in BOOL_VALUES:
            issues.append(
                ValidationIssue("error", "INVALID_BOOL", f"{key}: expected boolean, got {value!r}", key, line)
            )
            return issues
    elif var_type == "port":
        try:
            port_num = int(value)
        except ValueError:
            issues.append(
                ValidationIssue("error", "INVALID_PORT", f"{key}: expected port integer, got {value!r}", key, line)
            )
            return issues
        if not (1 <= port_num <= 65535):
            issues.append(
                ValidationIssue(
                    "error",
                    "PORT_OUT_OF_RANGE",
                    f"{key}: port {port_num} must be between 1 and 65535",
                    key,
                    line,
                )
            )
            return issues
        numeric_val = float(port_num)
    elif var_type == "url":
        parsed = urlparse(value)
        if not parsed.scheme or not parsed.netloc:
            issues.append(
                ValidationIssue("error", "INVALID_URL", f"{key}: expected valid URL with scheme and host", key, line)
            )
            return issues
    elif var_type == "email":
        if not _EMAIL_RE.match(value):
            issues.append(
                ValidationIssue("error", "INVALID_EMAIL", f"{key}: expected valid email address, got {value!r}", key, line)
            )
            return issues

    if numeric_val is not None:
        if "min" in rules and numeric_val < float(rules["min"]):
            issues.append(
                ValidationIssue("error", "BELOW_MIN", f"{key}: value {value} is less than min {rules['min']}", key, line)
            )
        if "max" in rules and numeric_val > float(rules["max"]):
            issues.append(
                ValidationIssue("error", "ABOVE_MAX", f"{key}: value {value} exceeds max {rules['max']}", key, line)
            )

    if "choices" in rules:
        allowed = [str(c) for c in rules["choices"]]
        if value not in allowed:
            issues.append(
                ValidationIssue(
                    "error",
                    "INVALID_CHOICE",
                    f"{key}: value {value!r} not in allowed choices {allowed}",
                    key,
                    line,
                )
            )

    if "regex" in rules:
        if not re.search(str(rules["regex"]), value):
            issues.append(
                ValidationIssue(
                    "error",
                    "REGEX_MISMATCH",
                    f"{key}: value does not match pattern {rules['regex']!r}",
                    key,
                    line,
                )
            )

    return issues


def validate_env(
    parsed: ParsedEnv,
    schema: dict[str, dict[str, Any]] | None = None,
    *,
    strict: bool = False,
) -> ValidationReport:
    """Validate a parsed .env file for syntax, duplicates, schema rules, and secret hygiene."""
    issues: list[ValidationIssue] = []

    for err in parsed.syntax_errors:
        issues.append(
            ValidationIssue(
                severity="error",
                code="SYNTAX_ERROR",
                message=f"Line {err.line}: {err.message}",
                line=err.line,
            )
        )

    for key, first_line, dup_line in parsed.duplicates:
        issues.append(
            ValidationIssue(
                severity="error",
                code="DUPLICATE_KEY",
                message=f"Duplicate key '{key}' on line {dup_line} (first defined on line {first_line})",
                key=key,
                line=dup_line,
            )
        )

    last_line_by_key = {entry.key: entry.line for entry in parsed.entries}
    schema_map = schema or {}

    # Schema checks
    for key, rules in schema_map.items():
        required = bool(rules.get("required", False))
        val = parsed.values.get(key)
        line = last_line_by_key.get(key)

        if val is None or val == "":
            if required:
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="MISSING_REQUIRED",
                        message=f"Missing required variable '{key}'",
                        key=key,
                        line=line,
                    )
                )
            continue

        var_type = str(rules.get("type", "str"))
        issues.extend(_validate_type(key, val, var_type, rules, line))

    # Strict unknown key checks
    if strict and schema_map:
        for key, line in last_line_by_key.items():
            if key not in schema_map:
                issues.append(
                    ValidationIssue(
                        severity="warning",
                        code="UNKNOWN_KEY",
                        message=f"Variable '{key}' is not defined in schema",
                        key=key,
                        line=line,
                    )
                )

    # Weak/placeholder secret checks
    for key, val in parsed.values.items():
        rules = schema_map.get(key, {})
        is_secret = bool(rules.get("secret", False)) or _looks_like_secret_key(key)
        if not is_secret:
            continue
        reason = _is_weak_or_placeholder(val)
        if reason:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="WEAK_SECRET",
                    message=f"Variable '{key}' {reason}",
                    key=key,
                    line=last_line_by_key.get(key),
                )
            )

    return ValidationReport(issues=issues, checked_keys=len(parsed.values))


def _sanitized_placeholder(key: str, var_type: str, is_secret: bool) -> str:
    if is_secret:
        return f"your-{key.lower().replace('_', '-')}-here"
    defaults = {
        "port": "8080",
        "int": "0",
        "float": "0.0",
        "bool": "false",
        "url": "https://example.com",
        "email": "admin@example.com",
        "str": "",
    }
    return defaults.get(var_type, "")


def generate_env_example(
    parsed: ParsedEnv,
    schema: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Generate a sanitized .env.example template from parsed entries and optional schema."""
    schema_map = schema or {}
    ordered_keys: list[str] = []
    seen: set[str] = set()

    for entry in parsed.entries:
        if entry.key not in seen:
            seen.add(entry.key)
            ordered_keys.append(entry.key)
    for key in schema_map:
        if key not in seen:
            seen.add(key)
            ordered_keys.append(key)

    lines: list[str] = [
        "# Generated sanitized .env.example",
        "# Copy to .env and fill in environment-specific values.",
        "",
    ]

    for key in ordered_keys:
        rules = schema_map.get(key, {})
        var_type = str(rules.get("type", "str"))
        is_secret = bool(rules.get("secret", False)) or _looks_like_secret_key(key)
        desc = rules.get("description")
        if desc:
            req_tag = " (required)" if rules.get("required") else ""
            lines.append(f"# {desc}{req_tag} [{var_type}]")

        if is_secret:
            out_val = _sanitized_placeholder(key, var_type, is_secret=True)
        elif "default" in rules:
            out_val = str(rules["default"])
        elif key in parsed.values:
            out_val = parsed.values[key]
        else:
            out_val = _sanitized_placeholder(key, var_type, is_secret=False)

        if any(ch.isspace() for ch in out_val):
            out_val = f'"{out_val}"'
        lines.append(f"{key}={out_val}")

    return "\n".join(lines) + "\n"


def format_validation_text(report: ValidationReport) -> str:
    """Format a ValidationReport for terminal output."""
    status = "PASS" if report.is_valid else "FAIL"
    lines = [
        f"[{status}] Checked {report.checked_keys} key(s): "
        f"{len(report.errors)} error(s), {len(report.warnings)} warning(s)"
    ]
    for issue in report.issues:
        loc = f" (line {issue.line})" if issue.line is not None else ""
        lines.append(f"  [{issue.severity.upper()}] {issue.code}{loc}: {issue.message}")
    return "\n".join(lines)
