"""Local authentication settings containing synthetic test-only keys."""

import pytest
from pydantic import SecretStr

from backend.api.auth.config import JWTSettings


@pytest.fixture
def jwt_settings() -> JWTSettings:
    return JWTSettings(secret_key=SecretStr("synthetic-test-only-signing-key-".ljust(64, "x")))
