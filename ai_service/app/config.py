"""AI service settings, read from environment variables (or a .env file)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mcp_url: str = "http://localhost:8002/mcp"

    # Any OpenAI-compatible chat API (Gemini, Groq, Ollama, ...).
    llm_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    llm_api_key: str = ""
    llm_model: str = "gemini-3.5-flash-lite"
    llm_timeout_s: float = 60.0
    # Optional "none" | "low" | "medium" | "high" for reasoning models; empty = provider default.
    llm_reasoning_effort: str = ""

    agent_max_steps: int = 8          # model turns that may call tools, per question
    agent_max_tool_calls: int = 12    # tool calls in total, per question
    max_question_chars: int = 500

    # True: /api/ask responses include the tool calls made. They are always logged.
    ai_debug: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
