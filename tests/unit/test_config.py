"""Settings validation without loading the developer's .env."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.api.core.config import Settings


def test_environment_variables_override_dotenv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "APP_NAME=From dotenv\nAPP_ENVIRONMENT=development\nPOSTGRES_PASSWORD=test-only\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_NAME", "From environment")
    monkeypatch.setenv("APP_ENVIRONMENT", "test")

    settings = Settings()

    assert settings.name == "From environment"
    assert settings.environment == "test"


def test_invalid_environment_is_rejected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("APP_ENVIRONMENT", "prodution")

    with pytest.raises(ValidationError, match="environment"):
        Settings()
