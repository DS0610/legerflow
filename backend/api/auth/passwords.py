"""Salted password hashes using a documented scrypt work factor."""

import base64
import hashlib
import hmac
import secrets
from functools import lru_cache

N, R, P = 2**15, 8, 3


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=N,
        r=R,
        p=P,
        dklen=64,
        maxmem=64 * 1024**2,
    )
    return "$".join(
        (
            "scrypt",
            str(N),
            str(R),
            str(P),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        )
    )


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return hash_password("synthetic-dummy-password-not-a-user-credential")


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Hash nonexistent users' attempts too, without accepting a dummy login."""
    encoded = stored_hash if stored_hash is not None else _dummy_hash()
    try:
        algorithm, n, r, p, salt_value, digest_value = encoded.split("$")
        if (algorithm, n, r, p) != ("scrypt", str(N), str(R), str(P)):
            return False
        salt = base64.b64decode(salt_value, validate=True)
        expected = base64.b64decode(digest_value, validate=True)
        if len(salt) != 16 or len(expected) != 64:
            return False
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=N,
            r=R,
            p=P,
            dklen=64,
            maxmem=64 * 1024**2,
        )
        return hmac.compare_digest(actual, expected) and stored_hash is not None
    except ValueError, TypeError:
        return False
