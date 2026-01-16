from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Centralized config for both API and scheduler containers.
    Everything is driven via env vars so deployments are explicit and debuggable.
    """

    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    # Shared
    database_url: str = "postgresql+asyncpg://consuma:consuma@localhost:5432/consuma"
    log_level: str = "INFO"

    # Scheduler
    scheduler_poll_interval_seconds: float = 1.0
    scheduler_batch_size: int = 50
    scheduler_lease_seconds: int = 30
    scheduler_max_concurrency: int = 20
    scheduler_response_json_max_bytes: int = 1_000_000
    scheduler_response_text_max_bytes: int = 20_000

    # HTTP client limits (scheduler)
    http_max_keepalive_connections: int = 20
    http_max_connections: int = 50


settings = Settings()

