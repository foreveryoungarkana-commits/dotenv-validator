"""Command-line interface for dotenv-validator."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from .parser import parse_env_file
from .validator import (
    format_validation_text,
    generate_env_example,
    load_schema,
    validate_env,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the envcheck CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="envcheck",
        description=".env file parser, schema validator, linter, and .env.example generator.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_check = subparsers.add_parser("check", help="Validate and lint a .env file.")
    p_check.add_argument("env_file", help="Path to the .env file.")
    p_check.add_argument("--schema", default=None, help="Path to JSON schema file.")
    p_check.add_argument(
        "--strict",
        action="store_true",
        help="Warn on keys present in .env that are not declared in the schema.",
    )
    p_check.add_argument("--json", action="store_true", dest="as_json", help="Output report as JSON.")

    p_example = subparsers.add_parser("example", help="Generate a sanitized .env.example file.")
    p_example.add_argument("env_file", help="Path to the source .env file.")
    p_example.add_argument("--schema", default=None, help="Optional JSON schema for descriptions/defaults.")
    p_example.add_argument("-o", "--output", default=None, help="Output file path (default: stdout).")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run envcheck CLI and return exit status code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        parsed = parse_env_file(args.env_file)
    except OSError as exc:
        print(f"Error reading '{args.env_file}': {exc}", file=sys.stderr)
        return 2

    schema = None
    if args.schema:
        try:
            schema = load_schema(args.schema)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"Error loading schema '{args.schema}': {exc}", file=sys.stderr)
            return 2

    if args.command == "check":
        report = validate_env(parsed, schema=schema, strict=args.strict)
        if args.as_json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            print(format_validation_text(report))
        return 0 if report.is_valid else 1

    if args.command == "example":
        rendered = generate_env_example(parsed, schema=schema)
        if args.output:
            Path(args.output).write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
        return 0

    return 1
