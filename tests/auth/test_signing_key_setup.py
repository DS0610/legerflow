"""Signing-key setup preserves existing .env values and never prints the key."""

from pathlib import Path

import pytest
from dotenv import dotenv_values

from backend.api.auth.setup import initialize_signing_key


def test_key_setup_preserves_existing_configuration(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    path = tmp_path / ".env"
    path.write_text("POSTGRES_PASSWORD=synthetic-db-value\n", encoding="utf-8")
    assert initialize_signing_key()
    first = path.read_text()
    key = dotenv_values(path)["JWT_SECRET_KEY"]
    assert key and len(key) >= 32
    assert "POSTGRES_PASSWORD=synthetic-db-value" in first
    assert not initialize_signing_key()
    assert path.read_text() == first
    assert key not in capsys.readouterr().out
