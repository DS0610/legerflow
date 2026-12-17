"""PostgreSQL settings; constructing settings does not open a connection."""

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class DatabaseSettings(BaseSettings):
    """Read POSTGRES_* variables, with environment values taking precedence over .env."""

    model_config = SettingsConfigDict(
        env_prefix="POSTGRES_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=5432, ge=1, le=65535)
    db: str = Field(default="financial_transaction_system", min_length=1)
    user: str = Field(default="fts_dev", min_length=1)
    password: SecretStr = Field(min_length=1)

    @property
    def sqlalchemy_url(self) -> URL:
        """Build a URL object without manually escaping credentials.

        Pass this object directly to SQLAlchemy's engine factory. Its string
        representation masks the password and must not be used to connect.
        """
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.user,
            password=self.password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.db,
        )
