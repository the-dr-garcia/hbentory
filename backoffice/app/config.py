"""Backoffice settings, read from environment variables (or a .env file)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://hbntory:hbntory@localhost:5433/hbntory"  # compose publishes the DB on 5433
    product_api_url: str = "http://localhost:5001"
    product_api_timeout_s: float = 5.0

    # Signs the Backoffice session cookie. Required to run the web app.
    session_secret: str | None = None
    session_https_only: bool = False
    session_max_age_s: int = 8 * 60 * 60

    # Seed-only secrets. Never stored as plain text: the seed script hashes them.
    admin_username: str = "admin"
    admin_password: str | None = None
    demo_user_password: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
