"""Local JWT settings supplied through .env or environment variables."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class JWTSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="JWT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )
    secret_key: SecretStr | None = None
    issuer: str = Field(default="financial-transaction-system", min_length=1)
    audience: str = Field(default="financial-transaction-api", min_length=1)
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    idle_timeout_seconds: int = Field(default=1800, ge=60, le=1800)
    session_max_seconds: int = Field(default=7200, ge=300, le=86400)
    allowed_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    ]

    @field_validator("secret_key")
    @classmethod
    def validate_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value().encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes")
        return value
