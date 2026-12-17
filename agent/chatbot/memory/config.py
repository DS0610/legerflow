"""Conversation retention and bounded Redis configuration."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class ChatMemorySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CHAT_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6379/0")
    idle_seconds: int = Field(default=1800, ge=60, le=86400)
    worker_interval_seconds: int = Field(default=15, ge=1, le=60)
    archive_grace_seconds: int = Field(default=3600, ge=60, le=86400)
    summary_retention_days: int = Field(default=90, ge=1, le=3650)
    max_turns: int = Field(default=50, ge=1, le=200)
    max_bytes: int = Field(default=262144, ge=4096, le=1048576)
