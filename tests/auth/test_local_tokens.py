"""Local access-token and password verification contracts."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from backend.api.auth.config import JWTSettings
from backend.api.auth.passwords import hash_password, verify_password
from backend.api.auth.service import AuthService, InvalidAccessToken


def test_passwords_are_salted_and_verified_without_truncation() -> None:
    password = "synthetic-비밀번호-12345"
    first = hash_password(password)
    second = hash_password(password)
    assert first != second and password not in first
    assert verify_password(password, first)
    assert not verify_password(password + "x", first)
    assert not verify_password(password, None)
    assert not verify_password(password, "invalid-hash")


def test_short_signing_keys_are_rejected() -> None:
    with pytest.raises(ValidationError):
        JWTSettings(secret_key=SecretStr("too-short"))


def test_local_token_round_trip(jwt_settings: JWTSettings) -> None:
    service = AuthService(jwt_settings)
    user_id = uuid4()
    session_id = uuid4()
    token = service.issue_token(user_id, session_id)
    assert service.verify_token(token).user_id == user_id
    assert service.verify_token(token).session_id == session_id
    assert token != service.issue_token(user_id, session_id)


@pytest.mark.parametrize(
    "case",
    [
        "expired",
        "audience",
        "issuer",
        "signature",
        "type",
        "missing_exp",
        "algorithm",
        "bad_sub",
        "id_token",
    ],
)
def test_invalid_access_tokens_are_rejected(jwt_settings: JWTSettings, case: str) -> None:
    service = AuthService(jwt_settings)
    now = datetime.now(UTC)
    claims = {
        "sub": str(uuid4()),
        "sid": str(uuid4()),
        "iss": jwt_settings.issuer,
        "aud": jwt_settings.audience,
        "iat": now,
        "exp": now + timedelta(minutes=15),
        "jti": str(uuid4()),
        "token_use": "access",
    }
    key = jwt_settings.secret_key.get_secret_value()
    headers = {"typ": "at+jwt"}
    if case == "expired":
        claims.update(iat=now - timedelta(minutes=2), exp=now - timedelta(minutes=1))
    elif case == "audience":
        claims["aud"] = "some-other-api"
    elif case == "issuer":
        claims["iss"] = "some-other-issuer"
    elif case == "signature":
        key = "different-synthetic-key-at-least-32-bytes"
    elif case == "type":
        headers["typ"] = "JWT"
    elif case == "missing_exp":
        del claims["exp"]
    elif case == "bad_sub":
        claims["sub"] = "not-a-uuid"
    elif case == "id_token":
        claims["token_use"] = "id"
    algorithm = "HS512" if case == "algorithm" else "HS256"
    token = jwt.encode(claims, key, algorithm=algorithm, headers=headers)
    with pytest.raises(InvalidAccessToken):
        service.verify_token(token)
