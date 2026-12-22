"""Unit tests for envcheck."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from envcheck.cli import main
from envcheck.parser import parse_env_text
from envcheck.validator import (
    format_validation_text,
    generate_env_example,
    validate_env,
)


class TestEnvParser(unittest.TestCase):
    def test_parse_valid_syntax_quotes_and_exports(self) -> None:
        raw = """
# Comment line
export APP_NAME="My App\\nV1"
SINGLE='hello # not a comment'
UNQUOTED=plain_value # inline comment
EMPTY=
"""
        parsed = parse_env_text(raw)
        self.assertEqual(parsed.syntax_errors, [])
        self.assertEqual(parsed.duplicates, [])
        self.assertEqual(parsed.values["APP_NAME"], "My App\nV1")
        self.assertEqual(parsed.values["SINGLE"], "hello # not a comment")
        self.assertEqual(parsed.values["UNQUOTED"], "plain_value")
        self.assertEqual(parsed.values["EMPTY"], "")

    def test_parse_syntax_errors_and_duplicates(self) -> None:
        raw = """
BAD_LINE_NO_EQUALS
123INVALID=abc
UNCLOSED="missing end
FOO=1
FOO=2
"""
        parsed = parse_env_text(raw)
        self.assertEqual(len(parsed.syntax_errors), 3)
        self.assertEqual(parsed.duplicates, [("FOO", 5, 6)])


class TestEnvValidatorAndGenerator(unittest.TestCase):
    def test_validate_all_types_and_constraints(self) -> None:
        schema = {
            "APP_ENV": {"type": "str", "required": True, "choices": ["dev", "prod"]},
            "WORKERS": {"type": "int", "min": 1, "max": 16},
            "RATE": {"type": "float", "min": 0.0, "max": 1.0},
            "DEBUG": {"type": "bool"},
            "API_URL": {"type": "url", "required": True},
            "ADMIN_EMAIL": {"type": "email", "required": True},
            "PORT": {"type": "port", "required": True},
            "API_SECRET": {"type": "str", "required": True, "secret": True},
        }
        good_env = """
APP_ENV=prod
WORKERS=4
RATE=0.75
DEBUG=true
API_URL=https://api.example.com/v1
ADMIN_EMAIL=ops@example.com
PORT=8443
API_SECRET=sUp3r_L0ng_R4nd0m_S3cr3t_Val!
"""
        report = validate_env(parse_env_text(good_env), schema=schema, strict=True)
        self.assertTrue(report.is_valid)
        self.assertEqual(len(report.warnings), 0)

    def test_validate_errors_and_weak_secrets(self) -> None:
        schema = {
            "PORT": {"type": "port", "required": True},
            "API_URL": {"type": "url", "required": True},
            "ADMIN_EMAIL": {"type": "email", "required": True},
            "DEBUG": {"type": "bool"},
            "MISSING_KEY": {"type": "str", "required": True},
        }
        bad_env = """
PORT=99999
API_URL=not-a-url
ADMIN_EMAIL=bad-email
DEBUG=maybe
JWT_SECRET=changeme
EXTRA_VAR=hello
"""
        report = validate_env(parse_env_text(bad_env), schema=schema, strict=True)
        self.assertFalse(report.is_valid)
        err_codes = {i.code for i in report.errors}
        warn_codes = {i.code for i in report.warnings}
        self.assertIn("PORT_OUT_OF_RANGE", err_codes)
        self.assertIn("INVALID_URL", err_codes)
        self.assertIn("INVALID_EMAIL", err_codes)
        self.assertIn("INVALID_BOOL", err_codes)
        self.assertIn("MISSING_REQUIRED", err_codes)
        self.assertIn("WEAK_SECRET", warn_codes)
        self.assertIn("UNKNOWN_KEY", warn_codes)
        self.assertIn("[FAIL]", format_validation_text(report))

    def test_generate_sanitized_env_example(self) -> None:
        parsed = parse_env_text("PORT=8080\nDB_PASSWORD=super_secret_real_pass\nAPP_NAME=My App\n")
        schema = {
            "PORT": {"type": "port", "required": True, "default": "8080", "description": "Server port"},
            "DB_PASSWORD": {"type": "str", "required": True, "secret": True, "description": "Database password"},
            "ADMIN_EMAIL": {"type": "email", "required": False},
        }
        example = generate_env_example(parsed, schema=schema)
        self.assertNotIn("super_secret_real_pass", example)
        self.assertIn("DB_PASSWORD=your-db-password-here", example)
        self.assertIn("PORT=8080", example)
        self.assertIn('APP_NAME="My App"', example)
        self.assertIn("ADMIN_EMAIL=admin@example.com", example)


class TestEnvCheckCLI(unittest.TestCase):
    def test_cli_check_and_example(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_p = Path(tmp) / ".env"
            schema_p = Path(tmp) / "schema.json"
            example_p = Path(tmp) / ".env.example"

            env_p.write_text(
                "PORT=8080\nAPI_TOKEN=real_secret_token_value_123\n",
                encoding="utf-8",
            )
            schema_p.write_text(
                json.dumps(
                    {
                        "PORT": {"type": "port", "required": True},
                        "API_TOKEN": {"type": "str", "required": True, "secret": True},
                    }
                ),
                encoding="utf-8",
            )

            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["check", str(env_p), "--schema", str(schema_p), "--json"])
            self.assertEqual(code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["valid"])

            code = main(["example", str(env_p), "--schema", str(schema_p), "-o", str(example_p)])
            self.assertEqual(code, 0)
            content = example_p.read_text(encoding="utf-8")
            self.assertNotIn("real_secret_token_value_123", content)
            self.assertIn("API_TOKEN=your-api-token-here", content)

    def test_cli_check_fails_on_invalid_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_p = Path(tmp) / ".env"
            env_p.write_text("BROKEN_LINE\n", encoding="utf-8")
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["check", str(env_p)])
            self.assertEqual(code, 1)
            self.assertIn("SYNTAX_ERROR", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
