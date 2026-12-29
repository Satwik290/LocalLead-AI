from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo-root .env when run from a checkout; absent in containers (they get real env vars).
_ENV_FILE = (
    Path(__file__).resolve().parents[4] / ".env"
    if len(Path(__file__).resolve().parents) > 4
    else None
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    app_env: str = "development"
    secret_key: str = ""
    web_origin: str = "http://localhost:3000"
    # The public demo: guest sign-in only, and every change is refused.
    demo_mode: bool = False
    database_url: str = "postgresql+psycopg://ll_app@127.0.0.1:5433/locallead"
    worker_database_url: str = "postgresql+psycopg://ll_worker@127.0.0.1:5433/locallead"
    migration_database_url: str = "postgresql+psycopg://ll_owner@127.0.0.1:5433/locallead"

    llm_api_key: str = ""
    llm_model: str = "gemini-3.6-flash"
    llm_min_interval_seconds: float = 6
    # Backup when Gemini refuses. No key means no backup; leave it empty for quality runs.
    openrouter_api_key: str = ""
    llm_fallback_model: str = "nvidia/nemotron-3.5-super-vl:free"
    # Tracing: both keys turn it on, and prompts then go to this server.
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = "https://cloud.langfuse.com"
    # Google's paid prices from 1 January 2027, used for estimates on the free tier too.
    llm_input_usd_per_mtok: float = 1.50
    llm_output_usd_per_mtok: float = 7.50

    @model_validator(mode="after")
    def _strong_secret_outside_development(self):
        if self.app_env != "development" and len(self.secret_key) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters outside development")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
