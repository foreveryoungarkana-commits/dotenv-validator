"""Zero-dependency .env parser, schema validator, linter, and .env.example generator."""

from .parser import EnvEntry, ParsedEnv, ParseErrorInfo, parse_env_file, parse_env_text
from .validator import (
    ValidationIssue,
    ValidationReport,
    format_validation_text,
    generate_env_example,
    load_schema,
    validate_env,
)

__all__ = [
    "EnvEntry",
    "ParseErrorInfo",
    "ParsedEnv",
    "ValidationIssue",
    "ValidationReport",
    "format_validation_text",
    "generate_env_example",
    "load_schema",
    "parse_env_file",
    "parse_env_text",
    "validate_env",
]

__version__ = "1.0.0"
