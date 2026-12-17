"""Database configuration contracts using only synthetic credentials."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.database.config import DatabaseSettings


@pytest.fixture(autouse=True)
def isolated_postgres_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HOST", "PORT", "DB", "USER", "PASSWORD"):
        monkeypatch.delenv(f"POSTGRES_{name}", raising=False)


def test_dotenv_loading_and_environment_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text(
        "POSTGRES_HOST=127.0.0.1\n"
        "POSTGRES_PORT=5433\n"
        "POSTGRES_DB=test_database\n"
        "POSTGRES_USER=test_user\n"
        "POSTGRES_PASSWORD='synthetic@:/?#%비밀번호'\n"
        "APP_ENVIRONMENT=test\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("POSTGRES_HOST", "db")

    settings = DatabaseSettings()
    url = settings.sqlalchemy_url

    assert (settings.host, settings.port, settings.db, settings.user) == (
        "db",
        5433,
        "test_database",
        "test_user",
    )
    assert url.drivername == "postgresql+psycopg"
    assert (url.host, url.port, url.database, url.username) == (
        "db",
        5433,
        "test_database",
        "test_user",
    )
    assert url.password == "synthetic@:/?#%비밀번호"
    assert url.password not in repr(settings)
    assert url.password not in settings.model_dump_json()
    assert url.password not in str(url)


@pytest.mark.parametrize("port", ["0", "65536", "not-a-port"])
def test_invalid_port_is_rejected(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "synthetic-password")
    monkeypatch.setenv("POSTGRES_PORT", port)

    with pytest.raises(ValidationError, match="port"):
        DatabaseSettings()


@pytest.mark.parametrize("password", [None, ""])
def test_password_is_required(monkeypatch: pytest.MonkeyPatch, password: str | None) -> None:
    if password is not None:
        monkeypatch.setenv("POSTGRES_PASSWORD", password)

    with pytest.raises(ValidationError, match="password") as error:
        DatabaseSettings()

    assert "input_value" not in str(error.value)
