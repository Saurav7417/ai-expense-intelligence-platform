"""Central configuration. Every setting comes from environment variables (see .env.example)."""
from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

INSECURE_DEFAULT_SECRET = "change-me-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://expense:expense_dev_pw@localhost:5432/expense_db"
    secret_key: str = INSECURE_DEFAULT_SECRET
    access_token_minutes: int = 60
    cors_origins: str = "http://localhost:5173"
    currency: str = "INR"

    # LLM (server side only). provider "none" disables the LLM; the app still works
    # through the deterministic rules path.
    llm_provider: Literal["none", "openai", "anthropic"] = "none"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""  # optional: OpenAI-compatible gateways
    llm_timeout_seconds: float = 15.0
    llm_max_retries: int = 2
    llm_max_rows_per_import: int = 200
    llm_batch_size: int = 20

    # Uncalibrated, model-reported number used only to route rows to the review queue.
    review_confidence_threshold: float = 0.7

    rate_limit_enabled: bool = True
    bcrypt_rounds: int = 12
    demo_password: str = "demo-password-123"

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_postgres_driver(cls, v: str) -> str:
        # Managed Postgres providers (Render, Railway, etc.) supply postgres:// or postgresql://.
        # SQLAlchemy defaults those to psycopg2, whereas this app installs psycopg v3.
        if isinstance(v, str):
            if v.startswith("postgres://"):
                return "postgresql+psycopg://" + v[len("postgres://"):]
            if v.startswith("postgresql://"):
                return "postgresql+psycopg://" + v[len("postgresql://"):]
        return v

    def validate_for_production(self) -> None:
        weak = (self.secret_key == INSECURE_DEFAULT_SECRET or len(self.secret_key) < 32
                or self.secret_key.upper().startswith("CHANGE"))
        if self.env == "production" and weak:
            raise RuntimeError("SECRET_KEY must be set to a random value of 32+ characters in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
