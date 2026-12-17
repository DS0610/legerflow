"""Validated application settings loaded from environment variables."""

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """APP_* environment variables override values in the working directory's .env."""

    model_config = SettingsConfigDict(
        env_prefix="APP_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # The same .env can contain Compose's POSTGRES_* variables.
    )

    name: str = Field(default="Financial Transaction System", min_length=1)
    environment: Literal["development", "test", "production"] = "development"
