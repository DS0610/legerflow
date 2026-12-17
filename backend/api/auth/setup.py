"""Create a local signing key without displaying it or replacing an existing key."""

import os
import secrets
from pathlib import Path

from dotenv import dotenv_values

from backend.api.auth.config import JWTSettings


def initialize_signing_key() -> bool:
    path = Path(".env")
    if "JWT_SECRET_KEY" in os.environ or "JWT_SECRET_KEY" in dotenv_values(path):
        if JWTSettings().secret_key is None:
            raise ValueError("An existing JWT_SECRET_KEY must not be empty")
        return False
    key = secrets.token_urlsafe(48)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as env_file:
        env_file.write(f"\n# Local JWT signing key\nJWT_SECRET_KEY={key}\n")
    path.chmod(0o600)
    return True


if __name__ == "__main__":
    try:
        created = initialize_signing_key()
    except ValueError:
        raise SystemExit(
            "Existing JWT settings are invalid; values have not been displayed."
        ) from None
    print("JWT signing key added to .env." if created else "Existing JWT signing key preserved.")
