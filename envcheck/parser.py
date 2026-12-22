"""Parser for .env files with line-accurate syntax and duplicate-key tracking."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class EnvEntry:
    """Single key-value definition parsed from a .env file."""

    key: str
    value: str
    line: int
    quoted: bool = False


@dataclass(frozen=True)
class ParseErrorInfo:
    """Syntax issue encountered while parsing a .env line."""

    line: int
    message: str
    raw_line: str


@dataclass
class ParsedEnv:
    """Complete parse result of a .env document."""

    entries: list[EnvEntry] = field(default_factory=list)
    values: dict[str, str] = field(default_factory=dict)
    duplicates: list[tuple[str, int, int]] = field(default_factory=list)  # (key, first_line, dup_line)
    syntax_errors: list[ParseErrorInfo] = field(default_factory=list)


def _unescape_double_quoted(raw: str) -> str:
    replacements = {"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\"}
    out: list[str] = []
    idx = 0
    length = len(raw)
    while idx < length:
        ch = raw[idx]
        if ch == "\\" and idx + 1 < length and raw[idx + 1] in replacements:
            out.append(replacements[raw[idx + 1]])
            idx += 2
        else:
            out.append(ch)
            idx += 1
    return "".join(out)


def _parse_quoted_value(raw_val: str, quote_char: str) -> tuple[str | None, str | None]:
    """Parse a single- or double-quoted value, returning `(value, error_msg)`."""
    idx = 1
    length = len(raw_val)
    while idx < length:
        ch = raw_val[idx]
        if quote_char == '"' and ch == "\\" and idx + 1 < length:
            idx += 2
            continue
        if ch == quote_char:
            inner = raw_val[1:idx]
            trailing = raw_val[idx + 1 :].strip()
            if trailing and not trailing.startswith("#"):
                return None, f"Unexpected trailing characters after closing {quote_char}: {trailing!r}"
            val = _unescape_double_quoted(inner) if quote_char == '"' else inner
            return val, None
        idx += 1
    return None, f"Unclosed {quote_char} quote"


def _strip_inline_comment(raw_val: str) -> str:
    """Strip an unquoted inline comment preceded by whitespace (e.g. `foo # note`)."""
    for idx, ch in enumerate(raw_val):
        if ch == "#" and (idx == 0 or raw_val[idx - 1].isspace()):
            return raw_val[:idx].rstrip()
    return raw_val.strip()


def parse_env_text(text: str) -> ParsedEnv:
    """Parse .env file text into entries, values, duplicate records, and syntax errors."""
    result = ParsedEnv()
    first_seen: dict[str, int] = {}

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        body = stripped
        if body.startswith("export ") or body.startswith("export\t"):
            body = body[6:].strip()

        if "=" not in body:
            result.syntax_errors.append(
                ParseErrorInfo(line=line_no, message="Missing '=' separator", raw_line=raw_line)
            )
            continue

        raw_key, raw_val = body.split("=", 1)
        key = raw_key.strip()
        if not _KEY_RE.match(key):
            result.syntax_errors.append(
                ParseErrorInfo(
                    line=line_no,
                    message=f"Invalid variable name {key!r}",
                    raw_line=raw_line,
                )
            )
            continue

        val_stripped = raw_val.lstrip()
        quoted = False
        if val_stripped.startswith(('"', "'")):
            quoted = True
            parsed_val, err = _parse_quoted_value(val_stripped, val_stripped[0])
            if err is not None or parsed_val is None:
                result.syntax_errors.append(
                    ParseErrorInfo(line=line_no, message=err or "Invalid quoted value", raw_line=raw_line)
                )
                continue
            value = parsed_val
        else:
            value = _strip_inline_comment(raw_val)

        if key in first_seen:
            result.duplicates.append((key, first_seen[key], line_no))
        else:
            first_seen[key] = line_no

        result.entries.append(EnvEntry(key=key, value=value, line=line_no, quoted=quoted))
        result.values[key] = value

    return result


def parse_env_file(path: str | Path) -> ParsedEnv:
    """Read and parse a .env file from disk."""
    content = Path(path).read_text(encoding="utf-8")
    return parse_env_text(content)
