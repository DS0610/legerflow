"""Local password verification and short-lived HS256 access tokens."""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from anyio import CapacityLimiter, to_thread

from backend.api.auth.config import JWTSettings
from backend.api.auth.passwords import hash_password, verify_password


class InvalidAccessToken(Exception):
    pass


@dataclass(frozen=True)
class AccessIdentity:
    user_id: UUID
    session_id: UUID


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def refresh_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class AuthService:
    def __init__(self, settings: JWTSettings) -> None:
        if settings.secret_key is None:
            raise ValueError("JWT_SECRET_KEY is required")
        self.settings = settings
        self._secret = settings.secret_key.get_secret_value()
        self._password_limiter = CapacityLimiter(4)

    async def hash_password(self, password: str) -> str:
        return await to_thread.run_sync(hash_password, password, limiter=self._password_limiter)

    async def verify_password(self, password: str, stored_hash: str | None) -> bool:
        return await to_thread.run_sync(
            verify_password,
            password,
            stored_hash,
            limiter=self._password_limiter,
        )

    def issue_token(self, user_id: UUID, session_id: UUID) -> str:
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "sub": str(user_id),
                "sid": str(session_id),
                "iss": self.settings.issuer,
                "aud": self.settings.audience,
                "iat": now,
                "exp": now + timedelta(minutes=self.settings.access_token_minutes),
                "jti": str(uuid4()),
                "token_use": "access",
            },
            self._secret,
            algorithm="HS256",
            headers={"typ": "at+jwt"},
        )

    def verify_token(self, token: str) -> AccessIdentity:
        try:
            if len(token) > 8192:
                raise InvalidAccessToken()
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "HS256" or header.get("typ") != "at+jwt" or header.get("crit"):
                raise InvalidAccessToken()
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=["HS256"],
                issuer=self.settings.issuer,
                audience=self.settings.audience,
                options={"require": ["sub", "sid", "iss", "aud", "iat", "exp", "jti", "token_use"]},
            )
            if claims["token_use"] != "access":
                raise InvalidAccessToken()
            return AccessIdentity(user_id=UUID(claims["sub"]), session_id=UUID(claims["sid"]))
        except jwt.PyJWTError, ValueError, TypeError, KeyError:
            raise InvalidAccessToken() from None
