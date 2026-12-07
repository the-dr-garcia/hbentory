"""MCP server settings, read from environment variables (or a .env file)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    product_api_url: str = "http://localhost:5001"
    product_api_timeout_s: float = 5.0

    # Read-only role (hbntory_readonly); stock tools report STOCK_DB_UNAVAILABLE without it.
    stock_database_url: str = ""

    # Streamable HTTP endpoint: http://<host>:<port>/mcp
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8002
    # Host headers accepted (DNS rebinding protection). "name:*" allows any port.
    mcp_allowed_hosts: str = "localhost:*,127.0.0.1:*,product-mcp-server:*"


@lru_cache
def get_settings() -> Settings:
    return Settings()
