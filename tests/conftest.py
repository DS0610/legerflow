"""Keep application tests independent of developer configuration and credentials."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_working_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Settings created inside tests must not load the repository's real .env."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_ENVIRONMENT", "test")
    monkeypatch.setenv("APP_NAME", "Financial Transaction System Test")
