from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


def _parse_rate_limit(value: int | str) -> int:
    if isinstance(value, int):
        return value
    head = str(value).strip().split("/", 1)[0]
    return int(head)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="MEMORA_", extra="ignore")

    app_name: str = "Memora"
    environment: str = "development"
    debug: bool = False
    database_url: str = "postgresql+asyncpg://memora:memora@localhost:5432/memora"

    admin_token: str = "dev-admin-token-change-me"
    session_secret_key: str = "dev-session-secret-change-me"
    session_ttl_seconds: int = 1800

    cors_allowed_origins: str = "http://localhost:5173"
    max_request_body_bytes: int = 1_048_576
    max_pointer_bytes: int = 524_288
    default_pointer_ttl_seconds: int = 3600

    rate_limit_general: int | str = 120
    rate_limit_embedding: int | str = 30
    rate_limit_compaction: int | str = 5

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allowed_origins.split(",") if origin.strip()]

    @property
    def general_limit_per_minute(self) -> int:
        return _parse_rate_limit(self.rate_limit_general)

    @property
    def embedding_limit_per_minute(self) -> int:
        return _parse_rate_limit(self.rate_limit_embedding)

    @property
    def compaction_limit_per_minute(self) -> int:
        return _parse_rate_limit(self.rate_limit_compaction)

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
