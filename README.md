# dotenv-validator

A zero-dependency `.env` file parser, schema validator, secret linter, and `.env.example` generator in Python.

## Features

- **Strict `.env` Parsing**: Handles comments, `export` prefixes, quoted strings, and escapes while catching syntax errors, malformed keys, unclosed quotes, and duplicate keys with line numbers.
- **Schema Validation**: Validates required variables, allowed choices, numeric ranges, regex patterns, and 7 built-in types: `str`, `int`, `float`, `bool`, `url`, `email`, and `port`.
- **Secret Hygiene Linting**: Warns when sensitive keys (`*_SECRET`, `*_KEY`, `*_TOKEN`, `*_PASSWORD`, or schema-marked secrets) use weak values or placeholder strings like `changeme` or `your_api_key`.
- **Sanitized `.env.example` Generator**: Produces clean, shareable `.env.example` templates with secret values safely redacted and optional schema descriptions included.

## Usage

### Lint and validate a `.env` file

```bash
# Lint syntax, duplicate keys, and weak/placeholder secrets
python -m envcheck check .env

# Validate against a JSON schema (with --strict to reject unknown keys)
python -m envcheck check .env --schema env.schema.json --strict

# Output structured JSON results for CI pipelines
python -m envcheck check .env --schema env.schema.json --json
```

### Generate a sanitized `.env.example`

```bash
python -m envcheck example .env --output .env.example
python -m envcheck example .env --schema env.schema.json --output .env.example
```

## Example Schema (`env.schema.json`)

```json
{
  "PORT": { "type": "port", "required": true, "default": "8080", "description": "HTTP port" },
  "DATABASE_URL": { "type": "url", "required": true, "secret": true },
  "DEBUG": { "type": "bool", "default": "false" },
  "ADMIN_EMAIL": { "type": "email", "required": true },
  "APP_ENV": { "type": "str", "choices": ["dev", "staging", "prod"] }
}
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## License

MIT License — see [LICENSE](LICENSE).
