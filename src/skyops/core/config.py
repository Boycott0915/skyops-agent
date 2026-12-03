from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_name: str = "SkyOps Agent"
    app_version: str = "0.1.0"
    log_level: str = "INFO"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    database_url: str = "postgresql+asyncpg://skyops:skyops@localhost:5432/skyops"
    llm_enabled: bool = False
    real_device_write_enabled: bool = False
    oidc_required: bool = False
    oidc_issuer: str = "http://localhost:8080/realms/skyops"
    oidc_audience: str = "skyops-api"
    oidc_jwks_url: str | None = None
    oidc_public_key_pem: str | None = None
    otel_enabled: bool = True
    otel_exporter_endpoint: str | None = None
    langfuse_enabled: bool = False
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "http://localhost:3000"

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
