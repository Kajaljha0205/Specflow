"""Application configuration via Pydantic v2 BaseSettings."""

from functools import lru_cache
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Specflow API"
    app_version: str = "0.1.0"
    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # Database (SQLite default for zero-setup local dev; Supabase/Neon PostgreSQL in prod)
    database_url: str = Field(default="sqlite+aiosqlite:///./pm_harness_dev.db")

    # Object Storage (Supabase S3-compatible Storage / R2 / AWS S3)
    s3_endpoint_url: str | None = Field(default=None)
    s3_region: str = Field(default="us-east-1")
    s3_bucket: str = Field(default="pm-harness-artifacts")
    s3_access_key: str = Field(default="")
    s3_secret_key: SecretStr = Field(default=SecretStr(""))

    # Security — AES-256-GCM master key (32-byte base64url or standard base64)
    master_encryption_key: SecretStr = Field(
        default=SecretStr("MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
    )
    master_encryption_key_version: str = Field(default="v1")

    # Session signing
    session_secret_key: SecretStr = Field(
        default=SecretStr("dev-session-secret-change-me-in-production-32bytes")
    )
    session_cookie_name: str = Field(default="pm_harness_session")
    session_max_age_seconds: int = Field(default=60 * 60 * 24 * 7)  # 7 days

    # Google OAuth 2.0
    google_client_id: str = Field(default="")
    google_client_secret: SecretStr = Field(default=SecretStr(""))
    google_redirect_uri: str = Field(
        default="http://localhost:8000/api/auth/google/callback"
    )

    # Local-only dev bypass (disabled automatically in production)
    dev_auth_bypass: bool = Field(default=False)

    # CORS / Frontend
    frontend_origin: str = Field(default="http://localhost:3000")

    # Upload limits
    max_upload_bytes: int = Field(default=10 * 1024 * 1024)  # 10 MB

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
