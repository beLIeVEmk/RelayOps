"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Central configuration for the RelayOps backend."""

    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "RelayOps"
    app_env: Literal["development", "test", "production"] = "development"
    app_secret_key: str = "change-me-in-production"
    log_level: str = "INFO"

    # Auth / JWT
    jwt_secret_key: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = Field(default=60, ge=1)

    # MongoDB
    mongodb_url: str = "mongodb://localhost:27017"
    mongodb_database: str = "relayops"

    # Redis & Celery (configured now for shared env consistency)
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"

    # Encryption & Email
    encryption_key: str = "change-me-in-production"
    email_provider: str = "resend"
    resend_api_key: str = ""
    email_from: str = "alerts@example.com"
    smtp_host: str = "localhost"
    smtp_port: int = Field(default=1025, ge=1)
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = False

    # Incident & health thresholds
    endpoint_degraded_threshold: int = Field(default=2, ge=1)
    incident_failure_threshold: int = Field(default=5, ge=1)

    # Rate limiting (per client IP per minute)
    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = Field(default=120, ge=1)

    # Webhook security & limits
    allow_local_webhook_urls: bool = False
    max_endpoint_event_types: int = Field(default=50, ge=1)
    secret_rotation_grace_hours: int = Field(default=24, ge=1)

    # Event & delivery defaults
    max_event_payload_bytes: int = Field(default=262144, ge=1024)
    default_delivery_max_attempts: int = Field(default=5, ge=1)
    webhook_request_timeout_seconds: float = Field(default=10.0, ge=1.0)
    delivery_lease_seconds: int = Field(default=60, ge=10)
    max_response_excerpt_chars: int = Field(default=1024, ge=128)
    retry_base_delay_seconds: int = Field(default=5, ge=1)
    retry_jitter_ratio: float = Field(default=0.2, ge=0.0, le=0.5)
    dispatcher_interval_seconds: int = Field(default=15, ge=5)
    queued_orphan_grace_seconds: int = Field(default=30, ge=5)

    # CORS
    frontend_url: str = "http://localhost:5173"

    @property
    def is_local_webhook_allowed(self) -> bool:
        """Allow local webhook URLs only when explicitly enabled outside production."""
        return self.app_env != "production" and self.allow_local_webhook_urls

    @property
    def jwt_expire_seconds(self) -> int:
        """Return JWT access token lifetime in seconds."""
        return self.jwt_expire_minutes * 60


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
