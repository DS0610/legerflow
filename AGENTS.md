# Repository Guidelines

## Project Structure & Module Organization

This workspace currently contains only a local Python virtual environment (`.venv/`). No application source, tests, assets, or dependency manifests are present. Use the following layout when introducing the initial implementation:

- `src/financial_transaction_system/` for application modules.
- `tests/` for automated tests, organized to mirror source modules.
- `docs/` for architecture notes and development instructions.

Keep `.venv/`, generated files, and local configuration out of version control. Add a `.gitignore` when initializing Git.

## Build, Test, and Development Commands

- `source .venv/bin/activate` activates the existing environment on macOS or Linux.
- `python --version` checks the interpreter selected by that environment.

No build, application startup, lint, or test commands are configured yet. When adding tooling, declare dependencies in a project manifest and document reproducible installation and execution commands. Do not assume that `pytest`, a formatter, or other development tools are installed.

## Coding Style & Naming Conventions

For new Python code, use four-space indentation, `snake_case` for modules and functions, `PascalCase` for classes, and `UPPER_CASE` for constants. Add type hints to public interfaces and keep modules focused on one responsibility. No formatter or linter configuration currently exists; establish shared configuration before requiring tool-specific checks.

## Testing Guidelines

There is no test framework or coverage threshold yet. If adopting pytest, place tests in `tests/test_*.py`, name test functions `test_*`, and run them with `python -m pytest` after declaring and installing pytest. For transaction logic, cover amount validation, precision, duplicate requests, failure handling, and balance invariants as applicable. Use synthetic test data.

## Commit & Pull Request Guidelines

This directory is not currently a Git repository, so no commit conventions can be inferred. After initialization, use concise, imperative subjects such as `Add transaction validation`. Pull requests should explain the change, link relevant issues, and report validation performed and any checks not run.

## Security & Configuration

Never commit credentials, account details, or real transaction records. Read secrets from environment variables and provide placeholder values in configuration examples. Use decimal arithmetic rather than binary floating point for monetary calculations.
